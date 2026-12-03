# Pruebas unitarias con dobles de prueba (FPI-14).
# Aíslan la lógica de app.py de la base de datos real:
# - Stub: reemplaza una dependencia y devuelve una respuesta fija.
#   Solo sirve para "preparar el escenario"; la prueba no le pregunta nada.
# - Mock: además registra cómo lo llamaron, y la prueba lo revisa.
#   Se usa solo cuando lo que importa es la interacción
#   (por ejemplo, que NO se escribió nada en la base).
from contextlib import contextmanager
from unittest.mock import MagicMock

import app as aplicacion


# ---------- _crear_orden (HU-02, regla RN-03) ----------

def test_crear_orden_con_examen_inexistente_no_abre_transaccion(monkeypatch):
    # Stub: la consulta "encuentra" solo 1 de los 2 exámenes pedidos.
    monkeypatch.setattr(aplicacion.db, "consultar", lambda sql, params=(), uno=False: [{"id_examen": 1}])
    # Mock: queremos saber si se intentó escribir algo.
    transaccion = MagicMock()
    monkeypatch.setattr(aplicacion.db, "transaccion", transaccion)

    resultado = aplicacion._crear_orden(7, ["1", "99999"])

    assert resultado is None
    transaccion.assert_not_called()          # no se guardó nada


def test_crear_orden_inserta_una_fila_por_examen_sin_repetidos(monkeypatch):
    # Stub: la consulta encuentra los 2 exámenes distintos.
    monkeypatch.setattr(aplicacion.db, "consultar",
                        lambda sql, params=(), uno=False: [{"id_examen": i} for i in params])
    # Mock de la conexión: registra cada INSERT.
    conexion = MagicMock()
    conexion.execute.return_value.lastrowid = 42

    @contextmanager
    def transaccion_falsa():
        yield conexion

    monkeypatch.setattr(aplicacion.db, "transaccion", transaccion_falsa)

    id_orden = aplicacion._crear_orden(7, ["1", "2", "1"])   # el 1 viene repetido

    assert id_orden == 42
    sentencias = [llamada.args[0] for llamada in conexion.execute.call_args_list]
    assert sum("INSERT INTO orden " in s for s in sentencias) == 1
    assert sum("INSERT INTO orden_examen" in s for s in sentencias) == 2   # 1 y 2, una vez cada uno


# ---------- orden_pago (HU-03, regla RN-04) ----------

ORDEN_FALSA = {"id_orden": 5, "total": 3500, "saldo": 3500, "monto_abonado": 0}


def _preparar_pago(monkeypatch, orden):
    # Stub: la vista v_orden_totales devuelve una orden fija (o ninguna).
    monkeypatch.setattr(aplicacion.db, "consultar", lambda sql, params=(), uno=False: orden)
    # Mock: registra si se ejecutó el UPDATE.
    ejecutar = MagicMock()
    monkeypatch.setattr(aplicacion.db, "ejecutar", ejecutar)
    return ejecutar


def test_abono_invalido_no_escribe_en_la_base(sesion, monkeypatch):
    ejecutar = _preparar_pago(monkeypatch, ORDEN_FALSA)
    sesion.post("/ordenes/5/pago", data={"tipo": "abono", "monto": "4000"})
    ejecutar.assert_not_called()


def test_abono_valido_guarda_monto_y_estado_parcial(sesion, monkeypatch):
    ejecutar = _preparar_pago(monkeypatch, ORDEN_FALSA)
    sesion.post("/ordenes/5/pago", data={"tipo": "abono", "monto": "1000"})
    ejecutar.assert_called_once()
    sql, parametros = ejecutar.call_args.args
    assert sql.startswith("UPDATE orden")
    assert parametros == (1000.0, "parcial", 5)


# Caminos que salieron del cálculo de complejidad ciclomática (V(G) = 5)
# y que ninguna prueba cubría antes de la FPI-14.

def test_pago_de_orden_inexistente_vuelve_a_la_lista_sin_escribir(sesion, monkeypatch):
    ejecutar = _preparar_pago(monkeypatch, None)
    respuesta = sesion.post("/ordenes/999/pago", data={"tipo": "completo"})
    assert respuesta.status_code == 302
    assert respuesta.headers["Location"].endswith("/ordenes")
    ejecutar.assert_not_called()


def test_tipo_de_pago_desconocido_no_escribe(sesion, monkeypatch):
    ejecutar = _preparar_pago(monkeypatch, ORDEN_FALSA)
    respuesta = sesion.post("/ordenes/5/pago", data={"tipo": "descuento"})
    assert respuesta.headers["Location"].endswith("/ordenes/5")
    ejecutar.assert_not_called()
