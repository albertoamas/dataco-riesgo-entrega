from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..database import get_db
from ..ml import entrenamiento as ml
from ..ml.gestor import EntrenamientoEnCurso, gestor, total_registros_activos
from ..models import Dataset
from ..schemas import CargaDatasetSalida, DatasetSalida, ErrorRespuesta, ReentrenamientoSalida
from .conversion import version_a_salida

router = APIRouter(prefix="/api", tags=["Datos de entrenamiento"])


@router.post(
    "/datasets",
    response_model=CargaDatasetSalida,
    status_code=status.HTTP_201_CREATED,
    summary="Cargar registros desde un archivo CSV",
    responses={400: {"model": ErrorRespuesta}, 409: {"model": ErrorRespuesta}, 413: {"model": ErrorRespuesta}},
)
def cargar_dataset(
    archivo: UploadFile = File(..., description="CSV con el formato original de DataCo"),
    modo: Literal["agregar", "reemplazar"] = Form("agregar", description="agregar: suma los registros nuevos a los existentes; reemplazar: desactiva los archivos anteriores"),
    reentrenar: bool = Form(True, description="Entrenar una nueva versión del modelo después de la carga"),
    db: Session = Depends(get_db),
):
    """Revisa el archivo **fila por fila** y lo compara con la base de datos:

    - **Inválida** (dato vacío, no numérico, fecha no válida o fuera de rango): no se carga, se cuenta.
    - **Duplicada** (su `Order Item Id` ya está en la base o se repite en el archivo): no se carga, se cuenta.
    - **Nueva**: se registra en la base de datos.

    Devuelve los tres contadores y un mensaje para el usuario. La primera carga, con la base vacía,
    entrena el primer modelo.
    """
    if not (archivo.filename or "").lower().endswith(".csv"):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "El archivo debe tener extensión .csv")
    contenido = archivo.file.read(settings.max_upload_mb * 1024 * 1024 + 1)
    if len(contenido) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, f"El archivo supera {settings.max_upload_mb} MB")
    if reentrenar and gestor.entrenando:
        raise HTTPException(status.HTTP_409_CONFLICT, "Ya hay un re-entrenamiento en curso")

    try:
        revision = ml.revisar_filas(ml.leer_csv(contenido))
    except ml.ErrorDatos as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e)) from e

    carga = gestor.cargar_registros(db, revision, archivo.filename, reemplazar=(modo == "reemplazar"))
    respuesta = CargaDatasetSalida(
        mensaje=carga.mensaje,
        filas_enviadas=carga.filas_enviadas,
        filas_cargadas=carga.filas_cargadas,
        filas_duplicadas=carga.filas_duplicadas,
        filas_invalidas=carga.filas_invalidas,
        motivos_invalidas=carga.motivos_invalidas,
        dataset=DatasetSalida.model_validate(carga.dataset),
        total_registros_activos=total_registros_activos(db),
    )

    if reentrenar:
        try:
            r = gestor.reentrenar(db, buscar_hiperparametros=False, activar_si_cumple=True)
        except (EntrenamientoEnCurso, ml.ErrorDatos) as e:
            respuesta.error_reentrenamiento = str(e)
            return respuesta
        respuesta.reentrenamiento = ReentrenamientoSalida(
            mensaje=f"Versión {r['nueva'].version} {'activada' if r['activado'] else 'no activada: no cumple el criterio de calidad'}",
            activado=r["activado"],
            nueva_version=version_a_salida(r["nueva"]),
            version_anterior=version_a_salida(r["anterior"]) if r["anterior"] else None,
            duracion_segundos=r["duracion"],
        )
    return respuesta


@router.get("/datasets", response_model=list[DatasetSalida], summary="Historial de cargas de archivos")
def listar_datasets(db: Session = Depends(get_db)):
    """Cada carga con sus contadores: filas enviadas, cargadas, duplicadas e inválidas."""
    return db.scalars(select(Dataset).order_by(Dataset.id.desc())).all()
