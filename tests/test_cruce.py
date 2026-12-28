"""Pruebas de las reglas del cruce, con movimientos inventados.

Enfoque: cada regla se prueba en su borde, con un caso que apenas la cumple y
otro que apenas la incumple. Las pruebas de "no inventar" y de "no marcar como
seguro" son las más importantes, porque protegen del error más costoso.
"""

from datetime import date, timedelta

import pytest

from conciliacion.cruce import Estado, Motivo, cruzar, palabras
from conciliacion.lectura import MovimientoContable, MovimientoExtracto

FECHA = date(2026, 10, 15)


def fila(numero=2, credito=100000, debito=0, fecha=FECHA, documento="", concepto="PAGO", detalle=""):
    """Crea una fila de extracto inventada. Los montos van en centavos."""
    return MovimientoExtracto(numero, fecha, concepto, detalle, documento, debito, credito)


def movimiento(numero=2, credito=100000, debito=0, fecha=FECHA, comprobante=None, tercero="", secuencia="1"):
    """Crea un movimiento contable inventado. Los montos van en centavos."""
    return MovimientoContable(
        fila=numero,
        comprobante=comprobante or f"CC-1-{numero}",
        secuencia=secuencia,
        fecha=fecha,
        identificacion="",
        tercero=tercero,
        descripcion="",
        detalle="",
        debito=debito,
        credito=credito,
    )


def unica(filas, movimientos):
    """Cruza y devuelve la única propuesta."""
    propuestas = cruzar(filas, movimientos).propuestas
    assert len(propuestas) == 1
    return propuestas[0]


def test_coincidencia_unica_y_exacta_es_segura():
    propuesta = unica([fila()], [movimiento()])
    assert propuesta.estado is Estado.SEGURA
    assert propuesta.movimiento.comprobante == "CC-1-2"
    assert propuesta.motivos == ()


def test_debito_cruza_con_debito():
    propuesta = unica([fila(debito=100000, credito=0)], [movimiento(debito=100000, credito=0)])
    assert propuesta.estado is Estado.SEGURA


@pytest.mark.parametrize(
    ("datos_fila", "datos_movimiento"),
    [
        ({"debito": 100000, "credito": 0}, {"debito": 0, "credito": 100000}),
        ({"debito": 0, "credito": 100000}, {"debito": 100000, "credito": 0}),
    ],
)
def test_lado_contrario_no_es_candidato(datos_fila, datos_movimiento):
    propuesta = unica([fila(**datos_fila)], [movimiento(**datos_movimiento)])
    assert propuesta.estado is Estado.PENDIENTE
    assert propuesta.movimiento is None


@pytest.mark.parametrize("monto_movimiento", [200000, 50000])
def test_diferencia_de_hasta_mil_pesos_es_segura_si_es_el_mas_cercano(monto_movimiento):
    # La fila es de $1.000: $2.000 difiere justo $1.000; $500 difiere $500.
    propuesta = unica([fila(credito=100000)], [movimiento(credito=monto_movimiento)])
    assert propuesta.movimiento is not None
    assert propuesta.estado is Estado.SEGURA
    assert propuesta.motivos == ()


@pytest.mark.parametrize("monto_movimiento", [200001, 99_999_999])
def test_diferencia_mayor_a_mil_pesos_queda_pendiente(monto_movimiento):
    propuesta = unica([fila(credito=100000)], [movimiento(credito=monto_movimiento)])
    assert propuesta.estado is Estado.PENDIENTE
    assert propuesta.movimiento is None
    assert propuesta.motivos == (Motivo.SIN_CANDIDATOS,)


def test_entre_varios_con_diferencia_el_mas_cercano_es_seguro():
    propuesta = unica(
        [fila(credito=100000)],
        [movimiento(2, credito=100800, tercero="UNO"), movimiento(3, credito=100300, tercero="DOS")],
    )
    assert propuesta.movimiento.fila == 3
    assert propuesta.estado is Estado.SEGURA


def test_lado_contrario_no_entra_aunque_el_monto_este_en_tolerancia():
    propuesta = unica([fila(credito=100000, debito=0)], [movimiento(debito=100500, credito=0)])
    assert propuesta.estado is Estado.PENDIENTE


def test_prefiere_monto_exacto_sobre_uno_con_diferencia():
    propuesta = unica([fila(credito=100000)], [movimiento(2, credito=100500), movimiento(3, credito=100000)])
    assert propuesta.movimiento.fila == 3


def test_fila_con_diferencia_no_le_quita_el_movimiento_a_una_exacta():
    # La fila 2 va primero en el extracto, pero la 3 coincide exacto.
    filas = [fila(2, credito=100500), fila(3, credito=100000)]
    resultado = cruzar(filas, [movimiento(9, credito=100000)])
    por_fila = {p.fila.fila: p for p in resultado.propuestas}
    assert por_fila[3].movimiento.fila == 9
    assert por_fila[2].estado is Estado.PENDIENTE
    assert por_fila[2].motivos == (Motivo.CANDIDATOS_YA_USADOS,)


def test_movimiento_mas_de_3_dias_despues_del_banco_queda_pendiente():
    # Hasta 3 días antes o después sí puede servir (ver C1, más abajo).
    propuesta = unica([fila()], [movimiento(fecha=FECHA + timedelta(days=4))])
    assert propuesta.estado is Estado.PENDIENTE
    assert propuesta.movimiento is None


def test_no_inventa_pareja_sin_movimientos():
    propuesta = unica([fila()], [])
    assert propuesta.estado is Estado.PENDIENTE
    assert propuesta.movimiento is None


def test_empate_de_monto_sin_nombre_que_distinga_es_dudosa():
    propuesta = unica(
        [fila(detalle="REF 123")],
        [movimiento(2, tercero="PROVEEDOR UNO"), movimiento(3, tercero="PROVEEDOR DOS")],
    )
    assert propuesta.estado is Estado.DUDOSA
    assert propuesta.motivos == (Motivo.NOMBRE_NO_DISTINGUE,)
    assert len(propuesta.candidatos) == 2


def test_empate_de_monto_con_el_mismo_tercero_es_segura():
    # Dos pagos iguales al mismo tercero el mismo día: da igual cuál se use.
    propuesta = unica(
        [fila(detalle="REF 123")],
        [movimiento(2, tercero="CLIENTE EJEMPLO"), movimiento(3, tercero="CLIENTE EJEMPLO")],
    )
    assert propuesta.estado is Estado.SEGURA


def test_movimiento_de_otra_fecha_no_cuenta_como_candidato():
    propuesta = unica(
        [fila()],
        [movimiento(2, fecha=FECHA + timedelta(days=1)), movimiento(3, fecha=FECHA)],
    )
    assert propuesta.movimiento.fila == 3
    assert propuesta.estado is Estado.SEGURA
    assert len(propuesta.candidatos) == 1


def test_empate_de_monto_se_resuelve_por_nombre_y_queda_amarillo():
    propuesta = unica(
        [fila(detalle="Cliente Ejemplo")],
        [movimiento(2, tercero="OTRO NOMBRE"), movimiento(3, tercero="CLIENTE EJEMPLO")],
    )
    assert propuesta.movimiento.fila == 3
    assert propuesta.estado is Estado.SEGURA
    assert propuesta.motivos == ()


@pytest.mark.parametrize(
    "detalle_banco",
    ["PAGO INVERS ALFAOMEGA", "PAGO INVERSIONES ALFAOMEG", "INVERCIONES ALFA OMEGA"],
)
def test_nombre_se_compara_de_forma_aproximada(detalle_banco):
    # Abreviado, cortado o con una letra distinta: igual debe reconocerlo.
    propuesta = unica(
        [fila(detalle=detalle_banco)],
        [movimiento(2, tercero="CLIENTE EJEMPLO"), movimiento(3, tercero="INVERSIONES ALFAOMEGA")],
    )
    assert propuesta.movimiento.fila == 3
    assert propuesta.estado is Estado.SEGURA


def test_dos_filas_iguales_en_monto_se_reparten_por_nombre_sin_importar_el_orden():
    # La fila 2 aparece primero, pero su nombre corresponde al movimiento 9.
    filas = [fila(2, detalle="CLIENTE BETA"), fila(3, detalle="CLIENTE ALFA")]
    movimientos = [movimiento(8, tercero="CLIENTE ALFA"), movimiento(9, tercero="CLIENTE BETA")]
    por_fila = {p.fila.fila: p for p in cruzar(filas, movimientos).propuestas}
    assert por_fila[2].movimiento.fila == 9
    assert por_fila[3].movimiento.fila == 8
    assert {p.estado for p in por_fila.values()} == {Estado.SEGURA}


def test_movimiento_se_usa_una_sola_vez_y_compartido_sin_nombre_es_dudosa():
    resultado = cruzar([fila(2, detalle="REF 111"), fila(3, detalle="REF 222")], [movimiento(2)])
    estados = sorted(p.estado.value for p in resultado.propuestas)
    assert estados == ["dudosa", "pendiente"]
    usados = [p.movimiento for p in resultado.propuestas if p.movimiento]
    assert len(usados) == 1


def test_movimiento_compartido_se_da_a_la_fila_cuyo_nombre_coincide():
    filas = [fila(2, detalle="CLIENTE BETA"), fila(3, detalle="CLIENTE ALFA")]
    resultado = cruzar(filas, [movimiento(8, tercero="CLIENTE ALFA")])
    por_fila = {p.fila.fila: p for p in resultado.propuestas}
    assert por_fila[3].estado is Estado.SEGURA
    assert por_fila[2].estado is Estado.PENDIENTE


def lineas_de_un_comprobante(*terceros):
    """Crea un comprobante con una línea por tercero, cada una de distinto monto."""
    return [
        movimiento(10 + i, credito=100000 * (i + 1), comprobante="CC-1-50", tercero=t, secuencia=str(i + 1))
        for i, t in enumerate(terceros)
    ]


def test_comprobante_en_dos_filas_con_terceros_distintos_queda_azul():
    filas = [fila(2, credito=100000), fila(3, credito=200000)]
    resultado = cruzar(filas, lineas_de_un_comprobante("PERSONA UNO", "PERSONA DOS"))
    por_fila = {p.fila.fila: p for p in resultado.propuestas}
    assert {p.estado for p in por_fila.values()} == {Estado.REPETIDA}
    assert por_fila[2].motivos == (Motivo.COMPROBANTE_REPETIDO,)
    assert por_fila[2].otras_filas == (3,)
    assert por_fila[3].otras_filas == (2,)


def test_comprobante_en_dos_filas_con_el_mismo_tercero_queda_amarillo():
    filas = [fila(2, credito=100000), fila(3, credito=200000)]
    resultado = cruzar(filas, lineas_de_un_comprobante("PERSONA UNO", "PERSONA UNO"))
    assert {p.estado for p in resultado.propuestas} == {Estado.SEGURA}


def test_comprobante_que_ella_ya_puso_en_otra_fila_tambien_cuenta():
    # Ella ya usó la primera línea en la fila 2; el script propone la segunda.
    filas = [fila(2, credito=100000, documento="CC-1-50"), fila(3, credito=200000)]
    resultado = cruzar(filas, lineas_de_un_comprobante("PERSONA UNO", "PERSONA DOS"))
    propuesta = resultado.propuestas[0]
    assert propuesta.fila.fila == 3
    assert propuesta.estado is Estado.REPETIDA
    assert propuesta.otras_filas == (2,)


def test_comprobante_repetido_en_fila_dudosa_sigue_naranja():
    # La fila 3 empata en monto con otra línea y el nombre no distingue.
    filas = [fila(2, credito=100000, detalle="REF 1"), fila(3, credito=200000, detalle="REF 2")]
    movimientos = lineas_de_un_comprobante("PERSONA UNO", "PERSONA DOS")
    movimientos.append(movimiento(20, credito=200000, tercero="PERSONA TRES"))
    por_fila = {p.fila.fila: p for p in cruzar(filas, movimientos).propuestas}
    assert por_fila[3].estado is Estado.DUDOSA


def test_filas_conciliadas_no_reciben_propuesta():
    resultado = cruzar([fila(documento="CC-9-9")], [movimiento(comprobante="CC-1-1")])
    assert resultado.propuestas == []
    assert resultado.filas_ya_conciliadas == 1


def test_comprobante_ya_usado_sale_de_los_candidatos():
    resultado = cruzar(
        [fila(2, documento="CC-1-1"), fila(3)],
        [movimiento(5, comprobante="CC-1-1")],
    )
    assert resultado.propuestas[0].estado is Estado.PENDIENTE
    assert resultado.movimientos_sin_pareja == []


def test_comprobante_repetido_solo_retira_la_fila_que_corresponde():
    conciliada = fila(2, credito=100000, documento="CC-1-1")
    pendiente = fila(3, credito=50000)
    movimientos = [
        movimiento(5, credito=100000, comprobante="CC-1-1", secuencia="1"),
        movimiento(6, credito=50000, comprobante="CC-1-1", secuencia="2"),
    ]
    propuesta = cruzar([conciliada, pendiente], movimientos).propuestas[0]
    assert propuesta.estado is Estado.SEGURA
    assert propuesta.movimiento.secuencia == "2"


def test_documento_inexistente_se_cuenta():
    resultado = cruzar([fila(documento="CC-9-9")], [])
    assert resultado.documentos_sin_movimiento == 1


def test_movimiento_sin_pareja_se_reporta():
    resultado = cruzar([fila(credito=100000)], [movimiento(2, credito=100000), movimiento(3, credito=999900)])
    assert [m.fila for m in resultado.movimientos_sin_pareja] == [3]


def test_fila_con_monto_en_ambos_lados_queda_pendiente():
    propuesta = unica([fila(debito=100, credito=100)], [movimiento(credito=100)])
    assert propuesta.estado is Estado.PENDIENTE
    assert propuesta.motivos == (Motivo.MONTO_EN_AMBOS_LADOS,)


def test_palabras_se_normalizan():
    assert palabras("Pagó a José, NIT 12", "de la") == {"PAGO", "JOSE", "NIT"}


def test_propuestas_conservan_el_orden_del_extracto():
    resultado = cruzar(
        [fila(2, credito=100), fila(3, credito=200)],
        [movimiento(9, credito=200), movimiento(8, credito=100)],
    )
    assert [p.fila.fila for p in resultado.propuestas] == [2, 3]


# C4. Comprobantes anulados: terminan en "*" y nunca sirven para conciliar.


def test_comprobante_anulado_nunca_es_candidato():
    propuesta = unica([fila()], [movimiento(comprobante="TRANS01*")])
    assert propuesta.estado is Estado.PENDIENTE
    assert propuesta.movimiento is None
    assert propuesta.motivos == (Motivo.SIN_CANDIDATOS,)


def test_anulado_no_queda_como_movimiento_sin_pareja():
    resultado = cruzar([], [movimiento(2, comprobante="TRANS01*"), movimiento(3)])
    assert [m.fila for m in resultado.movimientos_sin_pareja] == [3]
    assert [m.fila for m in resultado.anulados] == [2]


def test_anulado_no_le_quita_la_fila_a_un_movimiento_valido():
    # El anulado coincide exacto; el válido tiene $500 de diferencia.
    propuesta = unica(
        [fila(credito=100000)],
        [movimiento(2, credito=100000, comprobante="TRANS01*"), movimiento(3, credito=150000)],
    )
    assert propuesta.movimiento.fila == 3
    assert propuesta.estado is Estado.SEGURA


def test_comprobante_que_reaparece_sin_asterisco_queda_en_revision():
    propuesta = unica(
        [fila()],
        [movimiento(2, comprobante="TRANS01*"), movimiento(3, comprobante="TRANS01")],
    )
    assert propuesta.movimiento.fila == 3
    assert propuesta.estado is Estado.DUDOSA
    assert propuesta.motivos == (Motivo.COMPROBANTE_ANULADO,)


def test_comprobante_anulado_en_otra_fila_tiene_prioridad_sobre_el_azul():
    # Sin el anulado, estas dos filas serían azules (mismo comprobante, dos terceros).
    resultado = cruzar(
        [fila(2, credito=500, detalle="PERSONA SEIS"), fila(3, credito=900, detalle="PERSONA SIETE")],
        [
            movimiento(4, credito=500, comprobante="TRANS01", tercero="PERSONA SEIS"),
            movimiento(5, credito=900, comprobante="TRANS01", tercero="PERSONA SIETE"),
            movimiento(6, credito=700, comprobante="TRANS01*"),
        ],
    )
    for propuesta in resultado.propuestas:
        assert propuesta.estado is Estado.DUDOSA
        assert propuesta.motivos == (Motivo.COMPROBANTE_ANULADO,)


def test_dudosa_por_nombre_agrega_el_motivo_del_anulado():
    resultado = cruzar(
        [fila(2, detalle="REF 1"), fila(3, detalle="REF 2")],
        [
            movimiento(4, comprobante="TRANS01", tercero="UNO"),
            movimiento(5, comprobante="TRANS02", tercero="DOS"),
            movimiento(6, comprobante="TRANS01*"),
        ],
    )
    motivos = {p.movimiento.comprobante: p.motivos for p in resultado.propuestas}
    assert motivos["TRANS01"] == (Motivo.NOMBRE_NO_DISTINGUE, Motivo.COMPROBANTE_ANULADO)
    assert motivos["TRANS02"] == (Motivo.NOMBRE_NO_DISTINGUE,)


# C6. Documento anulado con su documento de anulación (AJTF): misma persona,
# mismo monto y columnas opuestas, con cualquier fecha.

OTRO_DIA = FECHA - timedelta(days=12)


def filas_de(movimientos):
    """Números de fila de una lista de movimientos, ordenados."""
    return sorted(m.fila for m in movimientos)


@pytest.mark.parametrize(
    ("lado_ajtf", "lado_original"),
    [({"debito": 100000, "credito": 0}, {"credito": 100000}), ({"credito": 100000}, {"debito": 100000, "credito": 0})],
)
def test_pareja_con_ajtf_queda_anulada_en_cualquier_columna_y_fecha(lado_ajtf, lado_original):
    resultado = cruzar(
        [fila(credito=100000)],
        [
            movimiento(2, comprobante="AJTF01", tercero="JUAN PEREZ", fecha=OTRO_DIA, **lado_ajtf),
            movimiento(3, comprobante="TRANS01", tercero="JUAN PEREZ", **lado_original),
        ],
    )
    assert filas_de(resultado.anulados) == [2, 3]
    assert resultado.movimientos_sin_pareja == []
    assert resultado.ajtf_sin_pareja == []
    assert resultado.propuestas[0].estado is Estado.PENDIENTE  # El original anulado no se usa.


@pytest.mark.parametrize(
    "cambios_original",
    [
        {"tercero": "MARIA GOMEZ"},  # Otro tercero.
        {"credito": 100100},  # Otro monto, aunque sea por $1.
        {"debito": 100000, "credito": 0},  # Misma columna que el AJTF.
    ],
)
def test_sin_pareja_exacta_no_hay_anulacion(cambios_original):
    datos = {"tercero": "JUAN PEREZ", "credito": 100000, **cambios_original}
    resultado = cruzar(
        [],
        [
            movimiento(2, comprobante="AJTF01", tercero="JUAN PEREZ", debito=100000, credito=0),
            movimiento(3, comprobante="TRANS01", **datos),
        ],
    )
    assert resultado.anulados == []
    assert filas_de(resultado.ajtf_sin_pareja) == [2]


def test_sin_ajtf_un_debito_y_un_credito_iguales_no_se_anulan():
    resultado = cruzar(
        [],
        [
            movimiento(2, comprobante="TRANS01", tercero="JUAN PEREZ", debito=100000, credito=0),
            movimiento(3, comprobante="TRANS02", tercero="JUAN PEREZ", credito=100000),
        ],
    )
    assert resultado.anulados == []
    assert filas_de(resultado.movimientos_sin_pareja) == [2, 3]


def test_el_tercero_se_compara_sin_tildes_ni_mayusculas():
    resultado = cruzar(
        [],
        [
            movimiento(2, comprobante="AJTF01", tercero="José Pérez", debito=100000, credito=0),
            movimiento(3, comprobante="TRANS01", tercero="JOSE PEREZ", credito=100000),
        ],
    )
    assert filas_de(resultado.anulados) == [2, 3]


def test_dos_ajtf_y_un_original_quedan_los_tres_anulados():
    resultado = cruzar(
        [],
        [
            movimiento(2, comprobante="AJTF01", tercero="JUAN PEREZ", debito=100000, credito=0),
            movimiento(3, comprobante="AJTF02", tercero="JUAN PEREZ", debito=100000, credito=0),
            movimiento(4, comprobante="TRANS01", tercero="JUAN PEREZ", credito=100000),
        ],
    )
    assert filas_de(resultado.anulados) == [2, 3, 4]
    assert resultado.ajtf_sin_pareja == []


def test_original_sobrante_sigue_siendo_un_movimiento_normal():
    # Un solo AJTF anula un solo original; el otro pago es real y se concilia.
    resultado = cruzar(
        [fila(credito=100000)],
        [
            movimiento(2, comprobante="AJTF01", tercero="JUAN PEREZ", debito=100000, credito=0),
            movimiento(3, comprobante="TRANS01", tercero="JUAN PEREZ", credito=100000),
            movimiento(4, comprobante="TRANS02", tercero="JUAN PEREZ", credito=100000),
        ],
    )
    assert filas_de(resultado.anulados) == [2, 3]
    assert resultado.propuestas[0].movimiento.fila == 4


def test_ajtf_anula_primero_al_original_que_ya_trae_asterisco():
    resultado = cruzar(
        [fila(credito=100000)],
        [
            movimiento(2, comprobante="AJTF01", tercero="JUAN PEREZ", debito=100000, credito=0),
            movimiento(3, comprobante="TRANS01", tercero="JUAN PEREZ", credito=100000),
            movimiento(4, comprobante="TRANS02*", tercero="JUAN PEREZ", credito=100000),
        ],
    )
    assert filas_de(resultado.anulados) == [2, 4]
    assert resultado.propuestas[0].movimiento.fila == 3


def test_pareja_con_original_con_asterisco_no_se_repite_en_anulados():
    resultado = cruzar(
        [],
        [
            movimiento(2, comprobante="AJTF01", tercero="JUAN PEREZ", debito=100000, credito=0),
            movimiento(3, comprobante="TRANS01*", tercero="JUAN PEREZ", credito=100000),
        ],
    )
    assert filas_de(resultado.anulados) == [2, 3]


def test_ajtf_sin_pareja_sigue_en_el_cruce_pero_en_revision():
    propuesta = unica(
        [fila(credito=100000)],
        [movimiento(2, comprobante="AJTF01", tercero="JUAN PEREZ", credito=100000)],
    )
    assert propuesta.movimiento.fila == 2
    assert propuesta.estado is Estado.DUDOSA
    assert propuesta.motivos == (Motivo.POSIBLE_ANULACION,)


def test_ajtf_sin_tercero_no_forma_pareja():
    resultado = cruzar(
        [],
        [
            movimiento(2, comprobante="AJTF01", debito=100000, credito=0),
            movimiento(3, comprobante="TRANS01", credito=100000),
        ],
    )
    assert resultado.anulados == []
    assert filas_de(resultado.ajtf_sin_pareja) == [2]


# C1. El banco y el sistema pueden registrar el mismo pago con hasta 3 días
# calendario de diferencia, en cualquier orden. Con fecha distinta, el monto
# debe ser exacto.


def dias_antes(dias):
    """Fecha del sistema contable `dias` antes de la fecha del banco.

    Con `dias` negativo, la fecha del sistema es posterior a la del banco.
    """
    return FECHA - timedelta(days=dias)


# Negativo: el banco registró el pago antes que el sistema (pasa en noviembre
# y diciembre, siempre con 1 día).
@pytest.mark.parametrize("dias", [1, 2, 3, -1, -2, -3])
def test_movimiento_hasta_3_dias_antes_o_despues_del_mismo_tercero_es_seguro(dias):
    propuesta = unica(
        [fila(detalle="JUAN PEREZ")],
        [movimiento(fecha=dias_antes(dias), tercero="JUAN PEREZ")],
    )
    assert propuesta.estado is Estado.SEGURA
    assert propuesta.motivos == ()


@pytest.mark.parametrize("dias", [4, -4])  # Más de 3 días antes o después del banco.
def test_fuera_de_la_ventana_de_dias_queda_pendiente(dias):
    propuesta = unica(
        [fila(detalle="JUAN PEREZ")],
        [movimiento(fecha=dias_antes(dias), tercero="JUAN PEREZ")],
    )
    assert propuesta.estado is Estado.PENDIENTE
    assert propuesta.motivos == (Motivo.SIN_CANDIDATOS,)


def test_con_otra_fecha_el_monto_debe_ser_exacto():
    propuesta = unica(
        [fila(credito=100000, detalle="JUAN PEREZ")],
        [movimiento(credito=100100, fecha=dias_antes(1), tercero="JUAN PEREZ")],
    )
    assert propuesta.estado is Estado.PENDIENTE


def test_con_otra_fecha_y_otro_tercero_queda_en_revision():
    propuesta = unica(
        [fila(detalle="JUAN PEREZ")],
        [movimiento(fecha=dias_antes(1), tercero="MARIA GOMEZ")],
    )
    assert propuesta.movimiento is not None
    assert propuesta.estado is Estado.DUDOSA
    assert propuesta.motivos == (Motivo.FECHA_DISTINTA_OTRO_TERCERO,)


def test_con_otra_fecha_y_varios_movimientos_queda_en_revision_con_el_mas_parecido():
    propuesta = unica(
        [fila(detalle="JUAN PEREZ")],
        [
            movimiento(2, fecha=dias_antes(1), tercero="MARIA GOMEZ"),
            movimiento(3, fecha=dias_antes(2), tercero="JUAN PEREZ"),
        ],
    )
    assert propuesta.movimiento.fila == 3
    assert propuesta.estado is Estado.DUDOSA
    assert propuesta.motivos == (Motivo.FECHA_DISTINTA_VARIOS,)
    assert sorted(m.fila for m in propuesta.candidatos) == [2, 3]


def test_la_misma_fecha_tiene_prioridad_aunque_tenga_diferencia_de_monto():
    propuesta = unica(
        [fila(credito=100000, detalle="JUAN PEREZ")],
        [
            movimiento(2, credito=150000, tercero="MARIA GOMEZ"),
            movimiento(3, credito=100000, fecha=dias_antes(1), tercero="JUAN PEREZ"),
        ],
    )
    assert propuesta.movimiento.fila == 2


def test_un_movimiento_usado_en_su_misma_fecha_no_se_ofrece_a_otro_dia():
    # El movimiento es exacto para la fila del día 15; la del 16 no lo toma.
    resultado = cruzar(
        [fila(2, detalle="JUAN PEREZ"), fila(3, fecha=FECHA + timedelta(days=1), detalle="JUAN PEREZ")],
        [movimiento(4, tercero="JUAN PEREZ")],
    )
    propuestas = {p.fila.fila: p for p in resultado.propuestas}
    assert propuestas[2].estado is Estado.SEGURA
    assert propuestas[3].estado is Estado.PENDIENTE


def test_dos_filas_que_compiten_por_un_movimiento_de_otra_fecha_no_quedan_seguras():
    resultado = cruzar(
        [fila(2, detalle="JUAN PEREZ"), fila(3, detalle="JUAN PEREZ")],
        [movimiento(4, fecha=dias_antes(1), tercero="JUAN PEREZ")],
    )
    propuestas = {p.fila.fila: p for p in resultado.propuestas}
    assert propuestas[2].estado is Estado.DUDOSA
    assert propuestas[2].motivos == (Motivo.FECHA_DISTINTA_VARIOS,)
    assert propuestas[3].estado is Estado.PENDIENTE
    assert propuestas[3].motivos == (Motivo.CANDIDATOS_YA_USADOS,)


# El nombre manda sobre la fecha: si el movimiento de la misma fecha no
# comparte ninguna palabra con la fila, pero sí con otra fila pendiente de 1 a
# 3 días antes o después, con el mismo monto exacto, se lo lleva esa otra fila.
# Queda en naranja, porque la fecha no coincide y hay otra fila que podía usarlo.
def test_el_movimiento_va_a_la_fila_de_otra_fecha_cuyo_nombre_coincide():
    resultado = cruzar(
        [
            fila(2, detalle="ALMACEN CENTRAL"),
            fila(3, fecha=FECHA + timedelta(days=1), detalle="SERV TRANSP"),
        ],
        [movimiento(4, tercero="TRANSPORTES RIO SAS")],
    )
    propuestas = {p.fila.fila: p for p in resultado.propuestas}
    assert propuestas[3].movimiento.fila == 4
    assert propuestas[3].estado is Estado.DUDOSA
    assert propuestas[3].motivos == (Motivo.NOMBRE_EN_OTRA_FECHA,)
    assert propuestas[2].movimiento is None
    assert propuestas[2].estado is Estado.PENDIENTE


def test_sin_nombre_que_coincida_en_otra_fecha_la_misma_fecha_conserva_el_movimiento():
    resultado = cruzar(
        [
            fila(2, detalle="ALMACEN CENTRAL"),
            fila(3, fecha=FECHA + timedelta(days=1), detalle="FERRETERIA NORTE"),
        ],
        [movimiento(4, tercero="TRANSPORTES RIO SAS")],
    )
    propuestas = {p.fila.fila: p for p in resultado.propuestas}
    assert propuestas[2].movimiento.fila == 4
    assert propuestas[2].estado is Estado.SEGURA
    assert propuestas[3].estado is Estado.PENDIENTE


def test_la_fila_de_otra_fecha_necesita_el_monto_exacto_para_llevarse_el_movimiento():
    resultado = cruzar(
        [
            fila(2, credito=100000, detalle="ALMACEN CENTRAL"),
            fila(3, credito=100100, fecha=FECHA + timedelta(days=1), detalle="SERV TRANSP"),
        ],
        [movimiento(4, credito=100000, tercero="TRANSPORTES RIO SAS")],
    )
    propuestas = {p.fila.fila: p for p in resultado.propuestas}
    assert propuestas[2].movimiento.fila == 4
    assert propuestas[3].estado is Estado.PENDIENTE


@pytest.mark.parametrize("dias", [4, -4])
def test_la_fila_de_otra_fecha_debe_estar_dentro_de_3_dias(dias):
    resultado = cruzar(
        [
            fila(2, detalle="ALMACEN CENTRAL"),
            fila(3, fecha=FECHA + timedelta(days=dias), detalle="SERV TRANSP"),
        ],
        [movimiento(4, tercero="TRANSPORTES RIO SAS")],
    )
    propuestas = {p.fila.fila: p for p in resultado.propuestas}
    assert propuestas[2].movimiento.fila == 4
    assert propuestas[2].estado is Estado.SEGURA


def test_una_fila_de_otra_fecha_con_candidatos_en_su_fecha_no_se_lleva_el_movimiento():
    otro_dia = FECHA + timedelta(days=1)
    resultado = cruzar(
        [
            fila(2, detalle="ALMACEN CENTRAL"),
            fila(3, fecha=otro_dia, detalle="SERV TRANSP"),
        ],
        [
            movimiento(4, tercero="TRANSPORTES RIO SAS"),
            movimiento(5, fecha=otro_dia, tercero="TRANSPORTES RIO SAS"),
        ],
    )
    propuestas = {p.fila.fila: p for p in resultado.propuestas}
    assert propuestas[2].movimiento.fila == 4
    assert propuestas[3].movimiento.fila == 5
    assert propuestas[2].estado is Estado.SEGURA
    assert propuestas[3].estado is Estado.SEGURA


def test_con_otra_fecha_tambien_aplica_la_revision_por_anulacion():
    propuesta = unica(
        [fila(detalle="JUAN PEREZ")],
        [movimiento(comprobante="AJTF01", fecha=dias_antes(1), tercero="JUAN PEREZ")],
    )
    assert propuesta.estado is Estado.DUDOSA
    assert propuesta.motivos == (Motivo.POSIBLE_ANULACION,)


# C3. Un movimiento del sistema que el banco divide en varias filas del mismo
# día: consignaciones por corresponsal o pagos de la misma persona. Siempre
# queda en revisión, porque no hay plena seguridad de que sean el mismo pago.

CORRESPONSAL = "CONSIGNACION CORRESPONSAL"
MILLON = 100_000_000  # $1.000.000 en centavos: lejos de la tolerancia de $1.000.
CIEN_PESOS = 10_000  # Diferencia máxima de una suma, en centavos.


def consignacion(numero, pesos_en_millones, fecha=FECHA, concepto=CORRESPONSAL, detalle=""):
    """Fila del extracto por un número entero de millones."""
    return fila(numero, credito=pesos_en_millones * MILLON, fecha=fecha, concepto=concepto, detalle=detalle)


def pago_del_sistema(numero, pesos_en_millones, fecha=dias_antes(3), comprobante=None, tercero="EMPRESA UNO"):
    """Movimiento contable por un número entero de millones."""
    return movimiento(numero, credito=pesos_en_millones * MILLON, fecha=fecha, comprobante=comprobante, tercero=tercero)


def por_fila(resultado):
    """Propuestas indexadas por número de fila del extracto."""
    return {p.fila.fila: p for p in resultado.propuestas}


def test_dos_consignaciones_que_suman_un_movimiento_quedan_en_revision():
    resultado = cruzar([consignacion(2, 1), consignacion(3, 2)], [pago_del_sistema(9, 3)])
    propuestas = por_fila(resultado)
    for numero, otra in ((2, 3), (3, 2)):
        assert propuestas[numero].estado is Estado.DUDOSA
        assert propuestas[numero].movimiento.fila == 9  # El mismo comprobante en ambas.
        assert propuestas[numero].motivos == (Motivo.SUMA_DE_FILAS,)
        assert propuestas[numero].otras_filas == (otra,)
    assert resultado.movimientos_sin_pareja == []


def test_mas_de_dos_consignaciones_tambien_se_suman():
    propuestas = por_fila(
        cruzar([consignacion(2, 1), consignacion(3, 2), consignacion(4, 4)], [pago_del_sistema(9, 7)])
    )
    assert {n: p.estado for n, p in propuestas.items()} == dict.fromkeys((2, 3, 4), Estado.DUDOSA)
    assert propuestas[2].otras_filas == (3, 4)


def test_no_todas_las_filas_del_dia_tienen_que_entrar_en_la_suma():
    propuestas = por_fila(
        cruzar([consignacion(2, 1), consignacion(3, 2), consignacion(4, 5)], [pago_del_sistema(9, 3)])
    )
    assert propuestas[2].estado is propuestas[3].estado is Estado.DUDOSA
    assert propuestas[4].estado is Estado.PENDIENTE


def test_pagos_de_la_misma_persona_se_suman():
    filas = [consignacion(2, 1, concepto="PAGO", detalle="JUAN PEREZ"), consignacion(3, 2, concepto="PAGO", detalle="JUAN PEREZ")]
    propuestas = por_fila(cruzar(filas, [pago_del_sistema(9, 3)]))
    assert propuestas[2].estado is propuestas[3].estado is Estado.DUDOSA


@pytest.mark.parametrize(
    "filas",
    [
        # Personas distintas, sin ser consignaciones por corresponsal.
        [consignacion(2, 1, concepto="PAGO", detalle="JUAN PEREZ"), consignacion(3, 2, concepto="PAGO", detalle="MARIA GOMEZ")],
        # Distinto día.
        [consignacion(2, 1), consignacion(3, 2, fecha=FECHA - timedelta(days=1))],
        # Una sola fila no es una suma.
        [consignacion(2, 1)],
    ],
)
def test_filas_que_no_forman_grupo_no_se_suman(filas):
    resultado = cruzar(filas, [pago_del_sistema(9, 3)])
    assert all(p.estado is Estado.PENDIENTE for p in resultado.propuestas)


@pytest.mark.parametrize(
    "cambios",
    [
        {"pesos": 3, "centavos": CIEN_PESOS + 1},  # Más de $100 de diferencia.
        {"pesos": 3, "centavos": -CIEN_PESOS - 1},
        {"pesos": 3, "dias": 4},  # Más de 3 días antes.
        {"pesos": 3, "dias": -4},  # Más de 3 días después.
    ],
)
def test_la_suma_fuera_de_la_tolerancia_o_de_los_dias_queda_pendiente(cambios):
    pago = movimiento(
        9,
        credito=cambios["pesos"] * MILLON + cambios.get("centavos", 0),
        fecha=dias_antes(cambios.get("dias", 0)),
    )
    resultado = cruzar([consignacion(2, 1), consignacion(3, 2)], [pago])
    assert all(p.estado is Estado.PENDIENTE for p in resultado.propuestas)


@pytest.mark.parametrize("diferencia", [1, -1, CIEN_PESOS, -CIEN_PESOS])
def test_la_suma_de_filas_acepta_hasta_100_pesos_de_diferencia(diferencia):
    pago = movimiento(9, credito=3 * MILLON + diferencia)
    propuestas = por_fila(cruzar([consignacion(2, 1), consignacion(3, 2)], [pago]))
    for numero in (2, 3):
        assert propuestas[numero].estado is Estado.DUDOSA
        assert propuestas[numero].movimiento.fila == 9


@pytest.mark.parametrize("dias", [-1, -2, -3])
def test_la_suma_de_filas_acepta_un_movimiento_de_hasta_3_dias_despues(dias):
    propuestas = por_fila(
        cruzar([consignacion(2, 1), consignacion(3, 2)], [pago_del_sistema(9, 3, fecha=dias_antes(dias))])
    )
    assert propuestas[2].estado is propuestas[3].estado is Estado.DUDOSA


def test_un_movimiento_antes_y_otro_despues_con_la_misma_suma_no_se_proponen():
    movimientos = [pago_del_sistema(8, 3, fecha=dias_antes(1)), pago_del_sistema(9, 3, fecha=dias_antes(-1))]
    resultado = cruzar([consignacion(2, 1), consignacion(3, 2)], movimientos)
    for propuesta in resultado.propuestas:
        assert propuesta.estado is Estado.PENDIENTE
        assert propuesta.motivos == (Motivo.VARIAS_COMBINACIONES,)


def test_la_suma_exacta_de_filas_tiene_prioridad_sobre_una_aproximada():
    # 1 + 2 = 3 exacto con el movimiento 9; con el 8 falta un centavo.
    movimientos = [movimiento(8, credito=3 * MILLON + 1), pago_del_sistema(9, 3)]
    resultado = cruzar([consignacion(2, 1), consignacion(3, 2)], movimientos)
    assert {p.movimiento.fila for p in resultado.propuestas} == {9}
    assert filas_de(resultado.movimientos_sin_pareja) == [8]


def test_movimiento_de_la_misma_fecha_tambien_sirve():
    propuestas = por_fila(cruzar([consignacion(2, 1), consignacion(3, 2)], [pago_del_sistema(9, 3, fecha=FECHA)]))
    assert propuestas[2].estado is Estado.DUDOSA


def test_varias_combinaciones_para_el_mismo_movimiento_no_se_proponen():
    # 1 + 2 = 3 y 1,5 + 1,5 = 3: no se puede saber cuál es.
    filas = [consignacion(2, 1), consignacion(3, 2), fila(4, credito=150_000_000, concepto=CORRESPONSAL), fila(5, credito=150_000_000, concepto=CORRESPONSAL)]
    propuestas = por_fila(cruzar(filas, [pago_del_sistema(9, 3)]))
    for propuesta in propuestas.values():
        assert propuesta.estado is Estado.PENDIENTE
        assert propuesta.motivos == (Motivo.VARIAS_COMBINACIONES,)
        assert [m.fila for m in propuesta.candidatos] == [9]
    assert [(filas_, filas_de(m)) for filas_, m in propuestas[2].combinaciones] == [((2, 3), [9])]
    assert [(filas_, filas_de(m)) for filas_, m in propuestas[4].combinaciones] == [((4, 5), [9])]


def test_fila_que_entra_en_dos_combinaciones_no_se_propone():
    # 1 + 2 = 3 con un movimiento y 2 + 1 = 3 con otro: la fila 3 sirve para ambos.
    filas = [consignacion(2, 1), consignacion(3, 2), consignacion(4, 1)]
    resultado = cruzar(filas, [pago_del_sistema(8, 3), pago_del_sistema(9, 3)])
    for propuesta in resultado.propuestas:
        assert propuesta.estado is Estado.PENDIENTE
        assert propuesta.motivos == (Motivo.VARIAS_COMBINACIONES,)


def test_la_coincidencia_de_uno_a_uno_tiene_prioridad_sobre_la_suma():
    propuestas = por_fila(
        cruzar([consignacion(2, 1), consignacion(3, 2)], [pago_del_sistema(8, 1, fecha=FECHA), pago_del_sistema(9, 3)])
    )
    assert propuestas[2].movimiento.fila == 8
    assert propuestas[2].estado is Estado.SEGURA
    assert propuestas[3].estado is Estado.PENDIENTE


def test_grupo_con_demasiadas_filas_no_busca_sumas_y_lo_indica():
    filas = [consignacion(numero, 1) for numero in range(2, 18)]  # 16 filas.
    resultado = cruzar(filas, [pago_del_sistema(30, 2)])
    for propuesta in resultado.propuestas:
        assert propuesta.estado is Estado.PENDIENTE
        assert propuesta.motivos == (Motivo.SIN_CANDIDATOS, Motivo.GRUPO_GRANDE)


def test_la_suma_tambien_aplica_la_revision_por_anulacion():
    propuestas = por_fila(cruzar([consignacion(2, 1), consignacion(3, 2)], [pago_del_sistema(9, 3, comprobante="AJTF01")]))
    assert propuestas[2].motivos == (Motivo.SUMA_DE_FILAS, Motivo.POSIBLE_ANULACION)


# C2. Varios movimientos del mismo tercero que el banco suma en una sola fila.
# Los comprobantes se escriben juntos, separados por un espacio.


def pago_del_banco(numero=2, pesos_en_millones=3, fecha=FECHA, detalle="JUAN PEREZ"):
    """Fila del extracto por un número entero de millones."""
    return fila(numero, credito=pesos_en_millones * MILLON, fecha=fecha, detalle=detalle)


def pago_del_tercero(numero, pesos_en_millones, fecha=FECHA, tercero="JUAN PEREZ", comprobante=None):
    """Movimiento contable por un número entero de millones."""
    return movimiento(numero, credito=pesos_en_millones * MILLON, fecha=fecha, tercero=tercero, comprobante=comprobante)


def test_todos_los_movimientos_del_tercero_en_la_fecha_suman_la_fila_y_es_segura():
    propuesta = unica(
        [pago_del_banco()],
        [pago_del_tercero(5, 1, comprobante="EGRES01"), pago_del_tercero(4, 2, comprobante="TRANS01")],
    )
    assert propuesta.estado is Estado.SEGURA
    assert filas_de(propuesta.movimientos_usados) == [4, 5]
    assert propuesta.comprobante_escrito == "TRANS01 EGRES01"  # En orden de fila.
    assert propuesta.motivos == ()


def test_tres_movimientos_tambien_se_suman():
    propuesta = unica(
        [pago_del_banco(pesos_en_millones=7)],
        [pago_del_tercero(4, 1), pago_del_tercero(5, 2), pago_del_tercero(6, 4)],
    )
    assert propuesta.estado is Estado.SEGURA
    assert filas_de(propuesta.movimientos_usados) == [4, 5, 6]


def test_suma_de_solo_algunos_movimientos_del_tercero_queda_en_revision():
    resultado = cruzar(
        [pago_del_banco()],
        [pago_del_tercero(4, 1), pago_del_tercero(5, 2), pago_del_tercero(6, 4)],
    )
    propuesta = resultado.propuestas[0]
    assert propuesta.estado is Estado.DUDOSA
    assert propuesta.motivos == (Motivo.SUMA_PARCIAL,)
    assert filas_de(propuesta.movimientos_usados) == [4, 5]
    assert filas_de(resultado.movimientos_sin_pareja) == [6]  # Queda libre.


def test_suma_con_movimientos_de_otra_fecha_queda_en_revision():
    propuesta = unica(
        [pago_del_banco()],
        [pago_del_tercero(4, 1, fecha=dias_antes(1)), pago_del_tercero(5, 2, fecha=dias_antes(3))],
    )
    assert propuesta.estado is Estado.DUDOSA
    assert propuesta.motivos == (Motivo.SUMA_OTRA_FECHA,)


@pytest.mark.parametrize(
    "movimientos",
    [
        # Terceros distintos: por ahora no se suman.
        [pago_del_tercero(4, 1), pago_del_tercero(5, 2, tercero="MARIA GOMEZ")],
        # El tercero no aparece en el texto del banco.
        [pago_del_tercero(4, 1, tercero="MARIA GOMEZ"), pago_del_tercero(5, 2, tercero="MARIA GOMEZ")],
        # La suma difiere en más de $100.
        [pago_del_tercero(4, 1), movimiento(5, credito=2 * MILLON + CIEN_PESOS + 1, tercero="JUAN PEREZ")],
        [pago_del_tercero(4, 1), movimiento(5, credito=2 * MILLON - CIEN_PESOS - 1, tercero="JUAN PEREZ")],
        # Uno es de 4 días antes o después.
        [pago_del_tercero(4, 1), pago_del_tercero(5, 2, fecha=dias_antes(4))],
        [pago_del_tercero(4, 1), pago_del_tercero(5, 2, fecha=dias_antes(-4))],
        # Lado contrario.
        [pago_del_tercero(4, 1), movimiento(5, debito=2 * MILLON, credito=0, tercero="JUAN PEREZ")],
    ],
)
def test_movimientos_que_no_cumplen_no_se_suman(movimientos):
    propuesta = unica([pago_del_banco()], movimientos)
    assert propuesta.estado is Estado.PENDIENTE


@pytest.mark.parametrize("diferencia", [1, -1, CIEN_PESOS, -CIEN_PESOS])
def test_suma_de_todos_los_del_dia_con_hasta_100_pesos_de_diferencia_es_segura(diferencia):
    # Al dividir un pago en dos, el sistema puede perder un centavo por redondeo.
    propuesta = unica(
        [pago_del_banco()],
        [pago_del_tercero(4, 1), movimiento(5, credito=2 * MILLON + diferencia, tercero="JUAN PEREZ")],
    )
    assert propuesta.estado is Estado.SEGURA
    assert filas_de(propuesta.movimientos_usados) == [4, 5]


def test_suma_parcial_con_diferencia_queda_en_revision():
    propuesta = unica(
        [pago_del_banco()],
        [
            pago_del_tercero(4, 1),
            movimiento(5, credito=2 * MILLON - 1, tercero="JUAN PEREZ"),
            pago_del_tercero(6, 4),
        ],
    )
    assert propuesta.estado is Estado.DUDOSA
    assert propuesta.motivos == (Motivo.SUMA_PARCIAL,)
    assert filas_de(propuesta.movimientos_usados) == [4, 5]


@pytest.mark.parametrize("dias", [-1, -2, -3])
def test_suma_con_un_movimiento_de_hasta_3_dias_despues_queda_en_revision(dias):
    propuesta = unica(
        [pago_del_banco()],
        [pago_del_tercero(4, 1), pago_del_tercero(5, 2, fecha=dias_antes(dias))],
    )
    assert propuesta.estado is Estado.DUDOSA
    assert propuesta.motivos == (Motivo.SUMA_OTRA_FECHA,)


def test_la_suma_exacta_de_movimientos_tiene_prioridad_sobre_una_aproximada():
    # 4 + 5 es exacta; 4 + 6 difiere en un centavo.
    propuesta = unica(
        [pago_del_banco()],
        [
            pago_del_tercero(4, 1),
            pago_del_tercero(5, 2),
            movimiento(6, credito=2 * MILLON + 1, tercero="JUAN PEREZ"),
        ],
    )
    assert propuesta.estado is Estado.DUDOSA
    assert filas_de(propuesta.movimientos_usados) == [4, 5]


def test_una_suma_aproximada_no_le_quita_la_suya_exacta_a_otra_fila():
    # Los mismos movimientos suman exacto la fila 2 y con un centavo menos la 3.
    otra = fila(3, credito=3 * MILLON + 1, detalle="JUAN PEREZ")
    propuestas = por_fila(
        cruzar([pago_del_banco(2), otra], [pago_del_tercero(4, 1), pago_del_tercero(5, 2)])
    )
    assert propuestas[2].estado is Estado.SEGURA
    assert propuestas[3].estado is Estado.PENDIENTE


def test_varias_sumas_posibles_no_se_proponen_y_se_muestran():
    # 1 + 2 = 3 y 1,5 + 1,5 = 3 (los cuatro, juntos, suman 6).
    propuesta = unica(
        [pago_del_banco()],
        [
            pago_del_tercero(4, 1),
            pago_del_tercero(5, 2),
            movimiento(6, credito=150_000_000, tercero="JUAN PEREZ"),
            movimiento(7, credito=150_000_000, tercero="JUAN PEREZ"),
        ],
    )
    assert propuesta.estado is Estado.PENDIENTE
    assert propuesta.motivos == (Motivo.VARIAS_COMBINACIONES,)
    assert [(filas_, filas_de(m)) for filas_, m in propuesta.combinaciones] == [((2,), [4, 5]), ((2,), [6, 7])]


def test_dos_filas_que_suman_los_mismos_movimientos_no_se_proponen():
    resultado = cruzar(
        [pago_del_banco(2), pago_del_banco(3)],
        [pago_del_tercero(4, 1), pago_del_tercero(5, 2)],
    )
    for propuesta in resultado.propuestas:
        assert propuesta.estado is Estado.PENDIENTE
        assert propuesta.motivos == (Motivo.VARIAS_COMBINACIONES,)


def test_el_cruce_de_uno_a_uno_tiene_prioridad_sobre_la_suma():
    propuesta = unica(
        [pago_del_banco()],
        [pago_del_tercero(4, 1), pago_del_tercero(5, 2), pago_del_tercero(6, 3)],
    )
    assert filas_de(propuesta.movimientos_usados) == [6]
    assert propuesta.comprobante_escrito == propuesta.movimiento.comprobante


def test_la_suma_de_movimientos_tambien_aplica_la_revision_por_anulacion():
    propuesta = unica(
        [pago_del_banco()],
        [pago_del_tercero(4, 1, comprobante="AJTF01"), pago_del_tercero(5, 2)],
    )
    assert propuesta.estado is Estado.DUDOSA
    assert propuesta.motivos == (Motivo.POSIBLE_ANULACION,)


def test_fila_de_ella_con_dos_comprobantes_retira_ambos_movimientos():
    resultado = cruzar(
        [fila(2, credito=300, documento="TRANS01 EGRES01"), fila(3, credito=100)],
        [movimiento(4, credito=100, comprobante="TRANS01"), movimiento(5, credito=200, comprobante="EGRES01")],
    )
    assert resultado.documentos_sin_movimiento == 0
    assert resultado.movimientos_sin_pareja == []
    assert resultado.propuestas[0].estado is Estado.PENDIENTE  # No se le ofrece un movimiento de ella.
