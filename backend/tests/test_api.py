"""Flujo completo, en orden: base vacía, carga inicial, actualización con inválidas y duplicadas,
predicción con resultado real y re-entrenamiento. Las pruebas comparten la misma base."""
from conftest import subir

from app.config import settings


def test_base_vacia_sin_modelo(client, pedido):
    assert client.get("/api/salud").json() == {
        "estado": "ok", "base_datos": True, "modelo_cargado": False, "version_modelo": None, "registros": 0,
    }
    assert client.get("/api/opciones").status_code == 503
    assert client.get("/api/metricas").status_code == 503
    assert client.post("/api/predicciones", json=pedido).status_code == 503
    assert client.post("/api/modelos/reentrenar", json={}).status_code == 400


def test_archivo_con_formato_incorrecto(client):
    r = client.post("/api/datasets", files={"archivo": ("datos.csv", b"a,b\n1,2\n", "text/csv")})
    assert r.status_code == 400
    r = client.post("/api/datasets", files={"archivo": ("datos.txt", b"a,b\n1,2\n", "text/plain")})
    assert r.status_code == 400


def test_carga_inicial_entrena_el_primer_modelo(client, muestra):
    r = subir(client, muestra.iloc[:5000], "inicial.csv")
    assert r.status_code == 201, r.text
    cuerpo = r.json()
    assert (cuerpo["filas_enviadas"], cuerpo["filas_cargadas"], cuerpo["filas_duplicadas"], cuerpo["filas_invalidas"]) == (5000, 5000, 0, 0)
    assert cuerpo["reentrenamiento"]["activado"] is True
    assert cuerpo["reentrenamiento"]["nueva_version"]["version"] == 1
    assert cuerpo["reentrenamiento"]["version_anterior"] is None

    salud = client.get("/api/salud").json()
    assert salud["modelo_cargado"] is True and salud["version_modelo"] == 1 and salud["registros"] == 5000


def test_actualizacion_cuenta_invalidas_duplicadas_y_nuevas(client, muestra):
    """El ejemplo del enunciado: 200 filas = 120 nuevas + 30 duplicadas + 50 inválidas."""
    nuevas = muestra.iloc[5000:5120].copy()
    duplicadas = muestra.iloc[:30].copy()  # ya están en la base
    invalidas = muestra.iloc[5120:5170].copy()
    invalidas.iloc[0:10, invalidas.columns.get_loc("Shipping Mode")] = ""
    invalidas.iloc[10:20, invalidas.columns.get_loc("Order Item Quantity")] = 0
    invalidas.iloc[20:30, invalidas.columns.get_loc("Order Item Discount Rate")] = 1.5
    invalidas.iloc[30:40, invalidas.columns.get_loc("order date (DateOrders)")] = "fecha"
    invalidas.iloc[40:50, invalidas.columns.get_loc("Late_delivery_risk")] = 7
    archivo = __import__("pandas").concat([nuevas, duplicadas, invalidas]).sample(frac=1, random_state=1)

    r = subir(client, archivo, "actualizacion.csv", reentrenar="false")
    assert r.status_code == 201, r.text
    cuerpo = r.json()
    assert (cuerpo["filas_enviadas"], cuerpo["filas_cargadas"], cuerpo["filas_duplicadas"], cuerpo["filas_invalidas"]) == (200, 120, 30, 50)
    assert cuerpo["mensaje"] == (
        "Se enviaron 200 filas para carga: se cargaron 120 filas exitosamente, "
        "30 filas no fueron cargadas por duplicidad y 50 eran inválidas."
    )
    assert sum(cuerpo["motivos_invalidas"].values()) == 50
    assert cuerpo["total_registros_activos"] == 5120
    assert cuerpo["reentrenamiento"] is None

    historial = client.get("/api/datasets").json()
    assert historial[0]["filas_cargadas"] == 120 and historial[0]["filas_duplicadas"] == 30


def test_duplicados_dentro_del_mismo_archivo(client, muestra):
    nuevas = muestra.iloc[5200:5210]
    r = subir(client, __import__("pandas").concat([nuevas, nuevas]), "repetido.csv", reentrenar="false")
    cuerpo = r.json()
    assert (cuerpo["filas_cargadas"], cuerpo["filas_duplicadas"]) == (10, 10)


def test_prediccion_guarda_dos_resultados(client, pedido):
    r = client.post("/api/predicciones", json=pedido)
    assert r.status_code == 201
    p = r.json()
    assert p["prediccion"] in (0, 1) and p["resultado_real"] is None and p["acierto"] is None

    r = client.put(f"/api/predicciones/{p['id']}/resultado-real", json={"resultado_real": p["prediccion"]})
    assert r.status_code == 200
    assert r.json()["resultado_real"] == p["prediccion"] and r.json()["acierto"] is True

    otra = client.post("/api/predicciones", json=pedido).json()
    r = client.put(f"/api/predicciones/{otra['id']}/resultado-real", json={"resultado_real": 1 - otra["prediccion"]})
    assert r.json()["acierto"] is False

    real = client.get("/api/metricas").json()["desempeno_real"]
    assert real == {"con_resultado_real": 2, "aciertos": 1, "exactitud": 0.5}

    assert client.put("/api/predicciones/999999/resultado-real", json={"resultado_real": 1}).status_code == 404
    assert client.put(f"/api/predicciones/{p['id']}/resultado-real", json={"resultado_real": 5}).status_code == 422


def test_prediccion_ignora_espacios_sobrantes(client, pedido):
    pedido["order_region"] = " South America  "
    assert client.post("/api/predicciones", json=pedido).status_code == 201


def test_prediccion_invalida(client, pedido):
    pedido["payment_type"] = "BITCOIN"
    assert client.post("/api/predicciones", json=pedido).status_code == 422


def test_reentrenamiento_usa_registros_y_resultados_reales(client):
    r = client.post("/api/modelos/reentrenar", json={})
    assert r.status_code == 200, r.text
    nueva = r.json()["nueva_version"]
    assert nueva["version"] == 2
    assert nueva["registros_reales"] == 2  # las dos predicciones con resultado real
    assert nueva["registros_entrenamiento"] + nueva["registros_prueba"] == 5130 + 2
    assert [d["nombre_archivo"] for d in nueva["datasets"]] == ["inicial.csv", "actualizacion.csv", "repetido.csv"]


def test_criterio_de_calidad_bloquea_la_activacion(client, monkeypatch):
    monkeypatch.setattr(settings, "min_accuracy", 0.99)
    r = client.post("/api/modelos/reentrenar", json={})
    assert r.json()["activado"] is False
    assert client.get("/api/salud").json()["version_modelo"] == 2


def test_activar_version_anterior(client):
    assert client.post("/api/modelos/1/activar").status_code == 200
    assert client.get("/api/salud").json()["version_modelo"] == 1
    assert client.post("/api/modelos/99/activar").status_code == 404


def test_modo_reemplazar(client, muestra):
    """Se mantiene para uso administrativo: desactiva los archivos anteriores."""
    r = subir(client, muestra.iloc[:3000], "reemplazo.csv", modo="reemplazar", reentrenar="false")
    cuerpo = r.json()
    assert cuerpo["filas_cargadas"] == 3000 and cuerpo["filas_duplicadas"] == 0
    assert cuerpo["total_registros_activos"] == 3000


def test_reemplazo_sin_filas_validas_no_toca_los_datos_activos(client, muestra):
    antes = client.get("/api/salud").json()["registros"]
    malas = muestra.iloc[:5].copy()
    malas["Order Item Quantity"] = 0
    cuerpo = subir(client, malas, "todas_invalidas.csv", modo="reemplazar", reentrenar="false").json()
    assert (cuerpo["filas_cargadas"], cuerpo["filas_invalidas"]) == (0, 5)
    assert client.get("/api/salud").json()["registros"] == antes
