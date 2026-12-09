from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from .config import settings
from .database import SessionLocal
from .ml.gestor import gestor, total_registros_activos
from .routers import datasets, modelos, predicciones
from .schemas import Salud


@asynccontextmanager
async def lifespan(app: FastAPI):
    # La base empieza vacía: el primer modelo se entrena con la primera carga de un CSV desde la app
    with SessionLocal() as db:
        gestor.cargar_activo(db)
    yield


app = FastAPI(
    title="DataCo - Servicio de IA de riesgo de entrega tardía",
    description=(
        "API REST que expone un modelo de clasificación (HistGradientBoosting) entrenado con el dataset "
        "**DataCo Smart Supply Chain** para predecir si un pedido tendrá entrega tardía.\n\n"
        "Permite: cargar registros desde archivos CSV (con revisión fila por fila de inválidos y duplicados), "
        "re-entrenar el modelo, realizar predicciones, registrar su resultado real, consultar el historial "
        "y las métricas. Todo se guarda en la base de datos, incluido el modelo entrenado."
    ),
    version="2.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(predicciones.router)
app.include_router(modelos.router)
app.include_router(datasets.router)


@app.get("/api/salud", response_model=Salud, tags=["Sistema"], summary="Estado del servicio")
def salud():
    registros = 0
    try:
        with SessionLocal() as db:
            db.execute(text("SELECT 1"))
            registros = total_registros_activos(db)
        base_datos = True
    except Exception:
        base_datos = False
    version = gestor.version
    return Salud(
        estado="ok",
        base_datos=base_datos,
        modelo_cargado=version is not None,
        version_modelo=version.version if version else None,
        registros=registros,
    )
