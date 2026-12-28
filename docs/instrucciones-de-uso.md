# Cómo usar el programa de conciliación

## Instalarlo (solo la primera vez)

1. Entra a la página de versiones (*Releases*) del repositorio y abre la más reciente.
2. Descarga el archivo de tu equipo:
   - **Windows:** `Conciliacion-Windows.zip`
   - **Mac:** `Conciliacion-Mac.zip`
3. Descomprime el archivo y guarda el programa en una carpeta tuya, por ejemplo en el Escritorio o en Documentos. En Windows, no lo pongas en "Archivos de programa": ahí el programa no se puede actualizar solo.
   - En Windows queda un archivo `Conciliacion.exe`.
   - En Mac queda una aplicación `Conciliacion`.

No hay que instalar nada más.

### La primera vez que lo abres

El programa no está firmado por una empresa, así que el sistema muestra una advertencia una sola vez:

- **Windows:** si aparece "Windows protegió su PC", haz clic en **Más información** y luego en **Ejecutar de todas formas**.
- **Mac:** haz clic derecho sobre la aplicación, elige **Abrir** y confirma con **Abrir**. Si no te deja, ve a **Ajustes del Sistema → Privacidad y seguridad** y pulsa **Abrir igualmente**.

Las siguientes veces abre con doble clic, sin advertencias.

## Conciliar

1. Abre el programa.
2. En **Extracto del banco**, pulsa **Elegir…** y busca tu archivo del extracto.
3. En **Movimientos del sistema**, pulsa **Elegir…** y busca la exportación de movimientos.
4. Pulsa **Conciliar** y espera unos segundos.
5. Pulsa **Abrir carpeta de resultados**.

Tus archivos originales nunca se modifican.

## Dónde quedan los resultados

En una carpeta `Conciliaciones`, junto al extracto que elegiste, con una subcarpeta por cada vez que concilias (con la fecha y la hora). Allí hay tres archivos:

| Archivo | Qué es |
|---|---|
| Extracto `..._conciliado.xlsx` | Tu extracto con los comprobantes escritos y las filas pintadas |
| Movimientos `..._conciliado.xlsx` | Tus movimientos, pintados del mismo color que su fila del extracto |
| `..._revision.xlsx` | Lo que debes revisar, con todos los candidatos, y lo que quedó pendiente |

Si concilias un archivo que ya decía `_conciliado`, el nombre no se repite.

## Qué significa cada color

| Color | Significa | Qué hacer |
|---|---|---|
| Amarillo | Coincide en lado, fecha y monto. También un pago que el banco reflejó hasta 3 días antes o después que el sistema, con el mismo valor y la misma persona, si es el único posible. También varios pagos de la misma persona en el día que suman la fila del banco (con hasta $100 de diferencia): sus comprobantes quedan juntos, separados por un espacio | Nada, igual que cuando lo marcas tú |
| Azul | El mismo comprobante quedó en otra fila con otra persona | Revisar que esté bien repartido |
| Naranja | Había varios movimientos iguales y el nombre no permitió elegir, el comprobante aparece anulado en otro movimiento, es un `AJTF` sin su documento anulado, el banco y el sistema tienen fechas distintas y hay varias opciones o el nombre no coincide, el movimiento del mismo día era de otra persona y pasó a la fila de otro día cuyo nombre sí coincide, varias filas del banco suman un solo movimiento (todas llevan el mismo comprobante), o solo algunos pagos de la persona, o de otros días, suman la fila | Confirmar o cambiar el comprobante escrito. En movimientos, revisar si el `AJTF` anula algo de otro mes |
| Rojo (solo en movimientos) | Documento anulado: el comprobante termina en `*`, o es un `AJTF` con el documento que anula (mismo proveedor, mismo valor y columna opuesta). No se usó para conciliar | Nada |
| Sin color | No se encontró pareja | Conciliar a mano |

## Si algo sale mal

- **"Si está abierto en Excel, ciérralo":** cierra el archivo en Excel y vuelve a pulsar **Conciliar**.
- **"Revisa que elegiste cada archivo en su lugar":** probablemente invertiste el extracto y los movimientos.
- **Cualquier otro mensaje:** anota el mensaje y el número de versión que aparece en el título de la ventana, y repórtalo.

## Actualizar

El número de versión aparece en el título de la ventana.

**En Windows** el programa se actualiza solo (desde la versión 0.3.0):

1. Al abrirlo, revisa si hay una versión nueva. Si no hay internet, no pasa nada y funciona igual.
2. Si la hay, pregunta: "Hay una versión nueva. ¿Actualizar ahora?".
   - **Sí:** lo descarga, se cierra y se abre de nuevo ya actualizado. No lo cierres mientras dice "Descargando…".
   - **No:** sigues con tu versión; te vuelve a preguntar la próxima vez que lo abras.
3. Si no se pudo actualizar, tu versión sigue funcionando y te ofrece abrir la página para descargarla a mano.

Puede que la versión nueva muestre otra vez la advertencia de Windows de la primera vez; se resuelve igual.

La actualización solo consulta la página de versiones del programa. Nunca envía tus archivos ni sus datos.

**En Mac** te avisa que hay una versión nueva y abre la página para descargarla. Descárgala igual que la primera vez y reemplaza el programa anterior.

## Créditos

El logo del programa es el ícono [Fund de Flaticon](https://www.flaticon.com/free-icon/fund_1351514), usado con la licencia gratuita de Flaticon, que pide dar crédito a su autor.
