-- =============================================================
-- Base de datos del Servicio de IA - DataCo Late Delivery Risk
-- PostgreSQL 16
-- Se ejecuta automaticamente al crear el contenedor de Docker
-- (docker-entrypoint-initdb.d) o manualmente con:
--   psql -U dataco -d dataco -f database/schema.sql
--
-- La base empieza VACIA: los datos se cargan desde la aplicacion web
-- (POST /api/datasets) y el primer modelo se entrena con esa carga.
-- Todo se guarda aqui, incluido el modelo entrenado: no hay archivos.
-- =============================================================

DROP TABLE IF EXISTS predicciones;
DROP TABLE IF EXISTS versiones_datasets;
DROP TABLE IF EXISTS versiones_modelo;
DROP TABLE IF EXISTS datos_entrenamiento;
DROP TABLE IF EXISTS datasets;

-- Cada carga de un archivo CSV y el resultado de su revision fila por fila
CREATE TABLE datasets (
    id                SERIAL PRIMARY KEY,
    nombre_archivo    VARCHAR(255) NOT NULL,
    filas_enviadas    INTEGER      NOT NULL CHECK (filas_enviadas >= 0),
    filas_cargadas    INTEGER      NOT NULL CHECK (filas_cargadas >= 0),
    filas_duplicadas  INTEGER      NOT NULL CHECK (filas_duplicadas >= 0),
    filas_invalidas   INTEGER      NOT NULL CHECK (filas_invalidas >= 0),
    activo            BOOLEAN      NOT NULL DEFAULT TRUE,
    fecha_carga       TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    CHECK (filas_cargadas + filas_duplicadas + filas_invalidas = filas_enviadas)
);

-- Registros de entrenamiento (solo variables sin fuga de informacion)
CREATE TABLE datos_entrenamiento (
    id                 BIGSERIAL PRIMARY KEY,
    dataset_id         INTEGER       NOT NULL REFERENCES datasets(id) ON DELETE CASCADE,
    order_item_id      BIGINT        NOT NULL,
    payment_type       VARCHAR(20)   NOT NULL,
    shipping_mode      VARCHAR(30)   NOT NULL,
    market             VARCHAR(30)   NOT NULL,
    order_region       VARCHAR(50)   NOT NULL,
    order_country      VARCHAR(100)  NOT NULL,
    customer_segment   VARCHAR(30)   NOT NULL,
    category_name      VARCHAR(100)  NOT NULL,
    quantity           INTEGER       NOT NULL CHECK (quantity > 0),
    product_price      NUMERIC(10,2) NOT NULL CHECK (product_price >= 0),
    discount_rate      NUMERIC(5,4)  NOT NULL CHECK (discount_rate BETWEEN 0 AND 1),
    order_month        SMALLINT      NOT NULL CHECK (order_month BETWEEN 1 AND 12),
    order_day_of_week  SMALLINT      NOT NULL CHECK (order_day_of_week BETWEEN 0 AND 6),
    order_hour         SMALLINT      NOT NULL CHECK (order_hour BETWEEN 0 AND 23),
    late_delivery_risk SMALLINT      NOT NULL CHECK (late_delivery_risk IN (0, 1))
);
CREATE INDEX idx_datos_entrenamiento_dataset ON datos_entrenamiento(dataset_id);
-- Clave natural de cada fila (Order Item Id): se usa para detectar duplicados al cargar
CREATE INDEX idx_datos_entrenamiento_order_item ON datos_entrenamiento(order_item_id);

-- Cada entrenamiento del modelo: metricas y el modelo serializado (joblib) dentro de la base
CREATE TABLE versiones_modelo (
    id                      SERIAL PRIMARY KEY,
    version                 INTEGER       NOT NULL UNIQUE,
    algoritmo               VARCHAR(100)  NOT NULL,
    hiperparametros         JSONB         NOT NULL DEFAULT '{}',
    accuracy                NUMERIC(6,4)  NOT NULL,
    precision_score         NUMERIC(6,4)  NOT NULL,
    recall                  NUMERIC(6,4)  NOT NULL,
    f1_score                NUMERIC(6,4)  NOT NULL,
    roc_auc                 NUMERIC(6,4)  NOT NULL,
    matriz_confusion        JSONB         NOT NULL,
    registros_entrenamiento INTEGER       NOT NULL,
    registros_prueba        INTEGER       NOT NULL,
    registros_reales        INTEGER       NOT NULL DEFAULT 0,
    modelo                  BYTEA         NOT NULL,
    opciones                JSONB         NOT NULL,
    cumple_calidad          BOOLEAN       NOT NULL,
    activo                  BOOLEAN       NOT NULL DEFAULT FALSE,
    fecha_entrenamiento     TIMESTAMPTZ   NOT NULL DEFAULT NOW()
);
-- Solo puede existir un modelo activo a la vez
CREATE UNIQUE INDEX idx_un_modelo_activo ON versiones_modelo(activo) WHERE activo;

-- Trazabilidad: archivos de entrenamiento con los que se entreno cada version (relacion N a N)
CREATE TABLE versiones_datasets (
    version_modelo_id  INTEGER NOT NULL REFERENCES versiones_modelo(id) ON DELETE CASCADE,
    dataset_id         INTEGER NOT NULL REFERENCES datasets(id) ON DELETE CASCADE,
    PRIMARY KEY (version_modelo_id, dataset_id)
);
CREATE INDEX idx_versiones_datasets_dataset ON versiones_datasets(dataset_id);

-- Historial de predicciones: dos columnas de resultado
--   prediccion:     lo que genera la IA
--   resultado_real: lo que ingresa el usuario cuando conoce el resultado (NULL mientras tanto)
CREATE TABLE predicciones (
    id                    BIGSERIAL PRIMARY KEY,
    version_modelo_id     INTEGER      NOT NULL REFERENCES versiones_modelo(id),
    datos_entrada         JSONB        NOT NULL,
    prediccion            SMALLINT     NOT NULL CHECK (prediccion IN (0, 1)),
    probabilidad          NUMERIC(6,4) NOT NULL CHECK (probabilidad BETWEEN 0 AND 1),
    resultado_real        SMALLINT     CHECK (resultado_real IN (0, 1)),
    fecha                 TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    fecha_resultado_real  TIMESTAMPTZ
);
CREATE INDEX idx_predicciones_fecha ON predicciones(fecha DESC);
