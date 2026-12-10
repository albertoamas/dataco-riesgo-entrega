# Contexto del proyecto para el agente

Sistema que predice si un pedido llegará tarde (`Late_delivery_risk`, clasificación binaria) con el dataset DataCo Smart Supply Chain. Trabajo final de Taller de Sistemas Inteligentes, metodología CRISP-ML(Q).

## Arquitectura

| Parte | Tecnología | Carpeta |
|---|---|---|
| Base de datos | PostgreSQL 16 en Docker, puerto 5433 | `database/schema.sql` |
| Servicio de IA | FastAPI, SQLAlchemy, scikit-learn, puerto 8000 | `backend/` |
| Cliente web | React 19, TypeScript, Vite, puerto 5180 | `frontend/` |
| Experimentación | Notebook con las seis fases de CRISP-ML(Q) | `notebooks/` |

Archivos clave del servicio:

- `backend/app/ml/entrenamiento.py`: columnas, validación de filas (`revisar_filas`), pipeline, hiperparámetros y criterio de calidad.
- `backend/app/ml/gestor.py`: carga de registros, detección de duplicados, re-entrenamiento y modelo activo.
- `backend/app/routers/`: endpoints de la API.

## Reglas del sistema (requisitos del docente)

- La base de datos empieza vacía. La carga inicial y las actualizaciones se hacen desde la interfaz con un CSV.
- Todo se guarda en la base de datos, nunca en archivos: registros, modelos entrenados (`BYTEA`) y predicciones.
- Cada fila de un CSV se revisa: las inválidas y las duplicadas se cuentan y no se cargan; las nuevas se insertan.
- Una fila es duplicada si su `Order Item Id` ya está en la base o se repite en el mismo archivo.
- El mensaje de una carga debe ser exactamente: "Se enviaron N filas para carga: se cargaron C filas exitosamente, D filas no fueron cargadas por duplicidad y I eran inválidas."
- Cada predicción guarda el resultado de la IA y el resultado real que ingresa el usuario. Los resultados reales se suman al re-entrenamiento.
- Una versión nueva del modelo solo se activa si cumple los tres mínimos: accuracy ≥ 0,70, F1 ≥ 0,70 y ROC-AUC ≥ 0,80.
- El modelo solo usa columnas conocidas al registrar el pedido. Nunca usar `Delivery Status`, `Days for shipping (real)` ni `shipping date`: revelan el resultado.

## Comandos

Desde la raíz del repositorio, en Windows:

```bash
docker compose up -d                      # base de datos (down -v la deja vacía)
cd backend && ..\.venv\Scripts\python -m uvicorn app.main:app --port 8000
cd frontend && npm run dev
python scripts/generar_csv_demo.py        # archivos de demostración en data/demo/
```

- Usar `python -m uvicorn` y `python -m pytest`: Windows bloquea los `.exe` de la `.venv`. No usar `--reload`.
- Pruebas: `cd backend && python -m pytest` (usan la base separada `dataco_test`).
- Frontend: `npx tsc -b`, `npm run lint` y `npm run build` deben pasar sin errores.

## Convenciones

- Código, textos de la interfaz y mensajes de commit en español.
- Ramas: `feature/*` → `develop` → `main`. Cada cambio entra por un Pull Request que revisa CodeRabbit.
- Toda regla nueva de validación o de carga lleva su prueba en `backend/tests/`.
- No subir los CSV del dataset (`data/` está ignorado).
