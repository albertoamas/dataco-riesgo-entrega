"""Las pruebas usan una base de datos separada (dataco_test) en el mismo contenedor de PostgreSQL.

La base de pruebas empieza vacía, igual que la real. La muestra de 6.000 registros es chica para
alcanzar el criterio de calidad real, así que aquí los umbrales se bajan con variables de entorno.
"""
import io
import os
from pathlib import Path

import pandas as pd
import pytest

RAIZ = Path(__file__).resolve().parents[2]
MUESTRA = Path(__file__).parent / "datos" / "muestra_dataco.csv"

os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL", "postgresql+psycopg://dataco:dataco@localhost:5433/dataco_test")
os.environ["MIN_ACCURACY"] = "0.60"
os.environ["MIN_F1"] = "0.60"
os.environ["MIN_ROC_AUC"] = "0.70"


def _crear_base_de_prueba():
    from sqlalchemy import create_engine, text
    from sqlalchemy.engine import make_url

    url = make_url(os.environ["DATABASE_URL"])
    admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text(f"DROP DATABASE IF EXISTS {url.database} WITH (FORCE)"))
        c.execute(text(f"CREATE DATABASE {url.database}"))
    admin.dispose()
    esquema = (RAIZ / "database" / "schema.sql").read_text(encoding="utf-8")
    motor = create_engine(url)
    with motor.begin() as c:
        c.exec_driver_sql(esquema)
    motor.dispose()


_crear_base_de_prueba()


@pytest.fixture(scope="session")
def client():
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="session")
def muestra() -> pd.DataFrame:
    """6.000 registros reales en el formato original de DataCo."""
    return pd.read_csv(MUESTRA)


def a_csv(df: pd.DataFrame) -> bytes:
    buffer = io.StringIO()
    df.to_csv(buffer, index=False)
    return buffer.getvalue().encode("utf-8")


def subir(client, df: pd.DataFrame, nombre="datos.csv", **form):
    return client.post("/api/datasets", files={"archivo": (nombre, a_csv(df), "text/csv")}, data=form)


@pytest.fixture
def pedido():
    return {
        "payment_type": "DEBIT",
        "shipping_mode": "First Class",
        "market": "LATAM",
        "order_region": "South America",
        "order_country": "Brasil",
        "customer_segment": "Consumer",
        "category_name": "Cleats",
        "quantity": 2,
        "product_price": 59.99,
        "discount_rate": 0.05,
        "order_date": "2026-11-23T14:30:00",
    }
