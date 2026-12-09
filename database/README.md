# Base de datos

PostgreSQL 16. El esquema completo está en [`schema.sql`](schema.sql).

## Diagrama

![Diagrama entidad-relación](../docs/img/figura_4_diagrama_bd.png)

```mermaid
erDiagram
    datasets ||--o{ datos_entrenamiento : "contiene"
    datasets ||--o{ versiones_datasets : "usado en"
    versiones_modelo ||--o{ versiones_datasets : "entrenada con"
    versiones_modelo ||--o{ predicciones : "genera"

    datasets {
        SERIAL id PK
        VARCHAR nombre_archivo
        INTEGER filas_enviadas
        INTEGER filas_cargadas
        INTEGER filas_duplicadas
        INTEGER filas_invalidas
        BOOLEAN activo
        TIMESTAMPTZ fecha_carga
    }

    datos_entrenamiento {
        BIGSERIAL id PK
        INTEGER dataset_id FK
        BIGINT order_item_id "detecta duplicados"
        VARCHAR payment_type
        VARCHAR shipping_mode
        VARCHAR market
        VARCHAR order_region
        VARCHAR order_country
        VARCHAR customer_segment
        VARCHAR category_name
        INTEGER quantity
        NUMERIC product_price
        NUMERIC discount_rate
        SMALLINT order_month
        SMALLINT order_day_of_week
        SMALLINT order_hour
        SMALLINT late_delivery_risk "objetivo 0 | 1"
    }

    versiones_modelo {
        SERIAL id PK
        INTEGER version UK
        VARCHAR algoritmo
        JSONB hiperparametros
        NUMERIC accuracy
        NUMERIC precision_score
        NUMERIC recall
        NUMERIC f1_score
        NUMERIC roc_auc
        JSONB matriz_confusion
        INTEGER registros_entrenamiento
        INTEGER registros_prueba
        INTEGER registros_reales
        BYTEA modelo "modelo serializado"
        JSONB opciones
        BOOLEAN cumple_calidad
        BOOLEAN activo "solo uno activo"
        TIMESTAMPTZ fecha_entrenamiento
    }

    versiones_datasets {
        INTEGER version_modelo_id PK, FK
        INTEGER dataset_id PK, FK
    }

    predicciones {
        BIGSERIAL id PK
        INTEGER version_modelo_id FK
        JSONB datos_entrada
        SMALLINT prediccion "resultado de la IA"
        NUMERIC probabilidad
        SMALLINT resultado_real "ingresado por el usuario"
        TIMESTAMPTZ fecha
        TIMESTAMPTZ fecha_resultado_real
    }
```

## Tablas

| Tabla | Propósito |
|---|---|
| `datasets` | Cada carga de un archivo CSV: filas enviadas, cargadas, duplicadas e inválidas |
| `datos_entrenamiento` | Registros válidos (13 variables + objetivo + `order_item_id`) de cada carga |
| `versiones_modelo` | Cada entrenamiento: métricas, hiperparámetros y el modelo serializado (`BYTEA`) |
| `versiones_datasets` | Tabla intermedia (N a N): con qué archivos de entrenamiento se entrenó cada versión |
| `predicciones` | Historial de predicciones: datos enviados, resultado de la IA, resultado real y versión del modelo |

La base no depende de archivos: los datos de entrenamiento, los modelos entrenados y las predicciones se guardan en estas tablas.

**Reglas de integridad:** `CHECK` de rangos (y que enviadas = cargadas + duplicadas + inválidas) y valores válidos, claves foráneas (borrado en cascada de los registros de un dataset), trazabilidad de los datos usados por cada versión, índice único parcial que garantiza **un solo modelo activo** e índices para el historial y el re-entrenamiento.

## Procedimiento de generación

### Opción A: Docker (recomendada)

Desde la raíz del repositorio:

```bash
docker compose up -d
```

`docker-compose.yml` monta `schema.sql` en `/docker-entrypoint-initdb.d/`, así que PostgreSQL lo ejecuta al crear el volumen por primera vez. Base `dataco`, usuario `dataco`, contraseña `dataco`, puerto `5433`.

Para recrear la base desde cero:

```bash
docker compose down -v && docker compose up -d
```

### Opción B: PostgreSQL existente

```bash
createdb -U postgres dataco
psql -U postgres -d dataco -f database/schema.sql
```

Luego configura `DATABASE_URL` en `backend/.env`:

```text
DATABASE_URL=postgresql+psycopg://postgres:<contraseña>@localhost:5432/dataco
```

### Carga inicial de datos

La base se crea vacía. La carga inicial y las actualizaciones se hacen desde la interfaz web (página **Datos de entrenamiento**) o con `POST /api/datasets`, enviando un CSV con el formato del dataset DataCo. Cada fila se revisa:

- **Inválida** (campo vacío, fecha o número no válido, valor fuera de rango): no se carga y se informa el motivo.
- **Duplicada** (su `Order Item Id` ya existe en la base o se repite en el mismo archivo): no se carga.
- **Nueva**: se inserta en `datos_entrenamiento`.

Después de cada carga se re-entrena el modelo con todos los registros y con las predicciones que ya tienen resultado real.

Para generar los archivos de demostración (60 % carga inicial, 200 filas de actualización, 30 % y 10 % para predecir):

```bash
python scripts/generar_csv_demo.py
```

## Consultas útiles

```sql
-- Modelo activo y sus métricas
SELECT version, accuracy, f1_score, roc_auc, fecha_entrenamiento
FROM versiones_modelo WHERE activo;

-- Últimas predicciones con la versión del modelo
SELECT p.id, p.fecha, p.datos_entrada->>'shipping_mode' AS modo, p.prediccion, p.probabilidad, v.version
FROM predicciones p JOIN versiones_modelo v ON v.id = p.version_modelo_id
ORDER BY p.fecha DESC LIMIT 10;

-- Con qué archivos se entrenó cada versión
SELECT v.version, d.nombre_archivo, d.filas_cargadas
FROM versiones_datasets vd
JOIN versiones_modelo v ON v.id = vd.version_modelo_id
JOIN datasets d ON d.id = vd.dataset_id
ORDER BY v.version;

-- Historial de cargas
SELECT nombre_archivo, filas_enviadas, filas_cargadas, filas_duplicadas, filas_invalidas, fecha_carga
FROM datasets ORDER BY fecha_carga;

-- Predicciones con resultado real (se suman al re-entrenamiento)
SELECT count(*) AS con_resultado, count(*) FILTER (WHERE prediccion = resultado_real) AS aciertos
FROM predicciones WHERE resultado_real IS NOT NULL;

-- Registros activos para entrenar
SELECT s.nombre_archivo, count(*) FROM datos_entrenamiento d
JOIN datasets s ON s.id = d.dataset_id WHERE s.activo GROUP BY s.nombre_archivo;
```
