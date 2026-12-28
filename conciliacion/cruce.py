"""Busca la pareja de cada fila del extracto entre los movimientos contables.

Este módulo no lee ni escribe archivos: recibe movimientos ya normalizados y
devuelve una propuesta por cada fila sin conciliar.

Un movimiento es candidato solo si está en el mismo lado (`DB` con débito, `CR`
con crédito), tiene la misma fecha y su monto difiere hasta $1.000. Si ninguno
cumple, la fila queda pendiente: el script nunca inventa una pareja.

Si una fila no tiene candidatos en su fecha, se buscan entre los movimientos
que quedaron libres los de hasta 3 días calendario antes o después, con el
monto exacto: casi siempre el sistema registra el pago primero y el banco lo
refleja después, pero también pasa al revés. Es segura solo si hay un único
movimiento posible y el nombre del tercero aparece en el texto del banco; si
no, queda dudosa.

Al final, las filas que siguen pendientes y son del mismo día y lado, y además
consignaciones por corresponsal o del mismo texto del banco (la misma persona),
se prueban en combinaciones de 2 o más: si suman un movimiento libre de hasta 3
días antes o después, cada fila recibe ese comprobante. Siempre quedan dudosas.
Si una combinación no es la única posible, no se propone nada.

Por último, a cada fila que sigue pendiente se le buscan varios movimientos
libres del mismo tercero (que aparezca en el texto del banco) que la sumen, de
la misma fecha o de hasta 3 días antes o después. Los comprobantes se escriben
juntos, separados por un espacio, como lo hace ella. Es segura si suman todos
los movimientos del tercero en la fecha del banco; si es solo una parte, o hay
otras fechas, queda dudosa.

En las dos reglas de sumas se aceptan hasta $100 de diferencia, porque al
dividir un pago se pierden centavos por redondeo. Una suma exacta siempre tiene
prioridad sobre una aproximada.

Entre los candidatos se elige el de monto más cercano. Si hay empate en el
monto, decide el nombre: se compara, de forma aproximada, el texto del banco con
el tercero del movimiento, porque el banco los escribe distinto (abreviados,
cortados o en otro orden).

Clasificación:

- Segura (amarillo): el elegido es el de monto más cercano. Vale aunque el
  monto tenga diferencia, y aunque haya otro igual de otro tercero si el
  nombre permitió elegir.
- Repetida (azul): el comprobante elegido también está en otra fila del
  extracto (puesto por ella o por el script) con otro tercero. Pasa cuando un
  comprobante tiene varias líneas, una por persona.
- Dudosa (naranja): había empate de monto y el nombre no permitió distinguir,
  o el comprobante elegido aparece anulado en otro movimiento. Tiene prioridad
  sobre el azul.
- Pendiente: sin candidatos.

Antes del cruce se apartan los movimientos anulados, que se devuelven para
pintarlos de rojo. No son candidatos ni quedan como movimientos sin pareja:

- Comprobante que termina en `*`.
- Pareja de anulación: un documento `AJTF` y otro del mismo tercero, con el
  mismo monto y en la columna opuesta, sin importar la fecha.

Un `AJTF` sin pareja puede ser una anulación cuyo original está en otro mes:
sigue en el cruce, pero la fila que lo use queda dudosa.
"""

import re
import unicodedata
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from dataclasses import dataclass, field, replace
from difflib import SequenceMatcher
from enum import Enum
from itertools import combinations

from conciliacion.lectura import MARCA_ANULADO

TOLERANCIA_CENTAVOS = 100_000  # Hasta $1.000 de diferencia en el monto.
LARGO_MINIMO_PALABRA = 3
LARGO_MINIMO_ABREVIATURA = 4  # "INVERS" cuenta como "INVERSIONES".
PARECIDO_MINIMO_PALABRA = 0.8  # Tolera una o dos letras distintas.
PREFIJO_ANULACION = "AJTF"  # Documento con el que se anula otro.
# Hasta $100 de diferencia en una suma: cubre el redondeo al dividir un pago. Es
# menor que la de una pareja, porque se prueban muchas combinaciones.
TOLERANCIA_SUMA_CENTAVOS = 10_000
# Días de diferencia aceptados entre el banco y el sistema, antes o después.
DIAS_FECHA_DISTINTA = 3
CONCEPTO_CORRESPONSAL = "CONSIGNACION CORRESPONSAL"
FILAS_MAXIMAS_POR_SUMA = 15  # Con más filas, las combinaciones son demasiadas.
SEPARADOR_COMPROBANTES = " "  # Así escribe ella varios comprobantes en una celda.


class Estado(Enum):
    """Clasificación de una fila del extracto."""

    SEGURA = "segura"
    REPETIDA = "comprobante repetido"
    DUDOSA = "dudosa"
    PENDIENTE = "pendiente"


class Motivo(Enum):
    """Explicación de por qué una fila no quedó como segura."""

    COMPROBANTE_REPETIDO = "el comprobante también está en otra fila con otro tercero"
    NOMBRE_NO_DISTINGUE = "mismo monto y fecha que otro de distinto tercero; el nombre no permite elegir"
    SIN_CANDIDATOS = "sin candidatos"
    CANDIDATOS_YA_USADOS = "candidatos ya usados"
    MONTO_EN_AMBOS_LADOS = "monto en DB y en CR"
    COMPROBANTE_ANULADO = "comprobante anulado en otra fila"
    POSIBLE_ANULACION = "posible anulación sin pareja"
    FECHA_DISTINTA_VARIOS = "fecha distinta: hay varias opciones posibles"
    FECHA_DISTINTA_OTRO_TERCERO = "fecha distinta y el nombre del tercero no coincide"
    NOMBRE_EN_OTRA_FECHA = (
        "fecha distinta, pero el nombre coincide; la fila de la misma fecha es de otro tercero"
    )
    SUMA_DE_FILAS = "el movimiento es la suma de varias filas del extracto"
    VARIAS_COMBINACIONES = "varias combinaciones de filas suman un movimiento"
    GRUPO_GRANDE = "demasiadas filas iguales el mismo día para buscar sumas"
    SUMA_PARCIAL = "suma de solo algunos movimientos del tercero"
    SUMA_OTRA_FECHA = "suma con movimientos de otra fecha"


@dataclass(frozen=True)
class Propuesta:
    """Resultado del cruce para una fila del extracto."""

    fila: object
    estado: Estado
    movimiento: object = None
    candidatos: tuple = ()
    motivos: tuple = ()
    otras_filas: tuple = ()  # Filas del extracto con el mismo comprobante.
    # Sumas posibles que no se propusieron: (filas del extracto, movimientos).
    combinaciones: tuple = ()
    adicionales: tuple = ()  # Otros movimientos que se suman a `movimiento`.

    @property
    def movimientos_usados(self):
        """Todos los movimientos de la propuesta, en orden de fila."""
        if self.movimiento is None:
            return ()
        return tuple(
            sorted((self.movimiento, *self.adicionales), key=lambda m: m.fila)
        )

    @property
    def comprobante_escrito(self):
        """Texto para `DOC CONCILIADO`: los comprobantes separados por un espacio."""
        return SEPARADOR_COMPROBANTES.join(
            m.comprobante for m in self.movimientos_usados
        )


@dataclass
class ResultadoCruce:
    """Propuestas por fila, movimientos que no encontraron pareja y anulados."""

    propuestas: list = field(default_factory=list)
    movimientos_sin_pareja: list = field(default_factory=list)
    anulados: list = field(default_factory=list)
    ajtf_sin_pareja: list = field(default_factory=list)
    filas_ya_conciliadas: int = 0
    documentos_sin_movimiento: int = 0


def comprobantes_escritos(documento):
    """Separa los comprobantes que ella escribió juntos en `DOC CONCILIADO`."""
    return documento.split()


def palabras(*textos):
    """Devuelve las palabras normalizadas: mayúsculas, sin tildes, 3 o más caracteres."""
    unido = " ".join(texto or "" for texto in textos)
    sin_tildes = unicodedata.normalize("NFKD", unido)
    limpio = "".join(c for c in sin_tildes if not unicodedata.combining(c)).upper()
    return frozenset(
        palabra
        for palabra in re.findall(r"[A-Z0-9]+", limpio)
        if len(palabra) >= LARGO_MINIMO_PALABRA
    )


def parecido_entre_palabras(una, otra):
    """Mide de 0 a 1 cuánto se parecen dos palabras.

    Una abreviatura (una palabra que empieza como la otra) cuenta casi como
    igual; si no, se mide cuántas letras comparten en orden.
    """
    if una == otra:
        return 1.0
    cortas = min(len(una), len(otra)) >= LARGO_MINIMO_ABREVIATURA
    if cortas and (una.startswith(otra) or otra.startswith(una)):
        return 0.9
    return SequenceMatcher(None, una, otra).ratio()


def texto_del_banco(fila):
    """Palabras del extracto donde aparece el nombre."""
    return palabras(fila.concepto, fila.detalle)


def nombre_del_tercero(movimiento):
    """Palabras del movimiento que identifican al tercero."""
    return palabras(movimiento.tercero, movimiento.identificacion)


def similitud_de_nombre(fila, movimiento):
    """Mide de 0 a 1 qué parte del nombre del tercero aparece en el banco.

    Cada palabra del tercero se compara con la más parecida del banco, y solo
    cuenta si se parece lo suficiente. No se exige coincidencia exacta.
    """
    banco = texto_del_banco(fila)
    tercero = nombre_del_tercero(movimiento)
    if not banco or not tercero:
        return 0.0
    puntajes = [max(parecido_entre_palabras(t, b) for b in banco) for t in tercero]
    return sum(p for p in puntajes if p >= PARECIDO_MINIMO_PALABRA) / len(tercero)


def lado_y_monto(fila):
    """Devuelve el lado y el monto de una fila, o `None` si tiene ambos lados."""
    if fila.debito and fila.credito:
        return None
    return ("debito", fila.debito) if fila.debito else ("credito", fila.credito)


def diferencia_de_monto(fila, movimiento):
    """Devuelve la diferencia en centavos, o `None` si están en lados distintos."""
    datos = lado_y_monto(fila)
    if datos is None:
        return None
    lado, monto = datos
    monto_movimiento = getattr(movimiento, lado)
    if not monto_movimiento:
        return None
    return abs(monto - monto_movimiento)


def es_candidato(fila, movimiento):
    """Indica si coinciden el lado y la fecha, y el monto dentro de la tolerancia."""
    diferencia = diferencia_de_monto(fila, movimiento)
    return (
        diferencia is not None
        and diferencia <= TOLERANCIA_CENTAVOS
        and fila.fecha == movimiento.fecha
    )


def es_candidato_con_otra_fecha(fila, movimiento):
    """Indica si el movimiento es de 1 a 3 días antes o después que la fila,
    con el monto exacto.

    Casi siempre el sistema registra primero y el banco refleja después, pero
    también pasa al revés: el banco lo registra un día antes que el sistema.
    """
    dias = abs((fila.fecha - movimiento.fecha).days)
    return (
        diferencia_de_monto(fila, movimiento) == 0
        and 1 <= dias <= DIAS_FECHA_DISTINTA
    )


def quitar_movimientos_ya_usados(conciliadas, movimientos):
    """Quita los movimientos que corresponden a filas que ella ya concilió.

    Un comprobante puede repetirse en varias filas de movimientos, y
    `DOC CONCILIADO` no indica la secuencia. Por eso cada comprobante escrito
    retira una sola fila: la de su mismo lado con el monto más parecido. Si
    ella escribió varios comprobantes en la celda, se retira uno por cada uno.

    Devuelve los movimientos disponibles, cuántos documentos no se encontraron
    y qué movimientos se retiraron por cada fila conciliada.
    """
    disponibles = list(movimientos)
    sin_movimiento = 0
    retirados = {}
    for fila in conciliadas:

        def orden(movimiento, fila=fila):
            diferencia = diferencia_de_monto(fila, movimiento)
            return (diferencia is None, diferencia or 0, movimiento.fila)

        de_la_fila = []
        for comprobante in comprobantes_escritos(fila.documento):
            del_documento = [m for m in disponibles if m.comprobante == comprobante]
            if not del_documento:
                sin_movimiento += 1
                continue
            de_la_fila.append(min(del_documento, key=orden))
            disponibles.remove(de_la_fila[-1])
        if de_la_fila:
            retirados[fila.fila] = tuple(de_la_fila)
    return disponibles, sin_movimiento, retirados


def asignar(candidatos_por_fila, filas_por_numero):
    """Reparte los movimientos entre las filas, de la pareja más parecida a la menos.

    Se ordenan todas las parejas posibles por diferencia de monto y, si empatan,
    por parecido del nombre. Se recorren en ese orden y se acepta cada pareja
    cuya fila y cuyo movimiento sigan libres. Así una fila con diferencia no le
    quita el movimiento a una exacta, y en un empate de monto cada fila se
    queda con el tercero que más se le parece.
    """
    parejas = sorted(
        (
            diferencia_de_monto(filas_por_numero[numero], movimiento),
            -similitud_de_nombre(filas_por_numero[numero], movimiento),
            numero,
            movimiento.fila,
            movimiento,
        )
        for numero, candidatos in candidatos_por_fila.items()
        for movimiento in candidatos
    )
    asignados = {}
    usados = set()
    for _, _, numero, numero_movimiento, movimiento in parejas:
        if numero in asignados or numero_movimiento in usados:
            continue
        asignados[numero] = movimiento
        usados.add(numero_movimiento)
    return asignados


def clasificar(fila, elegido, candidatos, filas_que_lo_comparten):
    """Decide el color de una fila con propuesta.

    Busca rivales: otro movimiento de la fila con la misma diferencia de monto,
    u otra fila con la misma diferencia frente al elegido. Un rival del mismo
    tercero (o con el mismo texto del banco) no cuenta, porque da igual cuál se
    use. Sin rivales, o si el nombre del elegido se parece más que el de todos
    los rivales, es segura; si no, dudosa.
    """
    diferencia = diferencia_de_monto(fila, elegido)
    otros_movimientos = [
        m
        for m in candidatos
        if m.fila != elegido.fila
        and diferencia_de_monto(fila, m) == diferencia
        and nombre_del_tercero(m) != nombre_del_tercero(elegido)
    ]
    otras_filas = [
        f
        for f in filas_que_lo_comparten
        if f.fila != fila.fila
        and diferencia_de_monto(f, elegido) == diferencia
        and texto_del_banco(f) != texto_del_banco(fila)
    ]
    if not otros_movimientos and not otras_filas:
        return Estado.SEGURA, ()

    propia = similitud_de_nombre(fila, elegido)
    rivales = [similitud_de_nombre(fila, m) for m in otros_movimientos]
    rivales += [similitud_de_nombre(f, elegido) for f in otras_filas]
    if propia > max(rivales):
        return Estado.SEGURA, ()
    return Estado.DUDOSA, (Motivo.NOMBRE_NO_DISTINGUE,)


def es_documento_de_anulacion(movimiento):
    """Indica si el comprobante es un documento de anulación (`AJTF`)."""
    return movimiento.comprobante.upper().startswith(PREFIJO_ANULACION)


def buscar_anulaciones(movimientos):
    """Busca los documentos anulados con su documento de anulación.

    Agrupa por tercero y monto. Si en un grupo hay un `AJTF` y algún movimiento
    en la columna opuesta, todos los `AJTF` del grupo quedan anulados, y en la
    columna opuesta a cada `AJTF` se anula un original: primero los que ya
    traen `*`, y luego por orden de fila. Un original sobrante es un pago real
    y no se toca. Sin tercero no se puede saber si es la misma persona, así que
    no se forma pareja.

    Devuelve los movimientos anulados y los `AJTF` que quedaron sin pareja.
    """
    grupos = defaultdict(lambda: ([], []))  # Débitos y créditos.
    for movimiento in movimientos:
        tercero = nombre_del_tercero(movimiento)
        if not tercero or bool(movimiento.debito) == bool(movimiento.credito):
            continue
        debitos, creditos = grupos[(tercero, movimiento.debito or movimiento.credito)]
        (debitos if movimiento.debito else creditos).append(movimiento)

    anulados = []
    for debitos, creditos in grupos.values():
        ajtf_debito = [m for m in debitos if es_documento_de_anulacion(m)]
        ajtf_credito = [m for m in creditos if es_documento_de_anulacion(m)]
        if not (ajtf_debito and creditos) and not (ajtf_credito and debitos):
            continue
        anulados += ajtf_debito + ajtf_credito
        for columna, ajtf_opuestos in ((debitos, ajtf_credito), (creditos, ajtf_debito)):
            originales = sorted(
                (m for m in columna if not es_documento_de_anulacion(m)),
                key=lambda m: (not m.anulado, m.fila),
            )
            anulados += originales[: len(ajtf_opuestos)]

    filas_anuladas = {m.fila for m in anulados}
    sin_pareja = [
        m
        for m in movimientos
        if es_documento_de_anulacion(m)
        and not m.anulado
        and m.fila not in filas_anuladas
    ]
    return anulados, sin_pareja


def comprobante_sin_anular(movimiento):
    """Devuelve el comprobante de un movimiento anulado, sin la marca final."""
    return movimiento.comprobante[: -len(MARCA_ANULADO)].rstrip()


def marcar_revision_por_anulacion(estado, motivos, elegido, anulados, ajtf_sin_pareja):
    """Manda a revisión una fila cuyo movimiento puede estar anulado.

    - Su comprobante aparece anulado (con `*`) en otro movimiento: el anulado
      ya no es candidato, pero que reaparezca sin `*` es raro.
    - Es un `AJTF` sin pareja: puede anular un documento de otro mes.

    En ambos casos ella debe confirmarlo, así que nunca queda como segura.
    """
    nuevos = []
    if elegido.comprobante in anulados:
        nuevos.append(Motivo.COMPROBANTE_ANULADO)
    if elegido.fila in ajtf_sin_pareja:
        nuevos.append(Motivo.POSIBLE_ANULACION)
    nuevos = [motivo for motivo in nuevos if motivo not in motivos]
    if not nuevos:
        return estado, motivos
    return Estado.DUDOSA, (*motivos, *nuevos)


def clasificar_con_otra_fecha(fila, elegido, candidatos, filas_que_lo_comparten):
    """Decide el color de una fila cruzada con un movimiento de otra fecha.

    Es segura solo si el movimiento es el único posible para la fila, ninguna
    otra fila lo puede usar y el nombre del tercero aparece en el banco. El
    banco suele cortar los nombres, así que basta con que coincida una palabra.
    """
    motivos = []
    if len(candidatos) > 1 or len(filas_que_lo_comparten) > 1:
        motivos.append(Motivo.FECHA_DISTINTA_VARIOS)
    if similitud_de_nombre(fila, elegido) == 0:
        motivos.append(Motivo.FECHA_DISTINTA_OTRO_TERCERO)
    if motivos:
        return Estado.DUDOSA, tuple(motivos)
    return Estado.SEGURA, ()


def reservar_por_nombre(candidatos_por_fila, filas_por_numero, disponibles):
    """Quita a las filas de la misma fecha los movimientos cuyo nombre no coincide,
    si otra fila pendiente de otra fecha sí coincide.

    Un movimiento se reserva cuando ninguna fila de su misma fecha comparte una
    palabra con su tercero y alguna fila sin candidatos en su fecha, de 1 a 3
    días antes o después y con el monto exacto, sí la comparte. El banco corta
    los nombres, así que basta una palabra o una abreviatura.

    Devuelve los candidatos sin los movimientos reservados y los números de
    fila de esos movimientos, para que la búsqueda con otra fecha los proponga.
    """
    sin_candidatos = [
        filas_por_numero[numero]
        for numero, candidatos in candidatos_por_fila.items()
        if not candidatos
    ]
    reservados = set()
    for movimiento in disponibles:
        del_dia = [
            numero
            for numero, candidatos in candidatos_por_fila.items()
            if movimiento in candidatos
        ]
        if not del_dia or any(
            similitud_de_nombre(filas_por_numero[numero], movimiento) > 0
            for numero in del_dia
        ):
            continue
        if any(
            es_candidato_con_otra_fecha(fila, movimiento)
            and similitud_de_nombre(fila, movimiento) > 0
            for fila in sin_candidatos
        ):
            reservados.add(movimiento.fila)
    sin_reservados = {
        numero: tuple(m for m in candidatos if m.fila not in reservados)
        for numero, candidatos in candidatos_por_fila.items()
    }
    return sin_reservados, reservados


def proponer_con_otra_fecha(
    propuestas, libres, filas_por_numero, revisar, reservados=frozenset()
):
    """Busca pareja con otra fecha a las filas sin candidatos en su fecha.

    Solo usa movimientos que quedaron libres, así una coincidencia en la misma
    fecha tiene prioridad, salvo los `reservados` por nombre, que quedan en
    revisión. `revisar` aplica la revisión por anulación.
    Devuelve las propuestas actualizadas y los movimientos asignados.
    """
    candidatos_por_fila = {}
    for propuesta in propuestas:
        if propuesta.motivos != (Motivo.SIN_CANDIDATOS,):
            continue
        candidatos = tuple(
            m for m in libres if es_candidato_con_otra_fecha(propuesta.fila, m)
        )
        if candidatos:
            candidatos_por_fila[propuesta.fila.fila] = candidatos
    filas_por_movimiento = defaultdict(list)
    for numero, candidatos in candidatos_por_fila.items():
        for movimiento in candidatos:
            filas_por_movimiento[movimiento.fila].append(filas_por_numero[numero])

    asignados = asignar(candidatos_por_fila, filas_por_numero)
    nuevas = {}
    for numero, candidatos in candidatos_por_fila.items():
        fila = filas_por_numero[numero]
        elegido = asignados.get(numero)
        if elegido is None:
            nuevas[numero] = Propuesta(
                fila,
                Estado.PENDIENTE,
                candidatos=candidatos,
                motivos=(Motivo.CANDIDATOS_YA_USADOS,),
            )
            continue
        estado, motivos = clasificar_con_otra_fecha(
            fila, elegido, candidatos, filas_por_movimiento[elegido.fila]
        )
        if elegido.fila in reservados:
            estado, motivos = Estado.DUDOSA, (Motivo.NOMBRE_EN_OTRA_FECHA, *motivos)
        estado, motivos = revisar(estado, motivos, elegido)
        nuevas[numero] = Propuesta(fila, estado, elegido, candidatos, motivos)
    return [nuevas.get(p.fila.fila, p) for p in propuestas], asignados


def grupo_de_suma(fila):
    """Devuelve con qué filas se puede sumar una fila, o `None` si no se suma.

    Se suman las del mismo día y lado que sean consignaciones por corresponsal,
    o que tengan el mismo texto del banco (la misma persona).
    """
    datos = lado_y_monto(fila)
    if datos is None:
        return None
    if palabras(CONCEPTO_CORRESPONSAL) <= palabras(fila.concepto):
        return fila.fecha, datos[0], CONCEPTO_CORRESPONSAL
    return fila.fecha, datos[0], texto_del_banco(fila)


def en_ventana_de_dias(fila, movimiento):
    """Indica si el movimiento es de la misma fecha o de hasta 3 días de diferencia."""
    return abs((fila.fecha - movimiento.fecha).days) <= DIAS_FECHA_DISTINTA


def diferencia_de_suma(filas, movimientos):
    """Devuelve la diferencia en centavos entre lo que suman filas y movimientos."""
    lado = lado_y_monto(filas[0])[0]
    return abs(
        sum(getattr(f, lado) for f in filas) - sum(getattr(m, lado) for m in movimientos)
    )


def preferir_sumas_exactas(sumas):
    """Descarta las sumas aproximadas que compiten con una exacta.

    Compiten si comparten una fila o un movimiento. Cada suma empieza por sus
    filas y sus movimientos. Así la tolerancia nunca le quita a una fila la
    suma exacta que ya tenía.
    """
    exactas = [s for s in sumas if diferencia_de_suma(s[0], s[1]) == 0]
    filas_exactas = {f.fila for s in exactas for f in s[0]}
    movimientos_exactos = {m.fila for s in exactas for m in s[1]}
    return [
        s
        for s in sumas
        if diferencia_de_suma(s[0], s[1]) == 0
        or (
            filas_exactas.isdisjoint(f.fila for f in s[0])
            and movimientos_exactos.isdisjoint(m.fila for m in s[1])
        )
    ]


def sumas_posibles(filas, libres):
    """Busca las combinaciones de 2 o más filas que suman un movimiento libre.

    El movimiento debe estar en el mismo lado, con hasta $100 de diferencia y
    hasta 3 días antes o después. Devuelve parejas (filas, movimiento).
    """
    lado = lado_y_monto(filas[0])[0]
    candidatos = sorted(
        (m for m in libres if getattr(m, lado) and en_ventana_de_dias(filas[0], m)),
        key=lambda m: getattr(m, lado),
    )
    montos = [getattr(m, lado) for m in candidatos]
    sumas = []
    for cantidad in range(2, len(filas) + 1):
        for combinacion in combinations(filas, cantidad):
            total = sum(getattr(f, lado) for f in combinacion)
            desde = bisect_left(montos, total - TOLERANCIA_SUMA_CENTAVOS)
            hasta = bisect_right(montos, total + TOLERANCIA_SUMA_CENTAVOS)
            sumas += [(combinacion, (m,)) for m in candidatos[desde:hasta]]
    return sumas


def proponer_sumas_de_filas(propuestas, libres, revisar):
    """Propone un mismo movimiento para varias filas del extracto que lo suman.

    Una suma se propone solo si es la única para su movimiento y ninguna de
    sus filas entra en otra suma; si no, esas filas quedan pendientes con las
    combinaciones posibles para que ella decida. Las propuestas siempre son
    dudosas. Devuelve las propuestas actualizadas y los movimientos usados.
    """
    grupos = defaultdict(list)
    for propuesta in propuestas:
        if propuesta.estado is Estado.PENDIENTE:
            clave = grupo_de_suma(propuesta.fila)
            if clave is not None:
                grupos[clave].append(propuesta)

    sumas = []
    nuevas = {}
    for grupo in grupos.values():
        if len(grupo) < 2:
            continue
        if len(grupo) > FILAS_MAXIMAS_POR_SUMA:
            for propuesta in grupo:
                nuevas[propuesta.fila.fila] = replace(
                    propuesta, motivos=(*propuesta.motivos, Motivo.GRUPO_GRANDE)
                )
            continue
        sumas += sumas_posibles([p.fila for p in grupo], libres)
    sumas = preferir_sumas_exactas(sumas)

    usos_movimiento = Counter(movimiento.fila for _, (movimiento,) in sumas)
    usos_fila = Counter(fila.fila for filas, _ in sumas for fila in filas)
    usados = set()
    for filas, (movimiento,) in sumas:
        numeros = tuple(fila.fila for fila in filas)
        unica = usos_movimiento[movimiento.fila] == 1 and all(
            usos_fila[numero] == 1 for numero in numeros
        )
        for fila in filas:
            if unica:
                estado, motivos = revisar(
                    Estado.DUDOSA, (Motivo.SUMA_DE_FILAS,), movimiento
                )
                otras = tuple(n for n in numeros if n != fila.fila)
                nuevas[fila.fila] = Propuesta(
                    fila, estado, movimiento, (movimiento,), motivos, otras
                )
                continue
            anterior = nuevas.get(fila.fila)
            previas = anterior.combinaciones if anterior else ()
            nuevas[fila.fila] = combinaciones_sin_propuesta(
                fila, (*previas, (numeros, (movimiento,)))
            )
        if unica:
            usados.add(movimiento.fila)
    return [nuevas.get(p.fila.fila, p) for p in propuestas], usados


def combinaciones_sin_propuesta(fila, combinaciones):
    """Deja la fila pendiente con las sumas posibles, para que ella decida."""
    return Propuesta(
        fila,
        Estado.PENDIENTE,
        candidatos=tuple(
            dict.fromkeys(m for _, movimientos in combinaciones for m in movimientos)
        ),
        motivos=(Motivo.VARIAS_COMBINACIONES,),
        combinaciones=tuple(combinaciones),
    )


def sumas_de_movimientos(fila, libres):
    """Busca grupos de 2 o más movimientos del mismo tercero que suman la fila.

    Primero prueba todos los del tercero en la fecha del banco; si no suman,
    prueba combinaciones de sus movimientos de hasta 3 días antes o después. Si
    todos los de la fecha suman con diferencia, solo les gana una combinación
    exacta. Devuelve tuplas ((fila,), movimientos, son todos los de la fecha) y
    si algún tercero tenía demasiados movimientos para probar combinaciones.
    """
    lado, _ = lado_y_monto(fila)
    del_tercero = defaultdict(list)
    for movimiento in libres:
        if (
            getattr(movimiento, lado)
            and not getattr(movimiento, "credito" if lado == "debito" else "debito")
            and en_ventana_de_dias(fila, movimiento)
            and similitud_de_nombre(fila, movimiento) > 0
        ):
            del_tercero[nombre_del_tercero(movimiento)].append(movimiento)

    sumas = []
    demasiados = False
    for movimientos in del_tercero.values():
        if len(movimientos) < 2:
            continue
        de_la_fecha = tuple(m for m in movimientos if m.fecha == fila.fecha)
        tolerancia = TOLERANCIA_SUMA_CENTAVOS
        if len(de_la_fecha) >= 2:
            diferencia = diferencia_de_suma((fila,), de_la_fecha)
            if diferencia <= TOLERANCIA_SUMA_CENTAVOS:
                sumas.append(((fila,), de_la_fecha, True))
                if diferencia == 0:
                    continue
                tolerancia = 0
        if len(movimientos) > FILAS_MAXIMAS_POR_SUMA:
            demasiados = True
            continue
        sumas += [
            ((fila,), combinacion, False)
            for cantidad in range(2, len(movimientos) + 1)
            for combinacion in combinations(movimientos, cantidad)
            if diferencia_de_suma((fila,), combinacion) <= tolerancia
        ]
    return sumas, demasiados


def proponer_sumas_de_movimientos(propuestas, libres, revisar):
    """Propone varios movimientos del mismo tercero para una fila que los suma.

    Una suma se propone solo si es la única de su fila y sus movimientos no
    sirven para otra fila; si no, la fila queda pendiente con las sumas
    posibles. Devuelve las propuestas actualizadas y los movimientos usados.
    """
    encontradas = []
    nuevas = {}
    for propuesta in propuestas:
        if propuesta.estado is not Estado.PENDIENTE or lado_y_monto(propuesta.fila) is None:
            continue
        sumas, demasiados = sumas_de_movimientos(propuesta.fila, libres)
        encontradas += sumas
        if demasiados and not sumas:
            nuevas[propuesta.fila.fila] = replace(
                propuesta, motivos=(*propuesta.motivos, Motivo.GRUPO_GRANDE)
            )

    encontradas = preferir_sumas_exactas(encontradas)
    opciones = defaultdict(list)
    for suma in encontradas:
        opciones[suma[0][0].fila].append(suma)
    usos = Counter(m.fila for _, movimientos, _ in encontradas for m in movimientos)
    usados = set()
    for numero, sumas in opciones.items():
        ((fila,), movimientos, completa), *otras = sumas
        if otras or any(usos[m.fila] > 1 for m in movimientos):
            nuevas[numero] = combinaciones_sin_propuesta(
                fila, [((numero,), movs) for _, movs, _ in sumas]
            )
            continue
        if completa:
            estado, motivos = Estado.SEGURA, ()
        elif any(m.fecha != fila.fecha for m in movimientos):
            estado, motivos = Estado.DUDOSA, (Motivo.SUMA_OTRA_FECHA,)
        else:
            estado, motivos = Estado.DUDOSA, (Motivo.SUMA_PARCIAL,)
        for movimiento in movimientos:
            estado, motivos = revisar(estado, motivos, movimiento)
        principal, *adicionales = sorted(movimientos, key=lambda m: m.fila)
        nuevas[numero] = Propuesta(
            fila,
            estado,
            principal,
            tuple(movimientos),
            tuple(motivos),
            adicionales=tuple(adicionales),
        )
        usados |= {m.fila for m in movimientos}
    return [nuevas.get(p.fila.fila, p) for p in propuestas], usados


def marcar_comprobantes_repetidos(propuestas, retirados):
    """Pasa a azul las filas cuyo comprobante está en otra fila con otro tercero.

    Se cuentan las filas que ella ya concilió (con los movimientos que se les
    retiraron) y las propuestas del script. Ella no se toca: solo cambian las
    propuestas seguras del script. Las dudosas siguen en naranja.
    """
    filas_por_comprobante = defaultdict(list)
    for numero, movimientos in retirados.items():
        for movimiento in movimientos:
            filas_por_comprobante[movimiento.comprobante].append((numero, movimiento))
    for propuesta in propuestas:
        for movimiento in propuesta.movimientos_usados:
            filas_por_comprobante[movimiento.comprobante].append(
                (propuesta.fila.fila, movimiento)
            )

    resultado = []
    for propuesta in propuestas:
        if propuesta.estado is Estado.SEGURA:
            otras = set()
            for propio in propuesta.movimientos_usados:
                grupo = filas_por_comprobante[propio.comprobante]
                de_otras = {n for n, _ in grupo if n != propuesta.fila.fila}
                if de_otras and len({nombre_del_tercero(m) for _, m in grupo}) > 1:
                    otras |= de_otras
            if otras:
                propuesta = replace(
                    propuesta,
                    estado=Estado.REPETIDA,
                    motivos=(Motivo.COMPROBANTE_REPETIDO,),
                    otras_filas=tuple(sorted(otras)),
                )
        resultado.append(propuesta)
    return resultado


def cruzar(filas_extracto, movimientos):
    """Propone un comprobante para cada fila del extracto sin conciliar."""
    anulaciones, ajtf_sin_pareja = buscar_anulaciones(movimientos)
    filas_anuladas = {m.fila for m in anulaciones} | {
        m.fila for m in movimientos if m.anulado
    }
    anulados = [m for m in movimientos if m.fila in filas_anuladas]
    validos = [m for m in movimientos if m.fila not in filas_anuladas]
    comprobantes_anulados = {comprobante_sin_anular(m) for m in anulados if m.anulado}
    filas_ajtf_sin_pareja = {m.fila for m in ajtf_sin_pareja}
    conciliadas = [fila for fila in filas_extracto if fila.conciliado]
    sin_conciliar = [fila for fila in filas_extracto if not fila.conciliado]
    disponibles, sin_movimiento, retirados = quitar_movimientos_ya_usados(
        conciliadas, validos
    )

    filas_por_numero = {fila.fila: fila for fila in sin_conciliar}
    candidatos_por_fila = {
        fila.fila: tuple(m for m in disponibles if es_candidato(fila, m))
        for fila in sin_conciliar
    }
    candidatos_por_fila, reservados = reservar_por_nombre(
        candidatos_por_fila, filas_por_numero, disponibles
    )
    filas_por_movimiento = defaultdict(list)
    for numero, candidatos in candidatos_por_fila.items():
        for movimiento in candidatos:
            filas_por_movimiento[movimiento.fila].append(filas_por_numero[numero])

    asignados = asignar(candidatos_por_fila, filas_por_numero)

    def revisar(estado, motivos, elegido):
        return marcar_revision_por_anulacion(
            estado, motivos, elegido, comprobantes_anulados, filas_ajtf_sin_pareja
        )

    propuestas = []
    for fila in sin_conciliar:
        candidatos = candidatos_por_fila[fila.fila]
        elegido = asignados.get(fila.fila)
        if lado_y_monto(fila) is None:
            motivos = (Motivo.MONTO_EN_AMBOS_LADOS,)
        elif not candidatos:
            motivos = (Motivo.SIN_CANDIDATOS,)
        elif elegido is None:
            motivos = (Motivo.CANDIDATOS_YA_USADOS,)
        else:
            estado, motivos = revisar(
                *clasificar(
                    fila, elegido, candidatos, filas_por_movimiento[elegido.fila]
                ),
                elegido,
            )
            propuestas.append(Propuesta(fila, estado, elegido, candidatos, motivos))
            continue
        propuestas.append(
            Propuesta(fila, Estado.PENDIENTE, candidatos=candidatos, motivos=motivos)
        )

    usados = {movimiento.fila for movimiento in asignados.values()}
    propuestas, con_otra_fecha = proponer_con_otra_fecha(
        propuestas,
        [m for m in disponibles if m.fila not in usados],
        filas_por_numero,
        revisar,
        reservados,
    )
    usados |= {movimiento.fila for movimiento in con_otra_fecha.values()}
    propuestas, sumados = proponer_sumas_de_filas(
        propuestas, [m for m in disponibles if m.fila not in usados], revisar
    )
    usados |= sumados
    propuestas, sumados = proponer_sumas_de_movimientos(
        propuestas, [m for m in disponibles if m.fila not in usados], revisar
    )
    usados |= sumados
    return ResultadoCruce(
        propuestas=marcar_comprobantes_repetidos(propuestas, retirados),
        movimientos_sin_pareja=[m for m in disponibles if m.fila not in usados],
        anulados=anulados,
        ajtf_sin_pareja=ajtf_sin_pareja,
        filas_ya_conciliadas=len(conciliadas),
        documentos_sin_movimiento=sin_movimiento,
    )
