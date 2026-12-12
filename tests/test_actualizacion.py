"""Pruebas de la actualización automática.

Ninguna prueba usa internet. En lugar de GitHub se pasa `abrir_url`, una
función falsa que devuelve las respuestas que cada prueba necesita. Los
ejecutables son archivos de texto inventados dentro de una carpeta temporal.
"""

import hashlib
import io
import json
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from conciliacion.actualizacion import (
    ARCHIVO_WINDOWS,
    URL_ULTIMA_VERSION,
    ErrorDeActualizacion,
    VersionPublicada,
    abrir_de_nuevo,
    actualizar,
    buscar_actualizacion,
    consultar_ultima_version,
    ejecutable_en_uso,
    hay_version_nueva,
    leer_huella,
    leer_version_publicada,
    limpiar_version_anterior,
    pregunta_de_actualizacion,
    reemplazar_ejecutable,
)

URL_ZIP = "https://descargas.invalid/Conciliacion-Windows.zip"
URL_HUELLA = URL_ZIP + ".sha256"


def github_falso(respuestas):
    """Devuelve una función que responde como `urlopen`, sin internet.

    También guarda las direcciones consultadas, para revisar que solo se
    consulte lo esperado.
    """
    consultadas = []

    def abrir_url(peticion, timeout):
        url = getattr(peticion, "full_url", peticion)
        consultadas.append(url)
        if url not in respuestas:
            raise OSError("sin conexión")
        return io.BytesIO(respuestas[url])

    abrir_url.consultadas = consultadas
    return abrir_url


def zip_con(nombre, contenido):
    memoria = io.BytesIO()
    with zipfile.ZipFile(memoria, "w") as archivo:
        archivo.writestr(nombre, contenido)
    return memoria.getvalue()


def huella_de(datos):
    return f"{hashlib.sha256(datos).hexdigest()}  {ARCHIVO_WINDOWS}\r\n".encode()


def publicada(url_zip=URL_ZIP, url_huella=URL_HUELLA):
    return VersionPublicada("0.3.0", "https://pagina.invalid", url_zip, url_huella)


@pytest.fixture
def ejecutable(tmp_path):
    ruta = tmp_path / "Conciliacion.exe"
    ruta.write_text("viejo")
    return ruta


# --- Versiones ---


@pytest.mark.parametrize(
    "actual, publicada_, esperado",
    [
        ("0.2.0", "v0.3.0", True),
        ("0.9.0", "v0.10.0", True),  # Como texto, "0.10.0" sería menor.
        ("0.3.0", "v0.3.0", False),
        ("0.3.0", "v0.2.0", False),
        ("0.3.0", "una-prueba", False),  # Una etiqueta rara no rompe nada.
    ],
)
def test_compara_versiones_por_numeros(actual, publicada_, esperado):
    assert hay_version_nueva(actual, publicada_) is esperado


# --- Lo que responde GitHub ---


def respuesta_de_github(archivos):
    return {
        "tag_name": "v0.3.0",
        "html_url": "https://pagina.invalid",
        "assets": [
            {"name": nombre, "browser_download_url": f"https://descargas.invalid/{nombre}"}
            for nombre in archivos
        ],
    }


def test_toma_el_zip_de_windows_y_su_huella():
    version = leer_version_publicada(
        respuesta_de_github(["Conciliacion-Mac.zip", ARCHIVO_WINDOWS, ARCHIVO_WINDOWS + ".sha256"])
    )
    assert version == VersionPublicada("v0.3.0", "https://pagina.invalid", URL_ZIP, URL_HUELLA)


def test_version_sin_archivo_de_windows():
    version = leer_version_publicada(respuesta_de_github(["Conciliacion-Mac.zip"]))
    assert (version.url_zip, version.url_huella) == (None, None)


def test_consulta_solo_la_direccion_fija_del_repositorio():
    abrir_url = github_falso(
        {URL_ULTIMA_VERSION: json.dumps(respuesta_de_github([ARCHIVO_WINDOWS])).encode()}
    )
    assert consultar_ultima_version(abrir_url).version == "v0.3.0"
    assert abrir_url.consultadas == [URL_ULTIMA_VERSION]
    assert URL_ULTIMA_VERSION == "https://api.github.com/repos/YamirC09/conciliaciones/releases/latest"


def test_sin_conexion_avisa_con_un_error_propio():
    with pytest.raises(ErrorDeActualizacion):
        consultar_ultima_version(github_falso({}))


@pytest.mark.parametrize(
    "texto",
    ["ABC123  Conciliacion-Windows.zip\r\n", "abc123\n", "  abc123  "],
)
def test_lee_la_huella_en_varios_formatos(texto):
    assert leer_huella(texto) == "abc123"


# --- Actualizar ---


def test_actualiza_el_ejecutable_y_guarda_el_anterior(ejecutable):
    datos_zip = zip_con("Conciliacion.exe", "nuevo")
    abrir_url = github_falso({URL_ZIP: datos_zip, URL_HUELLA: huella_de(datos_zip)})

    actualizar(publicada(), ejecutable, abrir_url)

    assert ejecutable.read_text() == "nuevo"
    assert (ejecutable.parent / "Conciliacion.old.exe").read_text() == "viejo"
    assert sorted(p.name for p in ejecutable.parent.iterdir()) == [
        "Conciliacion.exe",
        "Conciliacion.old.exe",
    ]


def contenido_de_la_carpeta(carpeta):
    return {p.name: p.read_text() for p in carpeta.iterdir()}


@pytest.mark.parametrize(
    "caso",
    ["huella distinta", "huella vacía", "zip sin ejecutable", "sin archivo de windows", "sin huella", "sin conexión"],
)
def test_si_algo_falla_el_ejecutable_queda_igual(ejecutable, caso):
    datos_zip = zip_con("Conciliacion.exe", "nuevo")
    respuestas = {URL_ZIP: datos_zip, URL_HUELLA: huella_de(datos_zip)}
    version = publicada()
    if caso == "huella distinta":
        respuestas[URL_HUELLA] = huella_de(b"otra cosa")
    elif caso == "huella vacía":
        respuestas[URL_HUELLA] = b""
    elif caso == "zip sin ejecutable":
        respuestas[URL_ZIP] = zip_con("Otro.exe", "nuevo")
        respuestas[URL_HUELLA] = huella_de(respuestas[URL_ZIP])
    elif caso == "sin archivo de windows":
        version = publicada(url_zip=None)
    elif caso == "sin huella":
        version = publicada(url_huella=None)
    elif caso == "sin conexión":
        respuestas = {}

    with pytest.raises(ErrorDeActualizacion):
        actualizar(version, ejecutable, github_falso(respuestas))

    assert contenido_de_la_carpeta(ejecutable.parent) == {"Conciliacion.exe": "viejo"}


def test_si_el_cambio_de_nombre_falla_devuelve_el_original(ejecutable):
    nuevo_que_no_existe = ejecutable.parent / "Conciliacion.new.exe"

    with pytest.raises(OSError):
        reemplazar_ejecutable(ejecutable, nuevo_que_no_existe)

    assert contenido_de_la_carpeta(ejecutable.parent) == {"Conciliacion.exe": "viejo"}


def test_limpia_lo_que_dejo_la_actualizacion_anterior(ejecutable):
    (ejecutable.parent / "Conciliacion.old.exe").write_text("viejo")
    (ejecutable.parent / "Conciliacion.new.exe").write_text("a medias")

    limpiar_version_anterior(ejecutable)
    limpiar_version_anterior(ejecutable)  # Sin nada que borrar, tampoco falla.

    assert contenido_de_la_carpeta(ejecutable.parent) == {"Conciliacion.exe": "viejo"}


# --- Lo que usa la ventana ---


def test_solo_el_ejecutable_se_actualiza():
    """Al correrlo con Python (durante el desarrollo) no se consulta nada."""
    exe = SimpleNamespace(frozen=True, executable="C:/Ella/Conciliacion.exe")
    assert ejecutable_en_uso(exe) == Path("C:/Ella/Conciliacion.exe")
    assert ejecutable_en_uso(SimpleNamespace(executable="/usr/bin/python3")) is None


def github_con_version(etiqueta):
    datos = respuesta_de_github([ARCHIVO_WINDOWS]) | {"tag_name": etiqueta}
    return github_falso({URL_ULTIMA_VERSION: json.dumps(datos).encode()})


def test_busca_y_devuelve_solo_una_version_mayor():
    assert buscar_actualizacion("0.3.0", github_con_version("v0.3.1")).version == "v0.3.1"
    assert buscar_actualizacion("0.3.0", github_con_version("v0.3.0")) is None


def test_sin_conexion_no_hay_aviso():
    assert buscar_actualizacion("0.3.0", github_falso({})) is None


def test_pregunta_segun_el_sistema():
    version = VersionPublicada("v0.3.1", "https://pagina.invalid", URL_ZIP, URL_HUELLA)
    assert pregunta_de_actualizacion(version, "win32") == (
        "Hay una versión nueva (0.3.1). ¿Actualizar ahora?\n\n"
        "El programa se cerrará y se abrirá de nuevo ya actualizado."
    )
    assert pregunta_de_actualizacion(version, "darwin") == (
        "Hay una versión nueva (0.3.1). ¿Abrir la página para descargarla?"
    )


def test_abre_el_nuevo_como_un_programa_aparte(tmp_path):
    lanzados = []
    ejecutable = tmp_path / "Conciliacion.exe"

    abrir_de_nuevo(ejecutable, lambda orden, env: lanzados.append((orden, env)))

    orden, env = lanzados[0]
    assert orden == [str(ejecutable)]
    assert env["PYINSTALLER_RESET_ENVIRONMENT"] == "1"


def test_carpeta_donde_no_se_puede_escribir_da_un_error_propio(tmp_path):
    """Como "Archivos de programa" en Windows: no se puede crear el `.new.exe`."""
    datos_zip = zip_con("Conciliacion.exe", "nuevo")
    abrir_url = github_falso({URL_ZIP: datos_zip, URL_HUELLA: huella_de(datos_zip)})
    sin_permiso = tmp_path / "carpeta que no existe" / "Conciliacion.exe"

    with pytest.raises(ErrorDeActualizacion):
        actualizar(publicada(), sin_permiso, abrir_url)


# --- Fallas poco comunes (encontradas en la revisión) ---


def github_que_corta_la_respuesta(peticion, timeout):
    import http.client

    raise http.client.IncompleteRead(b"a medias")


def test_respuesta_cortada_no_rompe_la_busqueda(ejecutable):
    assert buscar_actualizacion("0.3.0", github_que_corta_la_respuesta) is None
    with pytest.raises(ErrorDeActualizacion):
        actualizar(publicada(), ejecutable, github_que_corta_la_respuesta)
    assert ejecutable.read_text() == "viejo"


@pytest.mark.parametrize("respuesta", [b"[]", b'{"tag_name": null}', b"no es json"])
def test_respuesta_rara_de_github_no_rompe_la_busqueda(respuesta):
    assert buscar_actualizacion("0.3.0", github_falso({URL_ULTIMA_VERSION: respuesta})) is None


def test_antivirus_que_bloquea_el_archivo_nuevo_da_un_error_propio(ejecutable, monkeypatch):
    """Si el cambio de nombre falla y tampoco se puede borrar el `.new.exe`."""
    import conciliacion.actualizacion as modulo

    datos_zip = zip_con("Conciliacion.exe", "nuevo")
    abrir_url = github_falso({URL_ZIP: datos_zip, URL_HUELLA: huella_de(datos_zip)})

    def reemplazo_bloqueado(actual, nuevo):
        raise PermissionError("bloqueado por el antivirus")

    def borrado_bloqueado(self, missing_ok=False):
        raise PermissionError("bloqueado por el antivirus")

    monkeypatch.setattr(modulo, "reemplazar_ejecutable", reemplazo_bloqueado)
    monkeypatch.setattr(Path, "unlink", borrado_bloqueado)

    with pytest.raises(ErrorDeActualizacion):
        actualizar(publicada(), ejecutable, abrir_url)
    assert ejecutable.read_text() == "viejo"
