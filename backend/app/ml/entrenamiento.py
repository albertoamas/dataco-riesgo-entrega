"""Preparacion de datos y entrenamiento del modelo.

Replica las fases 2 a 4 de CRISP-ML(Q) del notebook notebooks/01_entrenamiento_crisp_ml.ipynb
para que el servicio pueda re-entrenar el modelo con datos actualizados.
"""
import io
from dataclasses import dataclass, field

import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score, precision_score, recall_score, roc_auc_score
from sklearn.model_selection import GridSearchCV, train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

COLUMNAS_CATEGORICAS = ["payment_type", "shipping_mode", "market", "order_region", "order_country", "customer_segment", "category_name"]
COLUMNAS_NUMERICAS = ["quantity", "product_price", "discount_rate", "order_month", "order_day_of_week", "order_hour"]
COLUMNAS = COLUMNAS_CATEGORICAS + COLUMNAS_NUMERICAS
OBJETIVO = "late_delivery_risk"
ALGORITMO = "HistGradientBoostingClassifier"

# Columnas del CSV original de DataCo -> nombres internos
RENOMBRAR_DATACO = {
    "Type": "payment_type",
    "Shipping Mode": "shipping_mode",
    "Market": "market",
    "Order Region": "order_region",
    "Order Country": "order_country",
    "Customer Segment": "customer_segment",
    "Category Name": "category_name",
    "Order Item Quantity": "quantity",
    "Product Price": "product_price",
    "Order Item Discount Rate": "discount_rate",
    "Late_delivery_risk": OBJETIVO,
}
COLUMNA_FECHA_DATACO = "order date (DateOrders)"
FORMATO_FECHA_DATACO = "%m/%d/%Y %H:%M"
# Identificador único de cada fila: se usa para detectar registros duplicados al cargar un archivo
COLUMNA_ID_DATACO = "Order Item Id"
ID = "order_item_id"

# Hiperparámetros del modelo:
# - learning_rate: cuánto corrige cada árbol nuevo los errores de los anteriores (más bajo = más estable).
# - max_iter: cantidad de árboles que se suman.
# - max_leaf_nodes: hojas por árbol; controla cuántas combinaciones de variables puede aprender cada uno.
# - max_depth: profundidad máxima del árbol (None = la limitan las hojas).
# - l2_regularization: penaliza hojas con valores extremos para evitar el sobreajuste.
# - early_stopping: se desactiva. Con más de 10.000 filas scikit-learn lo activa solo y cortaba el
#   entrenamiento antes de tiempo: con el 60 % de los datos el ROC-AUC bajaba de 0,82 a 0,79.
HIPERPARAMETROS_POR_DEFECTO = {
    "learning_rate": 0.1,
    "max_iter": 800,
    "max_leaf_nodes": 63,
    "max_depth": None,
    "l2_regularization": 1.0,
    "early_stopping": False,
}
GRILLA = {
    "modelo__learning_rate": [0.05, 0.1, 0.2],
    "modelo__max_iter": [400, 800],
    "modelo__max_leaf_nodes": [31, 63],
    "modelo__l2_regularization": [0.0, 1.0],
    "modelo__early_stopping": [False],
}


class ErrorDatos(ValueError):
    """El archivo o los datos no tienen el formato esperado."""


@dataclass
class ResultadoEntrenamiento:
    pipeline: Pipeline
    hiperparametros: dict
    metricas: dict
    matriz_confusion: list
    registros_entrenamiento: int
    registros_prueba: int
    opciones: dict = field(default_factory=dict)


def leer_csv(contenido: bytes) -> pd.DataFrame:
    """Lee un CSV en UTF-8 o latin-1 (el CSV original de DataCo usa latin-1)."""
    for codificacion in ("utf-8", "latin-1"):
        try:
            return pd.read_csv(io.BytesIO(contenido), encoding=codificacion, low_memory=False)
        except UnicodeDecodeError:
            continue
        except pd.errors.ParserError as e:
            raise ErrorDatos(f"El archivo no es un CSV valido: {e}") from e
    raise ErrorDatos("No se pudo leer el archivo (codificacion no soportada)")


@dataclass
class RevisionFilas:
    """Resultado de revisar un archivo fila por fila (antes de compararlo con la base de datos)."""

    validas: pd.DataFrame  # columnas: order_item_id + COLUMNAS + OBJETIVO
    filas_enviadas: int
    invalidas: int
    motivos_invalidas: dict[str, int]


def revisar_filas(df: pd.DataFrame) -> RevisionFilas:
    """Revisa cada fila del CSV y separa las válidas de las inválidas, con el motivo de cada inválida.

    Acepta el CSV original de DataCo (identificador: Order Item Id) o un CSV con las columnas internas
    (identificador: order_item_id). Si faltan columnas obligatorias se rechaza el archivo completo.
    Las columnas con fuga de información (Delivery Status, días reales de envío, fecha de envío) se ignoran.
    """
    columnas_dataco = set(RENOMBRAR_DATACO) | {COLUMNA_FECHA_DATACO, COLUMNA_ID_DATACO}
    if columnas_dataco.issubset(df.columns):
        datos = df[list(RENOMBRAR_DATACO)].rename(columns=RENOMBRAR_DATACO)
        datos.insert(0, ID, df[COLUMNA_ID_DATACO])
        fecha = pd.to_datetime(df[COLUMNA_FECHA_DATACO].astype("string").str.strip(), format=FORMATO_FECHA_DATACO, errors="coerce")
        datos["order_month"] = fecha.dt.month
        datos["order_day_of_week"] = fecha.dt.day_of_week
        datos["order_hour"] = fecha.dt.hour
        fecha_invalida = fecha.isna()
    elif set([ID] + COLUMNAS + [OBJETIVO]).issubset(df.columns):
        datos = df[[ID] + COLUMNAS + [OBJETIVO]].copy()
        fecha_invalida = pd.Series(False, index=df.index)
    else:
        faltantes = sorted(columnas_dataco - set(df.columns))
        raise ErrorDatos(
            "Formato no reconocido: envíe el CSV original de DataCo. "
            f"Faltan las columnas: {', '.join(faltantes)}"
        )

    for c in COLUMNAS_CATEGORICAS:
        datos[c] = datos[c].astype("string").str.strip()
    texto_original = {c: datos[c] for c in [ID, "quantity", "product_price", "discount_rate", OBJETIVO]}
    for c in [ID] + COLUMNAS_NUMERICAS + [OBJETIVO]:
        datos[c] = pd.to_numeric(datos[c], errors="coerce")

    # Cada fila inválida se cuenta una sola vez, con el primer motivo que la descarta
    reglas = [
        ("identificador vacío o no numérico", datos[ID].isna() | (datos[ID] % 1 != 0) | (datos[ID] <= 0)),
        ("campo de texto vacío", pd.concat([datos[c].isna() | (datos[c] == "") for c in COLUMNAS_CATEGORICAS], axis=1).any(axis=1)),
        ("fecha del pedido no válida", fecha_invalida),
        ("número no válido", pd.concat([datos[c].isna() & texto_original[c].notna() for c in ["quantity", "product_price", "discount_rate", OBJETIVO]], axis=1).any(axis=1)),
        ("dato numérico vacío", datos[COLUMNAS_NUMERICAS + [OBJETIVO]].isna().any(axis=1)),
        ("valor fuera de rango", ~(
            datos[OBJETIVO].isin([0, 1])
            & (datos["quantity"] > 0) & (datos["quantity"] % 1 == 0)
            & (datos["product_price"] >= 0)
            & datos["discount_rate"].between(0, 1)
        )),
    ]
    invalida = pd.Series(False, index=datos.index)
    motivos: dict[str, int] = {}
    for motivo, mascara in reglas:
        nuevas = mascara.fillna(True) & ~invalida
        if nuevas.any():
            motivos[motivo] = int(nuevas.sum())
        invalida |= nuevas

    validas = datos[~invalida].copy()
    enteros = [ID, "quantity", "order_month", "order_day_of_week", "order_hour", OBJETIVO]
    validas[enteros] = validas[enteros].astype("int64")
    validas["product_price"] = validas["product_price"].round(2)
    validas["discount_rate"] = validas["discount_rate"].round(4)
    return RevisionFilas(
        validas=validas[[ID] + COLUMNAS + [OBJETIVO]].reset_index(drop=True),
        filas_enviadas=len(df),
        invalidas=int(invalida.sum()),
        motivos_invalidas=motivos,
    )


def datos_desde_predicciones(registros: list[dict]) -> pd.DataFrame:
    """Convierte predicciones con resultado real (datos enviados + resultado) en registros de entrenamiento."""
    if not registros:
        return pd.DataFrame(columns=COLUMNAS + [OBJETIVO])
    df = pd.DataFrame(registros)
    fecha = pd.to_datetime(df["order_date"])
    df["order_month"] = fecha.dt.month
    df["order_day_of_week"] = fecha.dt.day_of_week
    df["order_hour"] = fecha.dt.hour
    df[OBJETIVO] = df["resultado_real"].astype(int)
    return df[COLUMNAS + [OBJETIVO]]


def construir_pipeline(hiperparametros: dict | None = None) -> Pipeline:
    preprocesador = ColumnTransformer([
        ("categoricas", OneHotEncoder(handle_unknown="infrequent_if_exist", min_frequency=50, sparse_output=False), COLUMNAS_CATEGORICAS),
        ("numericas", StandardScaler(), COLUMNAS_NUMERICAS),
    ])
    modelo = HistGradientBoostingClassifier(random_state=42, **(hiperparametros or HIPERPARAMETROS_POR_DEFECTO))
    return Pipeline([("preprocesador", preprocesador), ("modelo", modelo)])


def entrenar(datos: pd.DataFrame, buscar_hiperparametros: bool = False) -> ResultadoEntrenamiento:
    y = datos[OBJETIVO].astype(int)
    if y.nunique() < 2:
        raise ErrorDatos("Los datos de entrenamiento deben contener ambas clases (0 y 1)")
    if y.value_counts().min() < 10:
        raise ErrorDatos("Se necesitan al menos 10 registros de cada clase para entrenar")

    X = datos[COLUMNAS]
    X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, random_state=42, stratify=y)

    if buscar_hiperparametros:
        grid = GridSearchCV(construir_pipeline(), GRILLA, cv=3, scoring="f1", n_jobs=-1)
        grid.fit(X_train, y_train)
        pipeline = grid.best_estimator_
        hiperparametros = {k.replace("modelo__", ""): v for k, v in grid.best_params_.items()}
    else:
        hiperparametros = dict(HIPERPARAMETROS_POR_DEFECTO)
        pipeline = construir_pipeline(hiperparametros).fit(X_train, y_train)

    y_pred = pipeline.predict(X_test)
    y_prob = pipeline.predict_proba(X_test)[:, 1]
    metricas = {
        "accuracy": round(float(accuracy_score(y_test, y_pred)), 4),
        "precision": round(float(precision_score(y_test, y_pred, zero_division=0)), 4),
        "recall": round(float(recall_score(y_test, y_pred)), 4),
        "f1_score": round(float(f1_score(y_test, y_pred)), 4),
        "roc_auc": round(float(roc_auc_score(y_test, y_prob)), 4),
    }
    return ResultadoEntrenamiento(
        pipeline=pipeline,
        hiperparametros=hiperparametros,
        metricas=metricas,
        matriz_confusion=confusion_matrix(y_test, y_pred).tolist(),
        registros_entrenamiento=len(X_train),
        registros_prueba=len(X_test),
        opciones=obtener_opciones(datos),
    )


def obtener_opciones(datos: pd.DataFrame) -> dict:
    return {c: sorted(datos[c].dropna().unique().tolist()) for c in COLUMNAS_CATEGORICAS}


def cumple_calidad(metricas: dict, min_accuracy: float, min_f1: float, min_roc_auc: float) -> bool:
    """Indica si el modelo cumple todos los mínimos del criterio de calidad (fase 1 de CRISP-ML(Q))."""
    minimos = {"accuracy": min_accuracy, "f1_score": min_f1, "roc_auc": min_roc_auc}
    return all(metricas[nombre] >= minimo for nombre, minimo in minimos.items())
