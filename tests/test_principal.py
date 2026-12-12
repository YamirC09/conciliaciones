"""Prueba de punta a punta del comando principal, con archivos inventados.

Enfoque: se arman un extracto y unos movimientos donde ya sabemos qué debe
pasar con cada fila (segura, dudosa, pendiente, ya conciliada). Se corre el
comando completo y se abren los archivos generados para comprobar qué quedó
escrito y de qué color, como lo haría ella.
"""

import pytest
from openpyxl import Workbook, load_workbook

from conciliacion.__main__ import SalidaExistente, conciliar, huella, nombre_base

ENCABEZADOS_EXTRACTO = ["FECHA", "CONCEPTO", "DETALLE", "DOC CONCILIADO", " DB ", " CR ", " SALDOS "]
ENCABEZADOS_MOVIMIENTOS = [
    "Comprobante",
    "Secuencia",
    "Fecha Elaboración",
    "Identificación",
    "Nombre tercero",
    "Descripcion",
    "Detalle",
    "Débito",
    "Crédito",
]
AMARILLO = "FFFFFF00"
AZUL = "FF00B0F0"
NARANJA = "FFFFC000"
ROJO = "FFFF0000"


def crear_archivos(carpeta):
    """Crea un extracto y unos movimientos inventados.

    - Fila 3: ya conciliada por ella.
    - Fila 4: una sola pareja exacta: segura.
    - Fila 5 y 6: mismo monto y fecha, dos terceros que el nombre distingue: seguras.
    - Fila 7: $500 de diferencia, pero es el más cercano: segura.
    - Fila 8: comisión sin movimiento: pendiente.
    - Fila 9 y 10: mismo monto y fecha, y el nombre no distingue: dudosas.
    - Fila 11 y 12: un mismo comprobante con dos líneas de terceros distintos: azules.
    """
    extracto = Workbook()
    hoja = extracto.active
    hoja.append(ENCABEZADOS_EXTRACTO)
    hoja.append([20261001, "SALDO", None, None, 1000, None, 1000])
    filas = [
        [20261001, "PAGO", "CLIENTE UNO", "CC-1-1", None, 100],
        [20261002, "PAGO", "CLIENTE DOS", None, None, 200],
        [20261003, "PAGO", "CLIENTE TRES", None, None, 300],
        [20261003, "PAGO", "CLIENTE CUATRO", None, None, 300],
        [20261004, "PAGO", "CLIENTE CINCO", None, None, 1000],
        [20261005, "COMISION", None, None, 15, None],
        [20261006, "TRANSFERENCIA", "REF 111", None, None, 400],
        [20261006, "TRANSFERENCIA", "REF 222", None, None, 400],
        [20261007, "PAGO", "PERSONA SEIS", None, None, 500],
        [20261007, "PAGO", "PERSONA SIETE", None, None, 5000],
    ]
    for numero, fila in enumerate(filas, start=3):
        hoja.append([*fila, f"=G{numero - 1}+E{numero}-F{numero}"])
    extracto.create_sheet("Otra").append(["DATO", 1])

    movimientos = Workbook()
    hoja = movimientos.active
    hoja.append(ENCABEZADOS_MOVIMIENTOS)
    for datos in [
        ["CC-1-1", 1, "01-10-2026", 1, "CLIENTE UNO", "PAGO", "", None, 100],
        ["CC-1-2", 1, "02-10-2026", 2, "CLIENTE DOS", "PAGO", "", None, 200],
        ["CC-1-3", 1, "03-10-2026", 3, "CLIENTE TRES", "PAGO", "", None, 300],
        ["CC-1-4", 1, "03-10-2026", 4, "CLIENTE CUATRO", "PAGO", "", None, 300],
        ["CC-1-5", 1, "04-10-2026", 5, "CLIENTE CINCO", "PAGO", "", None, 1500],
        ["CC-1-6", 1, "09-10-2026", 6, "SIN PAREJA", "PAGO", "", None, 999],
        ["CC-1-7", 1, "06-10-2026", 7, "PROVEEDOR UNO", "PAGO", "", None, 400],
        ["CC-1-8", 1, "06-10-2026", 8, "PROVEEDOR DOS", "PAGO", "", None, 400],
        ["CC-1-9", 1, "07-10-2026", 9, "PERSONA SEIS", "PAGO", "", None, 500],
        ["CC-1-9", 2, "07-10-2026", 10, "PERSONA SIETE", "PAGO", "", None, 5000],
    ]:
        hoja.append(datos)

    ruta_extracto = carpeta / "extracto inventado.xlsx"
    ruta_movimientos = carpeta / "movimientos inventados.xlsx"
    extracto.save(ruta_extracto)
    movimientos.save(ruta_movimientos)
    return ruta_extracto, ruta_movimientos


@pytest.fixture
def ejecucion(tmp_path):
    ruta_extracto, ruta_movimientos = crear_archivos(tmp_path)
    huellas = (huella(ruta_extracto), huella(ruta_movimientos))
    resumen = conciliar(ruta_extracto, ruta_movimientos, tmp_path / "salida")
    return ruta_extracto, ruta_movimientos, huellas, resumen


def test_resumen_cuenta_cada_tipo_de_fila(ejecucion):
    *_, resumen = ejecucion
    assert resumen.ya_conciliadas == 1
    assert resumen.seguras == 4
    assert resumen.repetidas == 2
    assert resumen.dudosas == 2
    assert resumen.pendientes == 1
    assert resumen.sin_pareja == 1


def test_copia_tiene_comprobantes_y_colores(ejecucion):
    *_, resumen = ejecucion
    hoja = load_workbook(resumen.copia).worksheets[0]
    assert hoja["D3"].value == "CC-1-1"  # Ya estaba: no se toca.
    assert hoja["D3"].fill.fgColor.rgb != AMARILLO
    assert hoja["D4"].value == "CC-1-2"
    assert hoja["D5"].value == "CC-1-3"  # Elegidos por el nombre.
    assert hoja["D6"].value == "CC-1-4"
    assert hoja["D7"].value == "CC-1-5"
    assert hoja["D8"].value is None
    assert {hoja["D9"].value, hoja["D10"].value} == {"CC-1-7", "CC-1-8"}
    assert hoja["D11"].value == hoja["D12"].value == "CC-1-9"
    colores = {
        **dict.fromkeys((4, 5, 6, 7), AMARILLO),
        **dict.fromkeys((9, 10), NARANJA),
        **dict.fromkeys((11, 12), AZUL),
    }
    for columna in "ABCDEFG":
        for fila, color in colores.items():
            assert hoja[f"{columna}{fila}"].fill.fgColor.rgb == color
        assert hoja[f"{columna}8"].fill.fgColor.rgb not in {AMARILLO, AZUL, NARANJA}


def test_copia_conserva_formulas_y_otras_hojas(ejecucion):
    *_, resumen = ejecucion
    libro = load_workbook(resumen.copia)
    assert libro.worksheets[0]["G4"].value == "=G3+E4-F4"
    assert libro.sheetnames[1] == "Otra"


def test_revision_lista_candidatos_y_pendientes(ejecucion):
    *_, resumen = ejecucion
    libro = load_workbook(resumen.revision)
    assert libro.sheetnames == [
        "Resumen",
        "Para revisar",
        "Pendientes extracto",
        "Movimientos sin pareja",
        "Filas no leídas",
    ]
    por_revisar = list(libro["Para revisar"].iter_rows(min_row=2, values_only=True))
    # Filas 9 y 10 tienen dos candidatos cada una; la 11 y la 12, uno.
    assert len(por_revisar) == 6
    recomendados = {fila[0]: fila for fila in por_revisar if fila[7].startswith("Recomendado")}
    assert sorted(recomendados) == [9, 10, 11, 12]
    assert recomendados[11][1] == "Azul"
    assert "otra fila con otro tercero" in recomendados[11][16]
    assert recomendados[11][17] == "12"
    assert recomendados[9][1] == "Naranja"
    assert "no permite elegir" in recomendados[9][16]

    pendientes = list(libro["Pendientes extracto"].iter_rows(min_row=2, values_only=True))
    assert [fila[0] for fila in pendientes] == [8]
    sin_pareja = list(libro["Movimientos sin pareja"].iter_rows(min_row=2, values_only=True))
    assert [fila[1] for fila in sin_pareja] == ["CC-1-6"]


def test_originales_no_cambian(ejecucion):
    ruta_extracto, ruta_movimientos, huellas, _ = ejecucion
    assert (huella(ruta_extracto), huella(ruta_movimientos)) == huellas


def test_no_sobrescribe_una_salida_existente(ejecucion, tmp_path):
    ruta_extracto, ruta_movimientos, _, resumen = ejecucion
    contenido = resumen.copia.read_bytes()
    with pytest.raises(SalidaExistente):
        conciliar(ruta_extracto, ruta_movimientos, tmp_path / "salida")
    assert resumen.copia.read_bytes() == contenido


def test_copia_de_movimientos_pinta_cada_movimiento_usado_del_color_de_su_fila(ejecucion):
    _, ruta_movimientos, _, resumen = ejecucion
    copia = load_workbook(resumen.copia_movimientos).worksheets[0]
    original = load_workbook(ruta_movimientos).worksheets[0]
    # Fila de movimientos: color esperado (la 2 es del comprobante que ella ya
    # había puesto y la 7 no tiene pareja: quedan sin color).
    colores = {
        **dict.fromkeys((3, 4, 5, 6), AMARILLO),
        **dict.fromkeys((8, 9), NARANJA),
        **dict.fromkeys((10, 11), AZUL),
    }
    for fila in range(1, 12):
        for columna in "ABCDEFGHI":
            celda = copia[f"{columna}{fila}"]
            assert celda.value == original[f"{columna}{fila}"].value  # No escribe texto.
            if fila in colores:
                assert celda.fill.fgColor.rgb == colores[fila]
            else:
                assert celda.fill.fgColor.rgb not in {AMARILLO, AZUL, NARANJA}


def test_no_deja_archivos_temporales(ejecucion, tmp_path):
    archivos = sorted(ruta.name for ruta in (tmp_path / "salida").iterdir())
    assert archivos == [
        "extracto inventado_conciliado.xlsx",
        "extracto inventado_revision.xlsx",
        "movimientos inventados_conciliado.xlsx",
    ]


@pytest.mark.parametrize(
    ("archivo", "esperado"),
    [
        ("extracto.xlsx", "extracto"),
        ("extracto_conciliado.xlsx", "extracto"),
        ("extracto_conciliado_conciliado.xlsx", "extracto"),
        ("extracto_CONCILIADO.xlsx", "extracto"),
        ("extracto conciliado.xlsx", "extracto conciliado"),  # Sin guion bajo: es su nombre.
        ("_conciliado.xlsx", "_conciliado"),  # No deja el nombre vacío.
    ],
)
def test_nombre_base_quita_el_sufijo_solo_del_final(archivo, esperado):
    assert nombre_base(archivo) == esperado


def test_extracto_ya_conciliado_no_repite_el_sufijo(tmp_path):
    # Ella concilia el archivo que salió el día anterior.
    ruta_extracto, ruta_movimientos = crear_archivos(tmp_path)
    de_ayer = ruta_extracto.rename(tmp_path / "extracto inventado_conciliado.xlsx")
    resumen = conciliar(de_ayer, ruta_movimientos, tmp_path / "hoy")
    assert resumen.copia.name == "extracto inventado_conciliado.xlsx"
    assert resumen.revision.name == "extracto inventado_revision.xlsx"


def test_anulados_se_pintan_de_rojo_y_no_se_usan(tmp_path):
    """C4: un comprobante que termina en "*" está anulado.

    - Movimiento 2: anulado, con el mismo monto y fecha que la fila del banco.
    - Movimiento 3: el mismo comprobante sin "*": se propone, pero en naranja.
    - Movimiento 4: otro anulado sin pareja: no va a "Movimientos sin pareja".
    """
    extracto = Workbook()
    hoja = extracto.active
    hoja.append(ENCABEZADOS_EXTRACTO)
    hoja.append([20261001, "PAGO", "CLIENTE UNO", None, None, 100, "=E2-F2"])
    movimientos = Workbook()
    hoja = movimientos.active
    hoja.append(ENCABEZADOS_MOVIMIENTOS)
    hoja.append(["TRANS01*", 1, "01-10-2026", 1, "CLIENTE UNO", "PAGO", "", None, 100])
    hoja.append(["TRANS01", 1, "01-10-2026", 1, "CLIENTE UNO", "PAGO", "", None, 100])
    hoja.append(["TRANS02*", 1, "05-10-2026", 2, "OTRO", "PAGO", "", None, 700])
    ruta_extracto = tmp_path / "extracto.xlsx"
    ruta_movimientos = tmp_path / "movimientos.xlsx"
    extracto.save(ruta_extracto)
    movimientos.save(ruta_movimientos)

    resumen = conciliar(ruta_extracto, ruta_movimientos, tmp_path / "salida")

    assert (resumen.seguras, resumen.dudosas, resumen.sin_pareja) == (0, 1, 0)
    copia = load_workbook(resumen.copia).worksheets[0]
    assert copia["D2"].value == "TRANS01"
    assert copia["D2"].fill.fgColor.rgb == NARANJA

    copia_movimientos = load_workbook(resumen.copia_movimientos).worksheets[0]
    colores = {2: ROJO, 3: NARANJA, 4: ROJO}
    for fila, color in colores.items():
        for columna in "ABCDEFGHI":
            assert copia_movimientos[f"{columna}{fila}"].fill.fgColor.rgb == color

    revision = load_workbook(resumen.revision)
    por_revisar = list(revision["Para revisar"].iter_rows(min_row=2, values_only=True))
    assert [fila[9] for fila in por_revisar] == ["TRANS01"]  # El anulado no es candidato.
    assert por_revisar[0][16] == "comprobante anulado en otra fila"
    assert list(revision["Movimientos sin pareja"].iter_rows(min_row=2, values_only=True)) == []


def test_anulaciones_con_ajtf_en_rojo_y_ajtf_sin_pareja_en_naranja(tmp_path):
    """C6: el AJTF y su original van en rojo; un AJTF sin pareja, en naranja.

    - Movimientos 2 y 3: pareja de anulación (fechas distintas): rojos.
    - Movimiento 4: AJTF sin pareja: naranja y en "Movimientos sin pareja".
    """
    extracto = Workbook()
    hoja = extracto.active
    hoja.append(ENCABEZADOS_EXTRACTO)
    hoja.append([20261005, "PAGO", "JUAN PEREZ", None, None, 100, "=E2-F2"])
    movimientos = Workbook()
    hoja = movimientos.active
    hoja.append(ENCABEZADOS_MOVIMIENTOS)
    hoja.append(["AJTF01", 1, "20-10-2026", 1, "JUAN PEREZ", "AJUSTE", "", 100, None])
    hoja.append(["TRANS01", 1, "05-10-2026", 1, "JUAN PEREZ", "PAGO", "", None, 100])
    hoja.append(["AJTF02", 1, "07-10-2026", 2, "OTRA PERSONA", "AJUSTE", "", 300, None])
    ruta_extracto = tmp_path / "extracto.xlsx"
    ruta_movimientos = tmp_path / "movimientos.xlsx"
    extracto.save(ruta_extracto)
    movimientos.save(ruta_movimientos)

    resumen = conciliar(ruta_extracto, ruta_movimientos, tmp_path / "salida")

    assert (resumen.seguras, resumen.pendientes, resumen.sin_pareja) == (0, 1, 1)
    copia_movimientos = load_workbook(resumen.copia_movimientos).worksheets[0]
    for fila, color in {2: ROJO, 3: ROJO, 4: NARANJA}.items():
        for columna in "ABCDEFGHI":
            assert copia_movimientos[f"{columna}{fila}"].fill.fgColor.rgb == color

    sin_pareja = list(load_workbook(resumen.revision)["Movimientos sin pareja"].values)
    assert sin_pareja[0][-1] == "Observación"
    assert [(fila[1], fila[-1]) for fila in sin_pareja[1:]] == [("AJTF02", "posible anulación sin pareja")]


def test_consignaciones_que_suman_un_movimiento(tmp_path):
    """C3: varias filas del banco que suman un movimiento.

    - Filas 2 y 3 (día 13): suman exacto el movimiento 2: mismo comprobante
      en las dos, en naranja.
    - Filas 4 a 7 (día 14): 100 + 200 y 150 + 150 mil suman el movimiento 3:
      no se propone nada y la revisión muestra las dos combinaciones.
    """
    extracto = Workbook()
    hoja = extracto.active
    hoja.append(ENCABEZADOS_EXTRACTO)
    for fecha, monto in [(13, 100_000), (13, 200_000), (14, 100_000), (14, 200_000), (14, 150_000), (14, 150_000)]:
        hoja.append([20261000 + fecha, "CONSIGNACION CORRESPONSAL", None, None, None, monto])
    movimientos = Workbook()
    hoja = movimientos.active
    hoja.append(ENCABEZADOS_MOVIMIENTOS)
    hoja.append(["EGRES01", 1, "10-10-2026", 1, "EMPRESA UNO", "PAGO", "", None, 300_000])
    hoja.append(["EGRES02", 1, "14-10-2026", 2, "EMPRESA DOS", "PAGO", "", None, 300_000])
    ruta_extracto = tmp_path / "extracto.xlsx"
    ruta_movimientos = tmp_path / "movimientos.xlsx"
    extracto.save(ruta_extracto)
    movimientos.save(ruta_movimientos)

    resumen = conciliar(ruta_extracto, ruta_movimientos, tmp_path / "salida")

    assert (resumen.dudosas, resumen.pendientes, resumen.sin_pareja) == (2, 4, 1)
    copia = load_workbook(resumen.copia).worksheets[0]
    assert copia["D2"].value == copia["D3"].value == "EGRES01"
    assert copia["A2"].fill.fgColor.rgb == copia["A3"].fill.fgColor.rgb == NARANJA
    assert copia_movimientos_color(resumen, 2) == NARANJA

    revision = load_workbook(resumen.revision)
    por_revisar = list(revision["Para revisar"].iter_rows(min_row=2, values_only=True))
    assert [(fila[0], fila[9], fila[17]) for fila in por_revisar] == [(2, "EGRES01", "3"), (3, "EGRES01", "2")]
    assert por_revisar[0][16] == "el movimiento es la suma de varias filas del extracto"

    pendientes = list(revision["Pendientes extracto"].values)
    assert pendientes[0][-1] == "Combinaciones posibles"
    combinaciones = {fila[0]: fila[-1] for fila in pendientes[1:]}
    assert combinaciones[4] == combinaciones[5] == "filas 4 + 5 = movimiento 3"
    assert combinaciones[6] == combinaciones[7] == "filas 6 + 7 = movimiento 3"


def copia_movimientos_color(resumen, fila):
    """Color de relleno de la columna A de una fila de la copia de movimientos."""
    return load_workbook(resumen.copia_movimientos).worksheets[0][f"A{fila}"].fill.fgColor.rgb


def test_varios_movimientos_del_tercero_que_suman_una_fila(tmp_path):
    """C2: varios movimientos del mismo tercero que el banco suma en una fila.

    - Fila 2: los dos movimientos de Juan del día suman exacto: amarillo, con
      los dos comprobantes separados por un espacio.
    - Fila 3: dos parejas de movimientos de Ana suman la fila: queda pendiente
      y la revisión muestra las dos opciones.
    - Fila 4: ella ya escribió dos comprobantes: sus movimientos no se usan.
    """
    extracto = Workbook()
    hoja = extracto.active
    hoja.append(ENCABEZADOS_EXTRACTO)
    hoja.append([20261005, "PAGO A PROVEEDOR", "JUAN PEREZ", None, 300_000, None])
    hoja.append([20261006, "PAGO A PROVEEDOR", "ANA RUIZ", None, 300_000, None])
    hoja.append([20261007, "PAGO A PROVEEDOR", "LUIS DIAZ", "TRANS09 EGRES09", 300_000, None])
    movimientos = Workbook()
    hoja = movimientos.active
    hoja.append(ENCABEZADOS_MOVIMIENTOS)
    for datos in [
        ["TRANS01", 1, "05-10-2026", 1, "JUAN PEREZ", "PAGO", "", 100_000, None],
        ["EGRES01", 1, "05-10-2026", 1, "JUAN PEREZ", "PAGO", "", 200_000, None],
        ["TRANS02", 1, "06-10-2026", 2, "ANA RUIZ", "PAGO", "", 100_000, None],
        ["TRANS03", 1, "06-10-2026", 2, "ANA RUIZ", "PAGO", "", 200_000, None],
        ["TRANS04", 1, "06-10-2026", 2, "ANA RUIZ", "PAGO", "", 150_000, None],
        ["TRANS05", 1, "06-10-2026", 2, "ANA RUIZ", "PAGO", "", 150_000, None],
        ["TRANS09", 1, "07-10-2026", 3, "LUIS DIAZ", "PAGO", "", 100_000, None],
        ["EGRES09", 1, "07-10-2026", 3, "LUIS DIAZ", "PAGO", "", 200_000, None],
    ]:
        hoja.append(datos)
    ruta_extracto = tmp_path / "extracto.xlsx"
    ruta_movimientos = tmp_path / "movimientos.xlsx"
    extracto.save(ruta_extracto)
    movimientos.save(ruta_movimientos)

    resumen = conciliar(ruta_extracto, ruta_movimientos, tmp_path / "salida")

    assert (resumen.ya_conciliadas, resumen.seguras, resumen.pendientes, resumen.sin_pareja) == (1, 1, 1, 4)
    copia = load_workbook(resumen.copia).worksheets[0]
    assert copia["D2"].value == "TRANS01 EGRES01"
    assert copia["A2"].fill.fgColor.rgb == AMARILLO
    assert copia["D3"].value is None
    assert copia_movimientos_color(resumen, 2) == copia_movimientos_color(resumen, 3) == AMARILLO

    pendientes = list(load_workbook(resumen.revision)["Pendientes extracto"].values)
    assert pendientes[1][0] == 3
    assert pendientes[1][-1] == "fila 3 = movimientos 4 + 5; fila 3 = movimientos 6 + 7"
