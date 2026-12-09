"""Administra el modelo activo, la carga de registros, las versiones y el re-entrenamiento.

Todo queda en la base de datos: los registros de entrenamiento, el modelo serializado de cada
versión y las predicciones. El servicio no guarda archivos.
"""
import io
import threading
import time
from dataclasses import dataclass, field

import joblib
import pandas as pd
from sqlalchemy import bindparam, func, select, text, update
from sqlalchemy.orm import Session

from ..config import settings
from ..database import engine
from ..models import Dataset, Prediccion, VersionModelo
from . import entrenamiento as ml


class ModeloNoDisponible(RuntimeError):
    pass


class EntrenamientoEnCurso(RuntimeError):
    pass


@dataclass
class ResultadoCarga:
    dataset: Dataset
    filas_enviadas: int
    filas_cargadas: int
    filas_duplicadas: int
    filas_invalidas: int
    motivos_invalidas: dict[str, int] = field(default_factory=dict)

    @property
    def mensaje(self) -> str:
        return (
            f"Se enviaron {self.filas_enviadas} filas para carga: se cargaron {self.filas_cargadas} filas "
            f"exitosamente, {self.filas_duplicadas} filas no fueron cargadas por duplicidad y "
            f"{self.filas_invalidas} eran inválidas."
        )


class GestorModelo:
    def __init__(self):
        self._pipeline = None
        self._version: VersionModelo | None = None
        self._opciones: dict = {}
        self._lock_modelo = threading.Lock()
        self._lock_entrenamiento = threading.Lock()
        self._lock_carga = threading.Lock()

    # ---------- Modelo activo ----------
    @property
    def version(self) -> VersionModelo | None:
        return self._version

    @property
    def opciones(self) -> dict:
        return self._opciones

    @property
    def entrenando(self) -> bool:
        return self._lock_entrenamiento.locked()

    def cargar_activo(self, db: Session) -> None:
        """Lee de la base de datos la versión activa y su modelo serializado, y lo deja en memoria."""
        version = db.scalar(select(VersionModelo).where(VersionModelo.activo))
        with self._lock_modelo:
            if version is None:
                self._pipeline, self._version, self._opciones = None, None, {}
                return
            self._pipeline = joblib.load(io.BytesIO(version.modelo))
            self._opciones = version.opciones
            self._version = version

    def predecir(self, datos: dict) -> tuple[int, float, VersionModelo]:
        with self._lock_modelo:
            if self._pipeline is None:
                raise ModeloNoDisponible("Todavía no hay un modelo entrenado. Cargue un archivo CSV desde Datos de entrenamiento.")
            fila = pd.DataFrame([datos])[ml.COLUMNAS]
            probabilidad = float(self._pipeline.predict_proba(fila)[0, 1])
            prediccion = int(self._pipeline.predict(fila)[0])
            return prediccion, probabilidad, self._version

    # ---------- Carga y actualización de registros ----------
    def cargar_registros(self, db: Session, revision: ml.RevisionFilas, nombre_archivo: str, reemplazar: bool) -> ResultadoCarga:
        """Compara las filas válidas con la base de datos y guarda solo las nuevas.

        - Inválida: no se carga; se cuenta (ya la separó ml.revisar_filas).
        - Duplicada: su order_item_id ya está en los registros activos, o se repite dentro del mismo archivo.
        - Nueva: se inserta en datos_entrenamiento.
        """
        with self._lock_carga:
            # Un archivo sin filas válidas no reemplaza a los datos activos
            if reemplazar and not revision.validas.empty:
                db.execute(update(Dataset).where(Dataset.activo).values(activo=False))
                db.flush()

            validas = revision.validas
            repetidas_en_archivo = validas[ml.ID].duplicated(keep="first")
            ids = [int(i) for i in validas.loc[~repetidas_en_archivo, ml.ID]]
            existentes = ids_existentes(db, ids)
            ya_en_base = validas[ml.ID].isin(existentes)
            nuevas = validas[~repetidas_en_archivo & ~ya_en_base]
            duplicadas = int((repetidas_en_archivo | ya_en_base).sum())

            dataset = Dataset(
                nombre_archivo=nombre_archivo,
                filas_enviadas=revision.filas_enviadas,
                filas_cargadas=len(nuevas),
                filas_duplicadas=duplicadas,
                filas_invalidas=revision.invalidas,
                activo=True,
            )
            db.add(dataset)
            db.flush()
            insertar_registros(db, dataset.id, nuevas)
            db.commit()
            return ResultadoCarga(
                dataset=dataset,
                filas_enviadas=revision.filas_enviadas,
                filas_cargadas=len(nuevas),
                filas_duplicadas=duplicadas,
                filas_invalidas=revision.invalidas,
                motivos_invalidas=revision.motivos_invalidas,
            )

    # ---------- Re-entrenamiento ----------
    def reentrenar(self, db: Session, buscar_hiperparametros: bool, activar_si_cumple: bool) -> dict:
        """Entrena una versión nueva con todos los registros de la base de datos.

        Usa los registros de los archivos activos más las predicciones a las que el usuario ya
        les ingresó el resultado real. La versión solo se activa si cumple el criterio de calidad.
        """
        if not self._lock_entrenamiento.acquire(blocking=False):
            raise EntrenamientoEnCurso("Ya hay un re-entrenamiento en curso")
        try:
            inicio = time.perf_counter()
            usados = datasets_activos(db)
            de_archivos = cargar_datos_entrenamiento([d.id for d in usados])
            de_predicciones = ml.datos_desde_predicciones(predicciones_con_resultado_real(db))
            datos = pd.concat([de_archivos, de_predicciones], ignore_index=True)
            if datos.empty:
                raise ml.ErrorDatos("No hay registros de entrenamiento. Cargue un archivo CSV primero.")

            resultado = ml.entrenar(datos, buscar_hiperparametros=buscar_hiperparametros)
            anterior = db.scalar(select(VersionModelo).where(VersionModelo.activo))
            numero = (db.scalar(select(func.max(VersionModelo.version))) or 0) + 1

            binario = io.BytesIO()
            joblib.dump(resultado.pipeline, binario)

            m = resultado.metricas
            cumple = ml.cumple_calidad(m, settings.min_accuracy, settings.min_f1, settings.min_roc_auc)
            activar = cumple and activar_si_cumple
            nueva = VersionModelo(
                version=numero,
                algoritmo=ml.ALGORITMO,
                hiperparametros=resultado.hiperparametros,
                accuracy=m["accuracy"],
                precision_score=m["precision"],
                recall=m["recall"],
                f1_score=m["f1_score"],
                roc_auc=m["roc_auc"],
                matriz_confusion=resultado.matriz_confusion,
                registros_entrenamiento=resultado.registros_entrenamiento,
                registros_prueba=resultado.registros_prueba,
                registros_reales=len(de_predicciones),
                modelo=binario.getvalue(),
                opciones=resultado.opciones,
                cumple_calidad=cumple,
                activo=False,
            )
            nueva.datasets = usados  # trazabilidad: archivos con los que se entrenó esta versión
            db.add(nueva)
            if activar:
                db.execute(update(VersionModelo).where(VersionModelo.activo).values(activo=False))
                db.flush()
                nueva.activo = True
            db.commit()
            if activar:
                self.cargar_activo(db)
            return {
                "activado": activar,
                "cumple_calidad": cumple,
                "nueva": nueva,
                "anterior": anterior,
                "duracion": round(time.perf_counter() - inicio, 2),
            }
        finally:
            self._lock_entrenamiento.release()

    def activar_version(self, db: Session, numero: int) -> VersionModelo:
        version = db.scalar(select(VersionModelo).where(VersionModelo.version == numero))
        if version is None:
            raise LookupError(f"No existe la version {numero}")
        db.execute(update(VersionModelo).where(VersionModelo.activo).values(activo=False))
        db.flush()
        version.activo = True
        db.commit()
        self.cargar_activo(db)
        return version


def datasets_activos(db: Session) -> list[Dataset]:
    return list(db.scalars(select(Dataset).where(Dataset.activo).order_by(Dataset.id)))


def ids_existentes(db: Session, ids: list[int]) -> set[int]:
    """order_item_id que ya están en los registros activos de la base de datos."""
    if not ids:
        return set()
    consulta = text(
        "SELECT d.order_item_id FROM datos_entrenamiento d JOIN datasets s ON s.id = d.dataset_id "
        "WHERE s.activo AND d.order_item_id = ANY(:ids)"
    )
    return {fila[0] for fila in db.execute(consulta, {"ids": ids})}


def insertar_registros(db: Session, dataset_id: int, datos: pd.DataFrame) -> None:
    """Inserta los registros nuevos con COPY (rápido para cientos de miles de filas)."""
    if datos.empty:
        return
    columnas = ["dataset_id", ml.ID] + ml.COLUMNAS + [ml.OBJETIVO]
    filas = datos[[ml.ID] + ml.COLUMNAS + [ml.OBJETIVO]].copy()
    filas.insert(0, "dataset_id", dataset_id)
    cursor = db.connection().connection.driver_connection.cursor()
    with cursor.copy(f"COPY datos_entrenamiento ({', '.join(columnas)}) FROM STDIN") as copia:
        for fila in filas.itertuples(index=False, name=None):
            copia.write_row(fila)


def cargar_datos_entrenamiento(dataset_ids: list[int]) -> pd.DataFrame:
    """Lee de la base los registros de los archivos indicados (los que quedan ligados a la nueva versión)."""
    if not dataset_ids:
        return pd.DataFrame(columns=ml.COLUMNAS + [ml.OBJETIVO])
    columnas = ", ".join(f"d.{c}" for c in ml.COLUMNAS + [ml.OBJETIVO])
    consulta = text(
        f"SELECT {columnas} FROM datos_entrenamiento d WHERE d.dataset_id IN :ids ORDER BY d.id"
    ).bindparams(bindparam("ids", expanding=True))
    with engine.connect() as conexion:
        datos = pd.read_sql(consulta, conexion, params={"ids": dataset_ids})
    for c in ["product_price", "discount_rate"]:
        datos[c] = datos[c].astype(float)
    return datos


def predicciones_con_resultado_real(db: Session) -> list[dict]:
    """Predicciones a las que el usuario ya les ingresó el resultado real: se suman al entrenamiento."""
    filas = db.execute(
        select(Prediccion.datos_entrada, Prediccion.resultado_real)
        .where(Prediccion.resultado_real.is_not(None))
        .order_by(Prediccion.id)
    ).all()
    return [{**datos, "resultado_real": real} for datos, real in filas]


def total_registros_activos(db: Session) -> int:
    return db.scalar(select(func.coalesce(func.sum(Dataset.filas_cargadas), 0)).where(Dataset.activo))


gestor = GestorModelo()
