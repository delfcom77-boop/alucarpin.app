import contextlib
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

import api_central as api
from diario_trabajo import crear_diario


class DiarioTrabajoTests(unittest.TestCase):
    def setUp(self):
        self.carpeta = tempfile.TemporaryDirectory()
        self.addCleanup(self.carpeta.cleanup)
        ruta = Path(self.carpeta.name) / "diario.db"

        @contextlib.contextmanager
        def conexion():
            db = sqlite3.connect(ruta)
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            try:
                with db:
                    yield db
            finally:
                db.close()

        self.conexion = conexion
        with conexion() as db:
            db.executescript("""
                CREATE TABLE faenas (id INTEGER PRIMARY KEY, cliente TEXT, obra TEXT, fecha TEXT,
                  ubicacion TEXT, poblacion TEXT, precio REAL, ayudantes TEXT, estado_revision TEXT);
                CREATE TABLE presupuestos (id INTEGER PRIMARY KEY, cliente TEXT, num_presupuesto TEXT,
                  fecha TEXT, bruto REAL, iva REAL, total_iva REAL, presupuesto_iva REAL,
                  efectivo REAL, estado TEXT, presupuesto_final REAL, estado_revision TEXT);
                CREATE TABLE trabajos_propios (id INTEGER PRIMARY KEY, tipo TEXT, fecha_inicio TEXT,
                  cliente TEXT, obra TEXT, ubicacion TEXT, poblacion TEXT, observaciones TEXT,
                  estado_revision TEXT, importe REAL DEFAULT 0, estado_cobro TEXT DEFAULT 'No cobrado', cuenta_uid TEXT,
                  creado_en TEXT DEFAULT CURRENT_TIMESTAMP);
                CREATE TABLE jornadas_faenas (id INTEGER PRIMARY KEY, faena_id INTEGER REFERENCES faenas,
                  fecha TEXT, importe REAL NOT NULL DEFAULT 400, UNIQUE(faena_id,fecha));
                CREATE TABLE jornadas_propias (id INTEGER PRIMARY KEY,
                  presupuesto_id INTEGER REFERENCES presupuestos, trabajo_id INTEGER REFERENCES trabajos_propios,
                  fecha TEXT, UNIQUE(presupuesto_id,fecha), UNIQUE(trabajo_id,fecha));
                CREATE TABLE pagos_faenas (id INTEGER PRIMARY KEY);
                CREATE TABLE pagos_ingresos (id INTEGER PRIMARY KEY);
                CREATE TABLE ayudantes (id INTEGER PRIMARY KEY, nombre TEXT NOT NULL, activo INTEGER NOT NULL DEFAULT 1);
                INSERT INTO ayudantes (id, nombre) VALUES (1, 'Ana'), (2, 'Luis');
                CREATE TABLE fichajes_ayudantes (
                  id INTEGER PRIMARY KEY AUTOINCREMENT, ayudante_id INTEGER NOT NULL, fecha TEXT NOT NULL,
                  tipo_destino TEXT NOT NULL, cliente TEXT NOT NULL, obra TEXT NOT NULL,
                  ubicacion TEXT NOT NULL, poblacion TEXT NOT NULL, num_presupuesto TEXT,
                  faena_id_vinculada INTEGER, presupuesto_id INTEGER, trabajo_propio_id INTEGER,
                  estado_revision TEXT NOT NULL, confirmado_ayudante INTEGER NOT NULL, sincronizado INTEGER NOT NULL
                );
                CREATE TABLE pagos_jornadas (
                  id INTEGER PRIMARY KEY AUTOINCREMENT, fichaje_id INTEGER NOT NULL UNIQUE,
                  importe REAL NOT NULL, importe_pagado REAL NOT NULL, forma_pago TEXT NOT NULL, estado_pago TEXT NOT NULL
                );
            """)
        self.usuario = {"id": 1, "rol": "administrador"}

        def administrador():
            if self.usuario["rol"] != "administrador":
                raise HTTPException(403, "Solo administrador")
            return self.usuario

        app = FastAPI()
        app.include_router(crear_diario(conexion, administrador))
        self.client = TestClient(app)
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)

    def datos(self, tipo="faena", **cambios):
        return {
            "solicitud_id": str(uuid4()), "tipo": tipo, "fecha": "2026-10-01",
            "cliente": "Cliente", "obra": "Puerta", "ubicacion": "Calle 1",
            "poblacion": "Jaca", "observaciones": "Montaje", **cambios,
        }

    def guardar(self, datos):
        respuesta = self.client.post("/registro-dia", json=datos)
        self.assertEqual(respuesta.status_code, 201, respuesta.text)
        return respuesta.json()

    def test_tres_tipos_guardan_trabajo_dia_y_sello_sin_pagos(self):
        for tipo in ("faena", "presupuesto", "reparacion"):
            registro = self.guardar(self.datos(tipo))
            self.assertEqual(registro["tipo"], tipo)
            self.assertTrue(registro["creado_en"])
        dias = self.client.get("/mis-dias").json()
        self.assertEqual(len(dias), 3)
        self.assertEqual({d["tipo"] for d in dias}, {"faena", "presupuesto", "reparacion"})
        with self.conexion() as db:
            for tabla in ("pagos_faenas", "pagos_ingresos"):
                self.assertEqual(db.execute(f"SELECT COUNT(*) FROM {tabla}").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT precio FROM faenas").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT presupuesto_final FROM presupuestos").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT importe FROM trabajos_propios").fetchone()[0], 0)

    def test_precio_dia_de_faena_nueva_y_existente(self):
        nueva = self.guardar(self.datos(precio_dia=380))
        self.guardar(self.datos(origen="faena", origen_id=nueva["origen_id"], fecha="2026-10-02", precio_dia=420))
        self.guardar(self.datos(origen="faena", origen_id=nueva["origen_id"], fecha="2026-10-03"))
        with self.conexion() as db:
            self.assertEqual(db.execute("SELECT precio FROM faenas").fetchone()[0], 380)
            self.assertEqual(
                [tuple(f) for f in db.execute("SELECT fecha, importe FROM jornadas_faenas ORDER BY fecha")],
                [("2026-10-01", 380), ("2026-10-02", 420), ("2026-10-03", 400)],
            )
        for tipo in ("presupuesto", "reparacion", "alucarpin"):
            respuesta = self.client.post("/registro-dia", json=self.datos(tipo, precio_dia=400))
            self.assertEqual(respuesta.status_code, 422, tipo)

    def test_otro_dia_reutiliza_cada_tipo_sin_crear_otra_obra(self):
        for tipo, tabla in (("faena", "faenas"), ("presupuesto", "presupuestos"), ("reparacion", "trabajos_propios")):
            registro = self.guardar(self.datos(tipo))
            self.guardar(self.datos(tipo, origen=registro["origen"], origen_id=registro["origen_id"], fecha="2026-10-02"))
            with self.conexion() as db:
                self.assertEqual(db.execute(f"SELECT COUNT(*) FROM {tabla}").fetchone()[0], 1)
        self.assertEqual(len(self.client.get("/mis-dias").json()), 6)

    def test_alucarpin_varias_actividades_un_dia_sin_obra_facturable(self):
        for actividad in ("Oficina: presupuestos y facturación", "Preparar material y herramientas", "Limpiar taller"):
            datos = self.datos("alucarpin", cliente="", obra=actividad)
            registro = self.guardar(datos)
            self.assertEqual(self.guardar(datos), registro)
            self.assertEqual(registro["cliente"], "Alucarpin")
            self.assertEqual(registro["tipo"], "alucarpin")
        dias = self.client.get("/mis-dias").json()
        self.assertEqual(len(dias), 3)
        self.assertEqual(len({d["fecha"] for d in dias}), 1)
        self.assertTrue(all(d["creado_en"] for d in dias))
        with self.conexion() as db:
            for tabla in ("faenas", "presupuestos", "jornadas_faenas", "jornadas_propias", "pagos_faenas", "pagos_ingresos"):
                self.assertEqual(db.execute(f"SELECT COUNT(*) FROM {tabla}").fetchone()[0], 0)
            self.assertTrue(all(f["importe"] == 0 and f["estado_cobro"] == "No cobrado" and f["cuenta_uid"]
                                for f in db.execute("SELECT * FROM trabajos_propios")))
        self.assertEqual(self.client.post("/registro-dia", json=self.datos("alucarpin", obra="Limpiar taller")).status_code, 409)
        self.guardar(self.datos("faena"))
        self.assertEqual(len({d["fecha"] for d in self.client.get("/mis-dias").json()}), 1)

    def test_alucarpin_otro_dia_edicion_borrado_y_datos_del_pc(self):
        primero = self.guardar(self.datos("alucarpin", obra="Oficina"))
        segundo = self.guardar(self.datos("alucarpin", obra="Oficina", fecha="2026-10-02"))
        self.assertNotEqual(primero["origen_id"], segundo["origen_id"])
        with self.conexion() as db:
            db.execute("UPDATE trabajos_propios SET obra='Mediciones',fecha_inicio='2026-09-30' WHERE id=?", (primero["origen_id"],))
            db.execute("DELETE FROM trabajos_propios WHERE id=?", (segundo["origen_id"],))
            db.execute("INSERT INTO trabajos_propios(tipo,fecha_inicio,cliente,obra) VALUES('alucarpin','2026-10-03','Alucarpin','Desde PC')")
        dias = self.client.get("/mis-dias").json()
        self.assertEqual({(d["fecha"], d["obra"]) for d in dias}, {("2026-09-30", "Mediciones"), ("2026-10-03", "Desde PC")})

    def test_alucarpin_rechaza_obra_presupuesto_y_actividad_vacia(self):
        for cambios in ({"obra": " "}, {"origen": "propio", "origen_id": 1}, {"num_presupuesto": "P1"},
                        {"fecha": (date.today() + timedelta(days=1)).isoformat()}):
            self.assertEqual(self.client.post("/registro-dia", json=self.datos("alucarpin", **cambios)).status_code, 422)
        with self.conexion() as db:
            db.execute("CREATE TRIGGER fallo BEFORE INSERT ON diario_trabajo BEGIN SELECT RAISE(ABORT,'prueba'); END")
        with self.assertLogs("diario_trabajo", level="ERROR"):
            self.assertEqual(self.client.post("/registro-dia", json=self.datos("alucarpin")).status_code, 503)
        with self.conexion() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM trabajos_propios").fetchone()[0], 0)

    def test_reintento_misma_solicitud_no_duplica(self):
        datos = self.datos()
        primero = self.guardar(datos)
        segundo = self.guardar(datos)
        self.assertEqual(primero, segundo)
        self.assertEqual(len(self.client.get("/mis-dias").json()), 1)
        self.assertEqual(self.client.post("/registro-dia", json={**datos, "obra": "Otra"}).status_code, 409)

    def test_registra_ayudantes_en_el_mismo_trabajo_y_deja_el_pago_pendiente(self):
        datos = self.datos("presupuesto", ayudantes=[1, 2], importe_ayudante=65)
        primero = self.guardar(datos)
        self.assertEqual([a["nombre"] for a in primero["ayudantes"]], ["Ana", "Luis"])
        self.assertTrue(all(a["importe"] == 65 for a in primero["ayudantes"]))
        self.assertEqual(self.guardar(datos), primero)
        with self.conexion() as db:
            fichajes = db.execute(
                "SELECT ayudante_id, presupuesto_id, tipo_destino, confirmado_ayudante "
                "FROM fichajes_ayudantes ORDER BY ayudante_id"
            ).fetchall()
            pagos = db.execute(
                "SELECT importe, importe_pagado, estado_pago FROM pagos_jornadas ORDER BY fichaje_id"
            ).fetchall()
            relaciones = db.execute("SELECT COUNT(*) FROM diario_trabajo_ayudantes").fetchone()[0]
            imputaciones = db.execute(
                "SELECT destino, presupuesto_id FROM imputaciones_ayudantes ORDER BY ayudante_id"
            ).fetchall()
        self.assertEqual([f["ayudante_id"] for f in fichajes], [1, 2])
        self.assertTrue(all(f["presupuesto_id"] == primero["origen_id"] for f in fichajes))
        self.assertTrue(all(f["tipo_destino"] == "presupuesto" and f["confirmado_ayudante"] == 1 for f in fichajes))
        self.assertEqual([(p["importe"], p["importe_pagado"], p["estado_pago"]) for p in pagos],
                         [(65, 0, "No pagado"), (65, 0, "No pagado")])
        self.assertEqual(relaciones, 2)
        self.assertEqual([(i["destino"], i["presupuesto_id"]) for i in imputaciones],
                         [("presupuesto", primero["origen_id"]), ("presupuesto", primero["origen_id"])])
        dia = next(d for d in self.client.get("/mis-dias").json() if d["origen_id"] == primero["origen_id"])
        self.assertEqual([a["nombre"] for a in dia["ayudantes"]], ["Ana", "Luis"])

    def test_importe_distinto_por_ayudante(self):
        registro = self.guardar(self.datos(
            "faena", ayudantes=[1, 2], importe_ayudante=50, importes_ayudantes={"2": 70},
        ))
        self.assertEqual({a["ayudante_id"]: a["importe"] for a in registro["ayudantes"]}, {1: 50, 2: 70})
        with self.conexion() as db:
            importes = [f["importe"] for f in db.execute(
                "SELECT p.importe FROM pagos_jornadas p JOIN fichajes_ayudantes f ON f.id = p.fichaje_id "
                "ORDER BY f.ayudante_id"
            ).fetchall()]
        self.assertEqual(importes, [50, 70])
        for importes_invalidos in ({"3": 60}, {"1": 0}):
            respuesta = self.client.post("/registro-dia", json=self.datos(
                "faena", ayudantes=[1], importes_ayudantes=importes_invalidos,
            ))
            self.assertEqual(respuesta.status_code, 422)

    def test_alucarpin_imputa_ayudante_a_presupuesto_existente(self):
        with self.conexion() as db:
            db.execute(
                "INSERT INTO presupuestos(id,cliente,num_presupuesto) VALUES(20,'Cliente presupuesto','P-20')"
            )
        registro = self.guardar(self.datos(
            "alucarpin", cliente="", obra="Tomar medidas", ayudantes=[1],
            destino_ayudantes="presupuesto", destino_ayudantes_id=20,
        ))
        self.assertEqual(registro["tipo"], "alucarpin")
        with self.conexion() as db:
            fichaje = db.execute(
                "SELECT tipo_destino,cliente,obra,num_presupuesto,presupuesto_id,trabajo_propio_id "
                "FROM fichajes_ayudantes"
            ).fetchone()
            pago = db.execute(
                "SELECT importe,importe_pagado,estado_pago FROM pagos_jornadas"
            ).fetchone()
            imputacion = db.execute(
                "SELECT destino,presupuesto_id,trabajo_id FROM imputaciones_ayudantes"
            ).fetchone()
        self.assertEqual(
            tuple(fichaje),
            ("presupuesto", "Cliente presupuesto", "Presupuesto P-20", "P-20", 20, None),
        )
        self.assertEqual(tuple(pago), (50, 0, "No pagado"))
        self.assertEqual(tuple(imputacion), ("presupuesto", 20, None))

    def test_alucarpin_imputa_ayudante_a_reparacion_existente(self):
        with self.conexion() as db:
            db.execute(
                "INSERT INTO trabajos_propios(id,tipo,fecha_inicio,cliente,obra,ubicacion,poblacion,observaciones) "
                "VALUES(20,'reparacion','2026-09-01','Cliente reparación','Cambiar ventana','Calle 2','Jaca','')"
            )
        registro = self.guardar(self.datos(
            "alucarpin", cliente="", obra="Preparar presupuesto", ayudantes=[2],
            destino_ayudantes="propio", destino_ayudantes_id=20,
        ))
        self.assertEqual(registro["tipo"], "alucarpin")
        with self.conexion() as db:
            fichaje = db.execute(
                "SELECT tipo_destino,cliente,obra,ubicacion,poblacion,presupuesto_id,trabajo_propio_id "
                "FROM fichajes_ayudantes"
            ).fetchone()
            pago = db.execute(
                "SELECT importe,importe_pagado,estado_pago FROM pagos_jornadas"
            ).fetchone()
            imputacion = db.execute(
                "SELECT destino,trabajo_id,presupuesto_id FROM imputaciones_ayudantes"
            ).fetchone()
        self.assertEqual(
            tuple(fichaje),
            ("reparacion", "Cliente reparación", "Cambiar ventana", "Calle 2", "Jaca", None, 20),
        )
        self.assertEqual(tuple(pago), (50, 0, "No pagado"))
        self.assertEqual(tuple(imputacion), ("propio", 20, None))

    def test_destino_adicional_inexistente_o_sin_ayudantes_no_guarda(self):
        destino_inexistente = self.client.post(
            "/registro-dia",
            json=self.datos(
                "alucarpin", cliente="", obra="Medir", ayudantes=[1],
                destino_ayudantes="presupuesto", destino_ayudantes_id=999,
            ),
        )
        sin_ayudantes = self.client.post(
            "/registro-dia",
            json=self.datos(
                "alucarpin", cliente="", obra="Medir",
                destino_ayudantes="propio", destino_ayudantes_id=20,
            ),
        )
        self.assertEqual(destino_inexistente.status_code, 404)
        self.assertEqual(sin_ayudantes.status_code, 422)
        with self.conexion() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM trabajos_propios").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM fichajes_ayudantes").fetchone()[0], 0)

    def test_rechaza_ayudante_duplicado_en_fecha_sin_crear_otra_jornada(self):
        self.guardar(self.datos("faena", ayudantes=[1]))
        respuesta = self.client.post(
            "/registro-dia",
            json=self.datos("faena", ayudantes=[1]),
        )
        self.assertEqual(respuesta.status_code, 409)
        with self.conexion() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM fichajes_ayudantes").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM pagos_jornadas").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM faenas").fetchone()[0], 1)

    def test_ayudante_inexistente_revierte_el_registro_completo(self):
        respuesta = self.client.post("/registro-dia", json=self.datos("faena", ayudantes=[999]))
        self.assertEqual(respuesta.status_code, 404)
        with self.conexion() as db:
            for tabla in ("faenas", "jornadas_faenas", "diario_trabajo",
                          "fichajes_ayudantes", "pagos_jornadas", "diario_trabajo_ayudantes",
                          "imputaciones_ayudantes"):
                self.assertEqual(db.execute(f"SELECT COUNT(*) FROM {tabla}").fetchone()[0], 0)

    def test_error_al_imputar_revierte_jornada_fichaje_y_pago(self):
        with self.conexion() as db:
            db.execute(
                "CREATE TRIGGER fallo_imputacion BEFORE INSERT ON imputaciones_ayudantes "
                "BEGIN SELECT RAISE(ABORT, 'prueba'); END"
            )
        with self.assertLogs("diario_trabajo", level="ERROR"):
            respuesta = self.client.post("/registro-dia", json=self.datos("faena", ayudantes=[1]))
        self.assertEqual(respuesta.status_code, 503)
        with self.conexion() as db:
            for tabla in ("faenas", "jornadas_faenas", "diario_trabajo",
                          "fichajes_ayudantes", "pagos_jornadas", "diario_trabajo_ayudantes",
                          "imputaciones_ayudantes"):
                self.assertEqual(db.execute(f"SELECT COUNT(*) FROM {tabla}").fetchone()[0], 0)

    def test_dos_reintentos_simultaneos_no_duplican(self):
        datos = self.datos()
        with ThreadPoolExecutor(max_workers=2) as ejecutor:
            respuestas = list(ejecutor.map(lambda _: self.client.post("/registro-dia", json=datos), range(2)))
        self.assertEqual([r.status_code for r in respuestas], [201, 201])
        self.assertEqual(respuestas[0].json(), respuestas[1].json())
        with self.conexion() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM faenas").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM jornadas_faenas").fetchone()[0], 1)

    def test_duplicado_misma_obra_y_fecha_409(self):
        registro = self.guardar(self.datos())
        respuesta = self.client.post("/registro-dia", json=self.datos(
            origen="faena", origen_id=registro["origen_id"]
        ))
        self.assertEqual(respuesta.status_code, 409)
        self.assertEqual(len(self.client.get("/mis-dias").json()), 1)

    def test_transaccion_revierte_obra_y_jornada_si_falla_diario(self):
        with self.conexion() as db:
            db.execute("CREATE TRIGGER fallo BEFORE INSERT ON diario_trabajo BEGIN SELECT RAISE(ABORT,'prueba'); END")
        with self.assertLogs("diario_trabajo", level="ERROR"):
            respuesta = self.client.post("/registro-dia", json=self.datos(ayudantes=[1]))
        self.assertEqual(respuesta.status_code, 503)
        with self.conexion() as db:
            for tabla in ("faenas", "jornadas_faenas", "diario_trabajo", "fichajes_ayudantes", "pagos_jornadas"):
                self.assertEqual(db.execute(f"SELECT COUNT(*) FROM {tabla}").fetchone()[0], 0)

    def test_snapshot_conserva_ubicacion_y_obra_del_dia(self):
        registro = self.guardar(self.datos("presupuesto", obra="Obra exacta", ubicacion="Lugar exacto"))
        with self.conexion() as db:
            db.execute("UPDATE presupuestos SET cliente='Cliente editado' WHERE id=?", (registro["origen_id"],))
        dia = self.client.get("/mis-dias").json()[0]
        self.assertEqual((dia["cliente"], dia["obra"], dia["ubicacion"]), ("Cliente", "Obra exacta", "Lugar exacto"))

    def test_cliente_existente_no_se_suplanta_ni_modifica(self):
        registro = self.guardar(self.datos())
        segundo = self.guardar(self.datos(
            origen="faena", origen_id=registro["origen_id"], fecha="2026-10-02",
            cliente="Nombre distinto", ubicacion="Otro destino",
        ))
        self.assertEqual(segundo["cliente"], "Cliente")
        with self.conexion() as db:
            self.assertEqual(db.execute("SELECT ubicacion FROM faenas").fetchone()[0], "Calle 1")

    def test_presupuesto_existente_por_numero_no_se_duplica(self):
        self.guardar(self.datos("presupuesto", num_presupuesto="P-1"))
        respuesta = self.client.post("/registro-dia", json=self.datos("presupuesto", num_presupuesto="P-1"))
        self.assertEqual(respuesta.status_code, 409)

    def test_invalido_futuro_destino_inexistente_y_tipo_incompatible(self):
        for cambios in (
            {"cliente": "   "}, {"obra": " "},
            {"fecha": (date.today() + timedelta(days=1)).isoformat()},
            {"origen": "faena"}, {"origen": "presupuesto", "origen_id": 1},
        ):
            self.assertEqual(self.client.post("/registro-dia", json=self.datos(**cambios)).status_code, 422)
        self.assertEqual(self.client.post("/registro-dia", json=self.datos(origen="faena", origen_id=999)).status_code, 404)

    def test_legacy_dias_aparecen_sin_inventar_sello(self):
        registro = self.guardar(self.datos())
        with self.conexion() as db:
            db.execute("INSERT INTO jornadas_faenas(faena_id,fecha) VALUES (?,?)", (registro["origen_id"], "2026-09-30"))
        dias = self.client.get("/mis-dias").json()
        self.assertEqual(len(dias), 2)
        self.assertIsNone(dias[1]["creado_en"])

    def test_ayudantes_no_leen_ni_registran(self):
        self.usuario["rol"] = "ayudante"
        self.assertEqual(self.client.get("/mis-dias").status_code, 403)
        self.assertEqual(self.client.post("/registro-dia", json=self.datos()).status_code, 403)

    def test_rutas_reales_exigen_administrador(self):
        def denegar():
            raise HTTPException(403, "Prueba de permisos")

        api.app.dependency_overrides[api.administrador] = denegar
        try:
            cliente = TestClient(api.app)
            self.assertEqual(cliente.get("/mis-dias").status_code, 403)
            self.assertEqual(cliente.post("/registro-dia", json=self.datos()).status_code, 403)
        finally:
            api.app.dependency_overrides.pop(api.administrador)


class ActividadAlucarpinApiTests(unittest.TestCase):
    def setUp(self):
        carpeta = tempfile.TemporaryDirectory()
        self.addCleanup(carpeta.cleanup)
        self.parches = [
            patch.object(api, "DATABASE_URL", None),
            patch.object(api, "DATABASE_PATH", Path(carpeta.name) / "api.db"),
        ]
        for parche in self.parches:
            parche.start()
            self.addCleanup(parche.stop)
        @contextlib.contextmanager
        def conexion():
            db = sqlite3.connect(api.DATABASE_PATH)
            db.row_factory = sqlite3.Row
            try:
                with db:
                    yield db
            finally:
                db.close()
        parche_conexion = patch.object(api, "conexion", conexion)
        parche_conexion.start()
        self.addCleanup(parche_conexion.stop)
        api.startup()
        with api.conexion() as db:
            db.execute("CREATE TABLE IF NOT EXISTS pagos_faenas(id INTEGER PRIMARY KEY,faena_id INTEGER,fecha TEXT,importe_iva REAL,importe_b REAL,beneficiario TEXT)")
            db.execute("CREATE TABLE IF NOT EXISTS pagos_ingresos(id INTEGER PRIMARY KEY,num_presupuesto TEXT,fecha TEXT,importe_iva REAL,importe_b REAL)")
        api.app.dependency_overrides[api.administrador] = lambda: {"id": 999, "rol": "administrador"}
        self.addCleanup(api.app.dependency_overrides.pop, api.administrador)
        self.client = TestClient(api.app)
        self.addCleanup(self.client.close)
        self.datos = {"tipo": "alucarpin", "fecha_inicio": "2026-10-01", "cliente": "Alucarpin", "obra": "Oficina"}

    def test_crear_editar_borrar_sin_alarmas_catalogo_ni_cobros(self):
        respuesta = self.client.post("/trabajos", json=self.datos)
        self.assertEqual(respuesta.status_code, 201, respuesta.text)
        ident = respuesta.json()["id"]
        trabajos = self.client.get("/trabajos")
        self.assertEqual(trabajos.status_code, 200, trabajos.text)
        actividad = trabajos.json()[0]
        self.assertEqual(actividad["estado_cobro"], "No facturable")
        self.assertEqual(actividad["pendiente_cobro"], 0)
        self.assertIsNone(actividad["estado_ejecucion"])
        self.assertEqual(self.client.get("/alarmas").json(), [])
        with api.conexion() as db:
            self.assertEqual(api.catalogo_obras(db), [])
            self.assertEqual(db.execute("SELECT COUNT(*) FROM movimientos_reparaciones").fetchone()[0], 0)
        self.assertEqual(self.client.patch(f"/trabajos/{ident}/ejecucion", json={"estado": "Terminado"}).status_code, 409)
        self.assertEqual(self.client.patch(f"/trabajos/{ident}", json={**self.datos, "obra": "Preparar material"}).status_code, 200)
        self.assertEqual(self.client.delete(f"/trabajos/{ident}").status_code, 200)
        self.assertEqual(self.client.get("/trabajos").json(), [])

    def test_no_admite_importes_cobros_presupuestos_o_conversion(self):
        for cambios in ({"importe": 100}, {"estado_cobro": "Cobrado"}, {"forma_pago": "Efectivo"},
                        {"num_presupuesto": "P1"}, {"fecha_cobro": "2026-10-01"}, {"fecha_fin": "2026-10-02"}):
            self.assertEqual(self.client.post("/trabajos", json={**self.datos, **cambios}).status_code, 400)
        actividad = self.client.post("/trabajos", json=self.datos).json()
        self.assertEqual(self.client.patch(f"/trabajos/{actividad['id']}", json={**self.datos, "tipo": "reparacion"}).status_code, 409)

    def test_ayudante_solo_control_no_crea_cuenta_de_acceso(self):
        respuesta = self.client.post("/ayudantes?solo_control=true", json={"nombre": "Ayudante nuevo"})
        self.assertEqual(respuesta.status_code, 201, respuesta.text)
        ayudante_id = respuesta.json()["id"]
        self.assertTrue(respuesta.json()["solo_control"])
        with api.conexion() as db:
            cuenta = db.execute(
                "SELECT id FROM usuarios WHERE ayudante_id = ?", (ayudante_id,)
            ).fetchone()
            columnas = {fila["name"] for fila in db.execute("PRAGMA table_info(fichajes_ayudantes)")}
        self.assertIsNone(cuenta)
        self.assertIn("faena_id_vinculada", columnas)
        duplicado = self.client.post("/ayudantes?solo_control=true", json={"nombre": " ayudante nuevo "})
        self.assertEqual(duplicado.status_code, 409)


if __name__ == "__main__":
    unittest.main()
