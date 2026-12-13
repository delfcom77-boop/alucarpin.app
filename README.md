# AlucarpinSamitier - Sistema de Gestión Bidireccional

Sistema profesional de gestión empresarial con sincronización bidireccional entre aplicación de escritorio (PyQt6) y aplicación web (FastAPI + HTML/JS).

---

## 📋 Descripción General

**AlucarpinSamitier** es una solución integral que permite:

- ✅ Gestionar ayudantes, fichajes, faenas, presupuestos, gastos y pagos
- ✅ Sincronización automática entre desktop y web
- ✅ Almacenamiento centralizado en Supabase (PostgreSQL)
- ✅ Acceso desde PC (aplicación de escritorio) y navegador web
- ✅ Transacciones seguras con autenticación JWT

---

## 🏗️ Arquitectura

### Remates por obra

La web vincula los nuevos remates al catalogo de faenas, presupuestos y reparaciones por referencia exacta. Los antiguos se conservan sin asignacion automatica y pueden vincularse manualmente. Filtros, PDF, WhatsApp y ficha de obra separan destinos aunque tengan nombres iguales. La ficha permite imprimir o exportar sus remates a CSV. `remates_vinculos` se crea al iniciar la API y protege las obras vinculadas contra borrado.

### Respaldo manual verificable

Administracion → Configuracion permite descargar una copia nativa de todos los datos y objetos de la app (`public`, recomendada), o de la base completa con esquemas internos y extensiones de Supabase. Esta ultima necesita un entorno compatible, no solo PostgreSQL estandar. Ambas incluyen manifiesto SHA-256 e inventario. `respaldo.py` prueba su restauracion en una base nueva y separada y compara los datos; nunca restaura desde la web. Consulta [el procedimiento](MANUAL_USUARIO.md). No incluye archivos externos, configuracion ni roles globales PostgreSQL, ni configura copias automaticas. Los ZIP no estan cifrados: guardalos en almacenamiento privado cifrado fuera del repositorio y de Render.

Docker instala el cliente PostgreSQL para `pg_dump`; las herramientas deben ser compatibles con la version del servidor. En Windows, `Configurar copias diarias.bat` programa una copia local diaria de la app y otra de solo lectura de `Desktop\EmpresaPython\dist\empresa.db` en `%USERPROFILE%\AlucarpinCopias`; conserva hasta 30 ZIP de cada tipo y guarda la contraseña en el Administrador de credenciales. Si se configura **Configurar copia cifrada OneDrive.bat**, solo se sincronizan archivos cifrados a `%OneDrive%\AlucarpinCopias`; se conservan hasta 30 copias de cada tipo y la frase debe guardarse aparte para permitir la recuperacion. Supabase sigue siendo la base activa; el PC debe estar encendido, conectado y con la sesion de Windows iniciada. Si `DATABASE_URL` falla, la API devuelve un error y no cambia silenciosamente a SQLite. Sin esa variable sigue disponible el modo SQLite explicito.

La imagen de Render no incluye la `empresa.db` local: `DATABASE_URL` debe estar configurada para acceder a los datos persistentes. Sin ella, la API usa SQLite y crea una base nueva dentro del contenedor. El inicio prepara las tablas de fichajes, liquidaciones, gastos y pagos sin importar los datos del PC.

```
┌─────────────────────────────────────────────────────────────┐
│                     SUPABASE (PostgreSQL)                   │
│  Centro de datos: ayudantes, faenas, presupuestos, etc.     │
└────────────┬───────────────────────────────┬────────────────┘
             │                               │
      ↓ sincronizar_datos_app()    sincronizar_datos_locales()↓
             │                               │
┌────────────┴────────────────┐  ┌──────────┴──────────────────┐
│    DESKTOP (PyQt6)          │  │    WEB (FastAPI + HTML/JS)  │
│ • menu_principal.py         │  │ • api_central.py            │
│ • form_contabilidad.py      │  │ • app_web/administrador.html│
│ • sincronizacion_app.py     │  │ • app_web/agenda.html       │
│ • SQLite (empresa.db)       │  │ • PostgreSQL (DATABASE_URL)│
│                             │  │ • Render (https://...)      │
└─────────────────────────────┘  └─────────────────────────────┘
```

### Componentes Principales

| Componente | Tipo | Función |
|-----------|------|---------|
| **Supabase** | Backend Central | Base de datos PostgreSQL, autenticación |
| **Desktop App** | PyQt6 GUI | Interfaz de escritorio con caché local |
| **Web App** | FastAPI + HTML/JS | Interfaz web, endpoints REST |
| **Sincronización** | Python | Bidireccional automática y manual |

---

## 🗄️ Modelo de Datos

### Tablas Principales

#### `ayudantes`
```sql
id (INTEGER) | nombre (TEXT) | activo (INTEGER)
```

#### `fichajes_ayudantes`
```sql
 id | ayudante_id | fecha | tipo_destino | cliente | obra | ubicacion | poblacion
| num_presupuesto | faena_id_vinculada | presupuesto_id | trabajo_propio_id
| estado_revision | confirmado_ayudante | sincronizado
```

El ayudante registra fecha, tipo de destino, cliente, obra y ubicacion manualmente,
sin necesitar el catalogo ni crear obras provisionales. Los fichajes sin IDs de
destino quedan pendientes de vincular, aunque tengan un tipo declarado.
El administrador los asigna desde Mi control > Ayudantes mediante
`PATCH /fichajes/{id}` con `obra_catalogo` (referencia del catalogo); un valor
`null` explicito permite desvincularlos. Se conserva el mismo fichaje y su pago.
Las referencias de catalogo anteriores siguen admitidas por compatibilidad.

El menu principal del administrador destaca **Mi control**, con accesos a
**ALUCARPIN** y **FAENAS A 3º** que abren el formulario con el grupo seleccionado.
El resto se agrupa en Ayudantes y gastos, Organizacion, Material y Gestion.
El acceso Ayudantes abre Mi control > Ayudantes; el panel anterior sigue
disponible en `/app/administrador.html` para sus enlaces existentes.
Los accesos solo cambian la navegacion; no registran dias, gastos ni pagos.
El Resumen de gestion conserva su acceso con contrasena privada y usa
`GET /panel-resumen` para consultar trabajos, cobros, pagos diarios de ayudantes
y agenda. Distingue dias sin pago registrado de deudas con importe conocido.

Mi control mantiene una sola barra para Registrar dia, Mis trabajos, Ayudantes,
Gastos, Faenas a terceros y Presupuestos. Agenda, tareas, alarmas, almacen,
remates y resumen se abren desde el menu principal.

Mi control permite abrir una ficha de obra (`GET /obras/{origen}/{id}`) con datos vinculados, jornadas, gastos y cobros; se imprime localmente para guardar PDF. Los trabajos y los listados de Ayudantes se exportan a CSV respetando sus filtros. `app_web/exportar.js` comparte el escape CSV y la proteccion contra formulas; los pagos diarios no se suman como coste por obra.

Al registrar una actividad interna de Alucarpin en Mi control, el coste de sus
ayudantes puede quedarse como gasto general o imputarse a un presupuesto o
reparacion existente. Las mediciones o presupuestos aun no creados permanecen
como gasto general; el registro del dia y la imputacion se guardan en una sola
transaccion.

El calendario de trabajo usa solo dias registrados por el administrador: `jornadas_faenas` para terceros y `jornadas_propias` para presupuestos propios y reparaciones. Mi control permite Registrar dia en ambos tipos. Agenda descarga dos archivos ICS mediante `/calendario-trabajos.ics?tipo=propias|terceros`, para importarlos en dos calendarios de Google con colores distintos. No hay sincronizacion automatica ni se toman fechas de fichajes de ayudantes. Citas y recordatorios se exportan aparte por `/calendario.ics`.

#### `pagos_jornadas`

Mi control > Ayudantes conserva cada fichaje, pero cuenta los dias y sus estados
de pago una sola vez por ayudante y fecha. El importe y el boton de pago aparecen
solo en la primera fila visible de ese dia; las demas indican "Mismo dia".
Cuatro sitios a 50 EUR por dia suponen un unico coste de 50 EUR, no 200 EUR.
Cambiar de filtro no reparte ese coste entre las obras ni modifica el pago.

La app resuelve los pagos por ayudante y fecha (una jornada, incluidos fines de semana), manteniendo los registros historicos vinculados a fichajes. El pago diario es la referencia aunque se abone por semana; los gastos de obra asociados no se suman como otro pago al ayudante. Varios pagos diarios del mismo dia requieren revision y no se sobrescriben ni suman automaticamente. Sin pago diario se mantiene la consulta historica de gastos. Las liquidaciones cuentan fechas confirmadas distintas. Los estados de ejecucion se almacenan por separado del cobro en `estados_ejecucion_trabajos`, `estados_ejecucion_faenas` y `estados_ejecucion_presupuestos`; la API crea las tablas al iniciar y su SQL esta en `migracion_estado_ejecucion.sql`. Alarmas incluye faenas y presupuestos aceptados, usando los cobros sincronizados para calcular pendientes, y enlaza a la obra concreta en Mi control.
Registra el pago de cada jornada de forma independiente de su faena, presupuesto o reparacion. Una jornada puede estar `Pagado` y continuar `Pendiente de revisar` hasta que el administrador valide el trabajo.

#### `faenas`
```sql
id | cliente | obra | fecha | ubicacion | poblacion | precio | ayudantes
```

#### `presupuestos`
```sql
id | cliente | num_presupuesto | fecha | bruto | iva | total_iva
| presupuesto_iva | efectivo | estado | presupuesto_final
```

#### `pagos_faenas`, `pagos_gastos`, `pagos_ingresos`
```sql
id | {faena|presupuesto}_id | fecha | importe_iva | importe_b | observaciones | forma_pago
```

---

## 🔄 Sincronización Bidireccional

### Flujo 1: Descarga (Supabase → Local)

```python
# EmpresaPython/sincronizacion_app.py
sincronizar_datos_app()
├── Aplica las decisiones de conflictos solicitadas desde la web
└── Descarga de Supabase:
    ├── Ayudantes (merge por ID)
    ├── Fichajes (merge por natural keys)
    ├── Liquidaciones
    ├── Trabajos propios
    ├── Citas y seguimientos
    └── Retorna: {"ayudantes": 2, "fichajes": 6, ...}
```

**Botón en UI:** "ACTUALIZAR DATOS DE LA APP"

### Flujo 2: Procesamiento Local

```
1. El administrador da de alta clientes y obras en faenas, presupuestos o reparaciones.
2. El ayudante selecciona cliente y obra del catalogo compartido; el fichaje reutiliza el destino existente y sus nombres, sin crear una obra por cada fecha.
3. El administrador revisa y valida el trabajo desde la app o el programa.
4. El pago de la jornada se registra independientemente (PATCH /fichajes/{id}/pago).
```

### Flujo 3: Subida (Local → Supabase)

```python
# EmpresaPython/sincronizacion_app.py
sincronizar_datos_locales()
└── Sube a Supabase:
    ├── Faenas (match: cliente/obra/fecha/ubicación)
    ├── Presupuestos (match: número)
    ├── Pagos de ingresos/faenas/gastos
    ├── Liquidaciones
    ├── Gastos de faenas/presupuestos
    └── Retorna: {"faenas": 5, "presupuestos": 2, ...}
```

**Botón en UI:** "ENVIAR DATOS LOCALES A LA APP"

### Conflictos de sincronización

El escritorio compara faenas, presupuestos, gastos históricos, pagos y
liquidaciones antes del envío. En la descarga también comprueba esas entidades,
además de ayudantes, fichajes, jornadas, trabajos propios y agenda; detiene la
operación y registra las versiones cuando detecta diferencias que requieren
revisión.

En **Configuración → Conflictos de sincronización**, el administrador puede
solicitar conservar la versión del escritorio o de la app. La web solo guarda
la decisión: no modifica los datos de negocio ni cierra el conflicto. Se puede
cambiar la elección mientras siga pendiente.

Al recibir datos en el PC, tanto con **ACTUALIZAR DATOS DE LA APP** como al
iniciar el programa, se aplican primero las decisiones solicitadas. El
escritorio vuelve a comprobar ambas versiones, aplica la elegida y marca el
conflicto como resuelto. Elegir la versión del escritorio puede actualizar ese
registro en la app durante esta recepción; no equivale a un envío general de
todos los cambios locales. Si los datos han cambiado desde el aviso, se bloquea
la aplicación y el conflicto sigue pendiente.

Los conflictos de fichajes y ayudantes, las eliminaciones de faenas y los
cambios de número de presupuesto requieren revisión manual y no se resuelven
con estos botones. Tampoco se puede elegir una versión de la app sin su
identificador remoto, salvo una eliminación admitida. No hay combinación
editada de versiones ni resolución automática de todas las tablas.

El esquema admite los tipos de conflicto de las entidades protegidas. En una
base SQLite ya existente, el inicio de la API amplía la restricción conservando
el historial previo. La migración PostgreSQL actualiza también su restricción
de tipos.

En modo SQLite, el esquema de historial se crea al iniciar la API. En PostgreSQL,
el esquema requiere aplicar manualmente
[`migracion_conflictos_sincronizacion.sql`](migracion_conflictos_sincronizacion.sql)
cuando se autorice; no se ejecuta automáticamente. El programa de escritorio
comprueba su existencia antes de enviar y se detiene sin cambios si falta.
Aplicarla en una transaccion con `search_path` en `public` y comprobar los
indices y RLS antes de confirmar. La migración incluye las columnas de decisión
solicitada y debe estar aplicada antes de desplegar esta versión de la API y
del escritorio. Solo prepara el historial y la cola: por sí misma no envía
datos, no resuelve conflictos ni publica las rutas de la API. RLS impide el
acceso directo de clientes sin permisos; el escritorio utiliza su conexión
autorizada.

---

## 📡 API REST - Endpoints

### Autenticación

```http
POST /login
{
  "usuario": "administrador",
  "password": "AluCarpin2024"
}
→ {"token": "jwt_token", "usuario": "administrador", "rol": "admin", "ayudante_id": null}
```

### Ayudantes

```http
GET    /ayudantes                          # Listar
POST   /ayudantes                          # Crear
PATCH  /ayudantes/{id}                     # Editar
DELETE /ayudantes/{id}                     # Borrar
```

### Fichajes

```http
GET    /ayudantes/{id}/fichajes            # Por rango de fechas
POST   /fichajes                           # Crear
PATCH  /fichajes/{id}                      # Editar
DELETE /fichajes/{id}                      # Borrar
PATCH  /fichajes/{id}/vinculacion          # Vincular a faena
PATCH  /fichajes/{id}/pago                 # Registrar pago
GET    /fichajes/{id}/pago                 # Consultar pago
```

### Faenas (NUEVO CRUD)

```http
GET    /faenas                             # Listar todas
POST   /faenas                             # Crear nueva faena
PATCH  /faenas/{id}                        # Editar faena
DELETE /faenas/{id}                        # Borrar faena
```

**Modelo de datos (POST/PATCH):**
```json
{
  "cliente": "CRISTALERIA JACA",
  "obra": "Reparación puertas",
  "fecha": "2026-09-11",
  "ubicacion": "Calle Principal 5",
  "poblacion": "Barcelona",
  "precio": 500.00,
  "ayudantes": "Sí"
}
```

### Presupuestos (NUEVO CRUD)

```http
GET    /presupuestos                       # Listar todas
POST   /presupuestos                       # Crear nuevo presupuesto
PATCH  /presupuestos/{id}                  # Editar presupuesto
DELETE /presupuestos/{id}                  # Borrar presupuesto
```

**Modelo de datos (POST/PATCH):**
```json
{
  "cliente": "SALVADOR DE GUARDIOLA",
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
```

### Trabajos, Citas, Seguimientos

### Gestión desde la web

En `/app/administrador.html`, los usuarios administradores pueden gestionar directamente faenas y presupuestos:

- Crear, editar y borrar registros desde sus formularios y tablas.
- Cancelar una edición sin modificar el registro existente.
- Buscar faenas por cliente, obra, ubicación o población.
- Buscar presupuestos por cliente o número.
- Exportar a CSV las filas visibles después de aplicar un filtro.
- Validar clientes vacíos antes de enviar el formulario; la API aplica la misma validación.

Los archivos CSV incluyen encabezados, usan `;` como separador y excluyen la columna de acciones para abrirlos directamente en Excel.

```http
GET    /trabajos
POST   /trabajos
PATCH  /trabajos/{id}
DELETE /trabajos/{id}

GET    /citas
POST   /citas
PATCH  /citas/{id}
DELETE /citas/{id}

GET    /seguimientos
POST   /seguimientos
PATCH  /seguimientos/{id}
DELETE /seguimientos/{id}
```

---

## 🚀 Instalación y Configuración

### Requisitos

- Python 3.14+ (para compilar .exe)
- Supabase (PostgreSQL remoto)
- Render.com (hosting web gratuito) o servidor propio

### Backend (API)

```bash
# En alucarpin.app/
pip install -r requirements-api.txt

# Configurar variables de entorno
export DATABASE_URL="postgresql://usuario:password@host/bd"
export ALUCARPIN_DATABASE="/ruta/a/empresa.db"
export ALUCARPIN_SESSION_SECRET="tu-secreto"

# Ejecutar
uvicorn api_central:app --host 0.0.0.0 --port 8000
```

### Registrar los días trabajados en faenas

En Supabase, ejecuta `migracion_jornadas_faenas.sql` después de que existan las tablas `faenas` y `pagos_faenas`. Cuando la API usa SQLite, la tabla se crea al iniciar; si usa `DATABASE_URL`, hay que aplicar la migración en Supabase. En **Mi control → Mis trabajos**, filtra por tipo, cliente y obra; cada faena permite registrar sus días reales de trabajo. Las fechas antiguas no se convierten automáticamente en jornadas.

### Desktop App

```bash
# En EmpresaPython/
source .venv/Scripts/activate  # Windows: .venv\Scripts\activate
pip install -r requirements-api.txt

# Configurar variable de entorno (en terminal que ejecuta app)
export DATABASE_URL="postgresql://usuario:password@host/bd"

# Ejecutar
python menu_principal.py

# Compilar a .exe
pyinstaller AlucarpinSamitier.spec
# → Genera: dist/AlucarpinSamitier.exe
```

### Compilación (.exe)

```bash
cd EmpresaPython
pyinstaller AlucarpinSamitier.spec
```

El archivo `AlucarpinSamitier.exe` se genera en `dist/AlucarpinSamitier/`.

---

## 🔐 Seguridad

- **Autenticación:** JWT (Bearer token)
- **Autorización:** Roles (admin, usuario)
- **Contraseñas:** Hash PBKDF2 + salt
- **HTTPS:** Requerido en producción (Render)
- **CORS:** Configurado para desarrollo local

---

## 📊 Flujo de Prueba Completo

### Paso 1: Iniciar Desktop App
```
1. Ejecutar: python menu_principal.py (con DATABASE_URL)
2. Click: CENTRO DE CONTROL
3. Click: "Actualizar fichajes de la app"
   → Descarga ayudantes y fichajes de Supabase
```

### Paso 2: Procesar Datos Localmente
```
4. Seleccionar fichaje
5. Vincular a faena (dropdown)
6. Registrar pago
   → Se envía PATCH /fichajes/{id}/pago
```

### Paso 3: Sincronizar a Supabase
```
7. Click: "ENVIAR DATOS LOCALES A LA APP"
   → Sube: faenas, presupuestos, fichajes, gastos, pagos
```

### Paso 4: Verificar en Web App
```
8. Abrir: https://alucarpin-app.onrender.com/app/login.html
9. Login: usuario=administrador, password=AluCarpin2024
10. Click: Ayudantes
    → Debe mostrar 2 ayudantes + 6 fichajes (del paso 1)
```

---

## 🧪 Validación

**Última validación (2026-09-11):**

✅ Descarga: 2 ayudantes + 6 fichajes desde Supabase  
✅ Procesamiento: Pago registrado correctamente  
✅ Subida: 5 faenas, 2 presupuestos, 9 fichajes, 1 gasto  
✅ Web: Todos los datos visibles en administrador.html  

---

## 📝 Variables de Entorno

| Variable | Ejemplo | Descripción |
|----------|---------|-------------|
| `DATABASE_URL` | `postgresql://user:pass@host/db` | Conexión Supabase |
| `ALUCARPIN_DATABASE` | `/app/empresa.db` | Ruta SQLite local |
| `ALUCARPIN_SESSION_SECRET` | `abc123def456` | Secreto JWT |
| `PORT` | `8000` | Puerto del servidor |

---

## 🛠️ Troubleshooting

### "DATABASE_URL es None"
→ Configura la variable de entorno en la terminal que ejecuta app_principal.py

### "Render se suspende después de 15 min"
→ Es normal en plan free. Upgrade a Standard ($7/mes) para instancia siempre activa

### "Fichajes no se descargan"
→ Verifica que DATABASE_URL apunta a Supabase correcto

### "Campos vacíos al sincronizar"
→ Revisa sincronizacion_app.py líneas 500-850 (validaciones de datos)

---

## 📦 Estructura de Carpetas

```
alucarpin.app/
├── api_central.py              # API FastAPI principal
├── autenticacion.py            # JWT y hashing
├── base_datos.py               # Conexión SQLite/Postgres
├── app_web/
│   ├── login.html              # Pantalla de login
│   ├── inicio.html             # Menú principal
│   ├── administrador.html      # Gestión de ayudantes/fichajes
│   ├── agenda.html             # Citas y seguimientos
│   ├── alarmas.html            # Notificaciones
│   ├── mi_control.html         # Trabajos propios
│   └── pwa.js                  # Service worker
├── requirements-api.txt        # Dependencias Python
├── empresa.db                  # SQLite local, ignorada por Git
└── render.yaml                 # Config deploy Render

EmpresaPython/
├── menu_principal.py           # Ventana principal PyQt6
├── form_contabilidad.py        # Panel de control (Centro Control)
├── form_faenas.py              # Gestión de faenas
├── form_presupuestos.py        # Gestión de presupuestos
├── form_ayudantes.py           # Gestión de personal
├── sincronizacion_app.py       # Lógica de sync bidireccional
├── autenticacion.py            # Misma que alucarpin.app
├── base_datos.py               # Misma que alucarpin.app
├── .venv/                      # Virtual environment Python
├── requirements-api.txt        # Dependencias
├── empresa.db                  # Base de datos SQLite
└── AlucarpinSamitier.spec      # Config PyInstaller
```

---

## 🚀 Próximos Pasos (Opcional)

1. **Caché mejorado:** Implementar SQLite Write-Ahead Logging (WAL)
2. **Validaciones:** Añadir más controles de integridad de datos
3. **Reportes:** Dashboard con gráficos en web
4. **Móvil:** App nativa con React Native o Flutter

---

## 📞 Soporte

**Última actualización:** 2026-09-11  
**Versión:** 1.0.0 (Sincronización Bidireccional Completa)  
**Estado:** ✅ Producción

Para reportar problemas o sugerencias, contactar al equipo de desarrollo.
