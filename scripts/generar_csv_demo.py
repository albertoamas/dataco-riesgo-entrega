"""Divide el dataset de DataCo en los archivos de la demostración (60 % / 30 % / 10 %).

Uso (desde la raíz del repositorio):  python scripts/generar_csv_demo.py

Genera en data/demo/:
  01_carga_inicial_60.csv            60 % de los registros: primera carga, con la base vacía.
  02_actualizacion_200_filas.csv     Ejemplo del enunciado: 120 nuevas + 30 duplicadas + 50 inválidas.
  03_actualizacion_30.csv            30 % de los registros: segunda carga grande (incluye las 120 de 02,
                                     que en esa carga aparecen como duplicadas).
  04_pedidos_para_predecir_10.csv    10 % que el modelo nunca ve: pedidos para predecir en la app y
                                     luego ingresar su resultado real (columna Late_delivery_risk).
Todos conservan el formato original de DataCo (53 columnas, latin-1).
"""
from pathlib import Path

import pandas as pd

RAIZ = Path(__file__).resolve().parents[1]
ORIGEN = RAIZ / "data" / "DataCoSupplyChainDataset.csv"
DESTINO = RAIZ / "data" / "demo"


def guardar(df: pd.DataFrame, nombre: str) -> None:
    df.to_csv(DESTINO / nombre, index=False, encoding="latin-1")
    print(f"{nombre}: {len(df)} filas")


def main() -> None:
    DESTINO.mkdir(parents=True, exist_ok=True)
    df = pd.read_csv(ORIGEN, encoding="latin-1", low_memory=False).sample(frac=1, random_state=42).reset_index(drop=True)
    n60, n30 = int(len(df) * 0.6), int(len(df) * 0.3)
    inicial, actualizacion, prediccion = df.iloc[:n60], df.iloc[n60:n60 + n30], df.iloc[n60 + n30:]

    guardar(inicial, "01_carga_inicial_60.csv")

    # Ejemplo del enunciado: 200 filas = 120 nuevas + 30 duplicadas + 50 inválidas
    nuevas = actualizacion.iloc[:120]
    duplicadas = inicial.iloc[:30]
    invalidas = actualizacion.iloc[120:170].copy()
    invalidas["Product Price"] = invalidas["Product Price"].astype(object)  # permite escribir texto
    col = invalidas.columns.get_loc
    invalidas.iloc[0:10, col("Shipping Mode")] = ""                      # campo de texto vacío
    invalidas.iloc[10:20, col("Order Item Quantity")] = 0                # cantidad fuera de rango
    invalidas.iloc[20:30, col("Order Item Discount Rate")] = 1.5         # descuento mayor a 100 %
    invalidas.iloc[30:40, col("order date (DateOrders)")] = "sin fecha"  # fecha no válida
    invalidas.iloc[40:50, col("Product Price")] = "abc"                  # número no válido
    ejemplo = pd.concat([nuevas, duplicadas, invalidas]).sample(frac=1, random_state=1)
    guardar(ejemplo, "02_actualizacion_200_filas.csv")

    guardar(actualizacion, "03_actualizacion_30.csv")
    guardar(prediccion, "04_pedidos_para_predecir_10.csv")


if __name__ == "__main__":
    main()
