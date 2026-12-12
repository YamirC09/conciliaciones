"""Actualización del ejecutable de Windows desde GitHub.

Solo consulta cuál es la última versión publicada en el repositorio del
proyecto y descarga su ejecutable. Nunca envía datos de los archivos
contables: la consulta no lleva nada de ellos.

Windows no deja sobrescribir un programa abierto, pero sí cambiarle el nombre.
Por eso el reemplazo es:

1. El nuevo se deja junto al actual como `Conciliacion.new.exe`.
2. El actual pasa a llamarse `Conciliacion.old.exe`.
3. El nuevo pasa a llamarse `Conciliacion.exe`.
4. En la siguiente apertura se borra el `.old.exe`.

Si algo falla antes del paso 3, el ejecutable queda como estaba.

Las funciones reciben `abrir_url` para que las pruebas pasen una respuesta
falsa en lugar de conectarse a internet.
"""

import hashlib
import http.client
import io
import json
import os
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path

REPOSITORIO = "YamirC09/conciliaciones"
URL_ULTIMA_VERSION = f"https://api.github.com/repos/{REPOSITORIO}/releases/latest"
URL_PAGINA_DE_DESCARGA = f"https://github.com/{REPOSITORIO}/releases/latest"
ARCHIVO_WINDOWS = "Conciliacion-Windows.zip"
EXTENSION_HUELLA = ".sha256"
EJECUTABLE_EN_EL_ZIP = "Conciliacion.exe"
SEGUNDOS_DE_ESPERA = 5
SEGUNDOS_DE_DESCARGA = 120


class ErrorDeActualizacion(Exception):
    """La actualización no se pudo hacer; el programa sigue como estaba."""


@dataclass(frozen=True)
class VersionPublicada:
    """Lo que interesa de la última versión publicada en GitHub."""

    version: str
    pagina: str
    url_zip: str | None
    url_huella: str | None


def numeros_de_version(texto):
    """Convierte "v0.10.0" en (0, 10, 0), para comparar números y no texto."""
    return tuple(int(parte) for parte in texto.removeprefix("v").split("."))


def hay_version_nueva(actual, publicada):
    """Indica si la versión publicada es mayor que la actual.

    Una etiqueta que no sea una versión (por ejemplo, una de prueba) se ignora.
    """
    try:
        return numeros_de_version(publicada) > numeros_de_version(actual)
    except ValueError:
        return False


def leer_version_publicada(datos):
    """Toma de la respuesta de GitHub la versión y los archivos de Windows."""
    archivos = {
        archivo["name"]: archivo["browser_download_url"] for archivo in datos.get("assets", [])
    }
    return VersionPublicada(
        version=datos["tag_name"],
        pagina=datos.get("html_url", URL_PAGINA_DE_DESCARGA),
        url_zip=archivos.get(ARCHIVO_WINDOWS),
        url_huella=archivos.get(ARCHIVO_WINDOWS + EXTENSION_HUELLA),
    )


def descargar_bytes(url, abrir_url, segundos):
    peticion = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json"})
    try:
        with abrir_url(peticion, timeout=segundos) as respuesta:
            return respuesta.read()
    except (OSError, http.client.HTTPException) as error:
        # HTTPException incluye una respuesta cortada a la mitad (IncompleteRead).
        raise ErrorDeActualizacion(f"No se pudo conectar con GitHub: {error}") from error


def consultar_ultima_version(abrir_url=urllib.request.urlopen):
    """Pregunta a GitHub cuál es la última versión publicada del proyecto."""
    datos = descargar_bytes(URL_ULTIMA_VERSION, abrir_url, SEGUNDOS_DE_ESPERA)
    try:
        return leer_version_publicada(json.loads(datos))
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        raise ErrorDeActualizacion("GitHub respondió algo inesperado.") from error


def leer_huella(texto):
    """Toma la huella de un archivo `.sha256`.

    Acepta solo la huella o la huella seguida del nombre del archivo, con
    cualquier fin de línea.
    """
    partes = texto.split()
    return partes[0].lower() if partes else ""


def extraer_ejecutable(datos_zip, destino):
    """Guarda en `destino` el ejecutable que viene dentro del zip.

    Solo se lee el ejecutable por su nombre exacto; nada más del zip se escribe
    en el disco.
    """
    try:
        with zipfile.ZipFile(io.BytesIO(datos_zip)) as archivo, archivo.open(EJECUTABLE_EN_EL_ZIP) as origen:
            with open(destino, "wb") as salida:
                shutil.copyfileobj(origen, salida)
    except (KeyError, zipfile.BadZipFile) as error:
        destino.unlink(missing_ok=True)
        raise ErrorDeActualizacion("La descarga no trae el ejecutable.") from error


def nombre_con(ejecutable, marca):
    """Conciliacion.exe -> Conciliacion.old.exe o Conciliacion.new.exe."""
    return ejecutable.with_name(f"{ejecutable.stem}.{marca}{ejecutable.suffix}")


def reemplazar_ejecutable(actual, nuevo):
    """Pone el nuevo en lugar del actual, que queda como `.old.exe`.

    Si el segundo cambio de nombre falla, el actual recupera su nombre.
    """
    viejo = nombre_con(actual, "old")
    viejo.unlink(missing_ok=True)
    actual.rename(viejo)
    try:
        nuevo.rename(actual)
    except OSError:
        viejo.rename(actual)
        raise
    return viejo


def limpiar_version_anterior(ejecutable):
    """Borra lo que dejó la actualización anterior, si se puede.

    Si Windows todavía no deja borrarlo, se intenta en la siguiente apertura.
    """
    for marca in ("old", "new"):
        try:
            nombre_con(ejecutable, marca).unlink(missing_ok=True)
        except OSError:
            pass


def actualizar(publicada, ejecutable, abrir_url=urllib.request.urlopen):
    """Descarga la versión publicada y la pone en lugar de `ejecutable`.

    Comprueba la huella antes de tocar el ejecutable. Si algo falla, lanza
    `ErrorDeActualizacion` y el ejecutable queda como estaba.
    """
    if not publicada.url_zip or not publicada.url_huella:
        raise ErrorDeActualizacion("La versión publicada no trae el ejecutable de Windows.")
    datos_zip = descargar_bytes(publicada.url_zip, abrir_url, SEGUNDOS_DE_DESCARGA)
    huella = descargar_bytes(publicada.url_huella, abrir_url, SEGUNDOS_DE_ESPERA)
    if hashlib.sha256(datos_zip).hexdigest() != leer_huella(huella.decode("ascii", "replace")):
        raise ErrorDeActualizacion("La descarga llegó incompleta o alterada.")

    nuevo = nombre_con(ejecutable, "new")
    try:
        extraer_ejecutable(datos_zip, nuevo)
        reemplazar_ejecutable(ejecutable, nuevo)
    except OSError as error:
        try:
            nuevo.unlink(missing_ok=True)
        except OSError:
            pass  # Por ejemplo, el antivirus lo bloquea; se borra en la próxima apertura.
        raise ErrorDeActualizacion(f"No se pudo reemplazar el programa: {error}") from error


# --- Lo que usa la ventana ---


def ejecutable_en_uso(sistema=sys):
    """Ruta del `.exe` que está abierto, o None si se corre con Python.

    PyInstaller marca su ejecutable con `sys.frozen`. Al correr el código con
    Python, durante el desarrollo, no hay nada que actualizar.
    """
    if getattr(sistema, "frozen", False):
        return Path(sistema.executable)
    return None


def se_puede_reemplazar(plataforma=None):
    """Solo en Windows se reemplaza el programa; en Mac solo se avisa.

    El sistema se consulta en cada llamada: un valor por defecto como
    `plataforma=sys.platform` se calcularía una sola vez, al cargar el módulo.
    """
    return (plataforma or sys.platform).startswith("win")


def buscar_actualizacion(version_actual, abrir_url=urllib.request.urlopen):
    """Devuelve la versión publicada si es más nueva; si no, o ante cualquier falla, None.

    Buscar una actualización nunca debe impedir que ella trabaje, así que
    cualquier error cuenta como "no hay versión nueva".
    """
    try:
        publicada = consultar_ultima_version(abrir_url)
        return publicada if hay_version_nueva(version_actual, publicada.version) else None
    except Exception:
        return None


def pregunta_de_actualizacion(publicada, plataforma=None):
    """Texto con el que se le pregunta si quiere actualizar."""
    inicio = f"Hay una versión nueva ({publicada.version.removeprefix('v')})."
    if se_puede_reemplazar(plataforma):
        return (
            f"{inicio} ¿Actualizar ahora?\n\n"
            "El programa se cerrará y se abrirá de nuevo ya actualizado."
        )
    return f"{inicio} ¿Abrir la página para descargarla?"


def abrir_de_nuevo(ejecutable, lanzar=None):
    """Abre el ejecutable nuevo como un programa aparte.

    `PYINSTALLER_RESET_ENVIRONMENT` hace que el nuevo arranque como si ella lo
    abriera con doble clic. Sin esa variable intentaría usar los archivos
    temporales del programa viejo, que se borran al cerrarse.
    """
    if lanzar is None:
        lanzar = lambda orden, env: subprocess.Popen(orden, env=env)  # noqa: E731
    lanzar([str(ejecutable)], dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1"))
