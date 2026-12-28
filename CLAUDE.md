# CLAUDE.md

Script local en Python que automatiza la conciliación bancaria diaria de una contadora, novia del usuario. Es un proyecto de práctica, sin cobro. Responde siempre en español neutro.

## Objetivo

Cruzar dos archivos de Excel y entregar una copia del extracto con la columna `DOC CONCILIADO` llena y marcada, para que ella solo revise lo dudoso:

- **Extracto:** movimientos que ella descarga del banco y acumula en su plantilla.
- **Movimientos:** exportación del sistema contable de la empresa, con la columna `Comprobante`.

## Antes de empezar

Lee `docs/analisis-inicial.md`. Tiene la estructura de los archivos, las reglas observadas y los resultados contra los que se mide el trabajo.

## Datos reales

- Están en `~/Escritorio/mi-sistema/docs/`, fuera de este repositorio. Si no tienes acceso, pide abrir la sesión con `claude --add-dir ~/Escritorio/mi-sistema/docs`.
- El usuario decidió usarlos para desarrollar y evaluar, porque el script debe funcionar con ellos.
- Los archivos de octubre ya están conciliados y son la referencia. Los de noviembre están sin conciliar.
- Nunca modifiques esos archivos. Son solo de lectura.
- No los copies a este repositorio.
- No imprimas valores reales: ni nombres, identificaciones, comprobantes, montos ni números de cuenta. Para analizar, muestra columnas, conteos, porcentajes y formatos enmascarados.
- Los nombres de los archivos contienen datos de la cuenta. No los escribas en código, pruebas ni documentación. El script los recibe como argumentos.
- Las pruebas unitarias usan solo datos inventados, generados dentro de cada prueba.
- Si aparece un dato sensible en la conversación, avisa y no lo repitas.

## Orden de trabajo

Revisa cada etapa con el usuario antes de pasar a la siguiente.

1. **Prueba de la copia:** comprobar que abrir y guardar el extracto no daña su contenido. Tiene una tabla dinámica, fórmulas y una hoja de casi un millón de filas. Si `openpyxl` altera algo, buscar otra forma de escribir antes de seguir.
2. **Lectura:** leer y normalizar ambos archivos.
3. **Cruce:** implementar las reglas con pruebas unitarias.
4. **Evaluación:** medir contra octubre y comparar con la línea base de `docs/analisis-inicial.md`.
5. **Salida:** generar la copia marcada y la lista de pendientes.
6. **Prueba real:** correr con noviembre sin tocar los originales, para que ella revise el resultado.
7. **Entrega:** definir cómo lo ejecuta ella en su equipo y escribir las instrucciones de uso.

## Decisiones tomadas

El usuario pidió avanzar sin esperar más respuestas. Estas decisiones salen de lo observado en octubre, y se ajustan cuando ella revise resultados reales.

| Tema | Decisión | Por qué |
|---|---|---|
| Archivos originales | Nunca se modifican; siempre se genera una copia | Un error no debe dañar su trabajo contable |
| Ejecución | Local, sin servicios externos ni APIs de IA. Única excepción: el ejecutable consulta en GitHub la última versión publicada de este repositorio y la descarga. Esa consulta no lleva ningún dato de los archivos | Son datos financieros de una empresa y de terceros |
| Actualización | Al abrir el ejecutable, busca en segundo plano (máximo 5 segundos) una versión nueva y pregunta antes de actualizar. En Windows descarga el zip, comprueba su huella SHA-256 y reemplaza el `.exe` cambiando nombres (`.old.exe`, que se borra en la siguiente apertura). Si algo falla, el programa queda igual y ofrece la página de descarga. En Mac solo avisa | Lo pidió el usuario: que ella no dependa de que le pasen el descargable. Ella usa Windows |
| Sentido del cruce | `DB` con `Débito` y `CR` con `Crédito` | Es lo que ocurre en octubre |
| Comisiones, IVA, impuestos e intereses | Quedan sin comprobante | Casi todas las filas sin conciliar son de estos conceptos |
| Coincidencia | Mismo lado siempre, misma fecha y monto con hasta $1.000 de diferencia; lo demás va a pendientes | Lo definió el usuario. Reemplaza la tolerancia de $1 y los 3 días del análisis inicial |
| Fecha distinta | Si una fila no tiene candidatos en su fecha, se buscan entre los movimientos libres los de 1 a 3 días calendario antes o después, con monto exacto. Segura si es el único posible y alguna palabra del tercero aparece en el banco; si no, naranja | Lo pidió ella: el sistema registra primero y el banco refleja después. En noviembre y diciembre también pasa al revés (el banco, 1 día antes); el usuario pidió los mismos 3 días hacia ese lado. El banco corta los nombres: en octubre, 228 de 377 parejas de ella tienen parecido menor a 0,5, así que basta una palabra |
| El nombre antes que la fecha | Si ninguna fila de la misma fecha comparte una palabra (o una abreviatura) con el tercero de un movimiento, y una fila sin candidatos en su fecha, de 1 a 3 días antes o después y con monto exacto, sí la comparte, el movimiento pasa a esa fila, en naranja | Lo pidió el usuario: en diciembre, una fila del mismo día y de otro tercero se llevó el movimiento de una fila de un día después cuyo nombre sí coincidía. Medido en 14 conjuntos reales, también con todas las celdas vacías, y en los parciales de octubre: solo cambia ese caso |
| Diferencia de monto | Se elige el de monto más cercano y queda seguro aunque tenga diferencia; una coincidencia exacta nunca pierde su movimiento | Lo definió el usuario: es el que más coincide en lado, fecha y monto. En octubre, 9 de 9 únicos con diferencia coincidían |
| Empate de monto y fecha | Si los empatados son del mismo tercero, segura. Si son de terceros distintos, decide el nombre aproximado (abreviado, cortado o con letras distintas) y queda segura. Si el nombre no distingue, naranja | Lo definió el usuario. En octubre el nombre nunca eligió mal |
| Varias filas del banco para un movimiento | Al final, las filas pendientes del mismo día y lado que sean `CONSIGNACION CORRESPONSAL` o tengan el mismo texto del banco se prueban en combinaciones de 2 o más. Si suman un movimiento libre de hasta 3 días antes o después, con hasta $100 de diferencia, y es la única combinación posible, cada fila recibe ese comprobante, siempre en naranja. Si hay varias, quedan pendientes y la revisión muestra las combinaciones. Grupos de más de 15 filas no se prueban | Lo pidió ella. Medido en los cuatro conjuntos reales: 0 combinaciones coinciden por casualidad |
| Varios movimientos para una fila del banco | Por último, a cada fila pendiente se le buscan 2 o más movimientos libres del mismo tercero (que aparezca en el texto del banco), de hasta 3 días antes o después, que la sumen con hasta $100 de diferencia. Amarillo si suman todos los del tercero en la fecha del banco; naranja si es una parte o hay otras fechas. Si hay varias sumas posibles, queda pendiente con las opciones en la revisión | Lo pidió ella. Solo del mismo tercero, por decisión del usuario, aunque en diciembre ella sumó dos veces terceros distintos |
| Tolerancia de las sumas | Hasta $100, en las dos reglas de sumas. Una suma exacta siempre tiene prioridad sobre una aproximada que use las mismas filas o movimientos | Lo pidió el usuario: en diciembre, dos movimientos sumaban 1 centavo menos que la fila del banco. Es menor que los $1.000 de una pareja porque se prueban muchas combinaciones. Medido en 12 conjuntos reales: solo cambia ese caso |
| Varios comprobantes en una celda | Separados por un espacio, al leer lo que ella escribió y al escribir la copia | Así los escribe ella en diciembre |
| Comprobante repetido | Si el comprobante elegido también está en otra fila del extracto (de ella o del script) con otro tercero, la fila segura pasa a azul (`00B0F0`). El naranja tiene prioridad | Pasa cuando un comprobante tiene varias líneas, una por persona; ella debe revisar que esté bien repartido |
| Comprobantes anulados | Si el comprobante termina en `*`, el movimiento no entra a ningún cruce ni a los pendientes, y se pinta de rojo (`FF0000`) en la copia de movimientos. Si el mismo comprobante sin `*` aparece en otro movimiento, la fila que lo use queda en naranja | Lo pidió ella: un anulado no debe usarse para conciliar. El tono de rojo falta confirmarlo con ella |
| Documento anulado con su `AJTF` | Antes del cruce, en todas las ejecuciones: si un tercero tiene un `AJTF` y un movimiento en la columna opuesta con el mismo monto exacto (cualquier fecha), ambos van en rojo y fuera del cruce. Los `AJTF` sobrantes del grupo también; un original sobrante sigue normal. Un `AJTF` sin pareja va en naranja y sigue en el cruce | Lo pidieron ella y el usuario. En diciembre, las 4 parejas del banco con `AJTF` incluyen la que ella pintó de rojo a mano |
| Filas azules y naranjas en la copia | Se escribe el comprobante propuesto y la fila `A:G` se pinta | Lo definió el usuario: ella solo confirma o corrige. El color cambia si ella prefiere otro |
| Asignación | Se ordenan todas las parejas por diferencia de monto y luego por parecido del nombre, y se asignan en ese orden | Así el resultado no depende del orden de las filas del extracto |
| Lista de revisión | Archivo de Excel aparte, junto a la copia, no una hoja nueva | La copia solo cambia la hoja principal y los estilos, y su plantilla no acumula hojas en cada ejecución |
| Filas ya conciliadas | No se sobrescriben y sus comprobantes salen de los candidatos | Ella acumula el mes en el mismo archivo; así no se propone dos veces el mismo |
| Hoja de movimientos | Solo la primera; las demás no entran al proceso. `Secuencia` y `Detalle` son opcionales | Lo definió el usuario. El archivo de otro banco no trae esas dos columnas, que solo se muestran en la revisión |
| Escritura de la copia | Edición directa: solo cambian la hoja principal y los estilos. Falta confirmarla en Excel | `openpyxl` quita los saldos calculados y la configuración de impresora, y reescribe la tabla dinámica |
| Definición de “seguro” | El de monto más cercano, sin empate con otro tercero o con el empate resuelto por el nombre, y con un comprobante que no está en otra fila con otro tercero | Medido en octubre: 0 inventadas; las seguras distintas a ella son las parejas intercambiadas conocidas y la fila 488 |
| Evaluación | Además del mes completo, simular una exportación parcial con los primeros días de la primera hoja | En octubre casi todos tienen pareja; noviembre llega parcial. El script no debe inventar parejas |
| Nombre de la salida | Si el archivo ya termina en `_conciliado` (aunque esté repetido), no se agrega otra vez; la revisión usa el mismo nombre base | Ella concilia a diario el archivo del día anterior |
| Ubicación de columnas | Por encabezado, no por posición ni por nombre de hoja o archivo | Los nombres cambian de un mes a otro |

## Salida esperada

Una copia del extracto con:

- **Coincidencia segura:** comprobante en `DOC CONCILIADO` y fila `A:G` en amarillo (`FFFF00`), igual que hace ella.
- **Comprobante repetido:** el comprobante elegido también está en otra fila del extracto con otro tercero: comprobante propuesto y fila `A:G` en azul (`00B0F0`), con sus candidatos y las otras filas en la lista de revisión.
- **Caso dudoso:** empate que el nombre no resuelve, comprobante anulado en otro movimiento, `AJTF` sin pareja, fecha distinta sin certeza o elegida por el nombre, o varias filas que suman un movimiento, o una suma de movimientos parcial o con otra fecha: comprobante propuesto y fila `A:G` en naranja (`FFC000`), con sus candidatos en la lista de revisión.
- **Lista de revisión:** archivo aparte con los dudosos y sus candidatos (comprobante, fila de movimientos, monto, diferencia y cuál se recomienda), y los pendientes de ambos archivos, con su fila de origen.
- **Copia marcada de movimientos:** `<movimientos>_conciliado.xlsx`. Cada movimiento usado se pinta del mismo color que su fila del extracto, en todas sus columnas con encabezado; no se escribe texto. Los sin pareja quedan sin color, los anulados (comprobante terminado en `*`, o `AJTF` con su pareja) van en rojo (`FF0000`) y un `AJTF` sin pareja, en naranja. Ella ya marca en amarillo los movimientos que concilia a mano. Falta que confirme si le sirve así.

## Criterio de éxito

- **Evaluación con octubre:** igualar o superar la línea base sin proponer comprobantes en filas que ella dejó vacías.
- **Dudosos:** bajar los 154 casos con varios candidatos, porque revisar tantos reduce el ahorro de tiempo.
- **Errores:** un comprobante incorrecto no debe quedar marcado como seguro. Un caso dudoso de más cuesta unos segundos, pero un error marcado como seguro puede pasar sin revisión.
- **Validación real:** ella confirma que el resultado de noviembre le sirve y le ahorra tiempo.

La evaluación usa un solo mes, así que su resultado puede ser optimista. Cuando haya otro mes conciliado, se repite con ese mes.

## Por validar con ella

No bloquean el desarrollo:

- Si la empresa permite procesar estos datos fuera de sus herramientas habituales.
- Si las comisiones e impuestos siempre quedan sin comprobante, o los registra de otra forma.
- Si en los pares de filas intercambiadas da igual cuál comprobante use cada fila.
- Fila 488 de octubre: usó un comprobante del lado contrario; el script propone otro que coincide en `DB`, monto y fecha.
- Cómo distingue pagos con el mismo monto y fecha, o si da igual cuál comprobante use.
- Si puede instalar Python en su equipo o necesita un ejecutable. Usa Windows.

## Comandos

En Linux, desde la raíz del proyecto. En Windows, usa `.venv\Scripts\python` en lugar de `.venv/bin/python`.

```bash
# Instalar
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt

# Probar
.venv/bin/python -m pytest tests -q

# Verificar que una copia no dañe el extracto (solo imprime conteos)
# Agrega --libreoffice para abrir la copia también con LibreOffice
.venv/bin/python scripts/verificar_copia.py RUTA_EXTRACTO CARPETA_SALIDA --metodo directo
```

Para ver lo que se lee de los archivos (solo imprime conteos):

```bash
.venv/bin/python -m conciliacion.lectura RUTA_EXTRACTO RUTA_MOVIMIENTOS
```

Para medir el cruce contra un mes ya conciliado, incluidas exportaciones parciales (solo imprime conteos y números de fila):

```bash
.venv/bin/python -m conciliacion.evaluacion RUTA_EXTRACTO RUTA_MOVIMIENTOS --detalle
```

Para conciliar (comando principal):

```bash
.venv/bin/python -m conciliacion RUTA_EXTRACTO RUTA_MOVIMIENTOS CARPETA_SALIDA
```

Crea en la carpeta de salida `<extracto>_conciliado.xlsx` (amarillo: seguro; azul: comprobante repetido con otro tercero; naranja: dudoso), `<movimientos>_conciliado.xlsx` (mismos colores) y `<extracto>_revision.xlsx` (azules y naranjas con sus candidatos, y pendientes, con las combinaciones posibles cuando varias filas suman un movimiento o varios movimientos suman una fila). No sobrescribe archivos existentes y comprueba que los originales no cambien.

Para conciliar con la ventana (la forma pensada para ella):

```bash
.venv/bin/python -m conciliacion.interfaz
```

Guarda los resultados en `Conciliaciones/<fecha y hora>/`, junto al extracto elegido, para que cada ejecución quede aparte. En Linux requiere `sudo apt install python3-tk`; en Windows y macOS Tkinter viene con Python.

Ejecutable: `.github/workflows/ejecutable.yml` genera en GitHub los de Windows y Mac al subir una etiqueta `v*`, y los publica en Releases. La versión está en `conciliacion/__init__.py` (`__version__`) y debe coincidir con la etiqueta, porque el programa compara ese número con la última etiqueta para saber si hay una versión nueva. La publicación incluye `Conciliacion-Windows.zip.sha256`, que la actualización necesita (`conciliacion/actualizacion.py`). Instrucciones para ella en `docs/instrucciones-de-uso.md`. Para probar uno de Linux en local:

```bash
.venv/bin/python -m pip install -r requirements-ejecutable.txt
.venv/bin/python -m PyInstaller --noconfirm --onefile --windowed --name Conciliacion --icon recursos/logo.ico --add-data "recursos:recursos" abrir_conciliacion.py
```

El logo está en `recursos/`: `logo.png` (512×512, para la ventana fuera de Windows; es el ícono [Fund de Flaticon](https://www.flaticon.com/free-icon/fund_1351514), con licencia gratuita que exige atribución, que está en la sección Créditos de `docs/instrucciones-de-uso.md`) y, generados a partir de él, `logo.ico` (Windows, de 16 a 256) y `logo.icns` (Mac). Si cambia el logo, hay que regenerar los dos.

Guarda las copias con datos reales fuera del repositorio. Durante el desarrollo se usa `~/Escritorio/conciliacion-salida/`.

## Cómo trabajar

- Sé directo y explica el porqué de las decisiones técnicas importantes.
- En este proyecto, avanza con supuestos razonables y déjalos documentados. Pregunta solo si una decisión bloquea el trabajo o puede dañar datos.
- El usuario está aprendiendo: explica el enfoque de las pruebas al escribirlas.
- Entrega código completo, con nombres descriptivos y siguiendo PEP 8.
- Escribe pruebas y documentación de lo que se construye.
- No agregues ni cambies nada que no se haya pedido. Si crees que algo debería cambiar, pregunta primero.
- Pregunta antes de borrar o sobrescribir archivos.
- El código debe funcionar en Linux y en Windows. Usa `pathlib` para las rutas.

## Git

- Repositorio inicializado en la rama `main`, sin commits ni remoto.
- Antes del primer commit, pregunta qué identidad usar y configúrala solo en este repositorio. No cambies la configuración global de Git.
- Haz commit o push solo cuando el usuario lo pida.
- `.gitignore` excluye los archivos de Excel y CSV. Antes de cada commit, confirma que no se incluya ningún dato real.
