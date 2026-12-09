from ..models import Prediccion, VersionModelo
from ..schemas import DatasetResumen, Metricas, PrediccionSalida, VersionModeloSalida

ETIQUETAS = {0: "A tiempo", 1: "Entrega tardía"}


def version_a_salida(v: VersionModelo) -> VersionModeloSalida:
    return VersionModeloSalida(
        version=v.version,
        algoritmo=v.algoritmo,
        hiperparametros=v.hiperparametros,
        metricas=Metricas(
            accuracy=float(v.accuracy),
            precision=float(v.precision_score),
            recall=float(v.recall),
            f1_score=float(v.f1_score),
            roc_auc=float(v.roc_auc),
        ),
        matriz_confusion=v.matriz_confusion,
        registros_entrenamiento=v.registros_entrenamiento,
        registros_prueba=v.registros_prueba,
        registros_reales=v.registros_reales,
        cumple_calidad=v.cumple_calidad,
        activo=v.activo,
        fecha_entrenamiento=v.fecha_entrenamiento,
        datasets=[DatasetResumen(id=d.id, nombre_archivo=d.nombre_archivo, filas_cargadas=d.filas_cargadas) for d in v.datasets],
    )


def prediccion_a_salida(p: Prediccion) -> PrediccionSalida:
    return PrediccionSalida(
        id=p.id,
        prediccion=p.prediccion,
        etiqueta=ETIQUETAS[p.prediccion],
        probabilidad_tardia=float(p.probabilidad),
        resultado_real=p.resultado_real,
        acierto=None if p.resultado_real is None else p.resultado_real == p.prediccion,
        version_modelo=p.version_modelo.version,
        fecha=p.fecha,
        fecha_resultado_real=p.fecha_resultado_real,
        datos_entrada=p.datos_entrada,
    )
