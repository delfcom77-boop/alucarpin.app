import hashlib
import json
import logging
import sqlite3
from contextlib import contextmanager
from datetime import date
from typing import Literal
from uuid import UUID

import psycopg
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, model_validator

from costes_ayudantes import inicializar_imputaciones

logger = logging.getLogger(__name__)

class RegistroDia(BaseModel):
    solicitud_id: UUID
    fecha: date
    origen: Literal["faena", "presupuesto", "propio"] | None = None
    origen_id: int | None = Field(default=None, gt=0)
    tipo: Literal["faena", "presupuesto", "reparacion", "alucarpin"]
    cliente: str = Field(default="", max_length=160)
    obra: str = Field(default="", max_length=300)
    ubicacion: str = Field(default="", max_length=300)
    poblacion: str = Field(default="", max_length=160)
    observaciones: str = Field(default="", max_length=2000)
    num_presupuesto: str | None = Field(default=None, max_length=160)
    precio_dia: float | None = Field(default=None, gt=0, le=10000)
    ayudantes: list[int] = Field(default_factory=list, max_length=20)
    importe_ayudante: float = Field(default=50, gt=0, le=10000)
    importes_ayudantes: dict[int, float] = Field(default_factory=dict, max_length=20)
    destino_ayudantes: Literal["presupuesto", "propio"] | None = None
    destino_ayudantes_id: int | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def validar(self):
        if any(ayudante_id <= 0 for ayudante_id in self.ayudantes):
            raise ValueError("Selecciona ayudantes válidos.")
        if len(set(self.ayudantes)) != len(self.ayudantes):
            raise ValueError("No repitas un ayudante en el mismo día.")
        self.ayudantes.sort()
        if not set(self.importes_ayudantes) <= set(self.ayudantes):
            raise ValueError("Hay importes de ayudantes no seleccionados.")
        if any(not 0 < importe <= 10000 for importe in self.importes_ayudantes.values()):
            raise ValueError("El importe de cada ayudante debe estar entre 0,01 y 10.000 €.")
        if self.precio_dia is not None and self.tipo != "faena":
            raise ValueError("El precio del día solo se usa en faenas a terceros.")
        if self.tipo == "alucarpin":
            if self.origen is not None or self.origen_id is not None or self.num_presupuesto:
                raise ValueError("Alucarpin es una actividad interna, no una obra ni un presupuesto.")
            self.cliente = "Alucarpin"
            if not self.obra.strip():
                raise ValueError("Indica la actividad realizada.")
        if self.destino_ayudantes is None:
            if self.destino_ayudantes_id is not None:
                raise ValueError("Selecciona el destino del coste de los ayudantes.")
        elif self.tipo != "alucarpin" or not self.ayudantes:
            raise ValueError("El destino adicional solo se usa con ayudantes en una actividad interna.")
        elif self.destino_ayudantes_id is None:
            raise ValueError("Selecciona un presupuesto o reparación existente.")
        if (self.origen is None) != (self.origen_id is None):
            raise ValueError("Selecciona un trabajo existente completo o crea uno nuevo.")
        if self.origen is None and (not self.cliente.strip() or not self.obra.strip()):
            raise ValueError("Cliente y obra son obligatorios para un trabajo nuevo.")
        if self.origen and self.origen != {
            "faena": "faena", "presupuesto": "presupuesto", "reparacion": "propio", "alucarpin": "propio"
        }[self.tipo]:
            raise ValueError("El trabajo seleccionado no corresponde al tipo indicado.")
        if self.fecha > date.today():
            raise ValueError("Un día trabajado no puede tener una fecha futura. Usa Agenda para planificar.")
        return self


def crear_diario(conexion, administrador):
    @contextmanager
    def conexion_diario():
        try:
            with conexion() as db:
                yield db
        except (sqlite3.Error, psycopg.Error) as error:
            logger.error("No se pudo completar la operación del diario de trabajo.")
            raise HTTPException(503, "El diario no está disponible. No se ha guardado una parte del registro; reintenta la misma solicitud.") from error

    def publico(fila, db):
        resultado = {campo: fila[campo] for campo in (
            "solicitud_id", "origen", "origen_id", "fecha", "tipo", "cliente",
            "obra", "ubicacion", "poblacion", "observaciones", "creado_en"
        )}
        resultado["ayudantes"] = [
            dict(ayudante) for ayudante in db.execute(
                "SELECT ayudante_id, nombre, importe FROM diario_trabajo_ayudantes "
                "WHERE solicitud_id = ? ORDER BY nombre, ayudante_id",
                (fila["solicitud_id"],),
            ).fetchall()
        ]
        return resultado

    def iniciar():
        with conexion() as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS diario_trabajo ("
                "solicitud_id TEXT PRIMARY KEY, contenido_hash TEXT NOT NULL, usuario_id BIGINT NOT NULL, "
                "origen TEXT NOT NULL, origen_id BIGINT NOT NULL, fecha DATE NOT NULL, "
                "tipo TEXT NOT NULL, cliente TEXT NOT NULL, obra TEXT NOT NULL, "
                "ubicacion TEXT NOT NULL, poblacion TEXT NOT NULL, observaciones TEXT NOT NULL, "
                "creado_en TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP, "
                "UNIQUE (origen, origen_id, fecha))"
            )
            db.execute(
                "CREATE TABLE IF NOT EXISTS diario_trabajo_ayudantes ("
                "solicitud_id TEXT NOT NULL REFERENCES diario_trabajo(solicitud_id) ON DELETE CASCADE, "
                "ayudante_id BIGINT NOT NULL, fichaje_id BIGINT NOT NULL UNIQUE, "
                "nombre TEXT NOT NULL, importe DOUBLE PRECISION NOT NULL CHECK (importe > 0), "
                "PRIMARY KEY (solicitud_id, ayudante_id))"
            )
            inicializar_imputaciones(db)

    router = APIRouter(dependencies=[Depends(administrador)], on_startup=[iniciar])

    @router.get("/mis-dias")
    def listar():
        with conexion_diario() as db:
            dias = [dict(f) for f in db.execute(
                "SELECT j.fecha, 'faena' AS origen, f.id AS origen_id, 'faena' AS tipo, "
                "f.cliente, f.obra, f.ubicacion, f.poblacion FROM jornadas_faenas j "
                "JOIN faenas f ON f.id = j.faena_id"
            ).fetchall()]
            dias += [dict(f) for f in db.execute(
                "SELECT fecha_inicio AS fecha, 'propio' AS origen, id AS origen_id, tipo, "
                "cliente, obra, ubicacion, poblacion, observaciones, creado_en FROM trabajos_propios WHERE tipo='alucarpin'"
            ).fetchall()]
            dias += [dict(f) for f in db.execute(
                "SELECT j.fecha, 'presupuesto' AS origen, p.id AS origen_id, 'presupuesto' AS tipo, "
                "p.cliente, 'Presupuesto ' || coalesce(p.num_presupuesto, '') AS obra, "
                "'' AS ubicacion, '' AS poblacion FROM jornadas_propias j "
                "JOIN presupuestos p ON p.id = j.presupuesto_id"
            ).fetchall()]
            dias += [dict(f) for f in db.execute(
                "SELECT j.fecha, 'propio' AS origen, t.id AS origen_id, t.tipo, "
                "t.cliente, t.obra, t.ubicacion, t.poblacion FROM jornadas_propias j "
                "JOIN trabajos_propios t ON t.id = j.trabajo_id"
            ).fetchall()]
            detalles = {
                (f["origen"], f["origen_id"], str(f["fecha"])): dict(f)
                for f in db.execute("SELECT * FROM diario_trabajo").fetchall()
            }
            ayudantes_por_solicitud = {}
            for ayudante in db.execute(
                "SELECT solicitud_id, ayudante_id, nombre, importe "
                "FROM diario_trabajo_ayudantes ORDER BY nombre, ayudante_id"
            ).fetchall():
                ayudantes_por_solicitud.setdefault(ayudante["solicitud_id"], []).append({
                    "id": ayudante["ayudante_id"],
                    "nombre": ayudante["nombre"],
                    "importe": ayudante["importe"],
                })
        for dia in dias:
            dia["fecha"] = str(dia["fecha"])
            detalle = detalles.get((dia["origen"], dia["origen_id"], dia["fecha"]))
            for campo in ("cliente", "obra", "ubicacion", "poblacion", "observaciones", "creado_en"):
                dia[campo] = detalle[campo] if detalle and dia["tipo"] != "alucarpin" else dia.get(campo)
            dia["ayudantes"] = ayudantes_por_solicitud.get(
                detalle["solicitud_id"], []
            ) if detalle else []
        return sorted(dias, key=lambda d: (d["fecha"], d["origen"], d["origen_id"]), reverse=True)

    @router.post("/registro-dia", status_code=201)
    def registrar(datos: RegistroDia, usuario=Depends(administrador)):
        solicitud = str(datos.solicitud_id)
        # Sin precio se conserva la huella previa para que los reintentos antiguos sigan siendo idempotentes.
        contenido = hashlib.sha256(json.dumps(
            datos.model_dump(mode="json", exclude={"precio_dia"} if datos.precio_dia is None else None),
            sort_keys=True, ensure_ascii=True,
        ).encode()).hexdigest()
        with conexion_diario() as db:
            if hasattr(db, "db"):
                db.execute("SELECT pg_advisory_xact_lock(hashtextextended(?, 0))", (solicitud,))
            else:
                db.execute("BEGIN IMMEDIATE")
            anterior = db.execute(
                "SELECT * FROM diario_trabajo WHERE solicitud_id = ?", (solicitud,)
            ).fetchone()
            if anterior:
                if anterior["contenido_hash"] != contenido or anterior["usuario_id"] != usuario["id"]:
                    raise HTTPException(409, "La solicitud ya se utilizó para otro registro.")
                return publico(anterior, db)
            destino_ayudantes = None
            if datos.destino_ayudantes == "presupuesto":
                destino_ayudantes = db.execute(
                    "SELECT id, cliente, num_presupuesto FROM presupuestos WHERE id = ?",
                    (datos.destino_ayudantes_id,),
                ).fetchone()
                if not destino_ayudantes:
                    raise HTTPException(404, "El presupuesto elegido ya no existe.")
            elif datos.destino_ayudantes == "propio":
                destino_ayudantes = db.execute(
                    "SELECT id, cliente, obra, ubicacion, poblacion "
                    "FROM trabajos_propios WHERE id = ? AND tipo = 'reparacion'",
                    (datos.destino_ayudantes_id,),
                ).fetchone()
                if not destino_ayudantes:
                    raise HTTPException(404, "La reparación elegida ya no existe.")
            tipo = datos.tipo
            origen = datos.origen or {"faena": "faena", "presupuesto": "presupuesto", "reparacion": "propio", "alucarpin": "propio"}[tipo]
            ident = datos.origen_id
            tabla = {"faena": "faenas", "presupuesto": "presupuestos", "propio": "trabajos_propios"}[origen]
            if ident:
                trabajo = db.execute(f"SELECT * FROM {tabla} WHERE id = ?", (ident,)).fetchone()
                if not trabajo or (origen == "propio" and trabajo["tipo"] != "reparacion"):
                    raise HTTPException(404, "El trabajo seleccionado no existe.")
                cliente = trabajo["cliente"]
                obra = datos.obra.strip() or (
                    f"Presupuesto {trabajo['num_presupuesto'] or ''}" if origen == "presupuesto"
                    else trabajo["obra"] or "Sin nombre de obra"
                )
                ubicacion = datos.ubicacion.strip() or (trabajo["ubicacion"] or "" if origen != "presupuesto" else "")
                poblacion = datos.poblacion.strip() or (trabajo["poblacion"] or "" if origen != "presupuesto" else "")
            else:
                cliente, obra = datos.cliente.strip(), datos.obra.strip()
                ubicacion, poblacion = datos.ubicacion.strip(), datos.poblacion.strip()
                fecha = datos.fecha.isoformat()
                if origen == "faena":
                    trabajo = db.execute(
                        "INSERT INTO faenas (cliente, obra, fecha, ubicacion, poblacion, precio, ayudantes, estado_revision) "
                        "VALUES (?, ?, ?, ?, ?, ?, 'No', 'Pendiente de revisar') RETURNING id",
                        (cliente, obra, fecha, ubicacion, poblacion, datos.precio_dia or 0),
                    ).fetchone()
                elif origen == "presupuesto":
                    numero = (datos.num_presupuesto or "").strip() or None
                    if numero and hasattr(db, "db"):
                        db.execute(
                            "SELECT pg_advisory_xact_lock(hashtextextended(?, 0))",
                            (f"diario-presupuesto:{numero}",),
                        )
                    if numero and db.execute("SELECT id FROM presupuestos WHERE num_presupuesto = ?", (numero,)).fetchone():
                        raise HTTPException(409, "Ese presupuesto ya existe. Selecciónalo como trabajo existente.")
                    trabajo = db.execute(
                        "INSERT INTO presupuestos (cliente, num_presupuesto, fecha, bruto, iva, total_iva, "
                        "presupuesto_iva, efectivo, estado, presupuesto_final, estado_revision) "
                        "VALUES (?, ?, ?, 0, 0, 0, 0, 0, 'Presupuesto', 0, 'Pendiente de revisar') RETURNING id",
                        (cliente, numero, fecha),
                    ).fetchone()
                else:
                    if tipo == "alucarpin":
                        clave = f"alucarpin:{fecha}:{obra.casefold()}"
                        if hasattr(db, "db"):
                            db.execute("SELECT pg_advisory_xact_lock(hashtextextended(?, 0))", (clave,))
                        if db.execute(
                            "SELECT id FROM trabajos_propios WHERE tipo='alucarpin' AND fecha_inicio=? "
                            "AND lower(trim(obra))=lower(trim(?))", (fecha, obra),
                        ).fetchone():
                            raise HTTPException(409, "Esa actividad de Alucarpin ya está registrada en ese día.")
                    trabajo = db.execute(
                        "INSERT INTO trabajos_propios (tipo, fecha_inicio, cliente, obra, ubicacion, poblacion, "
                        "observaciones, estado_revision, cuenta_uid) VALUES (?, ?, ?, ?, ?, ?, ?, "
                        "'Pendiente de revisar', ?) RETURNING id",
                        (tipo, fecha, cliente, obra, ubicacion, poblacion, datos.observaciones.strip(),
                         solicitud if tipo == "alucarpin" else None),
                    ).fetchone()
                ident = trabajo["id"]
            tabla_dias, columna = (
                ("jornadas_faenas", "faena_id") if origen == "faena" else
                ("jornadas_propias", "presupuesto_id" if origen == "presupuesto" else "trabajo_id")
            )
            if tipo != "alucarpin":
                columnas_dia, valores_dia = [columna, "fecha"], [ident, datos.fecha.isoformat()]
                if datos.precio_dia is not None:
                    columnas_dia.append("importe")
                    valores_dia.append(datos.precio_dia)
                dia = db.execute(
                    f"INSERT INTO {tabla_dias} ({', '.join(columnas_dia)}) "
                    f"VALUES ({', '.join('?' for _ in valores_dia)}) "
                    f"ON CONFLICT ({columna}, fecha) DO NOTHING RETURNING fecha",
                    valores_dia,
                ).fetchone()
                if not dia:
                    raise HTTPException(409, "Ya has registrado ese día en este trabajo. No se ha duplicado.")
            db.execute(
                "INSERT INTO diario_trabajo (solicitud_id, contenido_hash, usuario_id, origen, origen_id, fecha, "
                "tipo, cliente, obra, ubicacion, poblacion, observaciones) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (solicitud, contenido, usuario["id"], origen, ident, datos.fecha.isoformat(),
                 tipo, cliente, obra, ubicacion, poblacion, datos.observaciones.strip()),
            )
            tipo_destino_ayudante = {
                "faena": "faena",
                "presupuesto": "presupuesto",
                "propio": "reparacion" if tipo == "reparacion" else "pendiente",
            }[origen]
            numero_presupuesto = None
            if origen == "presupuesto":
                presupuesto = db.execute(
                    "SELECT num_presupuesto FROM presupuestos WHERE id = ?", (ident,)
                ).fetchone()
                numero_presupuesto = presupuesto["num_presupuesto"] if presupuesto else None
            destino_imputacion = (
                "faena" if origen == "faena" else
                "presupuesto" if origen == "presupuesto" else
                "propio" if tipo == "reparacion" else "alucarpin"
            )
            ayudante_tipo_destino = tipo_destino_ayudante
            ayudante_cliente, ayudante_obra = cliente, obra
            ayudante_ubicacion, ayudante_poblacion = ubicacion, poblacion
            ayudante_numero_presupuesto = numero_presupuesto
            ayudante_faena_id = ident if origen == "faena" else None
            ayudante_presupuesto_id = ident if origen == "presupuesto" else None
            ayudante_trabajo_id = (
                ident if origen == "propio" and tipo == "reparacion" else None
            )
            id_imputacion = ident if destino_imputacion in ("faena", "presupuesto", "propio") else None
            if datos.destino_ayudantes == "presupuesto":
                numero = destino_ayudantes["num_presupuesto"]
                ayudante_tipo_destino = "presupuesto"
                ayudante_cliente = destino_ayudantes["cliente"]
                ayudante_obra = f"Presupuesto {numero}" if numero else f"Presupuesto #{destino_ayudantes['id']}"
                ayudante_ubicacion = ayudante_poblacion = ""
                ayudante_numero_presupuesto = numero
                ayudante_faena_id = ayudante_trabajo_id = None
                ayudante_presupuesto_id = destino_ayudantes["id"]
                destino_imputacion = "presupuesto"
                id_imputacion = destino_ayudantes["id"]
            elif datos.destino_ayudantes == "propio":
                ayudante_tipo_destino = "reparacion"
                ayudante_cliente = destino_ayudantes["cliente"]
                ayudante_obra = destino_ayudantes["obra"] or "Sin nombre de obra"
                ayudante_ubicacion = destino_ayudantes["ubicacion"] or ""
                ayudante_poblacion = destino_ayudantes["poblacion"] or ""
                ayudante_numero_presupuesto = None
                ayudante_faena_id = ayudante_presupuesto_id = None
                ayudante_trabajo_id = destino_ayudantes["id"]
                destino_imputacion = "propio"
                id_imputacion = destino_ayudantes["id"]
            for ayudante_id in sorted(datos.ayudantes):
                if hasattr(db, "db"):
                    db.execute(
                        "SELECT pg_advisory_xact_lock(hashtextextended(?, 0))",
                        (f"diario-ayudante:{ayudante_id}:{datos.fecha.isoformat()}",),
                    )
                ayudante = db.execute(
                    "SELECT id, nombre FROM ayudantes WHERE id = ? AND activo = 1",
                    (ayudante_id,),
                ).fetchone()
                if not ayudante:
                    raise HTTPException(404, "Uno de los ayudantes seleccionados ya no está disponible.")
                existente = db.execute(
                    "SELECT id FROM fichajes_ayudantes WHERE ayudante_id = ? AND fecha = ? LIMIT 1",
                    (ayudante_id, datos.fecha.isoformat()),
                ).fetchone()
                if existente:
                    raise HTTPException(
                        409,
                        f"{ayudante['nombre']} ya tiene un día registrado en esa fecha. "
                        "Actualiza el registro existente para evitar duplicar el gasto.",
                    )
                columnas = (
                    "ayudante_id, fecha, tipo_destino, cliente, obra, ubicacion, poblacion, "
                    "num_presupuesto, faena_id_vinculada, presupuesto_id, trabajo_propio_id, "
                    "estado_revision, confirmado_ayudante, sincronizado"
                )
                valores = (
                    ayudante_id, datos.fecha.isoformat(), ayudante_tipo_destino,
                    ayudante_cliente, ayudante_obra, ayudante_ubicacion,
                    ayudante_poblacion, ayudante_numero_presupuesto,
                    ayudante_faena_id, ayudante_presupuesto_id, ayudante_trabajo_id,
                    "Validado", 1, 1,
                )
                insertado = db.execute(
                    f"INSERT INTO fichajes_ayudantes ({columnas}) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
                    + (" RETURNING id" if hasattr(db, "db") else ""),
                    valores,
                )
                if hasattr(db, "db"):
                    fichaje_id = insertado.fetchone()["id"]
                else:
                    fichaje_id = db.execute(
                        "SELECT last_insert_rowid() AS id"
                    ).fetchone()["id"]
                importe = datos.importes_ayudantes.get(ayudante_id, datos.importe_ayudante)
                db.execute(
                    "INSERT INTO pagos_jornadas "
                    "(fichaje_id, importe, importe_pagado, forma_pago, estado_pago) "
                    "VALUES (?, ?, 0, 'Efectivo', 'No pagado')",
                    (fichaje_id, importe),
                )
                db.execute(
                    "INSERT INTO diario_trabajo_ayudantes "
                    "(solicitud_id, ayudante_id, fichaje_id, nombre, importe) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (solicitud, ayudante_id, fichaje_id, ayudante["nombre"], importe),
                )
                valores_imputacion = (
                    id_imputacion if destino_imputacion == "faena" else None,
                    id_imputacion if destino_imputacion == "presupuesto" else None,
                    id_imputacion if destino_imputacion == "propio" else None,
                )
                imputacion = db.execute(
                    "SELECT destino, faena_id, presupuesto_id, trabajo_id "
                    "FROM imputaciones_ayudantes WHERE ayudante_id = ? AND fecha = ?",
                    (ayudante_id, datos.fecha.isoformat()),
                ).fetchone()
                if imputacion:
                    anterior = (imputacion["destino"], imputacion["faena_id"],
                                imputacion["presupuesto_id"], imputacion["trabajo_id"])
                    nueva = (destino_imputacion, *valores_imputacion)
                    if anterior != nueva:
                        raise HTTPException(
                            409,
                            f"{ayudante['nombre']} ya tiene un destino de gasto distinto para esa fecha.",
                        )
                else:
                    db.execute(
                        "INSERT INTO imputaciones_ayudantes "
                        "(ayudante_id, fecha, destino, faena_id, presupuesto_id, trabajo_id) "
                        "VALUES (?, ?, ?, ?, ?, ?)",
                        (ayudante_id, datos.fecha.isoformat(), destino_imputacion, *valores_imputacion),
                    )
            return publico(
                db.execute("SELECT * FROM diario_trabajo WHERE solicitud_id = ?", (solicitud,)).fetchone(),
                db,
            )

    return router
