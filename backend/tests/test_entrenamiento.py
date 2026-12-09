import pandas as pd
import pytest

from app.ml import entrenamiento as ml


def fila(**cambios):
    datos = {
        "Order Item Id": 1, "Type": "DEBIT", "Shipping Mode": "First Class", "Market": "LATAM",
        "Order Region": "South America", "Order Country": "Brasil", "Customer Segment": "Consumer",
        "Category Name": "Cleats", "Order Item Quantity": 1, "Product Price": 59.99,
        "Order Item Discount Rate": 0.1, "Late_delivery_risk": 1, "order date (DateOrders)": "1/31/2018 22:56",
        "Delivery Status": "Late delivery", "Days for shipping (real)": 5,
    }
    datos.update(cambios)
    return datos


def test_fila_valida_deriva_fecha_y_quita_fuga():
    r = ml.revisar_filas(pd.DataFrame([fila()]))
    assert (r.filas_enviadas, r.invalidas) == (1, 0)
    v = r.validas
    assert list(v.columns) == [ml.ID] + ml.COLUMNAS + [ml.OBJETIVO]
    assert "Delivery Status" not in v.columns
    assert (v.loc[0, "order_month"], v.loc[0, "order_day_of_week"], v.loc[0, "order_hour"]) == (1, 2, 22)


@pytest.mark.parametrize(
    ("cambio", "motivo"),
    [
        ({"Order Item Id": None}, "identificador vacío o no numérico"),
        ({"Shipping Mode": " "}, "campo de texto vacío"),
        ({"order date (DateOrders)": "31-01-2018"}, "fecha del pedido no válida"),
        ({"Product Price": "abc"}, "número no válido"),
        ({"Order Item Quantity": 0}, "valor fuera de rango"),
        ({"Order Item Discount Rate": 1.5}, "valor fuera de rango"),
        ({"Late_delivery_risk": 2}, "valor fuera de rango"),
    ],
)
def test_filas_invalidas_con_su_motivo(cambio, motivo):
    r = ml.revisar_filas(pd.DataFrame([fila(), fila(**{"Order Item Id": 2, **cambio})]))
    assert (len(r.validas), r.invalidas) == (1, 1)
    assert r.motivos_invalidas == {motivo: 1}


@pytest.mark.parametrize("cambio", [{"order_month": 13}, {"order_day_of_week": 7}, {"order_hour": 24}, {"order_hour": 10.5}])
def test_formato_interno_rechaza_fecha_fuera_de_rango(cambio):
    base = {ml.ID: 1, **{c: v for c, v in zip(ml.COLUMNAS, ["DEBIT", "First Class", "LATAM", "South America", "Brasil", "Consumer", "Cleats", 1, 59.99, 0.1, 1, 2, 22])}, ml.OBJETIVO: 1}
    r = ml.revisar_filas(pd.DataFrame([base, {**base, ml.ID: 2, **cambio}]))
    assert (len(r.validas), r.invalidas) == (1, 1)
    assert r.motivos_invalidas == {"valor fuera de rango": 1}


def test_formato_desconocido_rechaza_el_archivo():
    with pytest.raises(ml.ErrorDatos):
        ml.revisar_filas(pd.DataFrame({"a": [1]}))


def test_entrenar_requiere_ambas_clases():
    r = ml.revisar_filas(pd.DataFrame([fila(**{"Order Item Id": i}) for i in range(1, 51)]))
    with pytest.raises(ml.ErrorDatos):
        ml.entrenar(r.validas)


def test_predicciones_con_resultado_real_se_convierten_en_registros():
    datos = ml.datos_desde_predicciones([{
        "payment_type": "DEBIT", "shipping_mode": "First Class", "market": "LATAM", "order_region": "South America",
        "order_country": "Brasil", "customer_segment": "Consumer", "category_name": "Cleats", "quantity": 2,
        "product_price": 59.99, "discount_rate": 0.05, "order_date": "2026-11-23T14:30:00", "resultado_real": 0,
    }])
    assert list(datos.columns) == ml.COLUMNAS + [ml.OBJETIVO]
    assert (datos.loc[0, "order_month"], datos.loc[0, "order_hour"], datos.loc[0, ml.OBJETIVO]) == (11, 14, 0)


def test_predicciones_con_fechas_con_y_sin_zona_horaria():
    base = {
        "payment_type": "DEBIT", "shipping_mode": "First Class", "market": "LATAM", "order_region": "South America",
        "order_country": "Brasil", "customer_segment": "Consumer", "category_name": "Cleats", "quantity": 2,
        "product_price": 59.99, "discount_rate": 0.05, "resultado_real": 1,
    }
    datos = ml.datos_desde_predicciones([
        {**base, "order_date": "2026-11-23T14:30:00"},
        {**base, "order_date": "2026-11-24T09:15:00Z"},
    ])
    assert datos["order_hour"].tolist() == [14, 9]
    assert datos["order_day_of_week"].tolist() == [0, 1]


def test_cumple_calidad_exige_las_tres_metricas():
    assert ml.cumple_calidad({"accuracy": 0.74, "f1_score": 0.73, "roc_auc": 0.83}, 0.7, 0.7, 0.8)
    assert not ml.cumple_calidad({"accuracy": 0.74, "f1_score": 0.65, "roc_auc": 0.83}, 0.7, 0.7, 0.8)
