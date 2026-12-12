from datetime import date, datetime
from decimal import Decimal
import json
import logging
import os
from pathlib import Path
import sqlite3
import sys
from typing import Annotated, Literal, Optional

import psycopg
from psycopg.rows import dict_row
from fastapi import Depends, FastAPI, HTTPException, Query, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator
from fastapi.staticfiles import StaticFiles
from base_datos import ruta_base_datos
from autenticacion import crear_token, inicializar_usuarios, password_valida, usuario_desde_token
from respaldo import ErrorRespaldo, crear_respaldo
from resumen_privado import crear_acceso_privado
from diario_trabajo import crear_diario
from imputaciones_api import crear_imputaciones
from costes_ayudantes import costes_destino, consultar_costes
from tareas_api import crear_tareas
from almacen import crear_almacen
from cuentas_reparaciones import inicializar_cuentas, resumenes_cuentas, movimientos, materializar_historico


BASE_PATH = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
DATABASE_PATH = ruta_base_datos()
DATABASE_URL = os.getenv("DATABASE_URL")
logger = logging.getLogger(__name__)
app = FastAPI(title="API AlucarpinSamitier", version="0.1.0")
app.mount("/app", StaticFiles(directory=str(BASE_PATH / "app_web"), html=True), name="app")
seguridad = HTTPBearer(auto_error=False)
SECRETO_SESION = os.getenv("ALUCARPIN_SESSION_SECRET", "cambiar-secreto-local-alucarpin")


class ConexionPostgres:
    def __init__(self, url):
        self.db = psycopg.connect(url, row_factory=dict_row, connect_timeout=15)

    def __enter__(self):
        return self

    def __exit__(self, tipo, valor, traza):
        if tipo:
            self.db.rollback()
        else:
            self.db.commit()
        self.db.close()

    def execute(self, sql, parametros=()):
        return self.db.execute(sql.replace("?", "%s"), parametros)

    def commit(self):
        self.db.commit()


TextoFichaje = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]


class FichajeCreate(BaseModel):
    ayudante_id: int
    fecha: date
    tipo_destino: Literal["pendiente", "faena", "presupuesto", "reparacion"] = "pendiente"
    cliente: TextoFichaje
    obra: TextoFichaje
    ubicacion: str = ""
    poblacion: str = ""
    num_presupuesto: Optional[str] = None
    obra_catalogo: Optional[str] = None


class FichajeUpdate(BaseModel):
    fecha: Optional[date] = None
    tipo_destino: Optional[Literal["pendiente", "faena", "presupuesto", "reparacion"]] = None
    cliente: Optional[TextoFichaje] = None
    obra: Optional[TextoFichaje] = None
    ubicacion: Optional[str] = None
    poblacion: Optional[str] = None
    num_presupuesto: Optional[str] = None
    obra_catalogo: Optional[str] = None

    @model_validator(mode="after")
    def comprobar_campos_no_nulos(self):
        for campo in ("fecha", "tipo_destino", "cliente", "obra", "ubicacion", "poblacion"):
            if campo in self.model_fields_set and getattr(self, campo) is None:
                raise ValueError(f"El campo {campo} no puede ser nulo")
        return self


class FichajeVinculacion(BaseModel):
    faena_id: Optional[int] = None


class TrabajoCreate(BaseModel):
    tipo: Literal["faena", "presupuesto", "reparacion", "alucarpin"]
    fecha_inicio: date
    fecha_fin: Optional[date] = None
    cliente: str = Field(min_length=1)
    obra: str = Field(min_length=1)
    ubicacion: str = ""
    poblacion: str = ""
    observaciones: str = ""
    num_presupuesto: Optional[str] = None
    importe: float = Field(default=0, ge=0)
    estado_cobro: Literal["No cobrado", "Cobrado"] = "No cobrado"
    forma_pago: str = ""
    fecha_cobro: Optional[date] = None


class TrabajoUpdate(TrabajoCreate):
    pass


class JornadaFaenaCreate(BaseModel):
    fecha: date


class ValidacionTrabajo(BaseModel):
    estado: Literal["Pendiente de revisar", "Validado", "Rechazado"]


class CitaCreate(BaseModel):
    fecha: date
    hora: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    tipo: Literal["visita", "faena", "presupuesto", "reparacion", "tomar_medidas", "reunion", "llamada", "otro"] = "visita"
    cliente: str = ""
    ubicacion: str = ""
    poblacion: str = ""
    telefono: str = ""
    observaciones: str = ""
    estado: Literal["Pendiente", "Realizada", "Cancelada"] = "Pendiente"


class CitaUpdate(CitaCreate):
    pass


class CitaEstadoUpdate(BaseModel):
    estado: Literal["Pendiente", "Realizada", "Cancelada"]


class SeguimientoCreate(BaseModel):
    fecha_llamada: Optional[date] = None
    fecha_recordatorio: Optional[date] = None
    hora: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    cliente: str = ""
    telefono: str = ""
    ubicacion: str = ""
    poblacion: str = ""
    motivo: str = Field(min_length=1)
    observaciones: str = ""
    estado: Literal["Pendiente", "Realizado"] = "Pendiente"


class SeguimientoUpdate(SeguimientoCreate):
    pass


class SilencioCalendarioCreate(BaseModel):
    fecha: date
    motivo: str = "Sin sonido"


class PagoCreate(BaseModel):
    ayudante_id: int
    desde: date
    hasta: date
    precio_dia: float = Field(ge=0, allow_inf_nan=False)
    importe_pagado: float = Field(default=0, ge=0, allow_inf_nan=False)
    fecha_pago: Optional[date] = None

    @model_validator(mode="after")
    def validar_fechas(self):
        if self.desde > self.hasta:
            raise ValueError("El rango de fechas no es válido.")
        return self


class SeguimientoEstadoUpdate(BaseModel):
    estado: Literal["Pendiente", "Realizado", "Archivado"]


class GastoCreate(BaseModel):
    tipo: Literal["faena", "presupuesto"]
    concepto: str = Field(min_length=1)
    proveedor: str = ""
    fecha: Optional[date] = None
    importe: float = Field(default=0, ge=0)
    bruto: float = Field(default=0, ge=0)
    iva: float = Field(default=0, ge=0)
    estado_pago: str = "No pagado"
    forma_pago: str = ""
    faena_id: Optional[int] = None
    num_presupuesto: Optional[str] = None
    categoria: str = "Extras"
    numero_documento: str = ""


class PagoGastoCreate(BaseModel):
    fecha: Optional[date] = None
    importe: float = Field(gt=0)
    forma_pago: str = "Transferencia"
    observaciones: str = ""


class PagoJornadaUpdate(BaseModel):
    importe: float = Field(default=0, ge=0, allow_inf_nan=False)
    importe_pagado: float = Field(default=0, ge=0, allow_inf_nan=False)
    forma_pago: str = "Efectivo"
    estado_pago: Literal["No pagado", "Parcial", "Pagado"] = "No pagado"

class EstadoEjecucionUpdate(BaseModel):
    estado: Literal["Pendiente", "Terminado"]


class LoginCreate(BaseModel):
    usuario: str
    password: str


class PasswordUpdate(BaseModel):
    password: str = Field(min_length=8)


class EstadoUsuarioUpdate(BaseModel):
    activo: bool


class AyudanteCreate(BaseModel):
    nombre: str = Field(min_length=1)


class AyudanteUpdate(BaseModel):
    nombre: str = Field(min_length=1)


class FaenaCreate(BaseModel):
    cliente: str = Field(min_length=1)
    obra: Optional[str] = None
    fecha: Optional[date] = None
    ubicacion: Optional[str] = None
    poblacion: Optional[str] = None
    precio: float = Field(default=0, ge=0)
    importe_acordado: Optional[Decimal] = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    ayudantes: Optional[str] = None


class FaenaUpdate(BaseModel):
    cliente: Optional[str] = None
    obra: Optional[str] = None
    fecha: Optional[date] = None
    ubicacion: Optional[str] = None
    poblacion: Optional[str] = None
    precio: Optional[float] = Field(default=None, ge=0)
    importe_acordado: Optional[Decimal] = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    ayudantes: Optional[str] = None


class FaenaCobroCreate(BaseModel):
    fecha: date
    importe_iva: Decimal = Field(default=Decimal("0.00"), ge=0, max_digits=12, decimal_places=2)
    importe_b: Decimal = Field(default=Decimal("0.00"), ge=0, max_digits=12, decimal_places=2)
    forma_pago: str = Field(default="Transferencia", min_length=1, max_length=80)
    beneficiario: str = Field(default="", max_length=160)
    observaciones: str = Field(default="", max_length=500)

    @model_validator(mode="after")
    def validar_importes(self):
        if self.importe_iva + self.importe_b <= 0:
            raise ValueError("El cobro debe tener un importe mayor que cero.")
        return self


class RemateCreate(BaseModel):
    origen: Literal["propia", "tercero"]
    origen_id: int = Field(default=0, ge=0)
    obra_catalogo: Optional[str] = None
    cliente: str = Field(min_length=1)
    obra: str = Field(min_length=1)
    pieza: str = Field(min_length=1)
    lacado_color: str = Field(min_length=1)
    tipo: Literal["chapa", "angulo", "u", "tubo", "tubo_redondo", "vierteaguas", "esquinero", "remate_techo", "remate_techo_2"]
    modo_chapa: Literal["normal", "desnivel"] = "normal"
    orientacion_chapa: Literal["arriba", "abajo"] = "abajo"
    posicion_medidas: Literal["interior", "exterior"] = "interior"
    medida_1: float = Field(default=0, ge=0)
    medida_2: float = Field(default=0, ge=0)
    medida_3: float = Field(default=0, ge=0)
    medida_4: float = Field(default=0, ge=0)
    largura: float = Field(gt=0)
    cantidad: int = Field(default=1, ge=1)
    observaciones: str = ""


class RemateVinculacion(BaseModel):
    obra_catalogo: str = Field(min_length=1)


class PresupuestoCreate(BaseModel):
    cliente: str = Field(min_length=1)
    num_presupuesto: Optional[str] = None
    fecha: Optional[date] = None
    bruto: float = Field(default=0, ge=0)
    iva: float = Field(default=0, ge=0)
    total_iva: float = Field(default=0, ge=0)
    presupuesto_iva: float = Field(default=0, ge=0)
    efectivo: float = Field(default=0, ge=0)
    estado: Optional[str] = None
    presupuesto_final: float = Field(default=0, ge=0)


class PresupuestoUpdate(BaseModel):
    cliente: Optional[str] = None
    num_presupuesto: Optional[str] = None
    fecha: Optional[date] = None
    bruto: Optional[float] = Field(default=None, ge=0)
    iva: Optional[float] = Field(default=None, ge=0)
    total_iva: Optional[float] = Field(default=None, ge=0)
    presupuesto_iva: Optional[float] = Field(default=None, ge=0)
    efectivo: Optional[float] = Field(default=None, ge=0)
    estado: Optional[str] = None
    presupuesto_final: Optional[float] = Field(default=None, ge=0)


class ConflictoSincronizacionCreate(BaseModel):
    tipo_registro: Literal[
        "faena", "presupuesto", "gasto_faena", "gasto_presupuesto",
        "pago_faena", "pago_ingreso", "pago_gasto", "pago_jornada",
        "liquidacion", "jornada_faena", "trabajo_propio", "cita_agenda",
        "seguimiento_agenda", "fichaje", "ayudante",
    ]
    id_local: str = Field(min_length=1, max_length=200)
    id_remoto: Optional[int] = None
    base_comun: Optional[dict] = None
    version_escritorio: dict
    version_app: dict


class ConflictoSincronizacionSolicitud(BaseModel):
    model_config = ConfigDict(extra="forbid")

    opcion: Literal["escritorio", "app"]


TIPOS_RESOLUBLES_DESDE_ESCRITORIO = frozenset({
    "faena", "presupuesto", "gasto_faena", "gasto_presupuesto",
    "pago_faena", "pago_ingreso", "pago_gasto", "pago_jornada",
    "liquidacion", "jornada_faena", "trabajo_propio", "cita_agenda",
    "seguimiento_agenda",
})


def conexion():
    if DATABASE_URL:
        try:
            return ConexionPostgres(DATABASE_URL)
        except psycopg.Error as error:
            logger.error("No se pudo conectar a PostgreSQL. No se usara una base local alternativa.")
            raise HTTPException(status_code=503, detail="La base de datos central no está disponible. No se ha cambiado a otra base. Inténtalo más tarde.") from error
    db = sqlite3.connect(str(DATABASE_PATH), timeout=30)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


def crear_tabla_conflictos_sqlite(db):
    tipos_registro = (
        "'faena', 'presupuesto', 'gasto_faena', 'gasto_presupuesto', "
        "'pago_faena', 'pago_ingreso', 'pago_gasto', 'pago_jornada', "
        "'liquidacion', 'jornada_faena', 'trabajo_propio', 'cita_agenda', "
        "'seguimiento_agenda', 'fichaje', 'ayudante'"
    )
    esquema = db.execute(
        "SELECT sql FROM sqlite_master "
        "WHERE type = 'table' AND name = 'conflictos_sincronizacion'"
    ).fetchone()
    migrando = bool(esquema and "'ayudante'" not in esquema[0])
    if migrando:
        db.execute(
            "ALTER TABLE conflictos_sincronizacion "
            "RENAME TO conflictos_sincronizacion_legacy"
        )
    db.execute(
        f"""
        CREATE TABLE IF NOT EXISTS conflictos_sincronizacion (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tipo_registro TEXT NOT NULL CHECK (
                tipo_registro IN ({tipos_registro})
            ),
            id_local TEXT NOT NULL,
            id_remoto INTEGER,
            base_comun TEXT,
            version_escritorio TEXT NOT NULL,
            version_app TEXT NOT NULL,
            estado TEXT NOT NULL DEFAULT 'pendiente' CHECK (
                estado IN ('pendiente', 'resuelto')
            ),
            opcion_resuelta TEXT CHECK (
                opcion_resuelta IN ('escritorio', 'app', 'combinada')
            ),
            version_resuelta TEXT,
            opcion_solicitada TEXT CHECK (
                opcion_solicitada IN ('escritorio', 'app')
            ),
            solicitado_en TEXT,
            solicitado_por TEXT,
            creado_en TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            resuelto_en TEXT,
            resuelto_por TEXT
        )
        """
    )
    if migrando:
        db.execute(
            "INSERT INTO conflictos_sincronizacion "
            "(id, tipo_registro, id_local, id_remoto, base_comun, "
            "version_escritorio, version_app, estado, opcion_resuelta, "
            "version_resuelta, creado_en, resuelto_en, resuelto_por) "
            "SELECT id, tipo_registro, id_local, id_remoto, base_comun, "
            "version_escritorio, version_app, estado, opcion_resuelta, "
            "version_resuelta, creado_en, resuelto_en, resuelto_por "
            "FROM conflictos_sincronizacion_legacy"
        )
        db.execute("DROP TABLE conflictos_sincronizacion_legacy")
    columnas = {
        fila[1]
        for fila in db.execute(
            "PRAGMA table_info(conflictos_sincronizacion)"
        )
    }
    if "opcion_solicitada" not in columnas:
        db.execute(
            "ALTER TABLE conflictos_sincronizacion ADD COLUMN "
            "opcion_solicitada TEXT CHECK "
            "(opcion_solicitada IN ('escritorio', 'app'))"
        )
    if "solicitado_en" not in columnas:
        db.execute(
            "ALTER TABLE conflictos_sincronizacion ADD COLUMN solicitado_en TEXT"
        )
    if "solicitado_por" not in columnas:
        db.execute(
            "ALTER TABLE conflictos_sincronizacion ADD COLUMN solicitado_por TEXT"
        )
    db.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_conflictos_sinc_pendiente_registro "
        "ON conflictos_sincronizacion (tipo_registro, id_local) "
        "WHERE estado = 'pendiente'"
    )
    db.execute(
        "CREATE INDEX IF NOT EXISTS idx_conflictos_sinc_estado_fecha "
        "ON conflictos_sincronizacion (estado, creado_en DESC)"
    )


def asegurar_medida_4_remates_sqlite(db):
    if "medida_4" not in {fila["name"] for fila in db.execute("PRAGMA table_info(remates)")}:
        db.execute("ALTER TABLE remates ADD COLUMN medida_4 REAL NOT NULL DEFAULT 0")


def inicializar_base_datos():
    from importes_faenas import inicializar_importes
    if DATABASE_URL:
        with conexion() as db:
            db.execute("SELECT 1")
            db.execute(
                "ALTER TABLE fichajes_ayudantes "
                "ADD COLUMN IF NOT EXISTS faena_id_vinculada BIGINT REFERENCES faenas(id)"
            )
            inicializar_importes(db, True)
            inicializar_usuarios(db)
            db.execute("ALTER TABLE citas_agenda ADD COLUMN IF NOT EXISTS convertida_en TIMESTAMP")
            db.execute("ALTER TABLE remates ADD COLUMN IF NOT EXISTS medida_4 DOUBLE PRECISION NOT NULL DEFAULT 0")
        return

    db = sqlite3.connect(str(DATABASE_PATH), timeout=30)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    crear_tabla_conflictos_sqlite(db)
    db.execute("CREATE TABLE IF NOT EXISTS usuarios (id INTEGER PRIMARY KEY AUTOINCREMENT, usuario TEXT UNIQUE NOT NULL, password_salt TEXT NOT NULL, password_hash TEXT NOT NULL, rol TEXT NOT NULL DEFAULT 'administrador', ayudante_id INTEGER, activo INTEGER NOT NULL DEFAULT 1, creado_en TEXT DEFAULT CURRENT_TIMESTAMP, actualizado_en TEXT DEFAULT CURRENT_TIMESTAMP)")
    db.execute("CREATE TABLE IF NOT EXISTS ayudantes (id INTEGER PRIMARY KEY AUTOINCREMENT, nombre TEXT NOT NULL, activo INTEGER NOT NULL DEFAULT 1)")
    db.execute("CREATE TABLE IF NOT EXISTS faenas (id INTEGER PRIMARY KEY AUTOINCREMENT, cliente TEXT NOT NULL, obra TEXT, fecha TEXT, ubicacion TEXT, poblacion TEXT, precio REAL NOT NULL DEFAULT 0, ayudantes TEXT, estado_revision TEXT NOT NULL DEFAULT 'Validado', creado_en TEXT DEFAULT CURRENT_TIMESTAMP, actualizado_en TEXT DEFAULT CURRENT_TIMESTAMP)")
    db.execute("CREATE TABLE IF NOT EXISTS jornadas_faenas (id INTEGER PRIMARY KEY AUTOINCREMENT, faena_id INTEGER NOT NULL REFERENCES faenas(id) ON DELETE RESTRICT, fecha TEXT NOT NULL, importe REAL NOT NULL DEFAULT 400, estado_cobro TEXT NOT NULL DEFAULT 'Pendiente' CHECK (estado_cobro IN ('Pendiente', 'Cobrado')), fecha_cobro TEXT, forma_pago TEXT NOT NULL DEFAULT 'Efectivo', pago_faena_id INTEGER, creado_en TEXT DEFAULT CURRENT_TIMESTAMP, actualizado_en TEXT DEFAULT CURRENT_TIMESTAMP, UNIQUE (faena_id, fecha))")
    db.execute("CREATE INDEX IF NOT EXISTS idx_jornadas_faenas_faena_fecha ON jornadas_faenas (faena_id, fecha)")
    db.execute("CREATE TABLE IF NOT EXISTS presupuestos (id INTEGER PRIMARY KEY AUTOINCREMENT, cliente TEXT NOT NULL, num_presupuesto TEXT, fecha TEXT, bruto REAL NOT NULL DEFAULT 0, iva REAL NOT NULL DEFAULT 0, total_iva REAL NOT NULL DEFAULT 0, presupuesto_iva REAL NOT NULL DEFAULT 0, efectivo REAL NOT NULL DEFAULT 0, estado TEXT, presupuesto_final REAL NOT NULL DEFAULT 0, estado_revision TEXT NOT NULL DEFAULT 'Validado', creado_en TEXT DEFAULT CURRENT_TIMESTAMP, actualizado_en TEXT DEFAULT CURRENT_TIMESTAMP)")
    db.execute("CREATE TABLE IF NOT EXISTS fichajes_ayudantes (id INTEGER PRIMARY KEY AUTOINCREMENT, ayudante_id INTEGER NOT NULL, fecha TEXT NOT NULL, tipo_destino TEXT NOT NULL DEFAULT 'pendiente', cliente TEXT NOT NULL, obra TEXT NOT NULL, ubicacion TEXT NOT NULL DEFAULT '', poblacion TEXT NOT NULL DEFAULT '', num_presupuesto TEXT, trabajo_propio_id INTEGER, presupuesto_id INTEGER, estado_revision TEXT NOT NULL DEFAULT 'Pendiente de revisar', confirmado_ayudante INTEGER NOT NULL DEFAULT 0, sincronizado INTEGER NOT NULL DEFAULT 0, creado_en TEXT DEFAULT CURRENT_TIMESTAMP, actualizado_en TEXT DEFAULT CURRENT_TIMESTAMP)")
    if "faena_id_vinculada" not in {
        fila["name"] for fila in db.execute("PRAGMA table_info(fichajes_ayudantes)")
    }:
        db.execute("ALTER TABLE fichajes_ayudantes ADD COLUMN faena_id_vinculada INTEGER")
    db.execute(
        "CREATE TABLE IF NOT EXISTS liquidaciones ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "ayudante_id INTEGER NOT NULL REFERENCES ayudantes(id), "
        "desde TEXT NOT NULL, hasta TEXT NOT NULL, precio_dia REAL NOT NULL, "
        "importe_pagado REAL NOT NULL DEFAULT 0, fecha_pago TEXT, "
        "creado_en TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, "
        "actualizado_en TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)"
    )
    for tabla, alternativa, referencia in (
        ("gastos_faenas_extras", "gasto_faenas", "faena_id INTEGER NOT NULL"),
        ("gastos_presupuestos", "gasto_presupuesto", "num_presupuesto TEXT NOT NULL"),
    ):
        if db.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name IN (?, ?)",
            (tabla, alternativa),
        ).fetchone():
            continue
        db.execute(
            f"CREATE TABLE IF NOT EXISTS {tabla} ("
            f"id INTEGER PRIMARY KEY AUTOINCREMENT, {referencia}, "
            "concepto TEXT NOT NULL, proveedor TEXT, fecha TEXT, importe REAL, "
            "bruto REAL, iva REAL, estado_pago TEXT, forma_pago TEXT, "
            "fecha_extra TEXT, tipo_iva TEXT, importe_pagado REAL DEFAULT 0, "
            "resto_pago REAL, pagado REAL, numero_documento TEXT, "
            "categoria TEXT DEFAULT 'Extras')"
        )
    db.execute(
        "CREATE TABLE IF NOT EXISTS pagos_gastos ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, gasto_id INTEGER, fecha TEXT, "
        "importe_banco REAL, importe_efectivo REAL, observaciones TEXT, "
        "tipo_gasto TEXT DEFAULT 'presupuesto', importe REAL DEFAULT 0, "
        "forma_pago TEXT DEFAULT 'Transferencia')"
    )
    db.execute("CREATE TABLE IF NOT EXISTS trabajos_propios (id INTEGER PRIMARY KEY AUTOINCREMENT, tipo TEXT NOT NULL, fecha_inicio TEXT NOT NULL, fecha_fin TEXT, cliente TEXT NOT NULL, obra TEXT NOT NULL, ubicacion TEXT NOT NULL DEFAULT '', poblacion TEXT NOT NULL DEFAULT '', observaciones TEXT NOT NULL DEFAULT '', num_presupuesto TEXT, importe REAL NOT NULL DEFAULT 0, estado_cobro TEXT NOT NULL DEFAULT 'No cobrado', forma_pago TEXT NOT NULL DEFAULT '', fecha_cobro TEXT, estado_revision TEXT NOT NULL DEFAULT 'Validado', creado_en TEXT DEFAULT CURRENT_TIMESTAMP, actualizado_en TEXT DEFAULT CURRENT_TIMESTAMP)")
    db.execute("CREATE TABLE IF NOT EXISTS citas_agenda (id INTEGER PRIMARY KEY AUTOINCREMENT, fecha TEXT NOT NULL, hora TEXT NOT NULL, duracion_minutos INTEGER NOT NULL DEFAULT 60, tipo TEXT NOT NULL DEFAULT 'visita', cliente TEXT NOT NULL DEFAULT '', ubicacion TEXT NOT NULL DEFAULT '', poblacion TEXT NOT NULL DEFAULT '', telefono TEXT NOT NULL DEFAULT '', observaciones TEXT NOT NULL DEFAULT '', estado TEXT NOT NULL DEFAULT 'Pendiente', creado_en TEXT DEFAULT CURRENT_TIMESTAMP, actualizado_en TEXT DEFAULT CURRENT_TIMESTAMP)")
    if "convertida_en" not in {fila["name"] for fila in db.execute("PRAGMA table_info(citas_agenda)")}:
        db.execute("ALTER TABLE citas_agenda ADD COLUMN convertida_en TIMESTAMP")
    db.execute("CREATE TABLE IF NOT EXISTS seguimientos_agenda (id INTEGER PRIMARY KEY AUTOINCREMENT, fecha_llamada TEXT, fecha_recordatorio TEXT, hora TEXT NOT NULL, cliente TEXT NOT NULL DEFAULT '', telefono TEXT NOT NULL DEFAULT '', ubicacion TEXT NOT NULL DEFAULT '', poblacion TEXT NOT NULL DEFAULT '', motivo TEXT NOT NULL, observaciones TEXT NOT NULL DEFAULT '', estado TEXT NOT NULL DEFAULT 'Pendiente', creado_en TEXT DEFAULT CURRENT_TIMESTAMP, actualizado_en TEXT DEFAULT CURRENT_TIMESTAMP)")
    db.execute("CREATE TABLE IF NOT EXISTS pagos_jornadas (id INTEGER PRIMARY KEY AUTOINCREMENT, fichaje_id INTEGER NOT NULL UNIQUE, importe REAL NOT NULL DEFAULT 0, importe_pagado REAL NOT NULL DEFAULT 0, forma_pago TEXT NOT NULL DEFAULT 'Efectivo', estado_pago TEXT NOT NULL DEFAULT 'No pagado', fecha_pago TEXT, creado_en TEXT DEFAULT CURRENT_TIMESTAMP, actualizado_en TEXT DEFAULT CURRENT_TIMESTAMP)")
    db.execute("CREATE TABLE IF NOT EXISTS notas_usuarios (id INTEGER PRIMARY KEY AUTOINCREMENT, usuario_id INTEGER NOT NULL, titulo TEXT NOT NULL, contenido TEXT NOT NULL, fecha_creacion TEXT DEFAULT CURRENT_TIMESTAMP, fecha_actualizacion TEXT DEFAULT CURRENT_TIMESTAMP, completada INTEGER NOT NULL DEFAULT 0)")
    db.execute("CREATE TABLE IF NOT EXISTS alarmas (id INTEGER PRIMARY KEY AUTOINCREMENT, cantidad INTEGER NOT NULL DEFAULT 0, descripcion TEXT NOT NULL, activo INTEGER NOT NULL DEFAULT 1, fecha_creacion TEXT DEFAULT CURRENT_TIMESTAMP, fecha_actualizacion TEXT DEFAULT CURRENT_TIMESTAMP)")
    db.execute("CREATE TABLE IF NOT EXISTS remates (id INTEGER PRIMARY KEY AUTOINCREMENT, origen TEXT NOT NULL DEFAULT 'propia', origen_id INTEGER NOT NULL DEFAULT 0, cliente TEXT NOT NULL, obra TEXT NOT NULL, pieza TEXT NOT NULL, lacado_color TEXT NOT NULL, tipo TEXT NOT NULL, modo_chapa TEXT NOT NULL DEFAULT 'normal', orientacion_chapa TEXT NOT NULL DEFAULT 'abajo', posicion_medidas TEXT NOT NULL DEFAULT 'interior', medida_1 REAL NOT NULL DEFAULT 0, medida_2 REAL NOT NULL DEFAULT 0, medida_3 REAL NOT NULL DEFAULT 0, medida_4 REAL NOT NULL DEFAULT 0, largura REAL NOT NULL DEFAULT 0, cantidad INTEGER NOT NULL DEFAULT 1, observaciones TEXT NOT NULL DEFAULT '', creado_en TEXT DEFAULT CURRENT_TIMESTAMP, actualizado_en TEXT DEFAULT CURRENT_TIMESTAMP)")
    asegurar_medida_4_remates_sqlite(db)
    inicializar_importes(db)
    inicializar_usuarios(db)
    db.commit()
    db.close()


def inicializar_usuarios(db):
    if db.execute("SELECT COUNT(*) AS cantidad FROM usuarios").fetchone()["cantidad"] == 0:
        from autenticacion import hash_password
        salt, hash_ = hash_password("AluCarpin2024")
        db.execute(
            "INSERT INTO usuarios (usuario, password_salt, password_hash, rol, activo) VALUES (?, ?, ?, ?, ?)",
            ("administrador", salt, hash_, "administrador", 1),
        )


@app.on_event("startup")
def startup():
    inicializar_base_datos()
    with conexion() as db:
        inicializar_cuentas(db, bool(DATABASE_URL))
        db.execute(
            "CREATE TABLE IF NOT EXISTS estados_ejecucion_trabajos ("
            "trabajo_id INTEGER PRIMARY KEY REFERENCES trabajos_propios(id) ON DELETE CASCADE, "
            "estado TEXT NOT NULL CHECK (estado IN ('Pendiente', 'Terminado')), "
            "actualizado_en TIMESTAMP DEFAULT CURRENT_TIMESTAMP)"
        )
        for tabla, columna, destino in (
            ("estados_ejecucion_faenas", "faena_id", "faenas"),
            ("estados_ejecucion_presupuestos", "presupuesto_id", "presupuestos"),
        ):
            db.execute(
                f"CREATE TABLE IF NOT EXISTS {tabla} ("
                f"{columna} BIGINT PRIMARY KEY REFERENCES {destino}(id) ON DELETE CASCADE, "
                "estado TEXT NOT NULL CHECK (estado IN ('Pendiente', 'Terminado')), "
                "actualizado_en TIMESTAMP DEFAULT CURRENT_TIMESTAMP)"
            )
        identificador = "BIGSERIAL PRIMARY KEY" if DATABASE_URL else "INTEGER PRIMARY KEY AUTOINCREMENT"
        db.execute(
            "CREATE TABLE IF NOT EXISTS remates_vinculos ("
            "remate_id BIGINT PRIMARY KEY REFERENCES remates(id) ON DELETE CASCADE, "
            "faena_id BIGINT REFERENCES faenas(id) ON DELETE RESTRICT, "
            "presupuesto_id BIGINT REFERENCES presupuestos(id) ON DELETE RESTRICT, "
            "trabajo_id BIGINT REFERENCES trabajos_propios(id) ON DELETE RESTRICT, "
            "CHECK ((CASE WHEN faena_id IS NULL THEN 0 ELSE 1 END + "
            "CASE WHEN presupuesto_id IS NULL THEN 0 ELSE 1 END + "
            "CASE WHEN trabajo_id IS NULL THEN 0 ELSE 1 END) = 1))"
        )
        db.execute(
            f"CREATE TABLE IF NOT EXISTS jornadas_propias (id {identificador}, "
            "presupuesto_id BIGINT REFERENCES presupuestos(id) ON DELETE RESTRICT, "
            "trabajo_id BIGINT REFERENCES trabajos_propios(id) ON DELETE RESTRICT, "
            "fecha DATE NOT NULL, "
            "CHECK ((presupuesto_id IS NOT NULL AND trabajo_id IS NULL) OR "
            "(presupuesto_id IS NULL AND trabajo_id IS NOT NULL)), "
            "UNIQUE (presupuesto_id, fecha), UNIQUE (trabajo_id, fecha))"
        )
        db.execute(
            f"CREATE TABLE IF NOT EXISTS pagos_faenas (id {identificador}, "
            "faena_id BIGINT NOT NULL REFERENCES faenas(id), fecha DATE, "
            "importe_iva DOUBLE PRECISION DEFAULT 0, importe_b DOUBLE PRECISION DEFAULT 0, "
            "observaciones TEXT, forma_pago TEXT DEFAULT 'Transferencia')"
        )
        db.execute(
            f"CREATE TABLE IF NOT EXISTS pagos_ingresos (id {identificador}, "
            "num_presupuesto TEXT NOT NULL, fecha DATE, "
            "importe_iva DOUBLE PRECISION DEFAULT 0, importe_b DOUBLE PRECISION DEFAULT 0, "
            "observaciones TEXT, forma_pago TEXT DEFAULT 'Transferencia')"
        )
        from importes_faenas import inicializar_beneficiarios
        inicializar_beneficiarios(db, bool(DATABASE_URL))


def usuario_actual(credenciales: HTTPAuthorizationCredentials = Depends(seguridad)):
    if not credenciales:
        raise HTTPException(status_code=401, detail="Debes iniciar sesión")
    usuario_id = usuario_desde_token(credenciales.credentials, SECRETO_SESION)
    if usuario_id is None:
        raise HTTPException(status_code=401, detail="Sesión no válida o caducada")
    with conexion() as db:
        usuario = db.execute(
            "SELECT id, usuario, rol, ayudante_id FROM usuarios WHERE id = ? AND activo = 1",
            (usuario_id,),
        ).fetchone()
    if not usuario:
        raise HTTPException(status_code=401, detail="Usuario no válido")
    return dict(usuario)


def administrador(usuario=Depends(usuario_actual)):
    if usuario["rol"] != "administrador":
        raise HTTPException(status_code=403, detail="Solo el administrador puede realizar esta acción")
    return usuario


router_resumen_privado, resumen_autorizado = crear_acceso_privado(conexion, administrador)
app.include_router(router_resumen_privado)
app.include_router(crear_diario(conexion, administrador))
app.include_router(crear_imputaciones(conexion, administrador, bool(DATABASE_URL)))
app.include_router(crear_tareas(conexion, administrador))
app.include_router(crear_almacen(conexion, usuario_actual, administrador))


def _normalizar_fila_conflicto(fila):
    resultado = dict(fila)
    for campo in (
        "base_comun", "version_escritorio", "version_app", "version_resuelta",
    ):
        valor = resultado.get(campo)
        if isinstance(valor, str):
            try:
                resultado[campo] = json.loads(valor)
            except json.JSONDecodeError as error:
                logger.error("Una versión del historial de conflictos no es JSON válido.")
                raise HTTPException(
                    status_code=500,
                    detail="El historial contiene una versión inválida.",
                ) from error
    return resultado


@app.get("/conflictos-sincronizacion")
def listar_conflictos_sincronizacion(
    estado: Literal["pendiente", "resuelto", "todos"] = "pendiente",
    usuario=Depends(administrador),
):
    consulta = (
        "SELECT id, tipo_registro, id_local, id_remoto, base_comun, "
        "version_escritorio, version_app, estado, opcion_resuelta, "
        "version_resuelta, opcion_solicitada, solicitado_en, solicitado_por, "
        "creado_en, resuelto_en, resuelto_por "
        "FROM conflictos_sincronizacion"
    )
    parametros = ()
    if estado != "todos":
        consulta += " WHERE estado = ?"
        parametros = (estado,)
    consulta += " ORDER BY creado_en DESC, id DESC"
    try:
        with conexion() as db:
            filas = db.execute(consulta, parametros).fetchall()
    except (sqlite3.Error, psycopg.Error) as error:
        logger.error("No se pudieron consultar los conflictos de sincronización.")
        raise HTTPException(
            status_code=503,
            detail="El historial de conflictos no está disponible. No se han cambiado datos.",
        ) from error
    return [_normalizar_fila_conflicto(fila) for fila in filas]


def _json_parametro_conflicto(valor):
    return json.dumps(valor, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


@app.post("/conflictos-sincronizacion", status_code=201)
def registrar_conflicto_sincronizacion(
    datos: ConflictoSincronizacionCreate,
    usuario=Depends(administrador),
):
    if datos.tipo_registro.startswith("gasto_") and datos.id_remoto is None:
        raise HTTPException(
            status_code=400,
            detail="Un conflicto de gasto necesita el identificador del registro de la app.",
        )
    json_marcador = "%s::jsonb" if DATABASE_URL else "?"
    valores = (
        datos.tipo_registro,
        datos.id_local,
        datos.id_remoto,
        _json_parametro_conflicto(datos.base_comun) if datos.base_comun is not None else None,
        _json_parametro_conflicto(datos.version_escritorio),
        _json_parametro_conflicto(datos.version_app),
    )
    try:
        with conexion() as db:
            fila = db.execute(
                "INSERT INTO conflictos_sincronizacion "
                "(tipo_registro, id_local, id_remoto, base_comun, "
                "version_escritorio, version_app) "
                f"VALUES (?, ?, ?, {json_marcador}, {json_marcador}, "
                f"{json_marcador}) RETURNING *",
                valores,
            ).fetchone()
    except sqlite3.IntegrityError as error:
        if "unique" in str(error).lower():
            raise HTTPException(
                status_code=409,
                detail="Ya existe un conflicto pendiente para este registro.",
            ) from error
        logger.error("No se pudo registrar un conflicto de sincronización.")
        raise HTTPException(
            status_code=503,
            detail="No se pudo guardar el conflicto; no se ha aplicado ninguna versión.",
        ) from error
    except psycopg.errors.UniqueViolation as error:
        raise HTTPException(
            status_code=409,
            detail="Ya existe un conflicto pendiente para este registro.",
        ) from error
    except (sqlite3.Error, psycopg.Error) as error:
        logger.error("No se pudo registrar un conflicto de sincronización.")
        raise HTTPException(
            status_code=503,
            detail="No se pudo guardar el conflicto; no se ha aplicado ninguna versión.",
        ) from error
    return _normalizar_fila_conflicto(fila)


@app.post("/conflictos-sincronizacion/{conflicto_id}/resolver", status_code=202)
def solicitar_resolucion_conflicto_sincronizacion(
    conflicto_id: int,
    datos: ConflictoSincronizacionSolicitud,
    usuario=Depends(administrador),
):
    try:
        with conexion() as db:
            conflicto = db.execute(
                "SELECT tipo_registro, id_remoto, estado, "
                "version_escritorio, version_app "
                "FROM conflictos_sincronizacion "
                "WHERE id = ?",
                (conflicto_id,),
            ).fetchone()
            if conflicto is None:
                raise HTTPException(
                    status_code=404, detail="El conflicto ya no existe."
                )
            if conflicto["estado"] != "pendiente":
                raise HTTPException(
                    status_code=409,
                    detail="El conflicto ya no está pendiente.",
                )
            conflicto = _normalizar_fila_conflicto(conflicto)
            eliminacion_faena = conflicto["tipo_registro"] == "faena" and any(
                conflicto[campo] == {"_eliminado": True}
                for campo in ("version_escritorio", "version_app")
            )
            if (
                conflicto["tipo_registro"] not in TIPOS_RESOLUBLES_DESDE_ESCRITORIO
                or eliminacion_faena
            ):
                raise HTTPException(
                    status_code=409,
                    detail=(
                        "Este conflicto requiere revisión desde el programa "
                        "de escritorio."
                    ),
                )
            if (
                conflicto["tipo_registro"] == "presupuesto"
                and (
                    "num_presupuesto" in conflicto["version_escritorio"]
                    or "num_presupuesto" in conflicto["version_app"]
                )
                and conflicto["version_escritorio"].get("num_presupuesto")
                != conflicto["version_app"].get("num_presupuesto")
            ):
                raise HTTPException(
                    status_code=409,
                    detail=(
                        "El número de presupuesto cambia entre versiones y "
                        "debe revisarse desde el programa de escritorio."
                    ),
                )
            if (
                datos.opcion == "app"
                and conflicto["id_remoto"] is None
                and conflicto["version_app"] != {"_eliminado": True}
            ):
                raise HTTPException(
                    status_code=409,
                    detail=(
                        "No hay una versión remota de la app que el programa "
                        "pueda validar; elige la versión del escritorio."
                    ),
                )
            fila = db.execute(
                "UPDATE conflictos_sincronizacion SET "
                "opcion_solicitada = ?, solicitado_en = CURRENT_TIMESTAMP, "
                "solicitado_por = ? WHERE id = ? AND estado = 'pendiente' "
                "RETURNING id, tipo_registro, id_local, id_remoto, base_comun, "
                "version_escritorio, version_app, estado, opcion_resuelta, "
                "version_resuelta, opcion_solicitada, solicitado_en, "
                "solicitado_por, creado_en, resuelto_en, resuelto_por",
                (datos.opcion, usuario["usuario"], conflicto_id),
            ).fetchone()
            if fila is None:
                raise HTTPException(
                    status_code=409,
                    detail="El conflicto cambió mientras se registraba la decisión.",
                )
    except (sqlite3.Error, psycopg.Error) as error:
        logger.error("No se pudo registrar la solicitud de resolución.")
        raise HTTPException(
            status_code=503,
            detail=(
                "No se pudo registrar la decisión; no se ha aplicado ninguna "
                "versión. Vuelve a intentarlo."
            ),
        ) from error
    return _normalizar_fila_conflicto(fila)


@app.get("/copias-seguridad")
def descargar_copia_seguridad(usuario=Depends(administrador), alcance: Literal["aplicacion", "completa"] = "aplicacion"):
    try:
        contenido, manifiesto = crear_respaldo(DATABASE_URL, DATABASE_PATH, alcance)
    except ErrorRespaldo as error:
        logger.error("No se pudo generar la copia de seguridad: %s", error)
        raise HTTPException(status_code=503, detail=str(error)) from error
    nombre = f"alucarpin-{alcance}-{manifiesto['motor']}-{datetime.now().strftime('%Y%m%d-%H%M%S')}.zip"
    return Response(contenido, media_type="application/zip", headers={
        "Content-Disposition": f'attachment; filename="{nombre}"',
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
        "X-Alucarpin-Motor": manifiesto["motor"],
        "X-Alucarpin-Alcance": alcance,
    })


@app.get("/salud")
def salud():
    return {"estado": "ok", "servicio": "AlucarpinSamitier"}


@app.post("/login")
def login(datos: LoginCreate):
    with conexion() as db:
        usuario = db.execute(
            "SELECT id, usuario, password_salt, password_hash, rol, ayudante_id FROM usuarios WHERE usuario = ? AND activo = 1",
            (datos.usuario.strip().lower(),),
        ).fetchone()
    if not usuario or not password_valida(datos.password, usuario["password_salt"], usuario["password_hash"]):
        raise HTTPException(status_code=401, detail="Usuario o contraseña incorrectos")
    return {
        "token": crear_token(usuario["id"], SECRETO_SESION),
        "usuario": usuario["usuario"],
        "rol": usuario["rol"],
        "ayudante_id": usuario["ayudante_id"],
    }


@app.get("/yo")
def yo(usuario=Depends(usuario_actual)):
    return usuario


@app.get("/usuarios")
def listar_usuarios(usuario=Depends(administrador)):
    with conexion() as db:
        filas = db.execute(
            """
            SELECT u.id, u.usuario, u.rol, u.ayudante_id,
                   a.nombre AS nombre_ayudante, u.activo
            FROM usuarios AS u
            LEFT JOIN ayudantes AS a ON a.id = u.ayudante_id
            ORDER BY u.rol, u.usuario
            """
        ).fetchall()
    return [dict(fila) for fila in filas]


@app.get("/resumen-gestion")
def resumen_gestion(usuario=Depends(administrador)):
    avisos = []

    def consultar(consulta, etiqueta):
        try:
            with conexion() as db:
                return [dict(fila) for fila in db.execute(consulta).fetchall()]
        except Exception as error:
            avisos.append(f"{etiqueta}: {type(error).__name__}")
            return []

    faenas = consultar(
        "SELECT id, cliente, obra, fecha, ubicacion, poblacion, precio, ayudantes "
        "FROM faenas ORDER BY fecha DESC, id DESC",
        "faenas",
    )
    presupuestos = consultar(
        "SELECT id, cliente, num_presupuesto, fecha, bruto, iva, "
        "presupuesto_final, estado FROM presupuestos ORDER BY fecha DESC, id DESC",
        "presupuestos",
    )
    gastos = []
    for nombres, tipo in (
        (("gastos_faenas_extras", "gasto_faenas"), "faena"),
        (("gastos_presupuestos", "gasto_presupuesto"), "presupuesto"),
    ):
        for tabla in nombres:
            filas = consultar(
                f"SELECT id, proveedor, concepto, importe, "
                f"COALESCE(importe_pagado, pagado, 0) AS importe_pagado, "
                f"forma_pago, fecha, estado_pago, categoria FROM {tabla} "
                f"ORDER BY fecha DESC, id DESC",
                tabla,
            )
            if filas or not avisos or not avisos[-1].startswith(tabla + ":"):
                for gasto in filas:
                    gasto["tipo"] = tipo
                    gasto["tabla_gasto"] = tabla
                gastos.extend(filas)
                break

    with conexion() as db:
        gastos = incluir_gastos_jornadas(db, gastos)
    return {
        "faenas": faenas,
        "presupuestos": presupuestos,
        "gastos": gastos,
        "totales": {
            "faenas": len(faenas),
            "presupuestos": len(presupuestos),
            "gastos": len(gastos),
        },
        "avisos": avisos,
    }


@app.get("/panel-resumen")
def panel_resumen(usuario=Depends(resumen_autorizado)):
    from datetime import timedelta

    hoy = date.today()
    limite = hoy + timedelta(days=7)
    alarmas = listar_alarmas(usuario)
    pendientes = [a for a in alarmas if a["tipo"] == "trabajo" and a["estado"] == "Pendiente"]
    cobros = [a for a in alarmas if a["tipo"] == "cobro"]
    importe_cobros = 0
    cobros_sin_importe = 0
    for alarma in cobros:
        importe = float(alarma["pendiente_cobro"])
        if importe > 0:
            importe_cobros += importe
        else:
            cobros_sin_importe += 1

    avisos = []
    for alarma in alarmas:
        if alarma["tipo"] not in ("nota", "cita") or alarma["estado"] != "Pendiente":
            continue
        fecha = alarma.get("fecha")
        if not fecha:
            continue
        fecha = fecha if isinstance(fecha, date) else date.fromisoformat(str(fecha))
        if fecha <= limite:
            avisos.append({**alarma, "fecha": fecha.isoformat(), "vencido": fecha < hoy})
    avisos.sort(key=lambda a: (a["fecha"], str(a.get("hora") or ""), a["tipo"], a["referencia_id"]))

    with conexion() as db:
        fichajes = [dict(f) for f in db.execute(
            "SELECT * FROM fichajes_ayudantes WHERE fecha <= ? ORDER BY ayudante_id, fecha, id",
            (hoy.isoformat(),),
        ).fetchall()]
        pagos = obtener_pagos_fichajes(db, fichajes)
        grupos = {}
        for fichaje in fichajes:
            grupos.setdefault((fichaje["ayudante_id"], fichaje["fecha"]), []).append(fichaje)
        jornadas = [agrupar_pagos_dia(db, grupo, pagos) for grupo in grupos.values()]
    estados = {"pagadas": 0, "parciales": 0, "pendientes": 0, "revision": 0, "sin_registro": 0}
    importe_pagos = 0
    for jornada in jornadas:
        if jornada["revision"]:
            estados["revision"] += 1
        elif not jornada["pagos_existentes"]:
            estados["sin_registro"] += 1
        else:
            pago = jornada["pago"]
            estado = pago["estado_pago"]
            estados["pagadas" if estado == "Pagado" else "parciales" if estado == "Parcial" else "pendientes"] += 1
            importe_pagos += max(float(pago["importe"]) - float(pago["importe_pagado"]), 0)
    return {
        "fecha": hoy.isoformat(),
        "trabajos": {
            "pendientes": len(pendientes),
            "vencidos": sum(str(a.get("fecha") or "")[:10] < hoy.isoformat() for a in pendientes if a.get("fecha")),
        },
        "cobros": {"pendientes": len(cobros), "importe_pendiente": round(importe_cobros, 2),
                   "sin_importe": cobros_sin_importe},
        "ayudantes": {**estados, "jornadas": len(jornadas), "importe_pendiente_registrado": round(importe_pagos, 2)},
        "agenda": {"hasta": limite.isoformat(), "total": len(avisos),
                   "vencidos": sum(a["vencido"] for a in avisos), "avisos": avisos[:8]},
    }


@app.get("/resumen-economico")
def resumen_economico(
    desde: Optional[date] = None, hasta: Optional[date] = None,
    usuario=Depends(resumen_autorizado),
):
    from resumen_economico import calcular_resumen, periodo_actual

    hoy = date.today()
    inicio, fin = periodo_actual(hoy)
    desde, hasta = desde or inicio, hasta or fin
    if desde > hasta:
        raise HTTPException(status_code=400, detail="La fecha inicial no puede ser posterior a la final.")
    with conexion() as db:
        return calcular_resumen(db, desde, hasta, hoy, bool(DATABASE_URL))


@app.get("/gastos")
def listar_gastos(
    tipo: Optional[Literal["faena", "presupuesto", "jornada"]] = None,
    usuario=Depends(administrador),
):
    configuraciones = (
        (("gastos_faenas_extras", "gasto_faenas"), "faena"),
        (("gastos_presupuestos", "gasto_presupuesto"), "presupuesto"),
    )
    resultado = []
    with conexion() as db:
        for nombres, tipo_gasto in configuraciones:
            tabla = next(
                (
                    nombre for nombre in nombres
                    if db.execute(
                        "SELECT 1 FROM information_schema.tables "
                        "WHERE table_schema = 'public' AND table_name = ?",
                        (nombre,),
                    ).fetchone()
                ),
                None,
            ) if DATABASE_URL else next(
                (
                    nombre for nombre in nombres
                    if db.execute(
                        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
                        (nombre,),
                    ).fetchone()
                ),
                None,
            )
            if not tabla:
                continue
            referencia = "faena_id" if tipo_gasto == "faena" else "num_presupuesto"
            filas = db.execute(
                f"SELECT id, {referencia}, proveedor, concepto, importe, "
                f"COALESCE(importe_pagado, pagado, 0) AS importe_pagado, "
                f"forma_pago, fecha, estado_pago, categoria FROM {tabla} "
                f"ORDER BY fecha DESC, id DESC"
            ).fetchall()
            for fila in filas:
                gasto = dict(fila)
                gasto["tipo"] = tipo_gasto
                gasto["tabla_gasto"] = tabla
                gasto["pendiente"] = round(
                    max(float(gasto["importe"] or 0) - float(gasto["importe_pagado"] or 0), 0),
                    2,
                )
                resultado.append(gasto)
        resultado = incluir_gastos_jornadas(db, resultado)
    return [gasto for gasto in resultado if not tipo or gasto["tipo"] == tipo]


@app.post("/gastos", status_code=201)
def crear_gasto(datos: GastoCreate, usuario=Depends(administrador)):
    if datos.tipo == "faena" and datos.faena_id is None:
        raise HTTPException(status_code=400, detail="El gasto de faena necesita una faena")
    if datos.tipo == "presupuesto" and not datos.num_presupuesto:
        raise HTTPException(status_code=400, detail="El gasto de presupuesto necesita un número")

    nombres = (
        ("gastos_faenas_extras", "gasto_faenas")
        if datos.tipo == "faena"
        else ("gastos_presupuestos", "gasto_presupuesto")
    )
    columnas = [
        "concepto", "proveedor", "fecha", "importe", "bruto", "iva",
        "estado_pago", "forma_pago", "categoria", "numero_documento",
    ]
    valores = [
        datos.concepto.strip(), datos.proveedor.strip(),
        datos.fecha.isoformat() if datos.fecha else None, datos.importe,
        datos.bruto, datos.iva, datos.estado_pago, datos.forma_pago.strip(),
        datos.categoria.strip(), datos.numero_documento.strip(),
    ]
    if datos.tipo == "faena":
        columnas.insert(0, "faena_id")
        valores.insert(0, datos.faena_id)
        columnas.extend(["pagado", "importe_pagado"])
        valores.extend([0, 0])
    else:
        columnas.insert(0, "num_presupuesto")
        valores.insert(0, datos.num_presupuesto.strip())
        columnas.extend(["importe_pagado", "resto_pago", "pagado"])
        valores.extend([0, datos.importe, 0])

    with conexion() as db:
        if datos.tipo == "faena":
            existe = db.execute("SELECT 1 FROM faenas WHERE id = ?", (datos.faena_id,)).fetchone()
        else:
            existe = db.execute(
                "SELECT 1 FROM presupuestos WHERE num_presupuesto = ?",
                (datos.num_presupuesto.strip(),),
            ).fetchone()
        if not existe:
            raise HTTPException(status_code=400, detail="El destino del gasto no existe")

        tabla = next(
            (
                nombre for nombre in nombres
                if db.execute(
                    "SELECT 1 FROM information_schema.tables "
                    "WHERE table_schema = 'public' AND table_name = ?",
                    (nombre,),
                ).fetchone()
            ),
            None,
        ) if DATABASE_URL else next(
            (
                nombre for nombre in nombres
                if db.execute(
                    "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
                    (nombre,),
                ).fetchone()
            ),
            None,
        )
        if not tabla:
            raise HTTPException(status_code=503, detail="La tabla de gastos no está disponible")
        nombres_columnas = ", ".join(columnas)
        marcadores = ", ".join("?" for _ in columnas)
        if DATABASE_URL:
            fila = db.execute(
                f"INSERT INTO {tabla} ({nombres_columnas}) VALUES ({marcadores}) RETURNING *",
                valores,
            ).fetchone()
        else:
            db.execute(
                f"INSERT INTO {tabla} ({nombres_columnas}) VALUES ({marcadores})",
                valores,
            )
            fila = db.execute(
                f"SELECT * FROM {tabla} WHERE id = last_insert_rowid()"
            ).fetchone()
    resultado = dict(fila)
    resultado["tipo"] = datos.tipo
    return resultado


@app.patch("/gastos/{tipo}/{gasto_id}")
def modificar_gasto(
    tipo: Literal["faena", "presupuesto"],
    gasto_id: int,
    datos: GastoCreate,
    usuario=Depends(administrador),
):
    if datos.tipo != tipo:
        raise HTTPException(status_code=400, detail="El tipo de la ruta y del gasto no coincide")
    nombres = (
        ("gastos_faenas_extras", "gasto_faenas")
        if tipo == "faena"
        else ("gastos_presupuestos", "gasto_presupuesto")
    )
    columnas = ["concepto", "proveedor", "fecha", "importe", "bruto", "iva", "estado_pago", "forma_pago", "categoria", "numero_documento"]
    valores = [
        datos.concepto.strip(), datos.proveedor.strip(),
        datos.fecha.isoformat() if datos.fecha else None, datos.importe,
        datos.bruto, datos.iva, datos.estado_pago, datos.forma_pago.strip(),
        datos.categoria.strip(), datos.numero_documento.strip(),
    ]
    if tipo == "faena":
        if datos.faena_id is None:
            raise HTTPException(status_code=400, detail="El gasto de faena necesita una faena")
        columnas.insert(0, "faena_id")
        valores.insert(0, datos.faena_id)
    else:
        if not datos.num_presupuesto:
            raise HTTPException(status_code=400, detail="El gasto de presupuesto necesita un número")
        columnas.insert(0, "num_presupuesto")
        valores.insert(0, datos.num_presupuesto.strip())
    asignaciones = ", ".join(f"{columna} = ?" for columna in columnas)

    with conexion() as db:
        tabla = next(
            (
                nombre for nombre in nombres
                if db.execute(
                    "SELECT 1 FROM information_schema.tables "
                    "WHERE table_schema = 'public' AND table_name = ?",
                    (nombre,),
                ).fetchone()
            ),
            None,
        ) if DATABASE_URL else next(
            (
                nombre for nombre in nombres
                if db.execute(
                    "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
                    (nombre,),
                ).fetchone()
            ),
            None,
        )
        if not tabla:
            raise HTTPException(status_code=503, detail="La tabla de gastos no está disponible")
        if tipo == "faena":
            existe = db.execute("SELECT 1 FROM faenas WHERE id = ?", (datos.faena_id,)).fetchone()
        else:
            existe = db.execute(
                "SELECT 1 FROM presupuestos WHERE num_presupuesto = ?",
                (datos.num_presupuesto.strip(),),
            ).fetchone()
        if not existe:
            raise HTTPException(status_code=400, detail="El destino del gasto no existe")
        cursor = db.execute(
            f"UPDATE {tabla} SET {asignaciones} WHERE id = ?",
            [*valores, gasto_id],
        )
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Gasto no encontrado")
        fila = db.execute(f"SELECT * FROM {tabla} WHERE id = ?", (gasto_id,)).fetchone()
    resultado = dict(fila)
    resultado["tipo"] = tipo
    return resultado


@app.delete("/gastos/{tipo}/{gasto_id}")
def borrar_gasto(
    tipo: Literal["faena", "presupuesto"],
    gasto_id: int,
    usuario=Depends(administrador),
):
    nombres = (
        ("gastos_faenas_extras", "gasto_faenas")
        if tipo == "faena"
        else ("gastos_presupuestos", "gasto_presupuesto")
    )
    with conexion() as db:
        tabla = next(
            (
                nombre for nombre in nombres
                if db.execute(
                    "SELECT 1 FROM information_schema.tables "
                    "WHERE table_schema = 'public' AND table_name = ?",
                    (nombre,),
                ).fetchone()
            ),
            None,
        ) if DATABASE_URL else next(
            (
                nombre for nombre in nombres
                if db.execute(
                    "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
                    (nombre,),
                ).fetchone()
            ),
            None,
        )
        if not tabla:
            raise HTTPException(status_code=503, detail="La tabla de gastos no está disponible")
        cursor = db.execute(f"DELETE FROM {tabla} WHERE id = ?", (gasto_id,))
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Gasto no encontrado")
    return {"eliminado": True, "id": gasto_id, "tipo": tipo}


@app.post("/gastos/{tipo}/{gasto_id}/pagos", status_code=201)
def registrar_pago_gasto(
    tipo: Literal["faena", "presupuesto"],
    gasto_id: int,
    pago: PagoGastoCreate,
    usuario=Depends(administrador),
):
    nombres_gasto = (
        ("gastos_faenas_extras", "gasto_faenas")
        if tipo == "faena"
        else ("gastos_presupuestos", "gasto_presupuesto")
    )
    with conexion() as db:
        tabla_gasto = next(
            (
                nombre for nombre in nombres_gasto
                if db.execute(
                    "SELECT 1 FROM information_schema.tables "
                    "WHERE table_schema = 'public' AND table_name = ?",
                    (nombre,),
                ).fetchone()
            ),
            None,
        ) if DATABASE_URL else next(
            (
                nombre for nombre in nombres_gasto
                if db.execute(
                    "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
                    (nombre,),
                ).fetchone()
            ),
            None,
        )
        if not tabla_gasto:
            raise HTTPException(status_code=503, detail="La tabla de gastos no está disponible")
        gasto = db.execute(
            f"SELECT id, importe, COALESCE(importe_pagado, pagado, 0) AS importe_pagado "
            f"FROM {tabla_gasto} WHERE id = ?",
            (gasto_id,),
        ).fetchone()
        if not gasto:
            raise HTTPException(status_code=404, detail="Gasto no encontrado")

        nombres_pagos = ("pagos_gastos",)
        tabla_pagos = next(
            (
                nombre for nombre in nombres_pagos
                if db.execute(
                    "SELECT 1 FROM information_schema.tables "
                    "WHERE table_schema = 'public' AND table_name = ?",
                    (nombre,),
                ).fetchone()
            ),
            None,
        ) if DATABASE_URL else next(
            (
                nombre for nombre in nombres_pagos
                if db.execute(
                    "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
                    (nombre,),
                ).fetchone()
            ),
            None,
        )
        if not tabla_pagos:
            raise HTTPException(status_code=503, detail="La tabla de pagos de gastos no está disponible")
        importe_pagado = float(gasto["importe_pagado"] or 0) + pago.importe
        estado = "Pagado" if importe_pagado >= float(gasto["importe"] or 0) else "Parcial"
        importe_banco = pago.importe if pago.forma_pago.lower() != "efectivo" else 0
        importe_efectivo = pago.importe if pago.forma_pago.lower() == "efectivo" else 0
        if DATABASE_URL:
            fila_pago = db.execute(
                f"INSERT INTO {tabla_pagos} "
                "(gasto_id, fecha, importe_banco, importe_efectivo, observaciones, tipo_gasto, importe, forma_pago) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?) RETURNING *",
                (gasto_id, pago.fecha.isoformat() if pago.fecha else None,
                 importe_banco, importe_efectivo, pago.observaciones,
                 tipo, pago.importe, pago.forma_pago),
            ).fetchone()
        else:
            db.execute(
                f"INSERT INTO {tabla_pagos} "
                "(gasto_id, fecha, importe_banco, importe_efectivo, observaciones, tipo_gasto, importe, forma_pago) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (gasto_id, pago.fecha.isoformat() if pago.fecha else None,
                 importe_banco, importe_efectivo, pago.observaciones,
                 tipo, pago.importe, pago.forma_pago),
            )
            fila_pago = db.execute(
                f"SELECT * FROM {tabla_pagos} WHERE id = last_insert_rowid()"
            ).fetchone()
        db.execute(
            f"UPDATE {tabla_gasto} SET importe_pagado = ?, pagado = ?, estado_pago = ? WHERE id = ?",
            (importe_pagado, importe_pagado, estado, gasto_id),
        )
    return {"pago": dict(fila_pago), "importe_pagado": importe_pagado, "estado_pago": estado}


@app.get("/gastos/{tipo}/{gasto_id}/pagos")
def listar_pagos_gasto(
    tipo: Literal["faena", "presupuesto"],
    gasto_id: int,
    usuario=Depends(administrador),
):
    with conexion() as db:
        existe = db.execute(
            "SELECT 1 FROM pagos_gastos WHERE gasto_id = ? AND tipo_gasto = ? LIMIT 1",
            (gasto_id, tipo),
        ).fetchone()
        if not existe:
            nombres_gasto = (
                ("gastos_faenas_extras", "gasto_faenas")
                if tipo == "faena"
                else ("gastos_presupuestos", "gasto_presupuesto")
            )
            tabla = next(
                (
                    nombre for nombre in nombres_gasto
                    if db.execute(
                        "SELECT 1 FROM information_schema.tables "
                        "WHERE table_schema = 'public' AND table_name = ?",
                        (nombre,),
                    ).fetchone()
                ),
                None,
            ) if DATABASE_URL else next(
                (
                    nombre for nombre in nombres_gasto
                    if db.execute(
                        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
                        (nombre,),
                    ).fetchone()
                ),
                None,
            )
            if not tabla or not db.execute(
                f"SELECT 1 FROM {tabla} WHERE id = ?", (gasto_id,)
            ).fetchone():
                raise HTTPException(status_code=404, detail="Gasto no encontrado")
        filas = db.execute(
            "SELECT id, gasto_id, fecha, importe_banco, importe_efectivo, "
            "observaciones, tipo_gasto, importe, forma_pago "
            "FROM pagos_gastos WHERE gasto_id = ? AND tipo_gasto = ? ORDER BY fecha DESC, id DESC",
            (gasto_id, tipo),
        ).fetchall()
    return [dict(fila) for fila in filas]


@app.get("/citas")
def listar_citas(usuario=Depends(administrador)):
    with conexion() as db:
        filas = db.execute(
            "SELECT * FROM citas_agenda ORDER BY fecha, hora, id"
        ).fetchall()
    return [dict(fila) for fila in filas]


def consultar_estados_obras(db):
    filas = db.execute("""
        SELECT f.id AS origen_id, 'faena' AS origen, f.fecha AS fecha_inicio,
               f.cliente, f.obra, f.ubicacion, f.poblacion,
               COALESCE(f.importe_acordado, f.precio, 0) - COALESCE(p.terceros,0) AS importe,
               COALESCE(p.cobrado, 0) AS importe_cobrado,
               COALESCE(e.estado, 'Pendiente') AS estado_ejecucion,
               '' AS estado_presupuesto, NULL AS num_presupuesto,
               COALESCE(f.importe_acordado, f.precio, 0) AS importe_total_obra,
               COALESCE(p.terceros,0) AS parte_terceros
        FROM faenas f
        LEFT JOIN estados_ejecucion_faenas e ON e.faena_id = f.id
        LEFT JOIN (
            SELECT faena_id,
                SUM(CASE WHEN TRIM(beneficiario)='' THEN COALESCE(importe_iva,0)+COALESCE(importe_b,0) ELSE 0 END) AS cobrado,
                SUM(CASE WHEN TRIM(beneficiario)<>'' THEN COALESCE(importe_iva,0)+COALESCE(importe_b,0) ELSE 0 END) AS terceros
            FROM pagos_faenas GROUP BY faena_id
        ) p ON p.faena_id = f.id
        UNION ALL
        SELECT b.id AS origen_id, 'presupuesto' AS origen, b.fecha AS fecha_inicio,
               b.cliente, 'Presupuesto' AS obra, '' AS ubicacion, '' AS poblacion,
               b.presupuesto_final AS importe, COALESCE(p.cobrado, 0) AS importe_cobrado,
               COALESCE(e.estado, CASE WHEN UPPER(TRIM(b.estado)) = 'COMPLETADO'
                    THEN 'Terminado' ELSE 'Pendiente' END) AS estado_ejecucion,
               b.estado AS estado_presupuesto, b.num_presupuesto,
               b.presupuesto_final AS importe_total_obra, 0 AS parte_terceros
        FROM presupuestos b
        LEFT JOIN estados_ejecucion_presupuestos e ON e.presupuesto_id = b.id
        LEFT JOIN (
            SELECT num_presupuesto, SUM(COALESCE(importe_iva, 0) + COALESCE(importe_b, 0)) AS cobrado
            FROM pagos_ingresos GROUP BY num_presupuesto
        ) p ON p.num_presupuesto = b.num_presupuesto
        WHERE UPPER(TRIM(b.estado)) IN ('ACEPTADO', 'COMPLETADO')
    """).fetchall()
    resultado = []
    for fila in filas:
        obra = dict(fila)
        obra["importe"] = round(float(obra["importe"] or 0), 2)
        obra["importe_cobrado"] = round(float(obra["importe_cobrado"] or 0), 2)
        historico = str(obra["estado_presupuesto"]).strip().upper() == "COMPLETADO"
        obra["pendiente_cobro"] = 0 if historico else round(max(obra["importe"] - obra["importe_cobrado"], 0), 2)
        obra["estado_cobro"] = "Cobrado" if historico or obra["importe"] > 0 and obra["pendiente_cobro"] == 0 else "No cobrado"
        if obra["origen"] == "presupuesto":
            obra["obra"] = f"Presupuesto nº {obra['num_presupuesto']}" if obra["num_presupuesto"] else f"Presupuesto provisional #{obra['origen_id']}"
        resultado.append(obra)
    return resultado


@app.get("/alarmas")
def listar_alarmas(usuario=Depends(administrador)):
    with conexion() as db:
        notas = db.execute("SELECT id, fecha_recordatorio AS fecha, hora, cliente, ubicacion, poblacion, motivo AS detalle, estado FROM seguimientos_agenda WHERE estado IN ('Pendiente', 'Archivado')").fetchall()
        citas = db.execute("SELECT id, fecha, hora, cliente, ubicacion, poblacion, observaciones AS detalle, estado FROM citas_agenda WHERE estado IN ('Pendiente', 'Archivado')").fetchall()
        trabajos = db.execute(
            "SELECT t.id, t.fecha_inicio AS fecha, '' AS hora, t.cliente, t.ubicacion, "
            "t.poblacion, t.obra AS detalle, t.estado_cobro, t.importe, 'propio' AS origen, "
            "COALESCE(e.estado, 'Pendiente') AS estado_ejecucion "
            "FROM trabajos_propios t LEFT JOIN estados_ejecucion_trabajos e ON e.trabajo_id = t.id "
            "WHERE t.tipo <> 'alucarpin'"
        ).fetchall()
        cuentas_reparacion = resumenes_cuentas(db, [
            dict(t) for t in db.execute("SELECT * FROM trabajos_propios WHERE tipo='reparacion'").fetchall()])
        obras = consultar_estados_obras(db)
    alarmas = []
    for fila in notas:
        item = dict(fila); item.update(tipo="nota", referencia_id=item.pop("id")); alarmas.append(item)
    for fila in citas:
        item = dict(fila); item.update(tipo="cita", referencia_id=item.pop("id")); alarmas.append(item)
    for fila in trabajos:
        datos = dict(fila)
        ident = datos.pop("id")
        ejecucion = datos.pop("estado_ejecucion")
        cobro = datos.pop("estado_cobro")
        cuenta = cuentas_reparacion.get(ident)
        pendiente = cuenta["pendiente_cobro"] if cuenta else max(float(datos["importe"] or 0), 0)
        if cuenta:
            cobro = cuenta["estado_cobro"]
        alarmas.append({**datos, "tipo": "trabajo", "referencia_id": ident,
                        "estado": "Archivado" if ejecucion == "Terminado" else "Pendiente",
                        "estado_ejecucion": ejecucion})
        if cobro != "Cobrado":
            alarmas.append({**datos, "tipo": "cobro", "referencia_id": ident, "estado": "No cobrado",
                            "pendiente_cobro": pendiente})
    for obra in obras:
        datos = {
            "fecha": obra["fecha_inicio"], "hora": "", "cliente": obra["cliente"],
            "ubicacion": obra["ubicacion"], "poblacion": obra["poblacion"],
            "detalle": obra["obra"], "origen": obra["origen"], "referencia_id": obra["origen_id"],
        }
        ejecucion = obra["estado_ejecucion"]
        alarmas.append({**datos, "tipo": "trabajo", "estado_ejecucion": ejecucion,
                        "estado": "Archivado" if ejecucion == "Terminado" else "Pendiente"})
        if obra["pendiente_cobro"] > 0:
            alarmas.append({**datos, "tipo": "cobro", "estado": "No cobrado",
                            "importe": obra["importe"], "importe_cobrado": obra["importe_cobrado"],
                            "pendiente_cobro": obra["pendiente_cobro"]})
    return sorted(alarmas, key=lambda item: (str(item.get("fecha") or ""), str(item.get("hora") or "")))

@app.patch("/trabajos/{trabajo_id}/ejecucion")
def actualizar_ejecucion_trabajo(
    trabajo_id: int, datos: EstadoEjecucionUpdate, usuario=Depends(administrador),
    origen: Literal["propio", "faena", "presupuesto"] = "propio",
):
    tablas = {
        "propio": ("trabajos_propios", "estados_ejecucion_trabajos", "trabajo_id"),
        "faena": ("faenas", "estados_ejecucion_faenas", "faena_id"),
        "presupuesto": ("presupuestos", "estados_ejecucion_presupuestos", "presupuesto_id"),
    }
    destino, estados, columna = tablas[origen]
    with conexion() as db:
        if not db.execute(f"SELECT id FROM {destino} WHERE id = ?", (trabajo_id,)).fetchone():
            raise HTTPException(status_code=404, detail="Trabajo no encontrado")
        if origen == "propio" and db.execute(
            "SELECT id FROM trabajos_propios WHERE id=? AND tipo='alucarpin'", (trabajo_id,),
        ).fetchone():
            raise HTTPException(409, "Alucarpin registra actividad diaria, no ejecución de una obra.")
        db.execute(
            f"INSERT INTO {estados} ({columna}, estado) VALUES (?, ?) "
            f"ON CONFLICT ({columna}) DO UPDATE SET estado = excluded.estado, actualizado_en = CURRENT_TIMESTAMP",
            (trabajo_id, datos.estado),
        )
    return {"trabajo_id": trabajo_id, "origen": origen, "estado": datos.estado}


@app.post("/calendario/silenciar")
def silenciar_dia(datos: SilencioCalendarioCreate, usuario=Depends(administrador)):
    fecha = datos.fecha.isoformat()
    with conexion() as db:
        if DATABASE_URL:
            db.execute("INSERT INTO calendario_silencios (fecha, motivo) VALUES (?, ?) ON CONFLICT (fecha) DO UPDATE SET motivo = EXCLUDED.motivo", (fecha, datos.motivo.strip() or "Sin sonido"))
        else:
            db.execute("INSERT OR REPLACE INTO calendario_silencios (fecha, motivo) VALUES (?, ?)", (fecha, datos.motivo.strip() or "Sin sonido"))
    return {"fecha": fecha, "silenciado": True}


def insertar_cita(db, datos: CitaCreate):
    valores = datos.model_dump()
    valores["fecha"] = valores["fecha"].isoformat()
    valores = {clave: valor.strip() if isinstance(valor, str) else valor for clave, valor in valores.items()}
    columnas = ", ".join(valores)
    marcadores = ", ".join("?" for _ in valores)
    if DATABASE_URL:
        fila = db.execute(
            f"INSERT INTO citas_agenda ({columnas}) VALUES ({marcadores}) RETURNING *",
            tuple(valores.values()),
        ).fetchone()
    else:
        db.execute(f"INSERT INTO citas_agenda ({columnas}) VALUES ({marcadores})", tuple(valores.values()))
        fila = db.execute("SELECT * FROM citas_agenda WHERE id = last_insert_rowid()").fetchone()
    return dict(fila)


@app.post("/citas", status_code=201)
def crear_cita(datos: CitaCreate, usuario=Depends(administrador)):
    with conexion() as db:
        return insertar_cita(db, datos)


@app.patch("/citas/{cita_id}")
def modificar_cita(cita_id: int, datos: CitaUpdate, usuario=Depends(administrador)):
    valores = datos.model_dump()
    valores["fecha"] = valores["fecha"].isoformat()
    valores = {clave: valor.strip() if isinstance(valor, str) else valor for clave, valor in valores.items()}
    asignaciones = ", ".join(f"{clave} = ?" for clave in valores)
    with conexion() as db:
        cursor = db.execute(
            f"UPDATE citas_agenda SET {asignaciones}, actualizado_en = CURRENT_TIMESTAMP WHERE id = ?",
            [*valores.values(), cita_id],
        )
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Cita no encontrada")
        fila = db.execute("SELECT * FROM citas_agenda WHERE id = ?", (cita_id,)).fetchone()
    return dict(fila)


@app.patch("/citas/{cita_id}/estado")
def modificar_estado_cita(cita_id: int, datos: CitaEstadoUpdate, usuario=Depends(administrador)):
    with conexion() as db:
        cursor = db.execute(
            "UPDATE citas_agenda SET estado = ?, actualizado_en = CURRENT_TIMESTAMP WHERE id = ?",
            (datos.estado, cita_id),
        )
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Cita no encontrada")
        fila = db.execute("SELECT * FROM citas_agenda WHERE id = ?", (cita_id,)).fetchone()
    return dict(fila)


@app.delete("/citas/{cita_id}")
def borrar_cita(cita_id: int, usuario=Depends(administrador)):
    with conexion() as db:
        cursor = db.execute("DELETE FROM citas_agenda WHERE id = ?", (cita_id,))
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Cita no encontrada")
    return {"eliminada": True}


@app.post("/citas/{cita_id}/convertir", status_code=201)
def convertir_cita(cita_id: int, usuario=Depends(administrador)):
    try:
        with conexion() as db:
            cita = db.execute(
                "UPDATE citas_agenda SET estado = 'Realizada', "
                "convertida_en = CURRENT_TIMESTAMP, actualizado_en = CURRENT_TIMESTAMP "
                "WHERE id = ? AND estado = 'Pendiente' AND convertida_en IS NULL "
                "RETURNING *", (cita_id,),
            ).fetchone()
            if not cita:
                if not db.execute("SELECT id FROM citas_agenda WHERE id = ?", (cita_id,)).fetchone():
                    raise HTTPException(status_code=404, detail="Cita no encontrada")
                raise HTTPException(
                    status_code=409,
                    detail="Solo se puede convertir una cita pendiente que no se haya convertido antes. "
                    "Revisa el listado y Mi control antes de continuar.",
                )
            tipo = cita["tipo"]
            if tipo not in {"faena", "presupuesto", "reparacion"}:
                raise HTTPException(status_code=400, detail="Esta cita es de planificación y no se convierte en un trabajo contable")
            cliente = cita["cliente"] or "Sin cliente"
            obra = cita["observaciones"] or tipo.title()
            if tipo == "faena":
                fila = db.execute(
                    "INSERT INTO faenas (cliente, obra, fecha, ubicacion, poblacion, precio, ayudantes, estado_revision) VALUES (?, ?, ?, ?, ?, 0, 'No', 'Pendiente de revisar') RETURNING *",
                    (cliente, obra, cita["fecha"], cita["ubicacion"] or "", cita["poblacion"] or ""),
                ).fetchone()
                origen = "faena"
            elif tipo == "presupuesto":
                fila = db.execute(
                    "INSERT INTO presupuestos (cliente, num_presupuesto, fecha, bruto, iva, total_iva, presupuesto_iva, efectivo, estado, presupuesto_final, estado_revision) VALUES (?, NULL, ?, 0, 0, 0, 0, 0, 'Presupuesto', 0, 'Pendiente de revisar') RETURNING *",
                    (cliente, cita["fecha"]),
                ).fetchone()
                origen = "presupuesto"
            else:
                fila = db.execute(
                    "INSERT INTO trabajos_propios (tipo, fecha_inicio, cliente, obra, ubicacion, poblacion, observaciones, importe, estado_cobro, estado_revision) VALUES ('reparacion', ?, ?, ?, ?, ?, ?, 0, 'No cobrado', 'Pendiente de revisar') RETURNING *",
                    (cita["fecha"], cliente, obra, cita["ubicacion"] or "", cita["poblacion"] or "", cita["observaciones"] or ""),
                ).fetchone()
                origen = "propio"
        return {"origen": origen, "origen_id": fila["id"], "trabajo": dict(fila)}
    except HTTPException:
        raise
    except Exception as error:
        raise HTTPException(status_code=500, detail=f"No se pudo convertir la cita: {error}") from error


@app.get("/citas/{cita_id}/calendario")
def calendario_cita(cita_id: int, usuario=Depends(administrador)):
    with conexion() as db:
        cita = db.execute("SELECT * FROM citas_agenda WHERE id = ?", (cita_id,)).fetchone()
    if not cita:
        raise HTTPException(status_code=404, detail="Cita no encontrada")
    if cita["estado"] == "Realizada":
        raise HTTPException(status_code=410, detail="La cita ya está realizada y no tiene evento de calendario")
    fecha = cita["fecha"]
    if hasattr(fecha, "strftime"):
        fecha_texto = fecha.strftime("%Y%m%d")
    else:
        fecha_texto = str(fecha).replace("-", "")
    inicio = datetime.strptime(f"{fecha_texto} {cita['hora']}", "%Y%m%d %H:%M")
    from datetime import timedelta
    fin = inicio + timedelta(minutes=int(cita["duracion_minutos"]))
    titulo = f"{cita['tipo'].capitalize()}" + (f": {cita['cliente']}" if cita["cliente"] else "")
    ubicacion = ", ".join(filter(None, [cita["ubicacion"], cita["poblacion"]]))
    contenido = "\r\n".join([
        "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Alucarpin//Agenda//ES", "X-WR-CALNAME:Alucarpin", "BEGIN:VEVENT",
        f"UID:alucarpin-cita-{cita_id}@alucarpin.app", f"DTSTAMP:{datetime.utcnow().strftime('%Y%m%dT%H%M%SZ')}",
        f"DTSTART:{inicio.strftime('%Y%m%dT%H%M%S')}", f"DTEND:{fin.strftime('%Y%m%dT%H%M%S')}",
        f"SUMMARY:{_ics_escape(titulo)}", f"LOCATION:{_ics_escape(ubicacion)}",
        f"DESCRIPTION:{_ics_escape(cita['observaciones'])}", "END:VEVENT", "END:VCALENDAR", "",
    ])
    return Response(content=contenido, media_type="text/calendar", headers={"Content-Disposition": f'attachment; filename="alucarpin-cita-{cita_id}.ics"'})


@app.get("/seguimientos")
def listar_seguimientos(usuario=Depends(administrador)):
    with conexion() as db:
        filas = db.execute(
            "SELECT * FROM seguimientos_agenda ORDER BY estado, fecha_recordatorio, hora, id"
        ).fetchall()
    return [dict(fila) for fila in filas]


@app.patch("/seguimientos/{seguimiento_id}/estado")
def actualizar_estado_seguimiento(
    seguimiento_id: int, datos: SeguimientoEstadoUpdate, usuario=Depends(administrador),
):
    with conexion() as db:
        cursor = db.execute(
            "UPDATE seguimientos_agenda SET estado = ?, actualizado_en = CURRENT_TIMESTAMP WHERE id = ?",
            (datos.estado, seguimiento_id),
        )
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Seguimiento no encontrado")
    return {"id": seguimiento_id, "estado": datos.estado}


@app.post("/seguimientos", status_code=201)
def crear_seguimiento(datos: SeguimientoCreate, usuario=Depends(administrador)):
    valores = datos.model_dump()
    valores["fecha_llamada"] = (valores.get("fecha_llamada") or date.today()).isoformat()
    valores["fecha_recordatorio"] = (valores.get("fecha_recordatorio") or date.today()).isoformat()
    valores = {clave: valor.strip() if isinstance(valor, str) else valor for clave, valor in valores.items()}
    columnas = ", ".join(valores)
    marcadores = ", ".join("?" for _ in valores)
    with conexion() as db:
        if DATABASE_URL:
            fila = db.execute(
                f"INSERT INTO seguimientos_agenda ({columnas}) VALUES ({marcadores}) RETURNING *",
                tuple(valores.values()),
            ).fetchone()
        else:
            db.execute(f"INSERT INTO seguimientos_agenda ({columnas}) VALUES ({marcadores})", tuple(valores.values()))
            fila = db.execute("SELECT * FROM seguimientos_agenda WHERE id = last_insert_rowid()").fetchone()
    return dict(fila)


@app.post("/seguimientos/{seguimiento_id}/cita", status_code=201)
def convertir_seguimiento_en_cita(
    seguimiento_id: int, datos: CitaCreate, usuario=Depends(administrador),
):
    with conexion() as db:
        cursor = db.execute(
            "UPDATE seguimientos_agenda SET estado = 'Archivado', actualizado_en = CURRENT_TIMESTAMP "
            "WHERE id = ? AND estado <> 'Archivado'",
            (seguimiento_id,),
        )
        if cursor.rowcount == 0:
            existente = db.execute(
                "SELECT 1 FROM seguimientos_agenda WHERE id = ?", (seguimiento_id,),
            ).fetchone()
            if not existente:
                raise HTTPException(status_code=404, detail="Seguimiento no encontrado")
            raise HTTPException(status_code=409, detail="La nota ya está archivada. Revisa las citas antes de crear otra.")
        return insertar_cita(db, datos)


@app.patch("/seguimientos/{seguimiento_id}")
def modificar_seguimiento(seguimiento_id: int, datos: SeguimientoUpdate, usuario=Depends(administrador)):
    valores = datos.model_dump()
    with conexion() as db:
        existente = db.execute(
            "SELECT fecha_recordatorio FROM seguimientos_agenda WHERE id = ?",
            (seguimiento_id,),
        ).fetchone()
    if not existente:
        raise HTTPException(status_code=404, detail="Seguimiento no encontrado")
    valores["fecha_llamada"] = (valores.get("fecha_llamada") or date.today()).isoformat()
    fecha_recordatorio = valores.get("fecha_recordatorio") or existente["fecha_recordatorio"]
    valores["fecha_recordatorio"] = fecha_recordatorio.isoformat() if hasattr(fecha_recordatorio, "isoformat") else fecha_recordatorio
    valores = {clave: valor.strip() if isinstance(valor, str) else valor for clave, valor in valores.items()}
    asignaciones = ", ".join(f"{clave} = ?" for clave in valores)
    with conexion() as db:
        cursor = db.execute(
            f"UPDATE seguimientos_agenda SET {asignaciones}, actualizado_en = CURRENT_TIMESTAMP WHERE id = ?",
            [*valores.values(), seguimiento_id],
        )
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Seguimiento no encontrado")
        fila = db.execute("SELECT * FROM seguimientos_agenda WHERE id = ?", (seguimiento_id,)).fetchone()
    return dict(fila)


@app.delete("/seguimientos/{seguimiento_id}")
def borrar_seguimiento(seguimiento_id: int, usuario=Depends(administrador)):
    with conexion() as db:
        cursor = db.execute("DELETE FROM seguimientos_agenda WHERE id = ?", (seguimiento_id,))
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Seguimiento no encontrado")
    return {"eliminado": True}


@app.get("/seguimientos/{seguimiento_id}/calendario")
def calendario_seguimiento(seguimiento_id: int, usuario=Depends(administrador)):
    with conexion() as db:
        seguimiento = db.execute("SELECT * FROM seguimientos_agenda WHERE id = ?", (seguimiento_id,)).fetchone()
    if not seguimiento:
        raise HTTPException(status_code=404, detail="Seguimiento no encontrado")
    if seguimiento["estado"] == "Realizado":
        raise HTTPException(status_code=410, detail="La nota ya está realizada y no tiene recordatorio de calendario")
    fecha = seguimiento["fecha_recordatorio"]
    fecha_texto = fecha.strftime("%Y%m%d") if hasattr(fecha, "strftime") else str(fecha).replace("-", "")
    inicio = datetime.strptime(f"{fecha_texto} {seguimiento['hora']}", "%Y%m%d %H:%M")
    from datetime import timedelta
    fin = inicio + timedelta(minutes=15)
    titulo = f"Llamar" + (f": {seguimiento['cliente']}" if seguimiento["cliente"] else "")
    fecha_llamada = seguimiento["fecha_llamada"] or ""
    ubicacion = ", ".join(filter(None, [seguimiento["ubicacion"], seguimiento["poblacion"]]))
    descripcion = " | ".join(filter(None, [f"Llamada recibida el {fecha_llamada}", seguimiento["motivo"], seguimiento["observaciones"], ubicacion, seguimiento["telefono"]]))
    recurrencia = ["RRULE:FREQ=DAILY;COUNT=365"] if seguimiento["estado"] == "Pendiente" else []
    contenido = "\r\n".join([
        "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Alucarpin//Agenda//ES", "BEGIN:VEVENT",
        f"UID:alucarpin-seguimiento-{seguimiento_id}@alucarpin.app", f"DTSTAMP:{datetime.utcnow().strftime('%Y%m%dT%H%M%SZ')}",
        f"DTSTART:{inicio.strftime('%Y%m%dT%H%M%S')}", f"DTEND:{fin.strftime('%Y%m%dT%H%M%S')}",
        f"SUMMARY:{_ics_escape(titulo)}", f"DESCRIPTION:{_ics_escape(descripcion)}",
        *recurrencia,
        "BEGIN:VALARM", "TRIGGER:-PT0M", "ACTION:DISPLAY", f"DESCRIPTION:{_ics_escape(titulo)}", "END:VALARM",
        "END:VEVENT", "END:VCALENDAR", "",
    ])
    return Response(content=contenido, media_type="text/calendar", headers={"Content-Disposition": f'attachment; filename="alucarpin-seguimiento-{seguimiento_id}.ics"'})


@app.get("/calendario.ics")
def calendario_completo(usuario=Depends(administrador)):
    eventos = []
    with conexion() as db:
        citas = db.execute("SELECT * FROM citas_agenda WHERE estado = 'Pendiente' ORDER BY fecha, hora, id").fetchall()
        seguimientos = db.execute("SELECT * FROM seguimientos_agenda WHERE estado = 'Pendiente' ORDER BY fecha_recordatorio, hora, id").fetchall()
        silencios = db.execute("SELECT fecha FROM calendario_silencios").fetchall()
    fechas_silenciadas = {fila["fecha"].isoformat() if hasattr(fila["fecha"], "isoformat") else str(fila["fecha"]) for fila in silencios}

    from datetime import timedelta
    for cita in citas:
        fecha_texto = cita["fecha"].strftime("%Y%m%d") if hasattr(cita["fecha"], "strftime") else str(cita["fecha"]).replace("-", "")
        inicio = datetime.strptime(f"{fecha_texto} {cita['hora']}", "%Y%m%d %H:%M")
        fin = inicio + timedelta(minutes=int(cita["duracion_minutos"]))
        titulo = f"{cita['tipo'].capitalize()}" + (f": {cita['cliente']}" if cita["cliente"] else "")
        ubicacion = ", ".join(filter(None, [cita["ubicacion"], cita["poblacion"]]))
        eventos.append([f"UID:alucarpin-cita-{cita['id']}@alucarpin.app", f"DTSTART:{inicio.strftime('%Y%m%dT%H%M%S')}", f"DTEND:{fin.strftime('%Y%m%dT%H%M%S')}", f"SUMMARY:{_ics_escape(titulo)}", f"LOCATION:{_ics_escape(ubicacion)}", f"DESCRIPTION:{_ics_escape(cita['observaciones'])}"])

    for seguimiento in seguimientos:
        titulo = f"Llamar" + (f": {seguimiento['cliente']}" if seguimiento["cliente"] else "")
        ubicacion = ", ".join(filter(None, [seguimiento["ubicacion"], seguimiento["poblacion"]]))
        descripcion = " | ".join(filter(None, [f"Llamada recibida el {seguimiento['fecha_llamada']}", seguimiento["motivo"], seguimiento["observaciones"], ubicacion, seguimiento["telefono"]]))
        inicio_fecha = seguimiento["fecha_recordatorio"] if hasattr(seguimiento["fecha_recordatorio"], "strftime") else date.fromisoformat(str(seguimiento["fecha_recordatorio"]))
        for dias in range(365 if seguimiento["estado"] == "Pendiente" else 1):
            fecha_evento = inicio_fecha + timedelta(days=dias)
            fecha_iso = fecha_evento.isoformat()
            fecha_texto = fecha_evento.strftime("%Y%m%d")
            inicio = datetime.strptime(f"{fecha_texto} {seguimiento['hora']}", "%Y%m%d %H:%M")
            fin = inicio + timedelta(minutes=15)
            alarma = [] if fecha_evento.weekday() >= 5 or fecha_iso in fechas_silenciadas else ["BEGIN:VALARM", "TRIGGER:-PT0M", "ACTION:DISPLAY", f"DESCRIPTION:{_ics_escape(titulo)}", "END:VALARM"]
            eventos.append([f"UID:alucarpin-seguimiento-{seguimiento['id']}-{fecha_iso}@alucarpin.app", f"DTSTART:{inicio.strftime('%Y%m%dT%H%M%S')}", f"DTEND:{fin.strftime('%Y%m%dT%H%M%S')}", f"SUMMARY:{_ics_escape(titulo)}", f"DESCRIPTION:{_ics_escape(descripcion)}", *alarma])

    lineas = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Alucarpin//Agenda//ES", "X-WR-CALNAME:Alucarpin"]
    for evento in eventos:
        lineas.extend(["BEGIN:VEVENT", f"DTSTAMP:{datetime.utcnow().strftime('%Y%m%dT%H%M%SZ')}", *evento, "END:VEVENT"])
    lineas.extend(["END:VCALENDAR", ""])
    return Response(content="\r\n".join(lineas), media_type="text/calendar", headers={"Content-Disposition": 'attachment; filename="alucarpin-calendario-completo.ics"'})


def _trabajo_datos(datos):
    valores = datos.model_dump()
    for clave in ("fecha_inicio", "fecha_fin", "fecha_cobro"):
        if valores.get(clave):
            valores[clave] = valores[clave].isoformat()
    for clave in ("cliente", "obra", "ubicacion", "poblacion", "observaciones", "num_presupuesto", "forma_pago"):
        if isinstance(valores.get(clave), str):
            valores[clave] = valores[clave].strip()
    if valores["fecha_fin"] and valores["fecha_fin"] < valores["fecha_inicio"]:
        raise HTTPException(status_code=400, detail="La fecha final no puede ser anterior a la inicial")
    if valores["tipo"] == "alucarpin":
        if (valores["importe"] != 0 or valores["estado_cobro"] != "No cobrado"
                or valores["num_presupuesto"] or valores["forma_pago"] or valores["fecha_cobro"]):
            raise HTTPException(400, "Alucarpin no admite importes, cobros ni presupuestos vinculados.")
        if datos.fecha_inicio > date.today() or valores["fecha_fin"]:
            raise HTTPException(400, "Registra cada actividad de Alucarpin en un único día ya trabajado.")
        if not valores["obra"]:
            raise HTTPException(400, "Indica la actividad realizada.")
        valores["cliente"] = "Alucarpin"
    if valores["tipo"] == "presupuesto" and not valores["num_presupuesto"]:
        raise HTTPException(status_code=400, detail="Selecciona un presupuesto existente")
    if valores["estado_cobro"] == "Cobrado" and not valores["fecha_cobro"]:
        valores["fecha_cobro"] = valores["fecha_inicio"]
    return valores


@app.get("/presupuestos")
def listar_presupuestos(q: str = "", usuario=Depends(usuario_actual)):
    patron = f"%{q.strip()}%"
    try:
        with conexion() as db:
            filas = db.execute(
                """
                SELECT id, cliente, num_presupuesto, fecha, bruto, iva, total_iva, presupuesto_iva, efectivo, estado, presupuesto_final
                FROM presupuestos
                WHERE (? = '' OR cliente LIKE ? OR num_presupuesto LIKE ?)
                ORDER BY id DESC
                """,
                (q.strip(), patron, patron),
            ).fetchall()
    except Exception as error:
        if "no such table" in str(error).lower() or "does not exist" in str(error).lower():
            return []
        raise HTTPException(status_code=503, detail="La tabla de presupuestos no está disponible") from error
    return [dict(fila) for fila in filas]


@app.post("/presupuestos", status_code=201)
def crear_presupuesto(datos: PresupuestoCreate, usuario=Depends(administrador)):
    valores = datos.model_dump()
    valores["cliente"] = valores["cliente"].strip()
    if not valores["cliente"]:
        raise HTTPException(status_code=400, detail="El cliente es obligatorio")
    valores["num_presupuesto"] = (valores.get("num_presupuesto") or "").strip() or None
    if valores.get("fecha"):
        valores["fecha"] = valores["fecha"].isoformat()
    columnas = ", ".join(valores.keys())
    marcadores = ", ".join("?" for _ in valores)
    with conexion() as db:
        if valores["num_presupuesto"] and db.execute(
            "SELECT id FROM presupuestos WHERE num_presupuesto = ?", (valores["num_presupuesto"],)
        ).fetchone():
            raise HTTPException(status_code=409, detail="Ya existe un presupuesto con ese número.")
        if DATABASE_URL:
            fila = db.execute(
                f"INSERT INTO presupuestos ({columnas}) VALUES ({marcadores}) RETURNING *",
                tuple(valores.values()),
            ).fetchone()
        else:
            db.execute(
                f"INSERT INTO presupuestos ({columnas}) VALUES ({marcadores})",
                tuple(valores.values()),
            )
            fila = db.execute("SELECT * FROM presupuestos WHERE id = last_insert_rowid()").fetchone()
    return dict(fila)


@app.patch("/presupuestos/{presupuesto_id}")
def modificar_presupuesto(presupuesto_id: int, datos: PresupuestoUpdate, usuario=Depends(administrador)):
    cambios = datos.model_dump(exclude_unset=True)
    if not cambios:
        raise HTTPException(status_code=400, detail="No hay datos para modificar")
    if "cliente" in cambios:
        cambios["cliente"] = (cambios["cliente"] or "").strip()
        if not cambios["cliente"]:
            raise HTTPException(status_code=400, detail="El cliente es obligatorio")
    if "num_presupuesto" in cambios:
        cambios["num_presupuesto"] = (cambios["num_presupuesto"] or "").strip() or None
    if cambios.get("fecha"):
        cambios["fecha"] = cambios["fecha"].isoformat()
    with conexion() as db:
        existente = db.execute(
            "SELECT estado FROM presupuestos WHERE id = ?", (presupuesto_id,)
        ).fetchone()
        if not existente:
            raise HTTPException(status_code=404, detail="Presupuesto no encontrado")
        if cambios.get("num_presupuesto") and db.execute(
            "SELECT id FROM presupuestos WHERE num_presupuesto = ? AND id != ?",
            (cambios["num_presupuesto"], presupuesto_id),
        ).fetchone():
            raise HTTPException(status_code=409, detail="Ya existe un presupuesto con ese número.")
        if "estado" in cambios:
            ejecucion_anterior = "Terminado" if str(existente["estado"]).strip().upper() == "COMPLETADO" else "Pendiente"
            db.execute(
                "INSERT INTO estados_ejecucion_presupuestos (presupuesto_id, estado) VALUES (?, ?) "
                "ON CONFLICT (presupuesto_id) DO NOTHING",
                (presupuesto_id, ejecucion_anterior),
            )
        set_clause = ", ".join(f"{clave} = ?" for clave in cambios.keys())
        db.execute(
            f"UPDATE presupuestos SET {set_clause} WHERE id = ?",
            tuple(list(cambios.values()) + [presupuesto_id]),
        )
        fila = db.execute("SELECT * FROM presupuestos WHERE id = ?", (presupuesto_id,)).fetchone()
    return dict(fila)


@app.delete("/presupuestos/{presupuesto_id}")
def borrar_presupuesto(presupuesto_id: int, usuario=Depends(administrador)):
    with conexion() as db:
        if db.execute("SELECT 1 FROM remates_vinculos WHERE presupuesto_id = ? LIMIT 1", (presupuesto_id,)).fetchone():
            raise HTTPException(status_code=409, detail="El presupuesto tiene remates vinculados y no se puede borrar.")
        if db.execute("SELECT 1 FROM jornadas_propias WHERE presupuesto_id = ? LIMIT 1", (presupuesto_id,)).fetchone():
            raise HTTPException(status_code=409, detail="El presupuesto tiene días propios registrados y no se puede borrar.")
        cursor = db.execute("DELETE FROM presupuestos WHERE id = ?", (presupuesto_id,))
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Presupuesto no encontrado")
    return {"eliminado": True, "id": presupuesto_id}


def catalogo_obras(db):
    obras = []
    fuentes = (
        ("faena", "SELECT id, cliente, obra, ubicacion, poblacion FROM faenas"),
        ("reparacion", "SELECT id, cliente, obra, ubicacion, poblacion FROM trabajos_propios WHERE tipo = 'reparacion'"),
        ("presupuesto", "SELECT id, cliente, num_presupuesto FROM presupuestos"),
    )
    for tipo, consulta in fuentes:
        for fila in db.execute(consulta).fetchall():
            datos = dict(fila)
            obra = (datos.get("obra") or "").strip()
            if tipo == "presupuesto":
                numero = datos.get("num_presupuesto")
                obra = f"Presupuesto nº {numero}" if numero else f"Presupuesto provisional #{datos['id']}"
            cliente = (datos["cliente"] or "").strip()
            if not cliente or not obra:
                continue
            obras.append({
                "referencia": f"{tipo}:{datos['id']}",
                "tipo": tipo,
                "id": datos["id"],
                "cliente": cliente,
                "obra": obra,
                "ubicacion": datos.get("ubicacion") or "",
                "poblacion": datos.get("poblacion") or "",
                "num_presupuesto": datos.get("num_presupuesto"),
            })
    return sorted(obras, key=lambda obra: (obra["cliente"].casefold(), obra["obra"].casefold(), obra["referencia"]))


@app.get("/catalogo-obras")
def listar_catalogo_obras(usuario=Depends(usuario_actual)):
    with conexion() as db:
        return catalogo_obras(db)


def resolver_obra_catalogo(db, referencia, tipo):
    if not referencia:
        raise HTTPException(status_code=400, detail="Selecciona una obra del catálogo. Solo el administrador puede crear clientes y obras.")
    obra = next((obra for obra in catalogo_obras(db) if obra["referencia"] == referencia), None)
    if obra is None:
        raise HTTPException(status_code=400, detail="La obra seleccionada ya no está disponible. Actualiza el catálogo.")
    if tipo not in ("pendiente", obra["tipo"]):
        raise HTTPException(status_code=400, detail="El tipo de trabajo no coincide con la obra seleccionada.")
    return obra


def datos_obra_catalogo(obra):
    return {
        "tipo_destino": obra["tipo"],
        "cliente": obra["cliente"],
        "obra": obra["obra"],
        "ubicacion": obra["ubicacion"],
        "poblacion": obra["poblacion"],
        "num_presupuesto": obra["num_presupuesto"],
        "faena_id_vinculada": obra["id"] if obra["tipo"] == "faena" else None,
        "presupuesto_id": obra["id"] if obra["tipo"] == "presupuesto" else None,
        "trabajo_propio_id": obra["id"] if obra["tipo"] == "reparacion" else None,
    }


@app.get("/faenas")
def listar_faenas(usuario=Depends(administrador)):
    try:
        with conexion() as db:
            filas = db.execute(
                "SELECT id, cliente, obra, fecha, ubicacion, poblacion, precio, "
                "importe_acordado, ayudantes "
                "FROM faenas ORDER BY fecha DESC, id DESC"
            ).fetchall()
            estados = {
                obra["origen_id"]: obra
                for obra in consultar_estados_obras(db)
                if obra["origen"] == "faena"
            }
    except Exception as error:
        if "no such table" in str(error).lower() or "does not exist" in str(error).lower():
            return []
        raise HTTPException(status_code=503, detail="La tabla de faenas no está disponible") from error
    return [{**dict(fila), **estados.get(fila["id"], {})} for fila in filas]


@app.get("/jornadas-faenas")
def listar_jornadas_faenas(
    faena_id: Optional[int] = Query(default=None),
    usuario=Depends(administrador),
):
    consulta = (
        "SELECT j.id, j.faena_id, j.fecha, j.importe, f.cliente, f.obra "
        "FROM jornadas_faenas AS j "
        "JOIN faenas AS f ON f.id = j.faena_id"
    )
    parametros = []
    if faena_id is not None:
        consulta += " WHERE j.faena_id = ?"
        parametros.append(faena_id)
    consulta += " ORDER BY j.fecha DESC, j.id DESC"
    try:
        with conexion() as db:
            filas = db.execute(consulta, parametros).fetchall()
    except (sqlite3.OperationalError, psycopg.errors.UndefinedTable) as error:
        raise HTTPException(
            status_code=503,
            detail="La tabla de jornadas no está disponible. Aplica migracion_jornadas_faenas.sql.",
        ) from error
    return [dict(fila) for fila in filas]


@app.post("/faenas/{faena_id}/jornadas", status_code=201)
def crear_jornada_faena(
    faena_id: int,
    datos: JornadaFaenaCreate,
    usuario=Depends(administrador),
):
    with conexion() as db:
        faena = db.execute(
            "SELECT id FROM faenas WHERE id = ?", (faena_id,)
        ).fetchone()
        if not faena:
            raise HTTPException(status_code=404, detail="Faena no encontrada")
        try:
            db.execute(
                "INSERT INTO jornadas_faenas (faena_id, fecha) VALUES (?, ?)",
                (faena_id, datos.fecha.isoformat()),
            )
        except (sqlite3.OperationalError, psycopg.errors.UndefinedTable) as error:
            raise HTTPException(
                status_code=503,
                detail="La tabla de jornadas no está disponible. Aplica migracion_jornadas_faenas.sql.",
            ) from error
        except sqlite3.IntegrityError as error:
            if "unique" in str(error).lower():
                raise HTTPException(
                    status_code=409,
                    detail="Ya hay una jornada registrada para esta faena en esa fecha.",
                ) from error
            raise
        except psycopg.errors.UniqueViolation as error:
            raise HTTPException(
                status_code=409,
                detail="Ya hay una jornada registrada para esta faena en esa fecha.",
            ) from error
        fila = db.execute(
            "SELECT id, faena_id, fecha FROM jornadas_faenas "
            "WHERE faena_id = ? AND fecha = ?",
            (faena_id, datos.fecha.isoformat()),
        ).fetchone()
    return dict(fila)


@app.delete("/faenas/{faena_id}/jornadas/{fecha}")
def borrar_jornada_faena(faena_id: int, fecha: date, usuario=Depends(administrador)):
    with conexion() as db:
        cursor = db.execute(
            "DELETE FROM jornadas_faenas WHERE faena_id = ? AND fecha = ?",
            (faena_id, fecha.isoformat()),
        )
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="No hay un día registrado en esa fecha para esta faena.")
    return {"eliminado": True}


@app.patch("/faenas/{faena_id}/jornadas/{fecha}")
def modificar_jornada_faena(
    faena_id: int, fecha: date, datos: JornadaFaenaCreate, usuario=Depends(administrador),
):
    with conexion() as db:
        try:
            cursor = db.execute(
                "UPDATE jornadas_faenas SET fecha = ? WHERE faena_id = ? AND fecha = ?",
                (datos.fecha.isoformat(), faena_id, fecha.isoformat()),
            )
        except sqlite3.IntegrityError as error:
            if "unique" in str(error).lower():
                raise HTTPException(
                    status_code=409,
                    detail="Ya hay una jornada registrada para esta faena en esa fecha.",
                ) from error
            raise
        except psycopg.errors.UniqueViolation as error:
            raise HTTPException(
                status_code=409,
                detail="Ya hay una jornada registrada para esta faena en esa fecha.",
            ) from error
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="No hay un día registrado en esa fecha para esta faena.")
    return {"faena_id": faena_id, "fecha": datos.fecha.isoformat()}


@app.post("/faenas", status_code=201)
def crear_faena(datos: FaenaCreate, usuario=Depends(administrador)):
    valores = datos.model_dump()
    valores["cliente"] = valores["cliente"].strip()
    if not valores["cliente"]:
        raise HTTPException(status_code=400, detail="El cliente es obligatorio")
    if valores["importe_acordado"] is not None:
        valores["importe_acordado"] = float(valores["importe_acordado"])
    if valores.get("fecha"):
        valores["fecha"] = valores["fecha"].isoformat()
    columnas = ", ".join(valores.keys())
    marcadores = ", ".join("?" for _ in valores)
    with conexion() as db:
        if DATABASE_URL:
            fila = db.execute(
                f"INSERT INTO faenas ({columnas}) VALUES ({marcadores}) RETURNING *",
                tuple(valores.values()),
            ).fetchone()
        else:
            db.execute(
                f"INSERT INTO faenas ({columnas}) VALUES ({marcadores})",
                tuple(valores.values()),
            )
            fila = db.execute("SELECT * FROM faenas WHERE id = last_insert_rowid()").fetchone()
    return dict(fila)


def consultar_jornadas_propias(db):
    return [dict(fila) for fila in db.execute(
        "SELECT j.id AS id, j.fecha AS fecha, 'presupuesto' AS origen, j.presupuesto_id AS origen_id, "
        "p.cliente, 'Presupuesto ' || coalesce(p.num_presupuesto, '') AS obra, "
        "'' AS ubicacion, '' AS poblacion FROM jornadas_propias j "
        "JOIN presupuestos p ON p.id = j.presupuesto_id "
        "UNION ALL SELECT j.id, j.fecha, 'propio' AS origen, j.trabajo_id AS origen_id, "
        "t.cliente, t.obra, t.ubicacion, t.poblacion FROM jornadas_propias j "
        "JOIN trabajos_propios t ON t.id = j.trabajo_id "
        "UNION ALL SELECT id, fecha_inicio, 'propio' AS origen, id AS origen_id, "
        "cliente, obra, ubicacion, poblacion FROM trabajos_propios WHERE tipo='alucarpin' "
        "ORDER BY fecha, id"
    ).fetchall()]


@app.get("/jornadas-propias")
def listar_jornadas_propias(usuario=Depends(administrador)):
    with conexion() as db:
        return consultar_jornadas_propias(db)


@app.post("/obras/{origen}/{obra_id}/jornadas", status_code=201)
def crear_jornada_propia(
    origen: Literal["propio", "presupuesto"], obra_id: int,
    datos: JornadaFaenaCreate, usuario=Depends(administrador),
):
    tabla, columna = ("presupuestos", "presupuesto_id") if origen == "presupuesto" else ("trabajos_propios", "trabajo_id")
    with conexion() as db:
        filtro = " AND tipo = 'reparacion'" if origen == "propio" else ""
        if not db.execute(f"SELECT id FROM {tabla} WHERE id = ?{filtro}", (obra_id,)).fetchone():
            raise HTTPException(status_code=404, detail="Obra no encontrada")
        fila = db.execute(
            f"INSERT INTO jornadas_propias ({columna}, fecha) VALUES (?, ?) "
            f"ON CONFLICT ({columna}, fecha) DO NOTHING RETURNING id, fecha",
            (obra_id, datos.fecha.isoformat()),
        ).fetchone()
        if not fila:
            raise HTTPException(status_code=409, detail="Ya hay un día propio registrado para esta obra y fecha.")
        return {**dict(fila), "origen": origen, "origen_id": obra_id}


@app.delete("/obras/{origen}/{obra_id}/jornadas/{fecha}")
def borrar_jornada_propia(
    origen: Literal["propio", "presupuesto"], obra_id: int, fecha: date, usuario=Depends(administrador),
):
    columna = "presupuesto_id" if origen == "presupuesto" else "trabajo_id"
    with conexion() as db:
        cursor = db.execute(
            f"DELETE FROM jornadas_propias WHERE {columna} = ? AND fecha = ?",
            (obra_id, fecha.isoformat()),
        )
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="No hay un día registrado en esa fecha para esta obra.")
    return {"eliminado": True}


@app.patch("/obras/{origen}/{obra_id}/jornadas/{fecha}")
def modificar_jornada_propia(
    origen: Literal["propio", "presupuesto"], obra_id: int, fecha: date,
    datos: JornadaFaenaCreate, usuario=Depends(administrador),
):
    columna = "presupuesto_id" if origen == "presupuesto" else "trabajo_id"
    with conexion() as db:
        try:
            cursor = db.execute(
                f"UPDATE jornadas_propias SET fecha = ? WHERE {columna} = ? AND fecha = ?",
                (datos.fecha.isoformat(), obra_id, fecha.isoformat()),
            )
        except sqlite3.IntegrityError as error:
            if "unique" in str(error).lower():
                raise HTTPException(
                    status_code=409,
                    detail="Ya hay un día propio registrado para esta obra y fecha.",
                ) from error
            raise
        except psycopg.errors.UniqueViolation as error:
            raise HTTPException(
                status_code=409,
                detail="Ya hay un día propio registrado para esta obra y fecha.",
            ) from error
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="No hay un día registrado en esa fecha para esta obra.")
    return {"origen": origen, "origen_id": obra_id, "fecha": datos.fecha.isoformat()}


@app.patch("/faenas/{faena_id}")
def modificar_faena(faena_id: int, datos: FaenaUpdate, usuario=Depends(administrador)):
    cambios = datos.model_dump(exclude_unset=True)
    if not cambios:
        raise HTTPException(status_code=400, detail="No hay datos para modificar")
    if cambios.get("importe_acordado") is not None:
        cambios["importe_acordado"] = float(cambios["importe_acordado"])
    if "cliente" in cambios:
        cambios["cliente"] = (cambios["cliente"] or "").strip()
        if not cambios["cliente"]:
            raise HTTPException(status_code=400, detail="El cliente es obligatorio")
    if cambios.get("fecha"):
        cambios["fecha"] = cambios["fecha"].isoformat()
    with conexion() as db:
        existente = db.execute(
            "SELECT 1 FROM faenas WHERE id = ?", (faena_id,)
        ).fetchone()
        if not existente:
            raise HTTPException(status_code=404, detail="Faena no encontrada")
        set_clause = ", ".join(f"{clave} = ?" for clave in cambios.keys())
        db.execute(
            f"UPDATE faenas SET {set_clause} WHERE id = ?",
            tuple(list(cambios.values()) + [faena_id]),
        )
        fila = db.execute("SELECT * FROM faenas WHERE id = ?", (faena_id,)).fetchone()
    return dict(fila)


@app.post("/faenas/{faena_id}/cobros", status_code=201)
def registrar_cobro_faena(
    faena_id: int, datos: FaenaCobroCreate, usuario=Depends(administrador),
):
    with conexion() as db:
        if not DATABASE_URL:
            db.execute("BEGIN IMMEDIATE")
        consulta_bloqueo = "SELECT id FROM faenas WHERE id = ?" + (
            " FOR UPDATE" if DATABASE_URL else ""
        )
        if not db.execute(consulta_bloqueo, (faena_id,)).fetchone():
            raise HTTPException(status_code=404, detail="Faena no encontrada.")
        estado = next(
            (obra for obra in consultar_estados_obras(db)
             if obra["origen"] == "faena" and obra["origen_id"] == faena_id),
            None,
        )
        if not estado:
            raise HTTPException(status_code=404, detail="Faena no encontrada.")
        pendiente = round(max(float(estado["pendiente_cobro"]), 0), 2)
        total_cobro = datos.importe_iva + datos.importe_b
        if pendiente <= 0:
            raise HTTPException(status_code=409, detail="La faena no tiene saldo pendiente.")
        if total_cobro != Decimal(str(pendiente)):
            raise HTTPException(
                status_code=400,
                detail="Los importes con IVA y en efectivo deben sumar el saldo pendiente.",
            )
        pago = db.execute(
            "INSERT INTO pagos_faenas "
            "(faena_id, fecha, importe_iva, importe_b, forma_pago, observaciones, beneficiario) "
            "VALUES (?, ?, ?, ?, ?, ?, ?) RETURNING *",
            (
                faena_id, datos.fecha.isoformat(), float(datos.importe_iva), float(datos.importe_b),
                datos.forma_pago.strip(), datos.observaciones.strip(),
                datos.beneficiario.strip(),
            ),
        ).fetchone()
        estado_actualizado = next(
            (obra for obra in consultar_estados_obras(db)
             if obra["origen"] == "faena" and obra["origen_id"] == faena_id),
            None,
        )
    return {
        "pago": dict(pago),
        "importe_cobrado": estado_actualizado["importe_cobrado"],
        "pendiente_cobro": estado_actualizado["pendiente_cobro"],
        "estado_cobro": estado_actualizado["estado_cobro"],
    }


@app.delete("/faenas/{faena_id}")
def borrar_faena(faena_id: int, usuario=Depends(administrador)):
    try:
        with conexion() as db:
            cursor = db.execute("DELETE FROM faenas WHERE id = ?", (faena_id,))
            if cursor.rowcount == 0:
                raise HTTPException(status_code=404, detail="Faena no encontrada")
    except (psycopg.errors.ForeignKeyViolation, sqlite3.IntegrityError) as error:
        raise HTTPException(
            status_code=409,
            detail="No se puede borrar: la faena tiene gastos, pagos, jornadas o remates vinculados. "
                   "Desvincula esos datos o solicita una eliminación completa.",
        ) from error
    return {"eliminado": True, "id": faena_id}


@app.get("/remates")
def listar_remates(origen: Optional[str] = Query(default=None), cliente: Optional[str] = Query(default=None), obra: Optional[str] = Query(default=None), usuario=Depends(administrador)):
    with conexion() as db:
        return consultar_remates(db, origen, cliente, obra)


def consultar_remates(db, origen=None, cliente=None, obra=None):
    catalogo = {o["referencia"]: o for o in catalogo_obras(db)}
    filas = db.execute(
        "SELECT r.*, v.faena_id AS vinculo_faena, v.presupuesto_id AS vinculo_presupuesto, "
        "v.trabajo_id AS vinculo_trabajo FROM remates r "
        "LEFT JOIN remates_vinculos v ON v.remate_id = r.id ORDER BY r.id DESC"
    ).fetchall()
    resultado = []
    for fila in filas:
        remate = dict(fila)
        referencia = None
        for tipo, columna in (("faena", "vinculo_faena"), ("presupuesto", "vinculo_presupuesto"), ("reparacion", "vinculo_trabajo")):
            ident = remate.pop(columna)
            if ident is not None:
                referencia = f"{tipo}:{ident}"
        remate["obra_catalogo"] = referencia
        if referencia:
            destino = catalogo.get(referencia)
            if not destino:
                raise HTTPException(status_code=409, detail=f"El remate {remate['id']} tiene un vínculo a una obra no disponible.")
            remate.update(cliente=destino["cliente"], obra=destino["obra"],
                          origen="tercero" if destino["tipo"] == "faena" else "propia", origen_id=destino["id"])
        if (origen not in {"propia", "tercero"} or remate["origen"] == origen) and (not cliente or remate["cliente"] == cliente) and (not obra or remate["obra"] == obra):
            resultado.append(remate)
    return resultado


def guardar_vinculo_remate(db, remate_id, destino):
    columnas = {"faena": "faena_id", "presupuesto": "presupuesto_id", "reparacion": "trabajo_id"}
    valores = {columna: destino["id"] if tipo == destino["tipo"] else None for tipo, columna in columnas.items()}
    db.execute(
        "INSERT INTO remates_vinculos (remate_id, faena_id, presupuesto_id, trabajo_id) VALUES (?, ?, ?, ?) "
        "ON CONFLICT (remate_id) DO UPDATE SET faena_id = excluded.faena_id, "
        "presupuesto_id = excluded.presupuesto_id, trabajo_id = excluded.trabajo_id",
        (remate_id, valores["faena_id"], valores["presupuesto_id"], valores["trabajo_id"]),
    )


@app.post("/remates", status_code=201)
def crear_remate(datos: RemateCreate, usuario=Depends(administrador)):
    with conexion() as db:
        valores = datos.model_dump()
        if not valores["obra_catalogo"]:
            raise HTTPException(status_code=400, detail="Selecciona una obra del catálogo para guardar el remate.")
        destino = resolver_obra_catalogo(db, valores.pop("obra_catalogo"), "pendiente")
        origen_esperado = "tercero" if destino["tipo"] == "faena" else "propia"
        if datos.origen != origen_esperado:
            raise HTTPException(status_code=400, detail="El tipo de faena no coincide con la obra seleccionada.")
        valores.update(cliente=destino["cliente"], obra=destino["obra"], origen_id=destino["id"])
        columnas = ", ".join(valores)
        marcadores = ", ".join("?" for _ in valores)
        if DATABASE_URL:
            fila = db.execute(
                f"INSERT INTO remates ({columnas}) VALUES ({marcadores}) RETURNING *",
                tuple(valores.values()),
            ).fetchone()
        else:
            db.execute(f"INSERT INTO remates ({columnas}) VALUES ({marcadores})", tuple(valores.values()))
            fila = db.execute("SELECT * FROM remates WHERE id = last_insert_rowid()").fetchone()
        guardar_vinculo_remate(db, fila["id"], destino)
    return {**dict(fila), "obra_catalogo": destino["referencia"]}


@app.patch("/remates/{remate_id}/vinculacion")
def vincular_remate(remate_id: int, datos: RemateVinculacion, usuario=Depends(administrador)):
    with conexion() as db:
        if not db.execute("SELECT id FROM remates WHERE id = ?", (remate_id,)).fetchone():
            raise HTTPException(status_code=404, detail="Remate no encontrado")
        destino = resolver_obra_catalogo(db, datos.obra_catalogo, "pendiente")
        guardar_vinculo_remate(db, remate_id, destino)
    return {"id": remate_id, "obra_catalogo": destino["referencia"]}


@app.delete("/remates/{remate_id}")
def borrar_remate(remate_id: int, usuario=Depends(administrador)):
    with conexion() as db:
        cursor = db.execute("DELETE FROM remates WHERE id = ?", (remate_id,))
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Remate no encontrado")
    return {"eliminado": True, "id": remate_id}


@app.get("/trabajos")
def listar_trabajos(usuario=Depends(administrador)):
    with conexion() as db:
        filas = db.execute(
         """
         SELECT id, fecha_inicio, fecha_fin, tipo, cliente, obra, ubicacion,
             poblacion, observaciones, num_presupuesto, importe,
             estado_cobro, forma_pago, fecha_cobro, estado_revision, 'propio' AS origen,
             id AS origen_id
         FROM trabajos_propios
         WHERE tipo IN ('reparacion', 'alucarpin')
         UNION ALL
         SELECT id, fecha AS fecha_inicio, NULL AS fecha_fin, 'faena' AS tipo,
             cliente, obra, ubicacion, poblacion, NULL AS observaciones,
             NULL AS num_presupuesto, COALESCE(importe_acordado, precio, 0) AS importe,
             'No cobrado' AS estado_cobro, NULL AS forma_pago,
             NULL AS fecha_cobro, estado_revision, 'faena' AS origen, id AS origen_id
         FROM faenas
         UNION ALL
         SELECT id, fecha AS fecha_inicio, NULL AS fecha_fin,
             'presupuesto' AS tipo, cliente,
             'Presupuesto' AS obra, NULL AS ubicacion, NULL AS poblacion,
             NULL AS observaciones, num_presupuesto,
             presupuesto_final AS importe,
             CASE WHEN estado = 'Completado' THEN 'Cobrado'
               ELSE 'No cobrado' END AS estado_cobro,
             NULL AS forma_pago, NULL AS fecha_cobro, estado_revision,
             'presupuesto' AS origen, id AS origen_id
         FROM presupuestos
         ORDER BY fecha_inicio DESC, origen_id DESC
         """
        ).fetchall()
        estados = {(obra["origen"], obra["origen_id"]): obra for obra in consultar_estados_obras(db)}
        propios = {fila["trabajo_id"]: fila["estado"] for fila in db.execute(
            "SELECT trabajo_id, estado FROM estados_ejecucion_trabajos"
        ).fetchall()}
        presupuestos = {fila["id"]: fila["estado"] for fila in db.execute(
            "SELECT id, estado FROM presupuestos"
        ).fetchall()}
        cuentas = resumenes_cuentas(db, [
            dict(t) for t in db.execute("SELECT * FROM trabajos_propios WHERE tipo='reparacion'").fetchall()])
    resultado = []
    for fila in filas:
        trabajo = dict(fila)
        estado = estados.get((trabajo["origen"], trabajo["origen_id"]))
        if estado:
            trabajo.update(estado)
        elif trabajo["origen"] == "propio":
            trabajo["estado_ejecucion"] = propios.get(trabajo["origen_id"], "Pendiente")
        else:
            trabajo["estado_ejecucion"] = None
        if trabajo["origen"] == "presupuesto":
            trabajo["estado"] = presupuestos.get(trabajo["origen_id"], trabajo.get("estado_cobro"))
        if trabajo["tipo"] == "alucarpin":
            trabajo.update(estado_cobro="No facturable", pendiente_cobro=0,
                           estado_ejecucion=None, cuenta_con_movimientos=False)
        elif trabajo["origen"] == "propio":
            cuenta = cuentas[trabajo["origen_id"]]
            trabajo.update(cuenta, pendiente_cobro=cuenta["pendiente_cobro"],
                           cuenta_con_movimientos=cuenta["tiene_historial"])
        resultado.append(trabajo)
    return resultado


@app.get("/obras/{origen}/{obra_id}")
def ficha_obra(
    origen: Literal["propio", "faena", "presupuesto"], obra_id: int,
    usuario=Depends(administrador),
):
    obra = next((t for t in listar_trabajos(usuario)
                 if t["origen"] == origen and t["origen_id"] == obra_id), None)
    if not obra or obra.get("tipo") == "alucarpin":
        raise HTTPException(status_code=404, detail="Obra no encontrada")
    columna = {"propio": "trabajo_propio_id", "faena": "faena_id_vinculada", "presupuesto": "presupuesto_id"}[origen]
    with conexion() as db:
        fichajes = [dict(f) for f in db.execute(
            f"SELECT f.*, a.nombre AS ayudante FROM fichajes_ayudantes f "
            f"JOIN ayudantes a ON a.id = f.ayudante_id WHERE f.{columna} = ? ORDER BY f.fecha, f.id",
            (obra_id,),
        ).fetchall()]
        hermanos = [dict(f) for f in db.execute(
            "SELECT f.* FROM fichajes_ayudantes f WHERE EXISTS "
            f"(SELECT 1 FROM fichajes_ayudantes o WHERE o.{columna} = ? "
            "AND o.ayudante_id = f.ayudante_id AND o.fecha = f.fecha) ORDER BY f.fecha, f.id",
            (obra_id,),
        ).fetchall()]
        pagos = obtener_pagos_fichajes(db, hermanos)
        grupos = {}
        for fichaje in hermanos:
            grupos.setdefault((fichaje["ayudante_id"], fichaje["fecha"]), []).append(fichaje)
        diarios = {clave: agrupar_pagos_dia(db, grupo, pagos) for clave, grupo in grupos.items()}
        jornadas = []
        vistos = set()
        for fichaje in fichajes:
            clave = (fichaje["ayudante_id"], fichaje["fecha"])
            if clave in vistos:
                continue
            vistos.add(clave)
            diario = diarios[clave]
            jornadas.append({
                "fecha": fichaje["fecha"], "ayudante_id": fichaje["ayudante_id"],
                "ayudante": fichaje["ayudante"], "estado_pago": diario["pago"]["estado_pago"],
                "importe_dia": diario["pago"]["importe"],
                "pagado_dia": diario["pago"]["importe_pagado"],
                "sin_registro": not diario["pagos_existentes"], "revision": diario["revision"],
                "obras_del_dia": diario["obra"],
            })
        dias_obra = [dict(f) for f in db.execute(
            "SELECT fecha FROM jornadas_faenas WHERE faena_id = ? ORDER BY fecha", (obra_id,),
        ).fetchall()] if origen == "faena" else [dict(f) for f in db.execute(
            f"SELECT fecha FROM jornadas_propias WHERE {'presupuesto_id' if origen == 'presupuesto' else 'trabajo_id'} = ? ORDER BY fecha",
            (obra_id,),
        ).fetchall()]
        referencia_remates = f"{'reparacion' if origen == 'propio' else origen}:{obra_id}"
        remates = [r for r in consultar_remates(db) if r["obra_catalogo"] == referencia_remates]
        if origen == "faena":
            cobros = [dict(f) for f in db.execute(
                "SELECT id, fecha, importe_iva, importe_b, forma_pago, observaciones, beneficiario "
                "FROM pagos_faenas WHERE faena_id = ? ORDER BY fecha, id", (obra_id,),
            ).fetchall()]
        elif origen == "presupuesto" and obra["num_presupuesto"]:
            cobros = [dict(f) for f in db.execute(
                "SELECT id, fecha, importe_iva, importe_b, forma_pago, observaciones "
                "FROM pagos_ingresos WHERE num_presupuesto = ? ORDER BY fecha, id",
                (obra["num_presupuesto"],),
            ).fetchall()]
        else:
            cobros = [
                {"id": m["id"], "fecha": m["fecha"], "importe_iva": m["importe"], "importe_b": 0,
                 "forma_pago": m["forma_pago"], "observaciones": m["concepto"]}
                for m in movimientos(db, obra_id) if m["clase"] == "ingreso"
            ] if origen == "propio" else []
        gastos_reparacion = [
            {**m, "pendiente": round(m["importe"] - m["importe_pagado"], 2)}
            for m in movimientos(db, obra_id) if m["clase"] == "gasto"
        ] if origen == "propio" else []
    gastos = [g for g in listar_gastos(tipo=origen, usuario=usuario)
              if (origen == "faena" and g["faena_id"] == obra_id) or
              (origen == "presupuesto" and obra["num_presupuesto"]
               and g["num_presupuesto"] == obra["num_presupuesto"])] if origen != "propio" else gastos_reparacion
    with conexion() as db:
        imputados, usados = costes_destino(db, origen, obra_id, bool(DATABASE_URL))
    gastos = [g for g in gastos if (origen, g["id"]) not in usados]
    if imputados:
        gastos += [
            {**g, "concepto": "Gasto diario de ayudante imputado a esta obra"
             + (" (estimado; sin pago registrado)" if not g["registrado"] else "")}
            for g in imputados if not g["revision"]
        ]
    for cobro in cobros:
        cobro["importe"] = round(float(cobro["importe_iva"] or 0) + float(cobro["importe_b"] or 0), 2)
    if origen == "propio" and obra.get("historico"):
        cobros.append({"id": None, "fecha": obra["fecha_cobro"], "importe": obra["importe"],
                       "forma_pago": obra["forma_pago"], "observaciones": "Estado de cobro registrado en Mi control, sin movimiento independiente."})
    return {
        "obra": obra, "jornadas_ayudantes": jornadas, "dias_obra": dias_obra,
        "gastos": gastos, "cobros": cobros, "remates": remates,
        "resumen": {
            "dias_ayudantes": len(jornadas),
            "fechas_trabajadas": len({j["fecha"] for j in jornadas}),
            "ayudantes": len({j["ayudante_id"] for j in jornadas}),
            "dias_obra_registrados": len(dias_obra),
            "gastos": round(sum(float(g["importe"] or 0) for g in gastos), 2),
            "gastos_pagados": round(sum(float(g["importe_pagado"] or 0) for g in gastos), 2),
            "costes_ayudantes_revision": sum(g["revision"] for g in imputados),
            "cobros_registrados": round(sum(float(c["importe"] or 0) for c in cobros
                                          if not (c.get("beneficiario") or "").strip()), 2),
            "cobros_terceros": round(sum(float(c["importe"] or 0) for c in cobros
                                        if (c.get("beneficiario") or "").strip()), 2),
        },
    }


@app.post("/trabajos", status_code=201)
def crear_trabajo(datos: TrabajoCreate, usuario=Depends(administrador)):
    valores = _trabajo_datos(datos)
    with conexion() as db:
        estado_revision = "Pendiente de revisar"
        if datos.tipo == "alucarpin":
            from uuid import uuid4
            valores["cuenta_uid"] = str(uuid4())
        if datos.tipo == "faena":
            existente = db.execute(
                "SELECT id FROM faenas WHERE lower(trim(cliente)) = lower(trim(?)) "
                "AND lower(trim(coalesce(obra, ''))) = lower(trim(?)) AND fecha = ? "
                "AND lower(trim(coalesce(ubicacion, ''))) = lower(trim(?)) LIMIT 1",
                (datos.cliente, datos.obra, datos.fecha.isoformat(), datos.ubicacion),
            ).fetchone()
            if existente:
                ident = existente["id"]
                db.execute("UPDATE faenas SET estado_revision = ? WHERE id = ?", (estado_revision, ident))
            else:
                fila = db.execute(
                    "INSERT INTO faenas (cliente, obra, fecha, ubicacion, poblacion, precio, ayudantes, estado_revision) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?) RETURNING *",
                    (datos.cliente, datos.obra, datos.fecha.isoformat(), datos.ubicacion,
                     datos.poblacion, datos.importe, "Sí", estado_revision),
                ).fetchone()
                ident = fila["id"]
            return {**dict(db.execute("SELECT * FROM faenas WHERE id = ?", (ident,)).fetchone()), "origen": "faena", "origen_id": ident}
        if datos.tipo == "presupuesto":
            numero = datos.num_presupuesto or None
            fila = db.execute(
                "INSERT INTO presupuestos (cliente, num_presupuesto, fecha, bruto, iva, total_iva, presupuesto_iva, efectivo, estado, presupuesto_final, estado_revision) "
                "VALUES (?, ?, ?, ?, 0, ?, ?, 0, 'Presupuesto', ?, ?) RETURNING *",
                (datos.cliente, numero, datos.fecha.isoformat(), datos.importe, datos.importe, datos.importe, datos.importe, estado_revision),
            ).fetchone()
            return {**dict(fila), "tipo": "presupuesto", "obra": "Presupuesto", "fecha_inicio": fila["fecha"], "importe": fila["presupuesto_final"], "origen": "presupuesto", "origen_id": fila["id"]}
        columnas = ", ".join(valores)
        marcadores = ", ".join("?" for _ in valores)
        if valores["num_presupuesto"]:
            presupuesto = db.execute("SELECT 1 FROM presupuestos WHERE num_presupuesto = ? LIMIT 1", (valores["num_presupuesto"],)).fetchone()
            if not presupuesto:
                raise HTTPException(status_code=400, detail="El presupuesto seleccionado no existe")
        db.execute(f"INSERT INTO trabajos_propios ({columnas}) VALUES ({marcadores})", tuple(valores.values()))
        fila = db.execute("SELECT * FROM trabajos_propios WHERE id = last_insert_rowid()").fetchone()
    return {**dict(fila), "origen": "propio", "origen_id": fila["id"]}


@app.patch("/trabajos/{trabajo_id}")
def modificar_trabajo(trabajo_id: int, datos: TrabajoUpdate, usuario=Depends(administrador)):
    valores = _trabajo_datos(datos)
    asignaciones = ", ".join(f"{clave} = ?" for clave in valores)
    with conexion() as db:
        anterior = db.execute("SELECT * FROM trabajos_propios WHERE id=?", (trabajo_id,)).fetchone()
        if anterior and (anterior["tipo"] == "alucarpin") != (datos.tipo == "alucarpin"):
            raise HTTPException(409, "No se puede convertir una actividad interna en una obra facturable ni al revés.")
        if anterior and anterior["tipo"] == "reparacion":
            if datos.tipo != "reparacion" and movimientos(db, trabajo_id, True):
                raise HTTPException(409, "La reparacion tiene historial contable y no se puede cambiar de tipo.")
            materializar_historico(db, dict(anterior))
        cursor = db.execute(
            f"UPDATE trabajos_propios SET {asignaciones}, actualizado_en = CURRENT_TIMESTAMP WHERE id = ?",
            [*valores.values(), trabajo_id],
        )
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Trabajo no encontrado")
        fila = db.execute("SELECT * FROM trabajos_propios WHERE id = ?", (trabajo_id,)).fetchone()
    return dict(fila)


@app.delete("/trabajos/{trabajo_id}")
def borrar_trabajo(trabajo_id: int, usuario=Depends(administrador)):
    with conexion() as db:
        if db.execute("SELECT 1 FROM movimientos_reparaciones WHERE trabajo_id=? LIMIT 1", (trabajo_id,)).fetchone():
            raise HTTPException(status_code=409, detail="La reparacion tiene historial contable y no se puede borrar.")
        if db.execute("SELECT 1 FROM remates_vinculos WHERE trabajo_id = ? LIMIT 1", (trabajo_id,)).fetchone():
            raise HTTPException(status_code=409, detail="La obra tiene remates vinculados y no se puede borrar.")
        if db.execute("SELECT 1 FROM jornadas_propias WHERE trabajo_id = ? LIMIT 1", (trabajo_id,)).fetchone():
            raise HTTPException(status_code=409, detail="La obra tiene días propios registrados y no se puede borrar.")
        cursor = db.execute("DELETE FROM trabajos_propios WHERE id = ?", (trabajo_id,))
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Trabajo no encontrado")
    return {"eliminado": True}


def _ics_escape(valor):
    return str(valor or "").replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def plegar_lineas_ics(lineas):
    resultado = []
    for linea in lineas:
        parte = ""
        longitud = 0
        for caracter in linea:
            tamano = len(caracter.encode("utf-8"))
            if longitud + tamano > 75:
                resultado.append(parte)
                parte, longitud = " ", 1
            parte += caracter
            longitud += tamano
        resultado.append(parte)
    return "\r\n".join(resultado)


def calendario_dias(tipo, usuario, origen=None, obra_id=None):
    from datetime import timedelta
    with conexion() as db:
        if tipo == "terceros":
            dias = [dict(f) for f in db.execute(
                "SELECT j.fecha, 'faena' AS origen, f.id AS origen_id, "
                "f.cliente, f.obra, f.ubicacion, f.poblacion FROM jornadas_faenas j "
                "JOIN faenas f ON f.id = j.faena_id ORDER BY j.fecha, f.id"
            ).fetchall()]
        else:
            dias = consultar_jornadas_propias(db)
    if origen is not None:
        obra = next((t for t in listar_trabajos(usuario) if t["origen"] == origen and t["origen_id"] == obra_id), None)
        if not obra:
            raise HTTPException(status_code=404, detail="Obra no encontrada")
        dias = [d for d in dias if d["origen"] == origen and d["origen_id"] == obra_id]
    if not dias:
        raise HTTPException(status_code=409, detail="No hay días trabajados registrados para exportar. Usa Registrar día en Mi control.")
    nombre = "Faenas a terceros" if tipo == "terceros" else "Faenas propias"
    lineas = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Alucarpin//Jornadas//ES", f"X-WR-CALNAME:{nombre}"]
    for dia in dias:
        fecha = dia["fecha"] if isinstance(dia["fecha"], date) else date.fromisoformat(str(dia["fecha"]))
        titulo = f"{nombre}: {dia['cliente']} - {dia['obra'] or 'Sin nombre de obra'}"
        lineas.extend([
            "BEGIN:VEVENT",
            f"UID:alucarpin-dia-{dia['origen']}-{dia['origen_id']}-{fecha.isoformat()}@alucarpin.app",
            f"DTSTAMP:{datetime.utcnow().strftime('%Y%m%dT%H%M%SZ')}",
            f"DTSTART;VALUE=DATE:{fecha.strftime('%Y%m%d')}",
            f"DTEND;VALUE=DATE:{(fecha + timedelta(days=1)).strftime('%Y%m%d')}",
            f"SUMMARY:{_ics_escape(titulo)}",
            f"LOCATION:{_ics_escape(', '.join(filter(None, [dia['ubicacion'], dia['poblacion']])))}",
            "DESCRIPTION:Día trabajado registrado por el administrador. No registra cobros ni pagos.",
            "END:VEVENT",
        ])
    lineas.extend(["END:VCALENDAR", ""])
    return Response(content=plegar_lineas_ics(lineas), media_type="text/calendar",
                    headers={"Content-Disposition": f'attachment; filename="alucarpin-faenas-{tipo}.ics"'})


@app.get("/calendario-trabajos.ics")
def calendario_trabajos(tipo: Literal["propias", "terceros"], usuario=Depends(administrador)):
    return calendario_dias(tipo, usuario)


@app.get("/trabajos/{trabajo_id}/calendario")
def calendario_trabajo(
    trabajo_id: int, origen: Literal["propio", "faena", "presupuesto"] = "propio",
    usuario=Depends(administrador),
):
    return calendario_dias("terceros" if origen == "faena" else "propias", usuario, origen, trabajo_id)


@app.patch("/usuarios/{usuario_id}/password")
def cambiar_password_usuario(usuario_id: int, datos: PasswordUpdate, usuario=Depends(administrador)):
    from autenticacion import hash_password
    salt, digest = hash_password(datos.password)
    with conexion() as db:
        cursor = db.execute(
            "UPDATE usuarios SET password_salt = ?, password_hash = ? WHERE id = ?",
            (salt, digest, usuario_id),
        )
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Usuario no encontrado")
        db.commit()
    return {"actualizado": True}


@app.patch("/usuarios/{usuario_id}/estado")
def cambiar_estado_usuario(usuario_id: int, datos: EstadoUsuarioUpdate, usuario=Depends(administrador)):
    if usuario_id == usuario["id"] and not datos.activo:
        raise HTTPException(status_code=400, detail="No puedes desactivar tu propia cuenta")
    with conexion() as db:
        cursor = db.execute(
            "UPDATE usuarios SET activo = ? WHERE id = ?",
            (1 if datos.activo else 0, usuario_id),
        )
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Usuario no encontrado")
        db.commit()
    return {"actualizado": True, "activo": datos.activo}


@app.get("/ayudantes")
def listar_ayudantes(usuario=Depends(usuario_actual)):
    with conexion() as db:
        if usuario["rol"] == "ayudante":
            consulta = "SELECT id, nombre, 1 AS activo FROM ayudantes WHERE id = ? ORDER BY nombre"
            parametros = (usuario["ayudante_id"],)
        else:
            consulta = "SELECT id, nombre, 1 AS activo FROM ayudantes ORDER BY nombre"
            parametros = ()
        return [dict(fila) for fila in db.execute(consulta, parametros)]


@app.post("/ayudantes", status_code=201)
def crear_ayudante(
    datos: AyudanteCreate,
    solo_control: bool = Query(default=False),
    usuario=Depends(administrador),
):
    from autenticacion import usuario_normalizado

    nombre = datos.nombre.strip()
    if not nombre:
        raise HTTPException(status_code=400, detail="El nombre es obligatorio")
    if solo_control:
        nombre_existente = "SELECT id FROM ayudantes WHERE lower(trim(nombre)) = lower(trim(?)) LIMIT 1"
        with conexion() as db:
            if db.execute(nombre_existente, (nombre,)).fetchone():
                raise HTTPException(status_code=409, detail="Ya existe un ayudante con ese nombre")
            if DATABASE_URL:
                siguiente_id = db.execute(
                    "SELECT COALESCE(MAX(id), 0) + 1 AS siguiente_id FROM ayudantes"
                ).fetchone()
                ayudante_id = siguiente_id["siguiente_id"]
                db.execute("INSERT INTO ayudantes (id, nombre) VALUES (?, ?)", (ayudante_id, nombre))
            else:
                db.execute("INSERT INTO ayudantes (nombre) VALUES (?)", (nombre,))
                ayudante_id = db.execute("SELECT last_insert_rowid() AS id").fetchone()["id"]
            db.commit()
        return {"id": ayudante_id, "nombre": nombre, "solo_control": True}

    from autenticacion import hash_password

    nombre_usuario = usuario_normalizado(nombre)
    salt, digest = hash_password("Cambiar123!")
    with conexion() as db:
        siguiente_id = db.execute("SELECT COALESCE(MAX(id), 0) + 1 AS siguiente_id FROM ayudantes").fetchone()
        ayudante_id = siguiente_id["siguiente_id"] if isinstance(siguiente_id, dict) else siguiente_id[0]
        try:
            db.execute("INSERT INTO ayudantes (id, nombre) VALUES (?, ?)", (ayudante_id, nombre))
            db.execute(
                "INSERT INTO usuarios (usuario, password_salt, password_hash, rol, ayudante_id) VALUES (?, ?, ?, 'ayudante', ?)",
                (nombre_usuario, salt, digest, ayudante_id),
            )
            db.commit()
        except Exception as error:
            db.rollback()
            if "usuario" in str(error).lower() or "unique" in str(error).lower():
                raise HTTPException(status_code=409, detail="Ya existe un ayudante o usuario con ese nombre") from error
            raise
    return {"id": ayudante_id, "nombre": nombre, "usuario": nombre_usuario, "password_inicial": "Cambiar123!"}


@app.patch("/ayudantes/{ayudante_id}")
def modificar_ayudante(ayudante_id: int, datos: AyudanteUpdate, usuario=Depends(administrador)):
    from autenticacion import usuario_normalizado

    nombre = datos.nombre.strip()
    if not nombre:
        raise HTTPException(status_code=400, detail="El nombre es obligatorio")
    nombre_usuario = usuario_normalizado(nombre)
    with conexion() as db:
        existente = db.execute("SELECT id FROM ayudantes WHERE id = ?", (ayudante_id,)).fetchone()
        if not existente:
            raise HTTPException(status_code=404, detail="Ayudante no encontrado")
        try:
            db.execute("UPDATE ayudantes SET nombre = ? WHERE id = ?", (nombre, ayudante_id))
            db.execute("UPDATE usuarios SET usuario = ? WHERE ayudante_id = ?", (nombre_usuario, ayudante_id))
            db.commit()
        except Exception as error:
            db.rollback()
            if "unique" in str(error).lower() or "usuario" in str(error).lower():
                raise HTTPException(status_code=409, detail="Ya existe un ayudante o usuario con ese nombre") from error
            raise
    return {"id": ayudante_id, "nombre": nombre, "usuario": nombre_usuario}


@app.delete("/ayudantes/{ayudante_id}")
def borrar_ayudante(ayudante_id: int, usuario=Depends(administrador)):
    with conexion() as db:
        existente = db.execute("SELECT id FROM ayudantes WHERE id = ?", (ayudante_id,)).fetchone()
        if not existente:
            raise HTTPException(status_code=404, detail="Ayudante no encontrado")
        fichajes = db.execute("SELECT 1 FROM fichajes_ayudantes WHERE ayudante_id = ? LIMIT 1", (ayudante_id,)).fetchone()
        pagos = db.execute("SELECT 1 FROM liquidaciones WHERE ayudante_id = ? LIMIT 1", (ayudante_id,)).fetchone()
        if fichajes or pagos:
            raise HTTPException(status_code=409, detail="No se puede borrar: tiene fichajes o pagos asociados")
        db.execute("DELETE FROM usuarios WHERE ayudante_id = ?", (ayudante_id,))
        db.execute("DELETE FROM ayudantes WHERE id = ?", (ayudante_id,))
        db.commit()
    return {"borrado": True}


@app.get("/ayudantes/{ayudante_id}/fichajes")
def listar_fichajes(
    ayudante_id: int,
    desde: Optional[date] = Query(default=None),
    hasta: Optional[date] = Query(default=None),
    usuario=Depends(usuario_actual),
):
    if usuario["rol"] == "ayudante" and ayudante_id != usuario["ayudante_id"]:
        raise HTTPException(status_code=403, detail="No puedes consultar otro ayudante")
    condiciones = ["ayudante_id = ?"]
    parametros = [ayudante_id]
    if desde:
        condiciones.append("fecha >= ?")
        parametros.append(desde.isoformat())
    if hasta:
        condiciones.append("fecha <= ?")
        parametros.append(hasta.isoformat())
    with conexion() as db:
        columnas_respuesta = (
            "id", "ayudante_id", "fecha", "tipo_destino", "cliente", "obra",
            "ubicacion", "poblacion", "num_presupuesto", "faena_id_vinculada",
            "presupuesto_id", "trabajo_propio_id", "estado_revision",
        )
        descripcion = db.execute(
            "SELECT * FROM fichajes_ayudantes LIMIT 0"
        ).description
        columnas_disponibles = {
            columna.name if hasattr(columna, "name") else columna[0]
            for columna in descripcion
        }
        columnas = [
            columna for columna in columnas_respuesta
            if columna in columnas_disponibles
        ]
        filas = db.execute(
            f"SELECT {', '.join(columnas)} FROM fichajes_ayudantes "
            f"WHERE {' AND '.join(condiciones)} "
            "ORDER BY fecha DESC, id DESC",
            parametros,
        ).fetchall()
        registros = [dict(fila) for fila in filas]
        for registro in registros:
            for columna in columnas_respuesta:
                registro.setdefault(columna, None)
        por_fecha = {}
        for registro in registros:
            por_fecha.setdefault(registro["fecha"], []).append(registro)
        pagos_fichajes = obtener_pagos_fichajes(db, registros)
        pagos_por_fecha = {fecha: agrupar_pagos_dia(db, grupo, pagos_fichajes) for fecha, grupo in por_fecha.items()}
        pagos = db.execute(
            "SELECT ayudante_id, desde, hasta, precio_dia, importe_pagado FROM liquidaciones WHERE ayudante_id = ?",
            (ayudante_id,),
        ).fetchall()
        for registro in registros:
            registro["pagado"] = False
            pagos_fecha = pagos_por_fecha[registro["fecha"]]
            if pagos_fecha["pagos_existentes"]:
                if pagos_fecha["revision"]:
                    registro["pago_revision"] = True
                    continue
                pago_jornada = pagos_fecha["pago"]
                registro["pagado"] = (
                    pago_jornada["importe"] > 0
                    and pago_jornada["importe_pagado"] >= pago_jornada["importe"]
                )
                continue
            for pago in pagos:
                desde_pago = pago["desde"]
                hasta_pago = pago["hasta"]
                if desde_pago <= registro["fecha"] <= hasta_pago:
                    cantidad = db.execute(
                        "SELECT COUNT(DISTINCT fecha) AS cantidad FROM fichajes_ayudantes WHERE ayudante_id = ? AND fecha BETWEEN ? AND ? AND confirmado_ayudante = 1",
                        (ayudante_id, desde_pago, hasta_pago),
                    ).fetchone()["cantidad"]
                    total = round(cantidad * pago["precio_dia"], 2)
                    registro["pagado"] = total > 0 and pago["importe_pagado"] >= total
                    break
        return registros


@app.post("/fichajes", status_code=201)
def crear_fichaje(fichaje: FichajeCreate, usuario=Depends(usuario_actual)):
    if usuario["rol"] == "ayudante" and fichaje.ayudante_id != usuario["ayudante_id"]:
        raise HTTPException(status_code=403, detail="No puedes registrar otro ayudante")
    if not fichaje.fecha:
        raise HTTPException(status_code=422, detail="Indica el día trabajado antes de guardar")
    try:
        with conexion() as db:
            fecha_trabajo = fichaje.fecha.isoformat()
            num_presupuesto = fichaje.num_presupuesto.strip() if fichaje.num_presupuesto else None
            cliente = fichaje.cliente.strip()
            obra = fichaje.obra.strip()
            ubicacion = fichaje.ubicacion.strip()
            poblacion = fichaje.poblacion.strip()
            faena_id = None
            trabajo_propio_id = None
            presupuesto_id = None
            estado_revision = "Pendiente de revisar"
            tipo_destino = fichaje.tipo_destino
            if fichaje.obra_catalogo:
                obra_catalogo = resolver_obra_catalogo(db, fichaje.obra_catalogo, tipo_destino)
                canonicos = datos_obra_catalogo(obra_catalogo)
                tipo_destino = canonicos["tipo_destino"]
                cliente, obra = canonicos["cliente"], canonicos["obra"]
                ubicacion, poblacion = canonicos["ubicacion"], canonicos["poblacion"]
                num_presupuesto = canonicos["num_presupuesto"]
                faena_id = canonicos["faena_id_vinculada"]
                presupuesto_id = canonicos["presupuesto_id"]
                trabajo_propio_id = canonicos["trabajo_propio_id"]
                if tipo_destino == "presupuesto" and num_presupuesto:
                    estado_revision = "Validado"
            elif usuario["rol"] == "ayudante":
                num_presupuesto = None
            elif fichaje.tipo_destino == "faena":
                existente = db.execute(
                    """
                    SELECT id FROM faenas
                    WHERE lower(trim(cliente)) = lower(trim(?))
                      AND lower(trim(coalesce(obra, ''))) = lower(trim(?))
                      AND fecha = ?
                      AND lower(trim(coalesce(ubicacion, ''))) = lower(trim(?))
                    ORDER BY id LIMIT 1
                    """,
                    (cliente, obra, fecha_trabajo, ubicacion),
                ).fetchone()
                if existente:
                    faena_id = existente["id"]
                    db.execute(
                        "UPDATE faenas SET estado_revision = 'Pendiente de revisar' WHERE id = ? AND estado_revision <> 'Validado'",
                        (faena_id,),
                    )
                else:
                    columnas = "cliente, obra, fecha, ubicacion, poblacion, precio, ayudantes, estado_revision"
                    valores = (cliente, obra, fecha_trabajo, ubicacion, poblacion, 0, "Sí", estado_revision)
                    if DATABASE_URL:
                        faena_id = db.execute(
                            f"INSERT INTO faenas ({columnas}) VALUES (?, ?, ?, ?, ?, ?, ?, ?) RETURNING id",
                            valores,
                        ).fetchone()["id"]
                    else:
                        db.execute(f"INSERT INTO faenas ({columnas}) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", valores)
                        faena_id = db.execute("SELECT id FROM faenas WHERE id = last_insert_rowid()").fetchone()["id"]
            elif fichaje.tipo_destino == "presupuesto":
                if num_presupuesto:
                    existente = db.execute(
                        "SELECT id FROM presupuestos WHERE num_presupuesto = ? LIMIT 1",
                        (num_presupuesto,),
                    ).fetchone()
                    if existente:
                        presupuesto_id = existente["id"]
                        estado_revision = "Validado"
                    else:
                        raise HTTPException(status_code=400, detail="El presupuesto seleccionado no existe")
                else:
                    if DATABASE_URL:
                        presupuesto_id = db.execute(
                            "INSERT INTO presupuestos (cliente, num_presupuesto, fecha, bruto, iva, total_iva, presupuesto_iva, efectivo, estado, presupuesto_final, estado_revision) VALUES (?, NULL, ?, 0, 0, 0, 0, 0, 'Presupuesto', 0, ?) RETURNING id",
                            (cliente, fecha_trabajo, estado_revision),
                        ).fetchone()["id"]
                    else:
                        raise HTTPException(status_code=503, detail="La creación de presupuestos provisionales requiere la aplicación publicada")
            elif fichaje.tipo_destino == "reparacion":
                if DATABASE_URL:
                    trabajo_propio_id = db.execute(
                        """
                        INSERT INTO trabajos_propios
                            (tipo, fecha_inicio, fecha_fin, cliente, obra, ubicacion, poblacion,
                             observaciones, num_presupuesto, importe, estado_cobro, forma_pago,
                             fecha_cobro, estado_revision)
                        VALUES ('reparacion', ?, NULL, ?, ?, ?, ?, '', NULL, 0, 'No cobrado', '', NULL, ?)
                        RETURNING id
                        """,
                        (fecha_trabajo, cliente, obra, ubicacion, poblacion, estado_revision),
                    ).fetchone()["id"]
                else:
                    db.execute(
                        """
                        INSERT INTO trabajos_propios
                            (tipo, fecha_inicio, cliente, obra, ubicacion, poblacion,
                             observaciones, importe, estado_cobro, forma_pago, estado_revision)
                        VALUES ('reparacion', ?, ?, ?, ?, ?, '', 0, 'No cobrado', '', ?)
                        """,
                        (fichaje.fecha.isoformat(), cliente, obra, ubicacion, poblacion, estado_revision),
                    )
                    trabajo_propio_id = db.execute("SELECT id FROM trabajos_propios WHERE id = last_insert_rowid()").fetchone()["id"]
            parametros = (fichaje.ayudante_id, fecha_trabajo, tipo_destino, cliente, obra, ubicacion, poblacion, num_presupuesto, faena_id, presupuesto_id, trabajo_propio_id, estado_revision)
            if DATABASE_URL:
                fila = db.execute(
                    "INSERT INTO fichajes_ayudantes (ayudante_id, fecha, tipo_destino, cliente, obra, ubicacion, poblacion, num_presupuesto, faena_id_vinculada, presupuesto_id, trabajo_propio_id, estado_revision, confirmado_ayudante, sincronizado) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, 1) RETURNING *",
                    parametros,
                ).fetchone()
            else:
                db.execute(
                    "INSERT INTO fichajes_ayudantes (ayudante_id, fecha, tipo_destino, cliente, obra, ubicacion, poblacion, num_presupuesto, faena_id_vinculada, presupuesto_id, trabajo_propio_id, estado_revision, confirmado_ayudante, sincronizado) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, 1)",
                    parametros,
                )
                fila = db.execute("SELECT * FROM fichajes_ayudantes WHERE id = last_insert_rowid()").fetchone()
            return dict(fila)
    except (sqlite3.IntegrityError, psycopg.IntegrityError) as error:
        raise HTTPException(status_code=409, detail=f"Fichaje duplicado o ayudante inexistente: {error}") from error


@app.patch("/fichajes/{fichaje_id}")
def modificar_fichaje(fichaje_id: int, cambios: FichajeUpdate, usuario=Depends(usuario_actual)):
    datos = cambios.model_dump(exclude_unset=True)
    desvincular = "obra_catalogo" in datos and datos["obra_catalogo"] is None
    referencia = datos.pop("obra_catalogo", None)
    if datos.get("num_presupuesto") and not referencia:
        datos["num_presupuesto"] = datos["num_presupuesto"].strip()
        with conexion() as db:
            presupuesto = db.execute(
                "SELECT 1 FROM presupuestos WHERE num_presupuesto = ? LIMIT 1",
                (datos["num_presupuesto"],),
            ).fetchone()
        if not presupuesto:
            raise HTTPException(status_code=400, detail="El presupuesto seleccionado no existe")
    if "fecha" in datos:
        datos["fecha"] = datos["fecha"].isoformat()
    datos = {clave: valor.strip() if isinstance(valor, str) else valor for clave, valor in datos.items()}
    if not datos and not referencia and not desvincular:
        raise HTTPException(status_code=400, detail="No hay datos para modificar")
    datos["actualizado_en"] = datetime.utcnow().isoformat(timespec="seconds")
    with conexion() as db:
        existente = db.execute("SELECT * FROM fichajes_ayudantes WHERE id = ?", (fichaje_id,)).fetchone()
        if not existente:
            raise HTTPException(status_code=404, detail="Fichaje no encontrado")
        if usuario["rol"] == "ayudante":
            permitido = db.execute("SELECT 1 FROM fichajes_ayudantes WHERE id = ? AND ayudante_id = ?", (fichaje_id, usuario["ayudante_id"])).fetchone()
            if not permitido:
                raise HTTPException(status_code=403, detail="No puedes modificar este fichaje")
            if desvincular:
                raise HTTPException(status_code=403, detail="Solo el administrador puede quitar la vinculación")
            vinculado = any(existente[campo] for campo in (
                "faena_id_vinculada", "presupuesto_id", "trabajo_propio_id", "num_presupuesto"
            ))
            cambia_destino = any(clave in datos and datos[clave] != existente[clave] for clave in (
                "cliente", "obra", "tipo_destino", "ubicacion", "poblacion", "num_presupuesto"
            ))
            if not referencia and vinculado and cambia_destino:
                raise HTTPException(status_code=409, detail="Este día ya está vinculado. Pide al administrador que corrija su destino.")
            if not referencia and not vinculado:
                datos["num_presupuesto"] = None
                datos["estado_revision"] = "Pendiente de revisar"
        if desvincular:
            datos.update(faena_id_vinculada=None, presupuesto_id=None,
                         trabajo_propio_id=None, num_presupuesto=None,
                         estado_revision="Pendiente de revisar")
        if referencia:
            canonicos = datos_obra_catalogo(resolver_obra_catalogo(db, referencia, datos.get("tipo_destino", "pendiente")))
            if any(canonicos[clave] != existente[clave] for clave in canonicos):
                datos["estado_revision"] = "Pendiente de revisar"
            datos.update(canonicos)
        columnas = ", ".join(f"{clave} = ?" for clave in datos)
        cursor = db.execute(
            f"UPDATE fichajes_ayudantes SET {columnas} WHERE id = ?",
            [*datos.values(), fichaje_id],
        )
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Fichaje no encontrado")
        return dict(db.execute("SELECT * FROM fichajes_ayudantes WHERE id = ?", (fichaje_id,)).fetchone())

@app.delete("/fichajes/{fichaje_id}")
def borrar_fichaje(fichaje_id: int, usuario=Depends(administrador)):
    with conexion() as db:
        cursor = db.execute(
            "DELETE FROM fichajes_ayudantes WHERE id = ?", (fichaje_id,)
        )
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Fichaje no encontrado")
        return {"eliminado": True, "id": fichaje_id}


@app.patch("/fichajes/{fichaje_id}/vinculacion")
def vincular_fichaje(
    fichaje_id: int,
    vinculacion: FichajeVinculacion,
    usuario=Depends(administrador),
):
    with conexion() as db:
        if not db.execute(
            "SELECT 1 FROM fichajes_ayudantes WHERE id = ?", (fichaje_id,)
        ).fetchone():
            raise HTTPException(status_code=404, detail="Fichaje no encontrado")
        if vinculacion.faena_id is not None and not db.execute(
            "SELECT 1 FROM faenas WHERE id = ?", (vinculacion.faena_id,)
        ).fetchone():
            raise HTTPException(status_code=400, detail="La faena seleccionada no existe")
        db.execute(
            "UPDATE fichajes_ayudantes SET faena_id_vinculada = ?, "
            "estado_revision = ?, actualizado_en = CURRENT_TIMESTAMP WHERE id = ?",
            (
                vinculacion.faena_id,
                "Vinculado" if vinculacion.faena_id is not None else "Pendiente",
                fichaje_id,
            ),
        )
        fila = db.execute(
            "SELECT * FROM fichajes_ayudantes WHERE id = ?", (fichaje_id,)
        ).fetchone()
    return dict(fila)


@app.patch("/fichajes/{fichaje_id}/validacion")
def validar_fichaje(
    fichaje_id: int,
    cambios: ValidacionTrabajo,
    usuario=Depends(administrador),
):
    with conexion() as db:
        fichaje = db.execute(
            "SELECT tipo_destino, faena_id_vinculada, presupuesto_id, trabajo_propio_id FROM fichajes_ayudantes WHERE id = ?",
            (fichaje_id,),
        ).fetchone()
        if not fichaje:
            raise HTTPException(status_code=404, detail="Fichaje no encontrado")
        if fichaje["tipo_destino"] == "pendiente":
            raise HTTPException(status_code=409, detail="El fichaje está pendiente de vincular a una faena o presupuesto")
        destino = {
            "faena": ("faenas", fichaje["faena_id_vinculada"]),
            "presupuesto": ("presupuestos", fichaje["presupuesto_id"]),
            "reparacion": ("trabajos_propios", fichaje["trabajo_propio_id"]),
        }[fichaje["tipo_destino"]]
        if not destino[1]:
            raise HTTPException(status_code=409, detail="El fichaje todavía no tiene un registro provisional")
        db.execute(
            f"UPDATE {destino[0]} SET estado_revision = ? WHERE id = ?",
            (cambios.estado, destino[1]),
        )
        db.execute(
            "UPDATE fichajes_ayudantes SET estado_revision = ?, actualizado_en = CURRENT_TIMESTAMP WHERE id = ?",
            (cambios.estado, fichaje_id),
        )
        fila = db.execute("SELECT * FROM fichajes_ayudantes WHERE id = ?", (fichaje_id,)).fetchone()
    return dict(fila)


def obtener_pagos_fichajes(db, fichajes):
    por_fichaje = {f["id"]: [] for f in fichajes}
    ids = list(por_fichaje)
    for inicio in range(0, len(ids), 900):
        lote = ids[inicio:inicio + 900]
        marcadores = ", ".join("?" for _ in lote)
        directos = db.execute(
            "SELECT fichaje_id, importe, importe_pagado, forma_pago, estado_pago, fecha_pago "
            f"FROM pagos_jornadas WHERE fichaje_id IN ({marcadores})",
            lote,
        ).fetchall()
        for fila in directos:
            pago = dict(fila)
            importe, pagado = pago["importe"], pago["importe_pagado"]
            pago.update(creado=True, origen="jornada", estado_pago=(
                "Pagado" if pagado >= importe and importe > 0 else "Parcial" if pagado > 0 else "No pagado"
            ))
            por_fichaje[pago["fichaje_id"]].append(pago)
        vinculados = [f["id"] for f in fichajes if f["id"] in lote and f["faena_id_vinculada"]]
        if not vinculados:
            continue
        marcadores_legacy = ", ".join("?" for _ in vinculados)
        for tabla in ("gastos_faenas_extras", "gasto_faenas"):
            db.execute("SAVEPOINT consulta_pago_legacy")
            try:
                gastos = db.execute(
                    "SELECT f.id AS fichaje_id, g.id AS gasto_id, g.importe, "
                    "COALESCE(g.importe_pagado, g.pagado, 0) AS importe_pagado, g.forma_pago "
                    f"FROM {tabla} g JOIN fichajes_ayudantes f "
                    "ON g.faena_id = f.faena_id_vinculada AND g.fecha = f.fecha "
                    "JOIN ayudantes a ON a.id = f.ayudante_id AND g.proveedor = a.nombre "
                    f"WHERE f.id IN ({marcadores_legacy}) AND g.categoria = 'Ayudantes' ORDER BY f.id, g.id",
                    vinculados,
                ).fetchall()
            except (sqlite3.OperationalError, psycopg.errors.UndefinedTable) as error:
                db.execute("ROLLBACK TO SAVEPOINT consulta_pago_legacy")
                db.execute("RELEASE SAVEPOINT consulta_pago_legacy")
                if isinstance(error, sqlite3.OperationalError) and "no such table" not in str(error).lower():
                    raise
                continue
            db.execute("RELEASE SAVEPOINT consulta_pago_legacy")
            for fila in gastos:
                pago = dict(fila)
                importe, pagado = pago["importe"], pago["importe_pagado"]
                pago.update(tabla_gasto=tabla, creado=True, estado_pago=(
                    "Pagado" if pagado >= importe and importe > 0 else "Parcial" if pagado > 0 else "No pagado"
                ))
                por_fichaje[pago["fichaje_id"]].append(pago)
    return por_fichaje


def agrupar_pagos_dia(db, fichajes, pagos_por_fichaje=None):
    if pagos_por_fichaje is None:
        pagos_por_fichaje = obtener_pagos_fichajes(db, fichajes)
    pagos = {}
    for fichaje in fichajes:
        for pago in pagos_por_fichaje[fichaje["id"]]:
            clave = ("jornada", fichaje["id"]) if pago.get("origen") == "jornada" else (pago["tabla_gasto"], pago["gasto_id"])
            pagos[clave] = pago
    directos = [pago for pago in pagos.values() if pago.get("origen") == "jornada"]
    gastos = [pago for pago in pagos.values() if pago.get("origen") != "jornada"]
    existentes = directos or gastos
    elegido = existentes[0] if len(existentes) == 1 else None
    revision = len(existentes) > 1
    return {
        "id": elegido["fichaje_id"] if elegido else min(f["id"] for f in fichajes),
        "fecha": fichajes[0]["fecha"],
        "obra": " | ".join(dict.fromkeys(f["obra"] or "Sin obra" for f in fichajes)),
        "fichajes_ids": [f["id"] for f in fichajes],
        "pago": elegido or {"importe": None if revision else 50, "importe_pagado": None if revision else 0,
                           "forma_pago": "Efectivo", "estado_pago": "Revisar" if revision else "No pagado", "creado": revision},
        "revision": revision,
        "pagos_existentes": existentes,
        "gastos_obra": gastos,
    }


def incluir_gastos_jornadas(db, gastos):
    fichajes = [dict(fila) for fila in db.execute(
        "SELECT f.*, a.nombre AS nombre_ayudante FROM fichajes_ayudantes f "
        "JOIN ayudantes a ON a.id = f.ayudante_id ORDER BY f.fecha DESC, f.ayudante_id, f.id"
    ).fetchall()]
    pagos = obtener_pagos_fichajes(db, fichajes)
    grupos = {}
    for fichaje in fichajes:
        grupos.setdefault((fichaje["ayudante_id"], fichaje["fecha"]), []).append(fichaje)
    vinculados = set()
    jornadas = []
    costes, historicos_usados = consultar_costes(db, bool(DATABASE_URL))
    por_dia = {(c["ayudante_id"], c["fecha"]): c for c in costes}
    for (ayudante_id, fecha), grupo in grupos.items():
        jornada = agrupar_pagos_dia(db, grupo, pagos)
        vinculados.update((pago["tabla_gasto"], pago["gasto_id"])
                          for pago in jornada["gastos_obra"])
        coste = por_dia[(ayudante_id, str(fecha))]
        pago = coste
        importe = pago["importe"]
        pagado = coste["importe_pagado"]
        historico = next((gasto for gasto in gastos
                          if not coste["pago_directo"]
                          and (gasto["tipo"], gasto["id"]) in coste["historicos"]), None)
        imputacion = coste["imputacion"]
        destino_coste = ("Alucarpin" if imputacion["destino"] == "alucarpin" else
                        f"{imputacion['destino']} #{imputacion['faena_id'] or imputacion['presupuesto_id'] or imputacion['trabajo_id']}") if imputacion else ""
        jornadas.append({
            "id": jornada["id"], "tipo": "jornada", "fecha": fecha,
            "ayudante_id": ayudante_id, "proveedor": grupo[0]["nombre_ayudante"],
            "concepto": "Jornada de ayudante" + (f" · Gasto imputado a {destino_coste}" if destino_coste else "")
            + (" · Estimado; sin importe registrado" if not coste["registrado"] else ""), "categoria": "Ayudantes",
            "obra": jornada["obra"], "fichajes_ids": jornada["fichajes_ids"],
            "importe": importe, "importe_pagado": pagado,
            "pendiente": coste["pendiente"],
            "estado_pago": pago["estado_pago"], "forma_pago": pago["forma_pago"],
            "revision": coste["revision"],
            "gasto_historico": historico,
            "imputacion": coste["imputacion"],
        })
    return [gasto for gasto in gastos
            if (gasto.get("tabla_gasto"), gasto["id"]) not in vinculados
            and (gasto["tipo"], gasto["id"]) not in historicos_usados] + jornadas


@app.get("/ayudantes/{ayudante_id}/jornadas-pago")
def listar_jornadas_pago(ayudante_id: int, desde: date, hasta: date, usuario=Depends(administrador)):
    if desde > hasta:
        raise HTTPException(status_code=400, detail="El rango de fechas no es válido.")
    with conexion() as db:
        if not db.execute("SELECT id FROM ayudantes WHERE id = ?", (ayudante_id,)).fetchone():
            raise HTTPException(status_code=404, detail="Ayudante no encontrado")
        fichajes = db.execute(
            "SELECT * FROM fichajes_ayudantes WHERE ayudante_id = ? AND fecha BETWEEN ? AND ? ORDER BY fecha, id",
            (ayudante_id, desde.isoformat(), hasta.isoformat()),
        ).fetchall()
        grupos = {}
        for fichaje in fichajes:
            grupos.setdefault(fichaje["fecha"], []).append(dict(fichaje))
        pagos = obtener_pagos_fichajes(db, fichajes)
        return [agrupar_pagos_dia(db, grupo, pagos) for grupo in grupos.values()]


@app.get("/fichajes/{fichaje_id}/pago")
def consultar_pago_jornada(fichaje_id: int, usuario=Depends(administrador)):
    with conexion() as db:
        fichajes = db.execute(
            "SELECT * FROM fichajes_ayudantes WHERE (ayudante_id, fecha) IN "
            "(SELECT ayudante_id, fecha FROM fichajes_ayudantes WHERE id = ?) ORDER BY id",
            (fichaje_id,),
        ).fetchall()
        if not fichajes:
            raise HTTPException(status_code=404, detail="Fichaje no encontrado")
        grupo = agrupar_pagos_dia(db, [dict(f) for f in fichajes])
    return {**grupo["pago"], "fichaje_id": fichaje_id, "revision": grupo["revision"],
            "estado_pago": "Revisar" if grupo["revision"] else grupo["pago"]["estado_pago"]}


@app.patch("/fichajes/{fichaje_id}/pago")
def actualizar_pago_jornada(fichaje_id: int, cambios: PagoJornadaUpdate, usuario=Depends(administrador)):
    with conexion() as db:
        fichajes = db.execute(
            "SELECT * FROM fichajes_ayudantes WHERE (ayudante_id, fecha) IN "
            "(SELECT ayudante_id, fecha FROM fichajes_ayudantes WHERE id = ?) ORDER BY id",
            (fichaje_id,),
        ).fetchall()
    if not fichajes:
        raise HTTPException(status_code=404, detail="Fichaje no encontrado")
    with conexion() as db:
        if DATABASE_URL:
            db.execute("SELECT id FROM fichajes_ayudantes WHERE ayudante_id = ? AND fecha = ? ORDER BY id FOR UPDATE",
                       (fichajes[0]["ayudante_id"], fichajes[0]["fecha"])).fetchall()
        else:
            db.execute("BEGIN IMMEDIATE")
        actuales = db.execute(
            "SELECT * FROM fichajes_ayudantes WHERE ayudante_id = ? AND fecha = ? ORDER BY id",
            (fichajes[0]["ayudante_id"], fichajes[0]["fecha"]),
        ).fetchall()
        if not any(f["id"] == fichaje_id for f in actuales):
            raise HTTPException(status_code=409, detail="El fichaje ha cambiado. Recarga las jornadas antes de guardar.")
        grupo = agrupar_pagos_dia(db, [dict(f) for f in actuales])
        if grupo["revision"]:
            raise HTTPException(status_code=409, detail="Hay varios pagos registrados para este día. Deben revisarse antes de guardar; no se ha modificado ninguno.")
        if grupo["pago"].get("gasto_id"):
            raise HTTPException(status_code=409, detail="Este día tiene un pago histórico en gastos. Revísalo desde Gastos; no se crea otro pago.")
        fichaje_id = grupo["id"]
        estado_calculado = (
            "Pagado" if cambios.importe_pagado >= cambios.importe and cambios.importe > 0
            else "Parcial" if cambios.importe_pagado > 0 else "No pagado"
        )
        fichaje = db.execute(
            "SELECT id FROM fichajes_ayudantes WHERE id = ?",
            (fichaje_id,),
        ).fetchone()
        if not fichaje:
            raise HTTPException(status_code=404, detail="Fichaje no encontrado")
        fecha_pago = (grupo["pago"].get("fecha_pago") or date.today().isoformat()) if cambios.importe_pagado > 0 else None
        db.execute(
            """
            INSERT INTO pagos_jornadas
                (fichaje_id, importe, importe_pagado, forma_pago, estado_pago, fecha_pago)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT (fichaje_id) DO UPDATE SET
                importe = excluded.importe,
                importe_pagado = excluded.importe_pagado,
                forma_pago = excluded.forma_pago,
                estado_pago = excluded.estado_pago,
                fecha_pago = excluded.fecha_pago,
                actualizado_en = CURRENT_TIMESTAMP
            """,
            (fichaje_id, cambios.importe, cambios.importe_pagado,
             cambios.forma_pago, estado_calculado, fecha_pago),
        )
        return {"fichaje_id": fichaje_id, "importe": cambios.importe, "importe_pagado": cambios.importe_pagado, "forma_pago": cambios.forma_pago, "estado_pago": estado_calculado, "origen": "jornada"}


@app.get("/liquidaciones")
def listar_liquidaciones(
    ayudante_id: Optional[int] = None,
    desde: Optional[date] = None,
    hasta: Optional[date] = None,
    usuario=Depends(administrador),
):
    condiciones = []
    parametros = []
    if ayudante_id is not None:
        condiciones.append("l.ayudante_id = ?")
        parametros.append(ayudante_id)
    if desde is not None:
        condiciones.append("l.hasta >= ?")
        parametros.append(desde.isoformat())
    if hasta is not None:
        condiciones.append("l.desde <= ?")
        parametros.append(hasta.isoformat())
    where = f"WHERE {' AND '.join(condiciones)}" if condiciones else ""
    with conexion() as db:
        filas = db.execute(
            f"""
            SELECT l.id, l.ayudante_id, a.nombre AS ayudante,
                   l.desde, l.hasta, l.precio_dia, l.importe_pagado,
                   l.fecha_pago, l.creado_en, l.actualizado_en,
                   COUNT(DISTINCT f.fecha) AS dias,
                   COUNT(DISTINCT f.fecha) * l.precio_dia AS total
            FROM liquidaciones l
            JOIN ayudantes a ON a.id = l.ayudante_id
            LEFT JOIN fichajes_ayudantes f
                ON f.ayudante_id = l.ayudante_id
               AND f.fecha BETWEEN l.desde AND l.hasta
               AND f.confirmado_ayudante = 1
            {where}
            GROUP BY l.id, a.nombre
            ORDER BY l.desde DESC, l.id DESC
            """,
            parametros,
        ).fetchall()
    resultado = []
    for fila in filas:
        datos = dict(fila)
        datos["total"] = round(float(datos["total"] or 0), 2)
        datos["importe_pagado"] = round(float(datos["importe_pagado"] or 0), 2)
        datos["pendiente"] = round(
            max(datos["total"] - datos["importe_pagado"], 0), 2
        )
        datos["estado"] = (
            "Pagado" if datos["pendiente"] == 0 and datos["total"] > 0
            else "Pendiente"
        )
        resultado.append(datos)
    return resultado


@app.post("/liquidaciones", status_code=201)
def crear_liquidacion(pago: PagoCreate, usuario=Depends(administrador)):
    with conexion() as db:
        dias = db.execute(
            "SELECT COUNT(DISTINCT fecha) AS cantidad FROM fichajes_ayudantes WHERE ayudante_id = ? AND fecha BETWEEN ? AND ? AND confirmado_ayudante = 1",
            (pago.ayudante_id, pago.desde.isoformat(), pago.hasta.isoformat()),
        ).fetchone()["cantidad"]
        total = round(dias * pago.precio_dia, 2)
        pendiente = round(max(total - pago.importe_pagado, 0), 2)
        estado = "Pagado" if pendiente == 0 and total > 0 else "Pendiente"
        parametros = (
            pago.ayudante_id,
            pago.desde.isoformat(),
            pago.hasta.isoformat(),
            pago.precio_dia,
            pago.importe_pagado,
            pago.fecha_pago.isoformat() if pago.fecha_pago else None,
        )
        existente = db.execute(
            "SELECT id FROM liquidaciones WHERE ayudante_id = ? AND desde = ? AND hasta = ? ORDER BY id DESC LIMIT 1",
            parametros[:3],
        ).fetchone()
        if existente:
            db.execute(
                "UPDATE liquidaciones SET precio_dia = ?, importe_pagado = ?, fecha_pago = ?, actualizado_en = CURRENT_TIMESTAMP WHERE id = ?",
                (parametros[3], parametros[4], parametros[5], existente["id"]),
            )
            accion = "modificado"
        else:
            db.execute(
                "INSERT INTO liquidaciones (ayudante_id, desde, hasta, precio_dia, importe_pagado, fecha_pago) VALUES (?, ?, ?, ?, ?, ?)",
                parametros,
            )
            accion = "guardado"
        return {"ayudante_id": pago.ayudante_id, "desde": pago.desde, "hasta": pago.hasta, "dias": dias, "precio_dia": pago.precio_dia, "total": total, "importe_pagado": pago.importe_pagado, "pendiente": pendiente, "estado": estado, "accion": accion}


@app.patch("/liquidaciones/{liquidacion_id}")
def modificar_liquidacion(
    liquidacion_id: int,
    pago: PagoCreate,
    usuario=Depends(administrador),
):
    with conexion() as db:
        existente = db.execute(
            "SELECT 1 FROM liquidaciones WHERE id = ?", (liquidacion_id,)
        ).fetchone()
        if not existente:
            raise HTTPException(status_code=404, detail="Liquidación no encontrada")
        db.execute(
            """
            UPDATE liquidaciones
            SET ayudante_id = ?, desde = ?, hasta = ?, precio_dia = ?,
                importe_pagado = ?, fecha_pago = ?, actualizado_en = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (
                pago.ayudante_id, pago.desde.isoformat(), pago.hasta.isoformat(),
                pago.precio_dia, pago.importe_pagado,
                pago.fecha_pago.isoformat() if pago.fecha_pago else None,
                liquidacion_id,
            ),
        )
        fila = db.execute(
            "SELECT * FROM liquidaciones WHERE id = ?", (liquidacion_id,)
        ).fetchone()
    return dict(fila)


@app.delete("/liquidaciones/{liquidacion_id}")
def borrar_liquidacion(liquidacion_id: int, usuario=Depends(administrador)):
    with conexion() as db:
        cursor = db.execute(
            "DELETE FROM liquidaciones WHERE id = ?", (liquidacion_id,)
        )
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Liquidación no encontrada")
    return {"eliminado": True, "id": liquidacion_id}
