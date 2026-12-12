# API - Especificación de Endpoints (CRUD Completo)

## Remates vinculados (administrador)

- `GET /remates`: incluye `obra_catalogo` (`faena:ID`, `presupuesto:ID`, `reparacion:ID`) o `null` para historicos sin vinculo. Los nombres y el origen de los vinculados se resuelven desde su obra actual. Se mantienen los filtros exactos `origen`, `cliente` y `obra`.
- `POST /remates`: requiere `obra_catalogo` de `/catalogo-obras` ademas de los campos del remate. El servidor valida la existencia y compatibilidad con `origen` (`tercero` para faenas, `propia` para presupuestos/reparaciones), y obtiene cliente, obra y `origen_id` del destino. Falta de referencia, destino inexistente o tipo incompatible: 400, sin insertar.
- `PATCH /remates/{id}/vinculacion`, cuerpo `{"obra_catalogo":"faena:25"}`: asigna o corrige el destino, sin modificar campos del remate ni movimientos economicos. Devuelve `id` y `obra_catalogo`; remate inexistente: 404; destino invalido: 400.
- `DELETE /remates/{id}`: elimina tambien su vinculo. Los destinos con remates vinculados quedan protegidos contra borrado.
- `GET /obras/{origen}/{id}` incluye `remates`, filtrados por referencia exacta; `propio` corresponde a `reparacion`. No incluye historicos por coincidencia de nombres.

El inicio crea `remates_vinculos` con claves foraneas y exactamente un destino por remate. No interpreta ni migra automaticamente el antiguo `origen_id`, que no distingue presupuestos y reparaciones.

## Copias de seguridad (administrador)

`GET /copias-seguridad?alcance=aplicacion|completa` devuelve `application/zip`, `Content-Disposition: attachment`, `Cache-Control: no-store`, `X-Alucarpin-Motor` (`sqlite` o `postgresql`) y `X-Alucarpin-Alcance`. Por defecto `aplicacion` respalda todos los objetos y datos del esquema `public`, sin esquemas internos de Supabase. `completa` respalda toda la base y requiere sus extensiones compatibles para restaurar. En SQLite ambas opciones contienen toda la base. Incluye `base.sqlite` o `base.dump` y `manifiesto.json` version 1 con `alcance_copia`, SHA-256 del archivo, tamano, fecha UTC y huellas del contenido por tabla. Usa la base configurada, sin fallback. Es una descarga manual, no una copia almacenada ni un servicio de copias automaticas.

SQLite se respalda con `Connection.backup`; PostgreSQL con `pg_dump --format=custom` (y `--schema=public` para `aplicacion`) y un snapshot de transaccion `REPEATABLE READ READ ONLY` compartido con el inventario del mismo alcance. Fallos de acceso, herramientas ausentes, incompatibilidad o limites: 503 con detalle sin credenciales. Alcance invalido: 422. Limite web: 256 MB de archivo nativo. El ZIP contiene datos privados y hashes de usuarios: debe almacenarse fuera del repositorio, en ubicacion privada cifrada.

No hay ruta de restauracion. `respaldo.py` restaura copias confiables solo en destinos separados y compara inventarios; no sustituye automaticamente produccion. PostgreSQL no incluye roles globales ni secretos del servidor; la comprobacion restaura sin propietarios ni ACL originales.

Si `DATABASE_URL` esta configurada, una conexion PostgreSQL fallida produce 503 y el inicio falla explicitamente. Nunca se abre SQLite como sustituto. Sin `DATABASE_URL`, se mantiene el modo SQLite explicito.

## Historial de conflictos de sincronizacion (administrador)

`GET /conflictos-sincronizacion?estado=pendiente|resuelto|todos` lista el historial; `estado` es opcional y por defecto `pendiente`. Cada elemento incluye el tipo e identificadores del registro, la ultima version comun, las versiones de escritorio y app, el estado, la decision solicitada desde la web y los datos de resolucion. Solo los administradores pueden consultar o registrar conflictos.

`POST /conflictos-sincronizacion` recibe `tipo_registro`, `id_local`, `version_escritorio` y `version_app`; `id_remoto` y `base_comun` son opcionales. Los tipos admitidos son `faena`, `presupuesto`, `gasto_faena`, `gasto_presupuesto`, `pago_faena`, `pago_ingreso`, `pago_gasto`, `pago_jornada`, `liquidacion`, `jornada_faena`, `trabajo_propio`, `cita_agenda`, `seguimiento_agenda`, `fichaje` y `ayudante`. Los conflictos de gasto requieren `id_remoto`. Devuelve 201; otro conflicto pendiente del mismo tipo e identificador local devuelve 409; una base no disponible devuelve 503. Registrar el historial no modifica el registro de negocio.

`POST /conflictos-sincronizacion/{conflicto_id}/resolver` recibe `{"opcion":"escritorio"|"app"}` y devuelve 202 al guardar la decision solicitada. No modifica el registro de negocio ni marca el conflicto como resuelto. El programa de escritorio aplica la decision a su SQLite y PostgreSQL durante la siguiente sincronizacion; solo entonces el historial pasa a `resuelto`. Si el conflicto se ha cerrado devuelve 409; si no existe, 404; y no se admiten solicitudes web para `fichaje`, `ayudante`, borrado de faena, cambio del numero de presupuesto o version de app sin identificador remoto (409). La decision puede cambiarse mientras el conflicto siga pendiente. La resolucion se limita a versiones de escritorio o app; la combinacion editada no esta habilitada.

SQLite crea y actualiza la tabla al iniciar la API. PostgreSQL requiere aplicar manualmente [`migracion_conflictos_sincronizacion.sql`](migracion_conflictos_sincronizacion.sql) antes de desplegar esta version; esta migracion no se ejecuta automaticamente.

## Base URL
```
https://alucarpin-app.onrender.com
```

## Autenticación
Todos los endpoints requieren header:
```
Authorization: Bearer {token}
```

Obtener token:
```http
POST /login
Content-Type: application/json

{
  "usuario": "administrador",
  "password": "AluCarpin2024"
}

Response 200:
{
  "token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
  "usuario": "administrador",
  "rol": "admin",
  "ayudante_id": null
}
```

---

## 🆕 ENDPOINTS NUEVOS - FAENAS

### GET /faenas
Listar todas las faenas.

**Autenticación:** Requerida (admin)

**Ejemplo:**
```bash
curl -H "Authorization: Bearer TOKEN" \
  https://alucarpin-app.onrender.com/faenas
```

**Response 200:**
```json
[
  {
    "id": 1,
    "cliente": "CRISTALERIA JACA",
    "obra": "Reparación puertas",
    "fecha": "2026-09-11",
    "ubicacion": "Calle Principal 5",
    "poblacion": "Barcelona",
    "precio": 500.00,
    "importe_acordado": 650.00,
    "importe_total_obra": 650.00,
    "importe_cobrado": 200.00,
    "parte_terceros": 0.00,
    "pendiente_cobro": 450.00,
    "estado_cobro": "No cobrado",
    "ayudantes": "Sí"
  },
  {
    "id": 2,
    "cliente": "SALVADOR DE GUARDIOLA",
    "obra": "Cristalería comercial",
    "fecha": "2026-09-10",
    "ubicacion": "Centro comercial",
    "poblacion": "Terrassa",
    "precio": 1200.00,
    "importe_acordado": null,
    "importe_total_obra": 1200.00,
    "importe_cobrado": 0.00,
    "parte_terceros": 0.00,
    "pendiente_cobro": 1200.00,
    "estado_cobro": "No cobrado",
    "ayudantes": "Sí"
  }
]
```

---

### POST /faenas
Crear nueva faena.

**Autenticación:** Requerida (admin)

**Body (application/json):**
```json
{
  "cliente": "NUEVO CLIENTE",
  "obra": "Descripción del trabajo",
  "fecha": "2026-09-15",
  "ubicacion": "Dirección completa",
  "poblacion": "Población",
  "precio": 750.50,
  "importe_acordado": 900.00,
  "ayudantes": "Sí"
}
```

**Campos:**
- `cliente` (string, requerido): Nombre del cliente
- `obra` (string, opcional): Descripción del trabajo
- `fecha` (date, opcional): YYYY-MM-DD
- `ubicacion` (string, opcional): Dirección
- `poblacion` (string, opcional): Municipio
- `precio` (float, ≥0, opcional): Precio en €
- `importe_acordado` (número, opcional o null): Total acordado con IVA incluido, máximo dos decimales. No registra cobros.
- `ayudantes` (string, opcional): Sí/No

**Ejemplo:**
```bash
curl -X POST \
  -H "Authorization: Bearer TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "cliente": "JACA",
    "obra": "Cristalería nueva",
    "fecha": "2026-09-15",
    "ubicacion": "Calle 1",
    "poblacion": "Barcelona",
    "precio": 500,
    "importe_acordado": 900,
    "ayudantes": "Sí"
  }' \
  https://alucarpin-app.onrender.com/faenas
```

**Response 201 (Created):**
```json
{
  "id": 15,
  "cliente": "JACA",
  "obra": "Cristalería nueva",
  "fecha": "2026-09-15",
  "ubicacion": "Calle 1",
  "poblacion": "Barcelona",
  "precio": 500.00,
  "importe_acordado": 900.00,
  "ayudantes": "Sí"
}
```

**Response 400 (Bad Request):**
```json
{
  "detail": "El cliente es requerido"
}
```

---

### PATCH /faenas/{id}
Editar faena existente.

**Autenticación:** Requerida (admin)

**URL:** `/faenas/15`

**Body (application/json):**
Solo los campos a actualizar:
```json
{
  "precio": 600.00,
  "importe_acordado": 900.00,
  "estado": "En progreso"
}
```

**Ejemplo:**
```bash
curl -X PATCH \
  -H "Authorization: Bearer TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"precio": 600.00, "importe_acordado": 900.00}' \
  https://alucarpin-app.onrender.com/faenas/15
```

**Response 200:**
```json
{
  "id": 15,
  "cliente": "JACA",
  "obra": "Cristalería nueva",
  "fecha": "2026-09-15",
  "ubicacion": "Calle 1",
  "poblacion": "Barcelona",
  "precio": 600.00,
  "importe_acordado": 900.00,
  "ayudantes": "Sí"
}
```

**Response 404 (Not Found):**
```json
{
  "detail": "Faena no encontrada"
}
```

---

### POST /faenas/{id}/cobros
Registrar el cobro total del saldo pendiente actual como un movimiento real en `pagos_faenas`.

**Autenticación:** Requerida (admin)

**Body (application/json):**
```json
{
  "fecha": "2026-11-03",
  "importe_iva": 400.00,
  "importe_b": 50.00,
  "forma_pago": "Transferencia",
  "beneficiario": ""
}
```

Los importes deben tener como máximo dos decimales, ser no negativos y sumar
exactamente el saldo pendiente. `observaciones` es opcional. Responde 201 con el
movimiento y el saldo actualizado; 400 si la suma no coincide, 404 si no existe
la faena y 409 si ya no tiene saldo pendiente. Guardar o editar
`importe_acordado` no crea por sí mismo un cobro.

```json
{
  "pago": {
    "id": 8,
    "faena_id": 15,
    "fecha": "2026-11-03",
    "importe_iva": 400.00,
    "importe_b": 50.00,
    "forma_pago": "Transferencia",
    "beneficiario": ""
  },
  "importe_cobrado": 450.00,
  "pendiente_cobro": 0.00,
  "estado_cobro": "Cobrado"
}
```

---

### DELETE /faenas/{id}
Borrar faena.

**Autenticación:** Requerida (admin)

**URL:** `/faenas/15`

**Ejemplo:**
```bash
curl -X DELETE \
  -H "Authorization: Bearer TOKEN" \
  https://alucarpin-app.onrender.com/faenas/15
```

**Response 200:**
```json
{
  "eliminado": true,
  "id": 15
}
```

**Response 404 (Not Found):**
```json
{
  "detail": "Faena no encontrada"
}
```

---

## 🆕 ENDPOINTS NUEVOS - PRESUPUESTOS

### GET /presupuestos
Listar presupuestos con búsqueda opcional.

**Autenticación:** Requerida (usuario)

**Query Parameters:**
- `q` (string, opcional): Buscar por cliente o número presupuesto

**Ejemplo:**
```bash
curl -H "Authorization: Bearer TOKEN" \
  'https://alucarpin-app.onrender.com/presupuestos?q=JACA'
```

**Response 200:**
```json
[
  {
    "id": 1,
    "cliente": "CRISTALERIA JACA",
    "num_presupuesto": "2026-001",
    "fecha": "2026-09-11",
    "bruto": 1000.00,
    "iva": 210.00,
    "total_iva": 1210.00,
    "presupuesto_iva": 1210.00,
    "efectivo": 0.00,
    "estado": "Presupuesto",
    "presupuesto_final": 1210.00
  }
]
```

---

### POST /presupuestos
Crear nuevo presupuesto.

**Autenticación:** Requerida (admin)

**Body (application/json):**
```json
{
  "cliente": "NUEVO CLIENTE",
  "num_presupuesto": "2026-005",
  "fecha": "2026-09-15",
  "bruto": 1500.00,
  "iva": 315.00,
  "total_iva": 1815.00,
  "presupuesto_iva": 1815.00,
  "efectivo": 0.00,
  "estado": "Presupuesto",
  "presupuesto_final": 1815.00
}
```

**Campos:**
- `cliente` (string, requerido)
- `num_presupuesto` (string, opcional, único): Número identificador
- `fecha` (date, opcional): YYYY-MM-DD
- `bruto` (float, ≥0, opcional): Base sin IVA
- `iva` (float, ≥0, opcional): Cantidad de IVA
- `total_iva` (float, ≥0, opcional): Total con IVA
- `presupuesto_iva` (float, ≥0, opcional): Presupuesto cliente
- `efectivo` (float, ≥0, opcional): Pagado en efectivo
- `estado` (string, opcional): "Presupuesto", "Aceptado", "Rechazado", etc.
- `presupuesto_final` (float, ≥0, opcional): Importe final

**Ejemplo:**
```bash
curl -X POST \
  -H "Authorization: Bearer TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "cliente": "JACA",
    "num_presupuesto": "2026-005",
    "fecha": "2026-09-15",
    "bruto": 2000,
    "iva": 420,
    "total_iva": 2420,
    "presupuesto_iva": 2420,
    "efectivo": 0,
    "estado": "Presupuesto",
    "presupuesto_final": 2420
  }' \
  https://alucarpin-app.onrender.com/presupuestos
```

**Response 201 (Created):**
```json
{
  "id": 8,
  "cliente": "JACA",
  "num_presupuesto": "2026-005",
  "fecha": "2026-09-15",
  "bruto": 2000.00,
  "iva": 420.00,
  "total_iva": 2420.00,
  "presupuesto_iva": 2420.00,
  "efectivo": 0.00,
  "estado": "Presupuesto",
  "presupuesto_final": 2420.00
}
```

---

### PATCH /presupuestos/{id}
Editar presupuesto.

**Autenticación:** Requerida (admin)

**URL:** `/presupuestos/8`

**Body (application/json):**
```json
{
  "estado": "Aceptado",
  "presupuesto_final": 2300.00
}
```

**Ejemplo:**
```bash
curl -X PATCH \
  -H "Authorization: Bearer TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"estado": "Aceptado"}' \
  https://alucarpin-app.onrender.com/presupuestos/8
```

**Response 200:**
```json
{
  "id": 8,
  "cliente": "JACA",
  "num_presupuesto": "2026-005",
  "fecha": "2026-09-15",
  "bruto": 2000.00,
  "iva": 420.00,
  "total_iva": 2420.00,
  "presupuesto_iva": 2420.00,
  "efectivo": 0.00,
  "estado": "Aceptado",
  "presupuesto_final": 2420.00
}
```

---

### DELETE /presupuestos/{id}
Borrar presupuesto.

**Autenticación:** Requerida (admin)

**URL:** `/presupuestos/8`

**Ejemplo:**
```bash
curl -X DELETE \
  -H "Authorization: Bearer TOKEN" \
  https://alucarpin-app.onrender.com/presupuestos/8
```

**Response 200:**
```json
{
  "eliminado": true,
  "id": 8
}
```

---

## Fichajes, pagos y validacion

### Panel principal

`GET /panel-resumen` requiere administrador. Devuelve `fecha`, `trabajos` (pendientes y vencidos), `cobros` (numero de pendientes, importe_pendiente y sin_importe), `ayudantes` (jornadas, pagadas, parciales, pendientes, revision, sin_registro e importe_pendiente_registrado), y `agenda` (hasta, total, vencidos y hasta ocho avisos).

Los dias de ayudantes se cuentan por persona y fecha hasta hoy, usando la misma resolucion diaria que Pagos. No se asigna importe a jornadas sin registro ni se suman conflictos o liquidaciones. La agenda incluye notas/citas pendientes vencidas y hasta hoy + 7 dias, ordenadas por fecha/hora. Los cobros y la ejecucion usan las fuentes existentes de Alarmas y Mi control. Los errores de consulta se propagan: no devuelven un resumen vacio con apariencia de exito.

### Ficha de obra

`GET /obras/{origen}/{id}` requiere administrador; origen es propio, faena o presupuesto. Devuelve `obra`, `resumen`, `jornadas_ayudantes`, `dias_obra`, `gastos` y `cobros`. Un destino inexistente devuelve 404 y un origen no admitido 422.

Los fichajes se vinculan por trabajo_propio_id/faena_id_vinculada/presupuesto_id. Cada ayudante/fecha se cuenta una vez. El pago se resuelve con todos los fichajes de esa persona/fecha, incluso de otras obras, y se indica como importe del dia completo, nunca agregado como coste de la obra. Los gastos y cobros utilizan faena_id o num_presupuesto; no se asignan por similitud de nombre. Reparaciones no tienen gastos vinculados en el modelo actual, y Cobrado se representa como estado, con id null, no como movimiento independiente inventado. No se modifica ningun registro.

CSV e impresion se generan localmente en el navegador usando la consulta ya mostrada. Las exportaciones de tablas conservan filtros y omiten acciones; los textos con prefijos de formula se neutralizan y las comillas/separadores se escapan.

```http
GET    /ayudantes/{id}/fichajes
POST   /fichajes
PATCH  /fichajes/{id}
DELETE /fichajes/{id}
PATCH  /fichajes/{id}/pago
GET    /fichajes/{id}/pago
GET    /ayudantes/{id}/jornadas-pago?desde=YYYY-MM-DD&hasta=YYYY-MM-DD
PATCH  /fichajes/{id}/validacion
```

`GET /ayudantes/{id}/fichajes` devuelve `estado_revision` de cada fichaje, independiente de `pagado`, para que Mi control conserve el estado de validacion al recargar.

Al crear un fichaje como ayudante sin `obra_catalogo`, los datos se guardan manualmente con el tipo declarado y `estado_revision = 'Pendiente de revisar'`; los IDs de destino y `num_presupuesto` quedan vacios. No se generan faenas, presupuestos ni reparaciones nuevos. El administrador mantiene la creacion de destinos provisionales cuando registra sin referencia. El pago de la jornada se guarda en `pagos_jornadas` y no depende de la validacion contable.

El pago corresponde a una fecha y ayudante, incluidos fines de semana. El endpoint de jornadas devuelve una fila por fecha con `id` representativo, `fecha`, `obra`, `fichajes_ids`, `pago`, `revision` y `pagos_existentes`. Consultar o modificar el pago desde cualquier fichaje de esa fecha resuelve el mismo pago. Se conserva el identificador y la fecha del pago existente.

Los registros de `pagos_jornadas` son la referencia por ayudante/fecha. Si existen, `pago` y `pagos_existentes` se resuelven exclusivamente con ellos, mientras `gastos_obra` conserva los gastos asociados como desglose sin sumarlos ni tratarlos como pagos diarios duplicados. Sin pagos diarios se mantiene la consulta historica de gastos.

Varios pagos de la fuente de referencia generan `revision: true`, estado `Revisar` e importes agregados `null` (no se suman automaticamente). PATCH devuelve 409 sin modificar ninguno. Sin pago diario, un pago historico de gastos tambien bloquea PATCH con 409 para evitar duplicarlo. Los rangos invertidos devuelven 400 en jornadas y 422 al crear/modificar una liquidacion. Las liquidaciones cuentan fechas distintas confirmadas, incluyendo sabados y domingos.

### Ejecucion y cobro de obras

`GET /alarmas` incluye trabajos propios, faenas y presupuestos Aceptado o Completado, de fechas pasadas y futuras. Emite `tipo: trabajo`, `origen: propio|faena|presupuesto`, `referencia_id`, `estado_ejecucion: Pendiente|Terminado` y estado visible `Pendiente|Archivado`; si queda dinero pendiente emite tambien `tipo: cobro`. Para faenas y presupuestos devuelve `importe`, `importe_cobrado` y `pendiente_cobro`, calculados con pagos_faenas/pagos_ingresos. Los importes cero no generan cobro pendiente. Presupuesto y Rechazado quedan fuera.

`PATCH /trabajos/{id}/ejecucion?origen=propio|faena|presupuesto` recibe `{"estado":"Pendiente"}` o `{"estado":"Terminado"}` y no modifica el cobro. `origen` es propio por defecto para preservar los clientes anteriores; evita mezclar identificadores de tablas distintas. Se almacena en estados_ejecucion_trabajos, estados_ejecucion_faenas o estados_ejecucion_presupuestos, creadas idempotentemente al arrancar y definidas en `migracion_estado_ejecucion.sql`. Un id inexistente devuelve 404.

`GET /trabajos` comparte estos estados y pendientes con Alarmas; los presupuestos no aceptados tienen estado_ejecucion null. Completado historico conserva la interpretacion anterior de terminado/cobrado sin fabricar movimientos monetarios; PATCH de estado comercial conserva la ejecucion previa.

`PATCH /seguimientos/{id}/estado` recibe `{"estado":"Realizado"}` (tambien admite Pendiente y Archivado) y modifica exclusivamente el estado, conservando el resto de la nota. Todos estos endpoints requieren administrador.

`POST /seguimientos/{id}/cita` recibe el mismo cuerpo que `POST /citas` y devuelve la cita creada con HTTP 201. Crea la cita y archiva la nota en una sola transaccion, sin modificar sus demas campos. Devuelve 404 si no existe la nota y 409 si ya esta archivada; el cambio de estado condicional impide duplicar la conversion incluso con peticiones simultaneas. Si falla la insercion, el archivo se revierte. Requiere administrador.

### Calendarios de dias trabajados

`GET /jornadas-propias` lista los dias del administrador con `id`, `fecha`, `origen` (propio o presupuesto), `origen_id`, cliente, obra y ubicacion. `POST /obras/{origen}/{id}/jornadas` recibe `{"fecha":"2026-10-05"}` y crea un dia propio (201); 404 si no existe el destino y 409 si ya se registro esa obra/fecha. No modifica importes ni pagos. Startup crea `jornadas_propias` idempotentemente para SQLite/PostgreSQL. Los destinos con dias quedan protegidos contra borrado (409).

`GET /calendario-trabajos.ics?tipo=propias|terceros` exporta exclusivamente dias registrados: jornadas_propias para propias y jornadas_faenas para terceros. No utiliza fichajes ni fechas generales. Devuelve 409 si no hay dias, eventos de dia completo con fin exclusivo y UID estable por origen/obra/fecha. `GET /trabajos/{id}/calendario?origen=propio|faena|presupuesto` exporta solo las jornadas de esa obra; origen por defecto propio. `GET /calendario.ics` queda reservado a citas y recordatorios, sin trabajos. Todos requieren administrador. Los dos archivos se importan manualmente en calendarios separados de Google para asignar colores; no hay sincronizacion automatica ni colores forzados.

---

## Códigos de Respuesta HTTP

| Código | Significado |
|--------|------------|
| **200** | OK - Solicitud exitosa |
| **201** | Created - Recurso creado exitosamente |
| **400** | Bad Request - Datos inválidos |
| **401** | Unauthorized - Token inválido/expirado |
| **403** | Forbidden - Sin permisos (no admin) |
| **404** | Not Found - Recurso no existe |
| **500** | Server Error - Error interno |

---

## Ejemplo de Flujo Completo (Client JavaScript)

```javascript
// 1. Login
const loginRes = await fetch('https://alucarpin-app.onrender.com/login', {
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({
    usuario: 'administrador',
    password: 'AluCarpin2024'
  })
});
const { token } = await loginRes.json();

// 2. Crear faena
const faenaRes = await fetch('https://alucarpin-app.onrender.com/faenas', {
  method: 'POST',
  headers: {
    'Authorization': `Bearer ${token}`,
    'Content-Type': 'application/json'
  },
  body: JSON.stringify({
    cliente: 'JACA',
    obra: 'Nueva obra',
    fecha: '2026-09-15',
    precio: 500
  })
});
const faena = await faenaRes.json();
console.log('Faena creada:', faena);

// 3. Editar faena
const editRes = await fetch(`https://alucarpin-app.onrender.com/faenas/${faena.id}`, {
  method: 'PATCH',
  headers: {
    'Authorization': `Bearer ${token}`,
    'Content-Type': 'application/json'
  },
  body: JSON.stringify({
    precio: 600
  })
});
const faenaActualizada = await editRes.json();

// 4. Listar faenas
const listRes = await fetch('https://alucarpin-app.onrender.com/faenas', {
  headers: { 'Authorization': `Bearer ${token}` }
});
const faenas = await listRes.json();
console.log('Todas las faenas:', faenas);

// 5. Borrar faena
const delRes = await fetch(`https://alucarpin-app.onrender.com/faenas/${faena.id}`, {
  method: 'DELETE',
  headers: { 'Authorization': `Bearer ${token}` }
});
console.log('Faena eliminada');
```

---

## Testing con cURL

```bash
# Guardar token
TOKEN=$(curl -s -X POST \
  -H "Content-Type: application/json" \
  -d '{"usuario":"administrador","password":"AluCarpin2024"}' \
  https://alucarpin-app.onrender.com/login | jq -r '.token')

# Crear faena
curl -X POST \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "cliente": "TEST",
    "obra": "Test obra",
    "precio": 100
  }' \
  https://alucarpin-app.onrender.com/faenas

# Listar faenas
curl -H "Authorization: Bearer $TOKEN" \
  https://alucarpin-app.onrender.com/faenas | jq

# Editar faena
curl -X PATCH \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"precio": 200}' \
  https://alucarpin-app.onrender.com/faenas/1

# Borrar faena
curl -X DELETE \
  -H "Authorization: Bearer $TOKEN" \
  https://alucarpin-app.onrender.com/faenas/1
```

---

## Status: ✅ Implementado
- Fecha: 2026-09-11
- Endpoints CRUD: 6 nuevos (POST/PATCH/DELETE faenas + presupuestos)
- Validación: Python py_compile sin errores
- Documentación: Completa
## Diario del administrador

- `GET /mis-dias`: jornadas de terceros y propias, incluidos registros anteriores;
  `fecha`, `tipo`, `origen`, `origen_id`, cliente, obra, ubicacion, poblacion,
  observaciones y `creado_en`. Los registros anteriores tienen `creado_en=null`.
- `POST /registro-dia`: `solicitud_id` UUID, `fecha`, `tipo` (`faena`,
  `presupuesto`, `reparacion`). Para reutilizar obra: `origen` (`faena`,
  `presupuesto`, `propio`) y `origen_id`. Para alta nueva: cliente y obra
  obligatorios; ubicacion, poblacion, observaciones y num_presupuesto opcionales.
  Devuelve 201 con la obra y el dia vinculados y el sello de alta. Ambos endpoints
  requieren administrador, no la contraseña privada del resumen.

Una unica transaccion crea o reutiliza la obra, inserta en `jornadas_faenas` o
`jornadas_propias` y conserva el detalle historico en `diario_trabajo`, creada al
inicio en SQLite/PostgreSQL. No crea movimientos monetarios ni acepta fechas
futuras. El alta nueva queda pendiente de revisar, con importe cero. El cliente
de una obra existente se toma del servidor; los datos del dia no modifican esa
obra. El destino debe corresponder al tipo.

Repetir la misma solicitud y contenido devuelve el registro original sin nuevas
escrituras. Reutilizar el UUID con otros datos, repetir obra/fecha o crear un
presupuesto cuyo numero ya existe devuelve 409; destino inexistente, 404; datos
invalidos, 422; fallo de base de datos, 503 con rollback. Los hashes de solicitud
y el identificador del usuario no se devuelven.

## Acceso privado al resumen

`GET /panel-resumen` y `GET /resumen-economico` requieren la sesion de
administrador y `X-Resumen-Token`. El token privado se genera tras verificar
la contraseña independiente y queda ligado al propietario y al token de
login concreto. Caduca a los 300 segundos y las respuestas llevan
`Cache-Control: no-store, private`. Sin acceso privado, devuelven 403 sin cifras.

- `GET /resumen-privado/estado`: indica si hay contraseña configurada; 403 para otro administrador.
- `PUT /resumen-privado/configuracion`: `password_admin`, `password_nueva` y, si ya existe, `password_actual`. Reautentica, asigna propietario en la primera configuracion y revoca sesiones privadas. Clave nueva distinta de login, 8-128 caracteres.
- `POST /resumen-privado/abrir`: `{"password":"..."}`; devuelve `token` y `duracion_segundos`. Cinco errores bloquean durante 300 segundos (429). Sin configuracion: 409.
- `POST /resumen-privado/cerrar`: revoca `X-Resumen-Token` del usuario actual, sin cerrar la sesion de administrador.

El inicio crea exclusivamente `resumen_privado` y `sesiones_resumen_privado`
en SQLite/PostgreSQL. Guarda hashes de contraseña y token, no sus valores.
No hay recuperacion o cambio de propietario desde la API. Esta proteccion
no cambia los permisos ni los importes de los demas endpoints.

## Catalogo compartido de clientes y obras

`GET /catalogo-obras` requiere una sesion autenticada y esta disponible para administradores y ayudantes. Devuelve una lista de objetos con `referencia`, `tipo`, `id`, `cliente`, `obra`, `ubicacion`, `poblacion` y `num_presupuesto`, sin importes. El catalogo se obtiene de las faenas con obra, los presupuestos y las reparaciones existentes; no requiere una tabla ni migracion nueva.

En `POST /fichajes`, un ayudante puede enviar fecha, tipo de destino, cliente, obra, ubicacion y poblacion manualmente, sin `obra_catalogo`. Cliente y obra deben tener entre 1 y 160 caracteres tras quitar espacios externos; no se admiten nombres vacios. El fichaje queda sin vinculo, aunque su tipo sea `faena`, `presupuesto` o `reparacion`. Para compatibilidad, si se envia `obra_catalogo` (por ejemplo `faena:25`, `presupuesto:10` o `reparacion:20`), el servidor toma los datos y vinculos del registro existente. Una referencia inexistente o incompatible con el tipo devuelve HTTP 400. El tipo `pendiente` acepta cualquier referencia y se resuelve al tipo del catalogo.

En `PATCH /fichajes/{id}`, `obra_catalogo` permite seleccionar otra obra y actualiza todos los vinculos en una sola transaccion, sin tocar pagos ni otros fichajes. Cambiar el destino reinicia la revision a `Pendiente de revisar`. El administrador puede enviar `{"obra_catalogo":null}` para retirar todos los vinculos, conservando los datos descriptivos y el pago. Omitir el campo no desvincula. Un ayudante puede corregir manualmente sus fichajes sin destino; si ya hay vinculo, cambiar sus datos de destino sin referencia devuelve HTTP 409 y debe revisarlo el administrador. Desvincular o editar fichajes ajenos como ayudante devuelve HTTP 403. Fecha, tipo, cliente, obra, ubicacion y poblacion no admiten `null` explicito en la edicion. El administrador mantiene la capacidad de crear nombres mediante los endpoints administrativos existentes.
