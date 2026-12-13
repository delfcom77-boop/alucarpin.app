# Manual de usuario de AlucarpinSamitier

## 1. Las dos herramientas

El sistema tiene dos formas de trabajo:

- **Aplicacion web**: permite trabajar desde el navegador y gestionar datos centralizados.
- **Programa de escritorio**: permite trabajar desde Windows con las tablas de clientes, faenas, presupuestos, contabilidad y agenda.

Los datos centrales se guardan en Supabase. El programa de escritorio usa tambien una base local SQLite llamada `empresa.db`.

Flujo de datos:

```text
Web -> Supabase -> Programa de escritorio
Programa de escritorio -> Supabase -> Web
```

## 2. Aplicacion web

### Almacen compartido y menu de ayudantes

Al entrar como ayudante aparece un menu con **Fichajes** y **Almacen**.
Fichajes conserva el funcionamiento anterior y tiene **Volver al menu**.
El administrador accede al mismo Almacen desde su menu principal.

**Nuevo material** crea una carpeta, por ejemplo Siliconas o Tornillos. Abrela
y pulsa **Anadir variante** para introducir Blanca, Negra, 4 x 30, etc., con
unidad, cantidad actual y minimo opcional. Cada variante tiene su stock
independiente. No hay subcarpetas, ubicacion, precios ni vinculacion con
Contabilidad. La unidad queda fija: no mezcles cajas con
unidades. Admite hasta tres decimales (por ejemplo, metros de cable).
Administradores y ayudantes pueden dar de alta material y registrar movimientos.
El administrador y los responsables autorizados del almacen pueden editar
nombre/minimo, desactivar/reactivar y eliminar materiales. Este permiso es
exclusivo del almacen y no convierte a un ayudante en administrador.
Las carpetas se muestran como **pestanas horizontales**, desplazables en movil.
Selecciona una pestana (tambien con flechas izquierda/derecha desde el teclado)
para ver sus variantes. El administrador y los responsables disponen de **Cambiar nombre de carpeta**:
no modifica stock ni movimientos historicos; los nuevos movimientos usan el
nombre actualizado.

**Eliminar carpeta completa** es exclusivo del administrador y los responsables y requiere escribir
su nombre exacto. **Borra definitivamente la carpeta, todas sus variantes, sus
cantidades y todo su historial, incluso con stock disponible. No se puede
deshacer desde la app.** No afecta a otras carpetas ni a materiales sin carpeta.
El borrado es una unica transaccion; si falla, no se elimina una parte suelta.
Los demas ayudantes no pueden renombrar ni eliminar carpetas o materiales.

En cada linea, **Eliminar material** borra definitivamente esa variante, su stock
y todo su historial, incluso si figura una cantidad disponible. Requiere escribir
el nombre exacto de la variante y muestra la cantidad que se va a borrar.
Conserva la carpeta y los demas materiales. Si el material cambia mientras se
confirma, hay que actualizar y confirmar de nuevo. No se puede deshacer.
Los permisos se comprueban en el servidor por cuenta, no por el nombre mostrado.
El alta o retirada de un responsable se realiza en `almacen_responsables`
mediante su `usuario_id`; no se concede este permiso al resto de ayudantes.

Los materiales anteriores aparecen en
**Sin carpeta** sin cambiar cantidades ni historial. El administrador o un responsable puede
usar **Editar** para elegir una carpeta y, si lo desea, abreviar el nombre de
la variante. El identificador y los movimientos anteriores no cambian.
Tambien pueden pulsar **Eliminar carpeta** en **Sin carpeta** y escribir
**Sin carpeta** para confirmar. Elimina definitivamente todos los materiales
sin carpeta, incluidos los desactivados u ocultos por filtros, sus cantidades
y todo su historial. Las carpetas normales y sus materiales se conservan.
Si los materiales cambian durante la confirmacion, debes actualizar y confirmar
de nuevo. No se puede deshacer. La agrupacion desaparece al quedar vacia y
puede volver a aparecer si se registra otro material sin carpeta.
Ambos roles pueden crear carpetas y variantes. No se repite una variante dentro
de su carpeta, pero puede haber Blanca en distintas carpetas.

Para una salida, busca el material, pulsa **Sacar**, escribe la cantidad y
confirma **Sacar material**. Si habia 12 botes y sacas 3 quedan 9. No se piden
persona, obra, destino ni explicaciones. El historial muestra **Salida de
material: 3 botes de Siliconas / Blanca**, con fecha/hora automatica y stock
restante, sin nombres de personas. **Anadir** suma una entrada.
**Corregir cantidad** registra el total real contado y exige un motivo breve;
si el stock cambio mientras contabas, hay que actualizar antes de corregirlo.

Los filtros permiten ver Todos los activos, Falta reponer (incluye agotados)
y Agotados; el administrador y los responsables tambien pueden ver Desactivados. Con minimo vacio
solo se avisa al agotarse. Con minimo definido se avisa al bajar de el.
El historial se filtra por material y permite cargar movimientos anteriores.
No se permite sacar mas cantidad de la disponible.

Requiere conexion: el stock se comparte directamente en Supabase, no hay una
copia offline ni sincronizacion de almacen con el programa Windows. Pulsa
**Actualizar** para ver cambios de otro dispositivo. Si se pierde una respuesta,
queda una operacion pendiente en ese navegador: usa **Reintentar operacion
pendiente**. La misma referencia evita duplicar entradas o salidas incluso tras
recargar. No vuelvas a registrar esa operacion desde otro dispositivo mientras
no se haya confirmado. Los registros conservan internamente la referencia de
usuario para control de integridad, pero no la exponen en el listado/API de stock.

### Tareas (app y programa)

Abre **Tareas** en el menu. Crea una tarea con un titulo (llamar, preparar un
presupuesto, comprar material...), tipo, prioridad, fecha prevista opcional y
notas. Cliente y obra son referencias de texto opcionales: puedes escribirlos
o copiarlos de un trabajo existente; esto no modifica ni crea la obra.

El listado compacto tiene filtros **Pendientes, Hoy, Atrasadas, Hechas y Todas**,
tipo, prioridad y busqueda por tarea, cliente, obra o notas. Hoy muestra tareas
pendientes previstas para ese dia; Atrasadas las de una fecha anterior.
Las pendientes sin fecha siguen visibles en Pendientes.

Pulsa **Hecha** al terminar: se guarda automaticamente la fecha y hora reales,
que se muestran en la hora local del dispositivo. Editar una tarea hecha no
cambia su fecha de finalizacion. **Reabrir** devuelve a pendiente y quita esa
fecha; al terminar de nuevo se registra una nueva. Las hechas no se borran:
se consultan con Hechas o Todas. No se crean ingresos, gastos ni dias trabajados.

En el ordenador se guardan primero en SQLite, incluso sin conexion. Al abrir
Tareas y despues de guardar se intenta enviar y recibir solo tareas. **Sincronizar
con la app** reintenta; el mensaje confirma si estan sincronizadas o pendientes.
La recepcion general solo descarga las tareas; el envio general tambien las envia.
En la app pulsa **Actualizar listado** para ver cambios del ordenador. La app
necesita conexion para consultar o guardar; no simula un guardado sin red.

Si una tarea cambia en ambos dispositivos no se sobrescribe automaticamente:
en Tareas del ordenador se ofrecen **Conservar PC**, **Conservar app** o
**Decidir mas tarde**, con los detalles de ambas versiones. Una edicion web
anticuada se rechaza para que recargues antes de guardar. Android Auto no
forma parte de esta version.

### Faenas con un importe total acordado

Los cobros pertenecientes a otro autonomo se identifican en **Contabilidad >
Ingresos > Cobro de otro autonomo**, escribiendo el beneficiario (vacio: cobro
propio). Se conservan como referencia en el historial y en la ficha de la app,
pero se excluyen de los ingresos propios y del beneficio. El total global de
obra y la parte de terceros se muestran por separado; esa parte no genera deuda
pendiente. Los costes adicionales se registran aparte, sin marcarlos pagados
hasta que se realice el pago.

En **Mi control -> Faenas a terceros**, el campo **Importe total acordado**
guarda el precio completo de la obra. Dejarlo vacio conserva el calculo anterior;
guardar o editar el importe no lo marca como cobrado. La lista muestra el total,
lo cobrado por ti, lo recibido por terceros y tu saldo pendiente.
**Registrar cobro** permite liquidar el saldo pendiente completo indicando fecha,
forma de pago y los importes con IVA y en efectivo; ambos deben sumar el
pendiente. El cobro queda guardado como movimiento en
`pagos_faenas` y actualiza los avisos. El beneficiario se deja vacio para un
cobro propio o se indica si lo recibio otro autonomo. La app web no registra
cobros parciales desde esta pantalla.

En el programa del ordenador, **Faenas > Total acordado (IVA incluido,
opcional)** guarda el precio completo sin modificar el precio diario ni los dias
trabajados. Ese importe tambien se utiliza para el total, el pendiente y los
avisos de cobro.

### Listados compactos de Mi control

Mis trabajos se presenta por lineas tambien en movil. Desliza la tabla
lateralmente para ver columnas y acciones; los nombres largos se consultan
completos en Ver ficha y no se recortan en el CSV. Los filtros se conservan.
Mis dias trabajados muestra una linea por registro con fecha, cliente, obra y
color de tipo. Pulsa la linea para desplegar ubicacion, observaciones, sello de
registro y enlace al trabajo. El calendario y la presentacion de Agenda no cambian.

### Ingresos de todos los trabajos desde el programa

En **Contabilidad > Ingresos** del ordenador puedes filtrar por presupuesto
propio, faena a terceros o reparacion, cliente y obra/numero de presupuesto.
Selecciona el trabajo para introducir uno o varios cobros parciales, consultar
el historial, modificar un ingreso o generar su comprobante PDF.

**Gastos del trabajo** consulta o registra costes del mismo destino. No son
gastos de cada ingreso: varios cobros no duplican el coste de materiales.
Las reparaciones tienen historial propio de gastos y cantidades pagadas.

Tras sincronizar, **Mi control > Ver ficha** muestra los cobros y gastos
vinculados de las reparaciones. Los pendientes del listado, las alarmas y el
resumen economico utilizan los cobros parciales reales. No se cuenta a la vez
el historial y el antiguo estado Cobrado. Un cobro antiguo sin fecha conserva
su importe, pero no se asigna a un mes inventado.

Si falla el envio, el PC indica **Pendiente de sincronizar** y conserva los
movimientos para reintentarlos. Los cambios simultaneos se detienen para
revision; no se elige un dispositivo automaticamente. Esta funcion necesita
la version actualizada tanto del programa como del servidor.

### Acceso

1. Abre `https://alucarpin-app.onrender.com`.
2. Inicia sesion con tu usuario y contrasena.
3. Entra en el panel correspondiente.

Render puede tardar unos segundos en despertar si llevaba tiempo sin usarse. Esto es normal.

### Gestion de faenas

En **Gestion de Faenas** puedes:

- Crear una faena rellenando cliente, obra, fecha, ubicacion, poblacion, precio y ayudantes.
- Indicar opcionalmente el importe total acordado, sin generar un cobro al guardar.
- Consultar total, cobrado, pendiente y estado de cada faena; registrar desde **Registrar cobro** el saldo pendiente completo, con desglose con IVA y en efectivo.
- Pulsar **Editar** para cargar una faena en el formulario.
- Pulsar **Cancelar edicion** para volver al formulario vacio sin guardar cambios.
- Pulsar **Borrar** para eliminar una faena despues de confirmar.
- Buscar por cliente, obra, ubicacion o poblacion.
- Pulsar **Exportar CSV** para descargar las filas visibles.

El cliente es obligatorio y no puede estar compuesto solo por espacios.

### Gestion de presupuestos

En **Gestion de Presupuestos** puedes:

- Crear presupuestos con cliente, numero, fecha, importes, estado y total.
- Editar un presupuesto.
- Cancelar una edicion.
- Borrar un presupuesto despues de confirmar.
- Buscar por cliente o numero de presupuesto.
- Exportar a CSV los resultados visibles.

Los CSV incluyen encabezados, usan separador `;` y no incluyen los botones de acciones, por lo que se pueden abrir con Excel.

### Otras funciones web

Desde el panel de administracion tambien se gestionan:

- Ayudantes.
- Fichajes.
- Pagos.
- Gastos.
- Liquidaciones.
- Usuarios y contrasenas.

Antes de borrar datos, comprueba siempre el cliente, la fecha y la obra mostrados en la confirmacion.

### Dias trabajados de ayudantes por faena

En **Ayudantes -> Fichajes -> Dias trabajados por faena** puedes:

- Filtrar por tipo de trabajo: faenas a terceros, presupuestos Alucarpin, reparaciones o pendientes de vincular.
- Seleccionar un cliente, por ejemplo Mercedes o Alucarpin Samitier, y un ayudante.
- Buscar una obra y limitar el periodo con las fechas Desde y Hasta, ambas incluidas.
- Ver el total de dias y el desglose por ayudante, cliente, obra y ubicacion.
- Pulsar **Limpiar filtros de dias** para volver a ver todos los fichajes.

Los dias se calculan a partir de los fichajes, no de las compras ni de los importes pagados. Se incluyen los fines de semana registrados. Una misma fecha cuenta una vez por ayudante: dos ayudantes trabajando el mismo dia suman dos dias de trabajo. Si un ayudante tiene varios fichajes en una misma faena y fecha, ese dia no se duplica. Si trabaja en varias faenas el mismo dia, figura en cada faena, pero solo una vez en el total. Los filtros de compras y los del resumen de dias son independientes.

### Filtros del listado general de fichajes

En **Ayudantes -> Listado general de fichajes** estan disponibles los mismos filtros por tipo de trabajo, cliente, ayudante, obra y fechas. Ademas, puedes filtrar por estado de pago. El listado muestra el numero de fichajes visibles y el total de dias trabajados de esos registros, con el mismo criterio de recuento anterior. Esta pantalla es solo de consulta y exportacion; para modificar jornadas, pagos o liquidaciones, entra en **Mi control -> Ayudantes**.

El selector de ayudante se coordina con los botones de ayudantes de la parte superior, y el estado de pago con los botones Pagado, Parcial, Pendiente y Total jornadas. **Limpiar filtros de fichajes** restablece todos los filtros del listado. Estos filtros no cambian el resumen de dias por faena.

### Organizacion de Ayudantes

En **Ayudantes** quedan **Fichajes**, **Pagos** y **Liquidaciones** para consulta.
**Gestionar ayudantes**, usuarios y copias estan en **Configuracion**. Desde
**Mi control -> Ayudantes** se gestionan jornadas, pagos y liquidaciones. El
filtro de tipo separa **Faenas a 3º** de **Alucarpin Samitier**, que agrupa
faena interna, reparaciones y presupuestos aceptados o pendientes. Los fichajes
sin destino se mantienen en **Pendiente de vincular**. Los gastos de jornadas
enlazan con **Pagos** del ayudante y la fecha correspondientes; no crean un
segundo pago.
Desde **Mi control** tambien hay accesos a **Resumen de gestion**, **Agenda y
citas**, **Tareas**, **Almacen**, **Alarmas** y **Remates**. El menu principal
conserva accesos directos a estas herramientas.
Solo se muestran las secciones del apartado
seleccionado; cambiar de apartado conserva los filtros y los formularios sin
guardar mientras no recargues la pagina.

Los botones superiores permiten seleccionar el ayudante activo, cuyo nombre se muestra debajo de los apartados. En **Configuracion**, una pagina separada accesible desde el menu, se crean, modifican y borran ayudantes, se gestionan usuarios y contrasenas y se descargan copias. Los contadores de estado de pago abren **Fichajes** con el filtro correspondiente. Los enlaces antiguos a gastos, faenas y presupuestos de Ayudantes redirigen a Mi control.

**TODOS LOS TRABAJOS** abre el listado de **Fichajes** de todos los ayudantes,
limpia sus filtros de tipo, cliente, obra, fechas y estado de pago y desplaza
la pantalla hasta el listado. El boton queda seleccionado. No cambia los filtros
del resumen de dias por faena ni modifica fichajes o pagos.

En el movil, los formularios y los botones se ajustan al ancho de la pantalla. Las tablas se desplazan horizontalmente dentro de su propio recuadro, sin desplazar toda la pagina. Tambien puedes enfocar una tabla con el teclado y desplazarla con las flechas. El formulario de edicion de fichajes solo aparece al seleccionar un registro; la pantalla se desplaza hasta el formulario. **Cancelar edicion** descarta ese borrador sin modificar el fichaje.

Esta reorganizacion no modifica los datos ni las reglas de pago y liquidacion.

### Catalogo de clientes y obras de la app

Solo el administrador puede crear clientes y obras nuevos. En **Mi control -> Faenas a terceros** se dan de alta las faenas con cliente y obra sin registrar automaticamente una jornada; en **Mis trabajos y dias** se crean las reparaciones, y en **Presupuestos** se crean los presupuestos. Los formularios administrativos sugieren clientes existentes y las obras de cada cliente. Escribir un nombre nuevo sigue estando permitido al administrador. Las sugerencias corrigen diferencias de mayusculas, espacios y acentos al salir del campo.

El ayudante introduce manualmente el dia, el tipo de destino, el cliente, la obra, la ubicacion y la poblacion. Si no sabe el tipo, puede elegir **No se el tipo de trabajo**. No necesita que el cliente o la obra existan en el catalogo: el fichaje se guarda **Pendiente de vincular**, sin crear faenas, presupuestos ni reparaciones automaticamente.

En **Mi control -> Ayudantes**, selecciona **Editar** y elige **Vincular a presupuesto, faena o reparacion**. Puede elegir cualquier destino existente, aunque no coincida con el tipo indicado por el ayudante. Se usan los datos de la obra elegida y se conserva el mismo fichaje, su fecha, ayudante y pago. **Sin vincular** retira la asignacion sin borrar el dia ni su pago. El filtro **Pendiente de vincular** incluye todos los registros sin destino, aunque el ayudante haya indicado un tipo.

En el escritorio, actualiza los datos de la app y utiliza **Guardar vinculacion** en el control de ayudantes para elegir el presupuesto o faena. **Verificar e ingresar** no asigna automaticamente los fichajes sin destino por coincidencias de nombre. El ayudante puede corregir los datos manuales mientras no esten vinculados; despues, las correcciones del destino debe hacerlas el administrador. **Nuevo dia / cancelar edicion** permite salir de una correccion y registrar otra jornada.

Esta mejora no modifica importes, pagos ni liquidaciones.

### Filtros de mis faenas (ayudante)

En **Listado general de mis faenas**, el ayudante puede combinar tipo de faena,
cliente, obra, ubicacion, poblacion, vinculacion y fechas desde/hasta. Las
busquedas de texto admiten partes del nombre y no distinguen mayusculas ni
acentos. Las fechas son inclusivas; un rango invertido muestra un aviso.
**Pendientes de vincular** incluye registros sin destino aunque tengan un tipo
de faena declarado. **Limpiar filtros** vuelve a mostrar todos los registros.
El resumen indica registros visibles y dias distintos, sin duplicar una fecha
cuando hay varias obras el mismo dia. Los filtros se conservan al actualizar
el listado o guardar un dia y no cambian el formulario de registro ni los datos.

### Resumen de gestion privado

**Resumen de gestion** es una opcion del menu principal, no muestra cifras al
entrar en la app. Su resumen y control economico requieren una contraseña
privada distinta de la contraseña de administrador. La primera vez, confirma
tu contraseña de administrador y crea la privada (entre 8 y 128 caracteres).
Esa cuenta queda como propietaria; otro administrador o un ayudante no puede
configurar, cambiar ni abrir su resumen.

La contraseña se guarda como hash con sal en el servidor, no en el movil.
El acceso privado no se guarda en localStorage ni sessionStorage y caduca a
los cinco minutos, aunque sigas usando la pantalla. **Bloquear resumen**,
cambiar de pestaña, apagar la pantalla, salir y volver atras bloquean la vista
y borran las cifras mostradas. El servidor revoca el acceso al cerrar; si no
hay conexion, el acceso remoto caduca como maximo a los cinco minutos.
Cinco intentos incorrectos bloquean el acceso durante cinco minutos.

**Cambiar contraseña privada** exige la contraseña de administrador y la
privada actual, y revoca los accesos anteriores. Guarda la privada en un gestor
de contraseñas: no existe recuperacion desde una sesion abierta ni se puede
consultar su valor. Si se pierde, hace falta un procedimiento administrativo
fuera de la app; no basta con volver a iniciar sesion.

Esta proteccion se limita a **Resumen de gestion** y su control economico.
Mi control, Alarmas, Ayudantes y otros apartados conservan sus permisos y
pueden mostrar sus propios importes. No es un modo de privacidad para toda
la aplicacion.

Si tras una actualizacion aparece «No se pudo consultar el resumen (HTTP 403)»,
cierra y vuelve a abrir la app para que se active su nueva version. Los scripts
del resumen se cargan con version y la actualizacion evita reutilizar codigo
antiguo de la cache del navegador. No es necesario cambiar la contraseña.

### Pagos diarios y liquidaciones

En **Pagos** aparece una fila por ayudante y fecha, con todas las obras realizadas ese dia. Se incluyen sabados y domingos; varios fichajes del mismo ayudante en una fecha no generan varias jornadas. El estado se calcula a partir del importe y lo realmente pagado; los pagos parciales reducen el pendiente.

Se paga cada dia trabajado contigo, independientemente de la obra, aunque se abonen todos los dias juntos al final de la semana. **El pago diario es la referencia**: si ese dia tiene ademas gastos asociados a obras, estos se conservan como desglose y no se suman como otro pago al ayudante ni generan una alerta de duplicado.

En **Mi control -> Gastos**, el filtro **Jornadas de ayudantes** muestra ese coste una sola vez por ayudante y fecha. Sin pago registrado, se muestra una jornada pendiente de 50 euros; un pago existente conserva su importe real. Las faenas sirven para controlar los sitios donde se trabajo, no para repartir ni multiplicar el coste del dia. Los totales visibles separan gasto, pagado y pendiente; las jornadas con pagos duplicados aparecen como **Revisar** y se excluyen con aviso. **Ver en Pagos** abre el ayudante y la fecha correspondientes. Los gastos historicos vinculados se muestran una sola vez y mantienen sus acciones de edicion; los registros originales no se borran.

Los pagos ya registrados no se renumeran, suman ni borran. Solo si hay varios pagos diarios en una misma fecha aparece **Revision necesaria**, se muestran sus importes y el dia queda bloqueado para evitar sobrescribirlos. Esos dias quedan excluidos de los totales automaticos, que no representan el periodo completo hasta revisar los casos. Si no existe pago diario, se mantiene la consulta historica de Gastos: se modifica en **Mi control -> Gastos**, sin crear otro pago desde Pagos.

Las liquidaciones cuentan las fechas distintas confirmadas por el ayudante, tambien en fin de semana. Las liquidaciones antiguas conservan sus importes pagados, pero sus dias, total y pendiente se recalculan con este criterio. Las liquidaciones y los pagos diarios siguen siendo registros independientes: no deben usarse para registrar dos veces el mismo pago.

### Trabajo terminado y cobro pendiente

En **Alarmas**, los trabajos propios registrados (incluidas reparaciones), las faenas y los presupuestos aceptados tienen recordatorios separados para **Trabajos por realizar** y **Cobros pendientes**, tambien cuando la fecha ya ha pasado. **Marcar terminado** solo cambia la ejecucion: no modifica el importe ni el cobro. Desde el historial archivado se puede **Reabrir trabajo**. Un trabajo cobrado sigue pendiente de ejecucion hasta marcarlo terminado.

**Revisar cobro en Mi control** abre la obra concreta, sin marcarla automaticamente como cobrada. **Ver todos los trabajos** elimina ese enfoque. Mi control muestra el cobro y la ejecucion por separado y permite terminar o reabrir la obra.

Los pendientes de faenas se calculan con su precio registrado menos sus pagos sincronizados (`pagos_faenas`). Para presupuestos aceptados se usa el importe final menos los cobros de su numero (`pagos_ingresos`). Un pago parcial reduce el aviso; un pago completo lo elimina, sin terminar la obra. Las obras de importe cero no generan un aviso monetario. No se convierten fechas antiguas en jornadas ni se inventan cobros.

Los presupuestos en estado Presupuesto o Rechazado no generan estos recordatorios. Los antiguos Completado se respetan como terminados y cobrados; su importe de cobros registrado no se modifica. Si desde la app se cambia el estado comercial de un presupuesto, su ejecucion previa se conserva. Completar una nota mantiene su telefono y observaciones.

### Notas y conversion a citas

Al borrar una cita, la app confirma el resultado o muestra el motivo del error.
Si se pierde la conexion, comprueba el listado antes de reintentarlo. Si el
borrado se confirma pero falla la actualizacion, la cita se retira de pantalla
y se indica que debes recargar, sin borrarla de nuevo.

La busqueda de notas se conserva al actualizar el listado, guardar o modificar
una nota, cambiar su estado y cambiar el filtro de estado. Vaciar el buscador
vuelve a mostrar todas las notas del estado seleccionado.

En el listado de citas, **Pendientes** solo muestra citas pendientes.
**Canceladas** permite consultar las canceladas, identificadas en gris y con
su estado escrito. **Todas** incluye tambien las realizadas y canceladas.
Las canceladas no ofrecen Calendario, Marcar realizada ni Convertir en trabajo.
Modificar sus datos conserva el estado; no las vuelve a poner pendientes.

Al guardar una nota, el guardado y la descarga del recordatorio son operaciones
separadas. Si falla la descarga, la nota permanece guardada y el formulario se
limpia. Usa **Reintentar descarga del recordatorio de la nota guardada**, o
**Alarma** en su fila: solo descarga el archivo, sin crear otra nota. Si falla
la actualizacion del listado, recarga; no vuelvas a guardar la misma nota.

**Convertir en trabajo** solo admite citas pendientes que no se hayan convertido
antes. Una cita cancelada o realizada no se convierte. Tras la conversion, la
cita queda realizada y conserva una marca que impide crear otro trabajo, incluso
si vuelves a ponerla pendiente. Si se pierde la respuesta, revisa Mi control:
repetir la peticion no crea un segundo trabajo. Los trabajos y citas anteriores
a esta proteccion no se vinculan automaticamente.

Los listados de notas y citas usan una linea compacta por registro, con los botones
en horizontal. Desliza la tabla lateralmente para consultar todos los datos y
acciones; no se recorta el texto. Tambien puedes enfocarla con el teclado.

En Agenda, **Archivar** y **Marcar realizada** cambian solo el estado de la nota y conservan telefono, fechas, motivo y observaciones. **Crear cita** prepara el formulario; puedes cancelar sin archivar la nota. Al guardar, la cita y el archivo de la nota se realizan juntos: si falla, no se guarda solo una parte. Una nota ya archivada no se convierte otra vez. Si falla la descarga del calendario despues de guardar, utiliza Calendario en la cita, sin crear otra.

### Panel resumen al entrar

El menu principal muestra al administrador un **Resumen de gestion** con accesos a trabajos por terminar, cobros pendientes, pagos de ayudantes y agenda. **Actualizar resumen** consulta de nuevo los registros; si falla, se muestra el error y se ocultan las cifras anteriores.

Los cobros pendientes utilizan los mismos datos que Alarmas y Mi control; terminar una obra no la cobra. Los casos sin importe se indican aparte. Los pagos de ayudantes cuentan fechas distintas por persona hasta hoy, incluidos fines de semana, y usan el pago diario como referencia. Solo se suma el pendiente de importes registrados: los dias sin registro y los casos para revisar se cuentan aparte, sin inventar deuda ni sumar las liquidaciones.

La agenda muestra notas y citas pendientes vencidas y las previstas hasta dentro de siete dias, ambos extremos incluidos. Se muestran los primeros ocho avisos, pero el contador incluye todos. Los enlaces de trabajos, cobros y avisos abren Alarmas con el tipo seleccionado. El panel no modifica registros ni genera pagos.

### Control economico: mes actual y pendientes

El inicio web y la primera pestana de Contabilidad de Windows muestran
**Control economico**, con el mes actual por defecto, fechas Desde/Hasta y
**Mes actual** para restablecerlas. Los extremos del periodo son inclusivos.
Las fechas posteriores a hoy no se consideran actividad realizada ni pendientes actuales.

- **Actividad del periodo:** cobros recibidos con fecha, gastos registrados
  por fecha del coste, abonado acumulado de esos gastos y su pendiente actual.
  El abonado no significa dinero salido durante el mes: algunos registros
  antiguos no conservan la fecha de cada abono. No se calcula beneficio ni saldo bancario.
- **Pendientes acumulados:** importes por cobrar y por pagar hasta hoy,
  incluidos meses anteriores, sin limitarse al periodo elegido. Incluye detalle
  por cliente/proveedor y referencia, ordenado desde la fecha mas antigua.
  La web muestra los primeros 20 de cada listado; los totales incluyen todos.
- **Por revisar:** jornadas duplicadas excluidas, trabajos sin importe,
  referencias ambiguas, fechas ausentes o invalidas y fuentes no disponibles.
  En Windows tambien se cuentan los pagos diarios pendientes de comprobar/enviar.

Una jornada sin pago registrado se muestra separada como estimacion de 50 euros,
no como otro pago confirmado. Varias obras no multiplican la jornada.
Los historicos vinculados no se suman otra vez si existe pago diario.
Las liquidaciones no se suman. Los presupuestos no aceptados no generan deuda;
los antiguos Completados conservan el criterio historico de no reclamar cobro.
Los trabajos vinculados a un presupuesto del resumen no duplican su importe.
En faenas, el total acordado prevalece; si esta vacio se suman las jornadas
realizadas, y solo sin jornadas se utiliza el precio de la ficha. Un total
acordado explicitamente de cero no genera aviso de importe desconocido.
Los cobros se cuentan una sola vez, desde su historial. Un cobro confirmado sin
fecha reduce la deuda acumulada, pero no se asigna a ningun periodo hasta
completar su fecha. Los gastos y sus abonos se comparan redondeados a centimos
para evitar pequenos saldos residuales del calculo del IVA.

La fuente se identifica expresamente: base central en la app y base local en
Windows. Consultar el resumen no sincroniza ni modifica registros; si falla,
se muestra el error y se ocultan las cifras anteriores. Para igualar los datos,
utiliza los botones de recibir/enviar del programa; no se presupone que todos
los cambios locales ya estan publicados.

### Tus dias trabajados en Google Calendar

Las **Citas pendientes e historial** se gestionan solo en **Agenda**, con filtros
por estado y tipo y busqueda. Mi control no consulta ni muestra citas.
**Convertir en trabajo**, disponible para citas pendientes de faena, presupuesto
o reparacion, crea el trabajo pendiente de revisar y marca la cita realizada.
No registra automaticamente un dia trabajado ni un cobro. El enlace posterior
abre el trabajo en Mi control, donde puedes registrar el dia cuando corresponda.

En **Mi control -> Registrar trabajo y mi dia**, elige el tipo (faena a terceros,
presupuesto o reparacion), el dia trabajado y un trabajo existente, o **Crear
trabajo nuevo** con cliente, obra y ubicacion. **Guardar trabajo** guarda la obra
y tu dia juntos y los muestra en el listado y el calendario, sin otro paso.
Para otra fecha en la misma obra, selecciona esa obra: no la crees de nuevo.
El alta nueva queda pendiente de revisar y con importe cero; no registra pagos,
cobros ni gastos y no cambia los importes de una obra existente. Un presupuesto
nuevo puede llevar numero; si ese numero ya existe, selecciona el presupuesto
existente. No se mezclan tipos ni obras por tener el mismo identificador.

**Mis dias trabajados**, tanto en Mi control como en Agenda, tiene calendario
mensual y listado: azul para terceros, verde para presupuestos y naranja para
reparaciones, siempre con texto. Pulsa un dia para consultar cliente, obra,
ubicacion y observaciones, o **Ver todo el mes**. Puedes filtrar tipo y buscar
cliente, obra o ubicacion. El contador distingue registros de fechas: puedes
haber ido a varias obras un mismo dia.

En **Tipo -> Alucarpin**, el desplegable **Trabajo** ofrece oficina
(presupuestos y facturacion), tomar medidas/visitar una obra, preparar material
y herramientas, compras/recoger material y **Otros** con descripcion libre.
La fecha registra una actividad interna realizada, no una obra a cobrar.
Aparece en Mi control y Agenda en morado, con etiqueta **Alucarpin**.
No genera ingresos, gastos automaticamente, cobros pendientes ni alarmas de ejecucion.
Cada actividad lleva su propio dia; varias actividades y una faena en la misma
fecha cuentan como un solo dia distinto. **Registrar otro dia** reutiliza la
actividad, no la fecha. Puedes editar o borrar la actividad en Mi control.
Tambien se incluye en la descarga de dias propios a Google Calendar.

Dentro de **Mi control -> Gasto de ayudantes del dia**, selecciona una fecha
y el destino de cada ayudante: **Alucarpin** para un gasto general o una obra,
presupuesto o reparacion. Tu actividad y el sitio del ayudante son independientes:
puedes estar en oficina y enviar al ayudante a otra obra. Pulsa **Guardar destino**.
Hay un solo coste por ayudante y fecha, aunque tenga varios fichajes o registres
varias actividades propias. Cambiar el destino mueve ese mismo coste, no lo duplica
en el total de empresa. Los gastos historicos equivalentes se sustituyen solo en
la visualizacion; no se borran facturas ni pagos.

La imputacion no paga la jornada ni cambia lo pagado: los pagos se gestionan
en Ayudantes. Si falta un importe registrado, se muestra una estimacion de 50 EUR
por jornada; no es un gasto pagado. Un pago parcial conserva su pendiente.
Si hay pagos duplicados se pide revisar y el total se marca incompleto.
**Resultado sin ingresos** muestra el gasto en negativo sin asignar cobros de
otras fechas a ese dia. Los destinos guardados aparecen en los gastos de la ficha
de obra. Solo el administrador puede modificar la imputacion.
En el programa Windows utiliza **Mi control -> alucarpin** y el mismo listado
de actividades. **Enviar datos / Recibir datos** las sincroniza con la app;
no hace falta registrarlas dos veces. No se crean nuevas pestanas.

No se admiten fechas futuras para fichar un dia realizado; las previsiones se
registran en Agenda. No se copian fichajes de ayudantes ni se inventan dias a
partir de la fecha general o de un rango de fechas. Se conservan todos los dias
anteriores y el boton **Registrar dia** de una obra sigue disponible.

El nuevo diario conserva los datos del lugar y la fecha de alta de cada registro,
aunque despues cambies los datos generales del trabajo. Los dias anteriores no
tienen ese sello y se indican como tales. Es un historial introducido manualmente,
no una prueba independiente de presencia fisica ni un fichaje con GPS.
Obra y dia se guardan en una transaccion; si falla, no queda solo una parte.
Si la conexion falla, reintenta sin cambiar el formulario: se reutiliza la misma
solicitud para evitar duplicados. Una fecha ya registrada en esa obra se rechaza.

En Agenda, descarga **Mis faenas propias** o **Mis faenas a terceros**. Cada archivo contiene un evento de dia completo por obra y fecha registrada, incluidos fines de semana. Una obra sin dias no genera eventos; si no hay dias para exportar, se muestra un aviso.

En Google Calendar, crea dos calendarios llamados Faenas propias y Faenas a terceros. En Configuracion -> Importar y exportar, importa cada archivo en el calendario correspondiente. Asigna un color diferente a cada calendario desde su menu de tres puntos. El archivo no puede forzar los colores de Google. La importacion es manual: no es una suscripcion ni borra o actualiza automaticamente eventos antiguos. Evita reimportar en calendarios diferentes; si necesitas reemplazar una importacion completa, hazlo en calendarios dedicados sin mezclar otros eventos.

El calendario de la app se actualiza automaticamente al guardar. Google Calendar
sigue requiriendo descargar e importar el archivo; no es una vinculacion
automatica. Las citas y recordatorios tienen una descarga aparte y no se incluyen
en los dos calendarios de jornadas. Tus dias aparecen tambien en la ficha de obra.

### Ficha de obra y exportaciones

En movil, los formularios y dialogos de Mi control se adaptan al ancho de pantalla.
**Mis trabajos** muestra cada trabajo como una ficha con etiquetas y color por
tipo, sin desplazar horizontalmente. Conserva filtros, importes, dias y acciones,
con botones tactiles. En pantallas de mas de 768 px mantiene la tabla y su
desplazamiento dentro del recuadro. La descarga CSV conserva las mismas columnas
y exporta solo los trabajos filtrados, sin las etiquetas de presentacion.

Al editar un presupuesto desde **Mi control**, cambiar cliente, fecha o estado conserva todos los importes. El campo Importe cambia solo el total final si lo modificas expresamente; no recalcula ni sobrescribe bruto, IVA, efectivo ni el desglose fiscal. El numero de presupuesto tampoco se modifica desde este editor.

En **Mi control -> Mis trabajos**, **Ver ficha** abre una consulta de cliente, obra, ubicacion, ejecucion, cobro, dias de ayudantes, dias propios de faena, gastos y cobros vinculados. Se agrupan los fichajes por ayudante y fecha. El pago mostrado es el del dia completo contigo, aunque ese dia se trabaje en otras obras; no se suma como coste de cada obra ni se calcula un beneficio ficticio.

Los datos se vinculan por identificadores, no por nombres similares. Los gastos y cobros de presupuestos se consultan por numero. Si falta un vinculo no se inventa: la ficha muestra Sin registros vinculados. Las reparaciones no tienen un vinculo directo a gastos en el modelo actual; su cobro es el estado registrado en Mi control. Un presupuesto historico Completado puede indicar cobrado sin tener movimientos independientes.

**Imprimir / guardar PDF** abre la impresion del navegador; selecciona Guardar como PDF. Se imprime la ficha completa consultada, sin botones y con las tablas adaptadas a papel. No se envia a servicios externos.

Puedes descargar CSV de trabajos, faenas, presupuestos y gastos filtrados en Mi control, y de fichajes, desglose de dias y liquidaciones en Ayudantes. Solo se exportan las filas visibles con los filtros actuales, sin botones de acciones. La ficha permite descargar sus dias/ayudantes, gastos y cobros por separado. Los CSV llevan separador punto y coma y codificacion UTF-8 para Excel; los textos con apariencia de formulas se exportan como texto. Las exportaciones son consultas, no modifican registros.

## 3. Programa de escritorio

### Abrir el programa

Usa siempre esta copia actualizada:

`C:\Users\AlucarpinSamitier\Desktop\EmpresaPython\dist\AlucarpinSamitier.exe`

No abras copias antiguas ni accesos directos que apunten a otra carpeta.

### Jornadas y pagos de ayudantes

En el registro diario puedes consultar todos los sitios visitados, pero se cuenta
**una sola jornada por ayudante y fecha**, de 50 euros por defecto. Los pagos y
gastos historicos existentes conservan su importe. No se reparte ni multiplica
el coste por cada faena.

Selecciona el dia para guardar su pago. El campo **Total abonado del dia**
es el total ya pagado: si habias abonado 20 euros y completas la jornada,
introduce 50, no 30 ni otro pago de 50 a sumar. El pendiente se calcula sobre
ese dia. El resumen del ayudante no crea un segundo pago por sus jornadas.

Con conexion configurada, guardar un pago diario comprueba el valor de la app
y actualiza ambos lados. Sin conexion configurada, se guarda solo en el PC
y se avisa de que falta enviarlo con **ENVIAR DATOS LOCALES A LA APP**.
Los errores de conexion no se presentan como pagos sincronizados.

Un pago editado sin conexion conserva su valor anterior para comprobarlo al
enviar. Si la app ha cambiado ese pago, el envio se bloquea para revisarlo;
recibir datos tampoco borra pagos pendientes del PC. Los pendientes antiguos
sin esa referencia requieren revision si difieren de la app.
Los pagos duplicados se muestran como **Revisar** y no se suman ni borran
automaticamente. Estas protecciones afectan a los pagos diarios de ayudantes,
no son una resolucion automatica de conflictos de todas las tablas.

### Recibir datos de la web

El boton **ACTUALIZAR DATOS DE LA APP** descarga datos desde Supabase al programa.

Tambien se realiza una recepcion automatica al iniciar el programa. No hace un
envio general de datos locales. Antes de descargar, si hay decisiones de
conflictos solicitadas desde la web, el PC las comprueba y aplica; conservar la
version del escritorio puede actualizar ese registro en la app.

El resultado esperado puede mostrar:

- Ayudantes: 2.
- Fichajes: 6.
- Liquidaciones: 1.
- Faenas: 5.
- Presupuestos: 2.

Despues de recibir datos, abre **CENTRO DE CONTROL** para revisar las tablas.

### Enviar cambios del programa

El boton **ENVIAR DATOS LOCALES A LA APP** sube a Supabase los cambios hechos en el programa de escritorio.

Usalo solamente cuando quieras publicar cambios locales en la web. Este envio es manual para evitar sobrescrituras accidentales.

### Elegir que version conservar en un conflicto

1. En la web, entra como administrador y abre **Menu → Configuracion →
   Conflictos de sincronizacion**. Compara **Ultima version comun**,
   **Escritorio** y **App**.
2. Pulsa **Conservar version del escritorio** o **Conservar version de la app**
   y confirma solo si reconoces los datos. Cancelar no registra la eleccion.
3. **Decision registrada** significa que el PC aun debe aplicarla: los datos
   no cambian y el conflicto sigue pendiente. Puedes cambiar la decision antes
   de que se aplique.
4. En el PC actualizado y con conexion, pulsa **ACTUALIZAR DATOS DE LA APP**.
   La recepcion automatica al iniciar el programa tambien procesa estas
   decisiones. El PC comprueba que ambas versiones sigan siendo las revisadas,
   aplica la elegida y cierra el conflicto.
5. En la web, pulsa **Actualizar conflictos**. Si se ha aplicado correctamente,
   ese conflicto ya no aparece entre los pendientes; su resolucion se conserva
   en el historial.

Si los datos cambiaron despues de registrar el conflicto, la sincronizacion
se bloquea y lo mantiene pendiente para no sobrescribir esos cambios. Revisa
el aviso del PC y los datos actuales; no consideres resuelto un caso solo
porque la web muestre una decision registrada. **Actualizar conflictos**
recarga la lista, pero no aplica decisiones ni renueva las versiones guardadas.

Fichajes, ayudantes, eliminaciones de faenas y cambios de numero de presupuesto
requieren revision manual: sus botones de eleccion no estan disponibles. Sin
un identificador remoto valido tampoco se puede elegir la version de la app,
salvo una eliminacion admitida. La eleccion conserva una version completa,
no mezcla campos. El escritorio mantiene su acceso **REVISAR CONFLICTOS** para
los tipos de resolucion que admite.

### Centro de control

Desde **CENTRO DE CONTROL** puedes revisar:

- Faenas.
- Presupuestos.
- Fichajes.
- Gastos.
- Pagos y liquidaciones.

Tras una recepcion, si alguna ventana estaba abierta, sus tablas se actualizan.

### Remates vinculados a obras

En **Remates**, elige tipo de faena, cliente y una obra existente del catalogo antes de guardar. Las referencias distinguen faenas, presupuestos y reparaciones, aunque compartan nombre o numero interno.

Los remates anteriores permanecen como **Sin vincular**. Para asignar uno, selecciona su obra en **Nuevo remate**, pulsa **Vincular** en la fila y confirma el destino. **Cambiar vinculo** permite corregir una asignacion. Solo cambia el vinculo: medidas, pieza, color, cantidad y observaciones se conservan. No se asignan automaticamente por nombres parecidos.

Los filtros, PDF y WhatsApp separan cada referencia y los grupos antiguos sin vinculo. Si se renombra una obra, sus remates vinculados muestran el nombre actual. La **ficha de obra** incluye sus remates y permite imprimirlos o exportarlos a CSV. Las obras con remates vinculados no se pueden borrar.

El tipo **Vierteaguas** guarda las cotas **A** (horizontal), **B** (vertical) y **C** (inclinada) del croquis, además de la largura de la pieza. Introduce las medidas directamente: no se calculan ángulos ni pliegues.

Los perfiles **Esquinero** y **Remate techo** guardan cuatro cotas (**A-D**); **Remate techo 2** guarda dos (**A-B**). La largura sigue siendo la longitud de la pieza, separada de las medidas del perfil.

### Copia completa y comprobacion de restauracion

En **Menu → Configuracion → Copias de seguridad**, elige el contenido, pulsa **Descargar copia de seguridad** y confirma. **Todos los datos de la app** es la opcion recomendada: respalda todos los objetos y tablas del esquema `public`, incluidos usuarios, movimientos economicos, agenda, obras, remates y vinculos, sin los esquemas internos de Supabase. **Base completa** conserva tambien esos esquemas y requiere sus extensiones para restaurarse (por ejemplo, `supabase_vault` no existe en PostgreSQL estandar). En SQLite ambas opciones contienen toda la base.

Guarda el ZIP en un lugar privado fuera del servidor y del repositorio. Contiene datos personales, movimientos economicos y hashes de contrasenas. No lo envies por WhatsApp ni lo publiques. El archivo no esta cifrado: usa almacenamiento privado cifrado. No sustituye a copias automaticas.

La copia incluye un manifiesto con alcance, fecha UTC, SHA-256, tablas, columnas, recuentos y huellas del contenido. SQLite utiliza una instantanea nativa, incluidos datos pendientes de volcar desde WAL. PostgreSQL usa `pg_dump` nativo y una instantanea compartida con el inventario; requiere acceso directo compatible con snapshots, no un pool en modo transaccion. Si falla la base o el respaldo, aparece un error: nunca se descarga otra base como alternativa.

El ZIP no incluye archivos externos, configuracion del servidor, secretos de conexion ni roles globales de PostgreSQL. Guarda por separado la configuracion necesaria para una recuperacion completa del servicio. PostgreSQL requiere herramientas cliente compatibles con la version del servidor; Docker las instala. La descarga web admite bases de hasta 256 MB y no guarda copias permanentes en Render.

**Comprobar un ZIP propio y confiable**, desde la carpeta del programa:

```powershell
# SQLite: el destino debe ser un archivo nuevo que no exista.
& '.\.venv\Scripts\python.exe' respaldo.py 'C:\CopiasPrivadas\alucarpin-sqlite.zip' --destino-sqlite 'C:\CopiasPrivadas\prueba-restaurada.sqlite' --confirmar-copia-confiable

# PostgreSQL: configura RESTAURACION_DATABASE_URL con una base NUEVA, VACIA y separada.
# No pongas credenciales en el comando ni utilices DATABASE_URL de produccion.
& '.\.venv\Scripts\python.exe' respaldo.py 'C:\CopiasPrivadas\alucarpin-postgresql.zip' --destino-postgres-env RESTAURACION_DATABASE_URL --confirmar-copia-confiable
```

El verificador rechaza destinos existentes en SQLite y destinos con tablas, funciones o tipos propios en PostgreSQL. La copia de la app recrea el esquema `public` vacio del destino. PostgreSQL restaura en una transaccion, sin propietarios ni permisos originales: deben configurarse para el entorno de recuperacion. Un dump puede ejecutar codigo; solo verifica copias propias. No se permite restaurar desde la web.

**RESTAURACION VERIFICADA** significa que se ha restaurado en el destino separado y comparado el contenido de todas las tablas con el inventario; en SQLite tambien se comparan el esquema y la integridad. Los problemas de claves foraneas ya existentes se conservan y se avisan, no se corrigen silenciosamente. Una mera descarga o un SHA-256 correcto no prueba que se pueda restaurar. Si falla la comparacion PostgreSQL, no uses la base de prueba como recuperacion; permanece separada para investigar.

Conserva varias copias fechadas y prueba una restauracion periodicamente. No borres ni sustituyas la base de produccion como parte de esta comprobacion.

### Añadir una copia diaria a este PC (Windows)

La app sigue usando Supabase como hasta ahora. La tarea local descarga una copia adicional de la app y crea una copia consistente de solo lectura de la base del escritorio; no mueve datos ni cambia las bases activas.

1. Enciende el PC y abre sesión en Windows con internet.
2. Abre la carpeta de Alucarpin y ejecuta **Configurar copias diarias.bat**. Si Windows indica que no puede registrar la tarea, vuelve a abrirlo con el botón derecho → **Ejecutar como administrador** y acepta el aviso usando la misma cuenta de Windows.
3. Escribe tu usuario de administrador y contraseña de Alucarpin en esa ventana. La contraseña no se muestra, no se guarda en un archivo y no la envíes por chat.
4. El instalador descarga y comprueba una copia inicial de la app, y crea una tarea de Windows a las 21:00 y cinco minutos después de iniciar sesión. Las ejecuciones diarias guardan por separado la copia de la app y una copia de solo lectura de `Desktop\EmpresaPython\dist\empresa.db`. Si una ejecución falla, Windows vuelve a intentarla hasta tres veces, con 15 minutos entre intentos. Si el equipo estaba apagado, intenta ponerse al día al volver a iniciar sesión. Debe estar abierta la sesión de Windows para ejecutarse.

Los ZIP se guardan en `%USERPROFILE%\AlucarpinCopias`; el acceso de Alucarpin se conserva en el Administrador de credenciales de Windows. Se conservan hasta 30 copias de cada tipo y se borra la más antigua solo después de guardar una nueva válida. La copia del escritorio requiere que exista `empresa.db` en la ruta indicada; si falta, se registra el error y aun así se intenta descargar la copia de la app. `copias_diarias.log` muestra ejecuciones y errores: el configurador diferencia si Alucarpin rechazó el usuario o la contraseña o si falló la sesión al descargar. No almacenes ni sincronices estos ZIP en una carpeta compartida: incluyen datos personales y hashes de contraseñas. Esta copia local no reemplaza las copias nativas de Supabase ni protege por sí sola contra la pérdida o avería del mismo PC.

Para quitar la tarea, en **Programador de tareas de Windows → Biblioteca del Programador de tareas**, elimina **Alucarpin - copia diaria**. Luego borra la credencial **AlucarpinAppCopiaDiaria** desde **Administrador de credenciales → Credenciales de Windows**. Las copias ZIP se pueden conservar o borrar manualmente.

### Copia cifrada en OneDrive

Para mantener una segunda copia fuera de este PC, ejecuta **Configurar copia cifrada OneDrive.bat**. La herramienta guarda la frase de cifrado en el Administrador de credenciales de Windows y cifra la copia de la app disponible en `%OneDrive%\AlucarpinCopias`. La tarea diaria local añade allí los respaldos cifrados de la app y del escritorio, conservando hasta 30 de cada tipo. Los ZIP sin cifrar permanecen solo en `%USERPROFILE%\AlucarpinCopias`.

El mensaje de la tarea confirma la validación en la **carpeta local**, no la subida. Para comprobar una fecha concreta, busca el nombre completo del `.zip.enc` en OneDrive web y comprueba que está en `AlucarpinCopias`. Que aparezca allí no prueba que se pueda restaurar: para comprobarlo, usa el procedimiento de recuperación que se indica a continuación.

La frase debe tener al menos 16 caracteres. Anótala y guárdala en un lugar privado distinto de este PC: no se puede recuperar desde OneDrive ni desde el Administrador de credenciales si pierdes el equipo. No la envíes por chat. Sin la frase no se pueden descifrar las copias en la nube.

Para recuperar una copia en otro equipo, descarga el archivo `.zip.enc`, instala la dependencia local ejecutando `python -m pip install -r requirements-copias.txt` y descífralo con `python copias_diarias.py --descifrar "C:\ruta\copia.zip.enc" --destino "C:\ruta\copia.zip"`. Escribe la frase cuando la solicite. El ZIP resultante se valida; el descifrado crea un archivo nuevo y no sobrescribe destinos existentes.

Las copias de la app (`alucarpin-aplicacion-...`) se comprueban con el procedimiento anterior, siempre en una base PostgreSQL nueva y separada, nunca en producción. Las copias del escritorio (`alucarpin-escritorio-...`) contienen `empresa.db` de SQLite y su manifiesto: su integridad se comprueba al descifrarlas. Extráelas en una carpeta privada nueva para revisar la recuperación, sin sustituir la base activa del escritorio. Este segundo formato no se restaura con el verificador PostgreSQL anterior.

## 4. Flujo diario recomendado

### Si trabajas desde la web

1. Entra en la web.
2. Crea o edita faenas y presupuestos.
3. Abre el programa de escritorio.
4. Pulsa **ACTUALIZAR DATOS DE LA APP** si necesitas tener esos cambios en el programa.
5. Revisa los datos en **CENTRO DE CONTROL**.

### Si trabajas desde el programa

1. Abre el programa.
2. Deja que haga la recepcion inicial o pulsa **ACTUALIZAR DATOS DE LA APP**.
3. Haz tus cambios locales.
4. Pulsa **ENVIAR DATOS LOCALES A LA APP**.
5. Comprueba los cambios en la web.

## 5. Botones importantes

| Boton | Accion |
|---|---|
| **ACTUALIZAR DATOS DE LA APP** | Recibe datos de Supabase en el programa |
| **ENVIAR DATOS LOCALES A LA APP** | Envia cambios del programa a Supabase |
| **Editar** | Carga un registro para modificarlo |
| **Cancelar edicion** | Abandona la edicion sin guardar |
| **Borrar** | Elimina un registro despues de confirmar |
| **Exportar CSV** | Descarga las filas visibles de una tabla web |

## 6. Errores habituales

### La web parece no responder

Espera unos segundos. Render puede estar despertando el servicio. Despues recarga la pagina.

### No aparecen cambios en el programa

1. Comprueba que has pulsado **ACTUALIZAR DATOS DE LA APP**.
2. Espera a que termine el mensaje de sincronizacion.
3. Abre o actualiza **CENTRO DE CONTROL**.
4. Comprueba que estas usando el `.exe` de la carpeta `dist`.

### No aparecen cambios de escritorio en la web

1. Comprueba que el cambio se guardo localmente.
2. Pulsa **ENVIAR DATOS LOCALES A LA APP**.
3. Recarga la web con `Ctrl + F5` si ves datos antiguos.

### No se debe pulsar el boton equivocado

- Para descargar datos: **ACTUALIZAR DATOS DE LA APP**.
- Para subir datos: **ENVIAR DATOS LOCALES A LA APP**.

### El programa muestra una version antigua

Cierra todas las copias abiertas y abre:

`C:\Users\AlucarpinSamitier\Desktop\EmpresaPython\dist\AlucarpinSamitier.exe`

## 7. Recomendaciones de seguridad

- No compartas contrasenas.
- No borres manualmente `empresa.db`.
- No pulses el envio local si solo querias recibir datos.
- Antes de borrar una faena o presupuesto, revisa la confirmacion.
- Si hay cambios simultaneos en web y escritorio, sincroniza primero y trabaja despues en un solo lugar.
- Mantén una copia de seguridad de los datos importantes.

## 8. Comprobacion rapida del sistema

El sistema esta funcionando correctamente cuando:

- La web muestra faenas y presupuestos.
- El programa recibe datos sin errores.
- Las cantidades de la web y del programa coinciden.
- Los cambios enviados desde el programa aparecen en la web.
- Las exportaciones CSV se abren correctamente en Excel.
