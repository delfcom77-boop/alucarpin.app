from contextlib import closing, contextmanager
from datetime import date
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]


def leer(nombre):
    return (ROOT / nombre).read_text(encoding="utf-8")


class ContratosTests(unittest.TestCase):
    def test_schema_incluye_pagos_y_revision(self):
        schema = leer("supabase_schema.sql")
        self.assertIn("CREATE TABLE IF NOT EXISTS pagos_jornadas", schema)
        self.assertIn("ADD COLUMN IF NOT EXISTS estado_revision", schema)
        self.assertIn("ADD COLUMN IF NOT EXISTS presupuesto_id", schema)
        self.assertIn("ADD COLUMN IF NOT EXISTS trabajo_propio_id", schema)


    def test_api_crea_y_valida_los_tres_tipos(self):
        api = leer("api_central.py")
        self.assertIn('Literal["pendiente", "faena", "presupuesto", "reparacion"]', api)
        self.assertIn('@app.patch("/fichajes/{fichaje_id}/validacion")', api)
        self.assertIn('estado_revision = "Pendiente de revisar"', api)


    def test_documentacion_menciona_pago_independiente(self):
        readme = leer("README.md")
        self.assertIn("pagos_jornadas", readme)
        self.assertIn("Pendiente de revisar", readme)

    def test_conexion_no_cambia_a_sqlite_si_database_url_es_invalida(self):
        import importlib
        api = importlib.import_module("api_central")
        with (patch.object(api, "DATABASE_URL", "postgresql://bad"),
              patch.object(api, "ConexionPostgres", side_effect=api.psycopg.OperationalError("Prueba")),
              patch.object(api.sqlite3, "connect") as local,
              self.assertLogs(api.logger, level="ERROR")):
            with self.assertRaises(api.HTTPException) as error:
                api.conexion()
        self.assertEqual(error.exception.status_code, 503)
        local.assert_not_called()


class InicializacionSqliteTests(unittest.TestCase):
    def setUp(self):
        import api_central as api

        self.api = api
        carpeta = tempfile.TemporaryDirectory()
        self.addCleanup(carpeta.cleanup)
        ruta = Path(carpeta.name) / "prueba.db"

        @contextmanager
        def conexion():
            with closing(sqlite3.connect(ruta)) as db:
                db.row_factory = sqlite3.Row
                db.execute("PRAGMA foreign_keys = ON")
                with db:
                    yield db

        for cambio in (
            patch.object(api, "DATABASE_URL", None),
            patch.object(api, "DATABASE_PATH", ruta),
            patch.object(api, "conexion", conexion),
        ):
            cambio.start()
            self.addCleanup(cambio.stop)
        api.startup()
        self.administrador = {"rol": "administrador"}

    def test_fichajes_y_liquidaciones_se_conservan_al_reiniciar(self):
        api = self.api
        with api.conexion() as db:
            ayudante_id = db.execute(
                "INSERT INTO ayudantes (nombre) VALUES ('Ayudante de prueba') RETURNING id"
            ).fetchone()["id"]
        dia = date(2026, 1, 2)
        fichaje = api.crear_fichaje(
            api.FichajeCreate(
                ayudante_id=ayudante_id, fecha=dia, cliente="Prueba", obra="Prueba",
            ),
            self.administrador,
        )
        self.assertIsNone(fichaje["faena_id_vinculada"])
        self.assertFalse(
            api.listar_fichajes(ayudante_id, None, None, self.administrador)[0]["pagado"]
        )
        api.crear_liquidacion(
            api.PagoCreate(
                ayudante_id=ayudante_id, desde=dia, hasta=dia,
                precio_dia=50, importe_pagado=50,
            ),
            self.administrador,
        )
        api.startup()
        registros = api.listar_fichajes(ayudante_id, None, None, self.administrador)
        self.assertEqual([registro["id"] for registro in registros], [fichaje["id"]])
        self.assertTrue(registros[0]["pagado"])
        self.assertEqual(
            set(registros[0]),
            {
                "id", "ayudante_id", "fecha", "tipo_destino", "cliente", "obra",
                "ubicacion", "poblacion", "num_presupuesto", "faena_id_vinculada",
                "presupuesto_id", "trabajo_propio_id", "estado_revision", "pagado",
            },
        )

    def test_listado_refleja_la_validacion_sin_marcar_la_jornada_como_pagada(self):
        api = self.api
        with api.conexion() as db:
            ayudante_id = db.execute(
                "INSERT INTO ayudantes (nombre) VALUES ('Prueba') RETURNING id"
            ).fetchone()["id"]
        dia = date(2026, 1, 2)
        fichaje = api.crear_fichaje(
            api.FichajeCreate(ayudante_id=ayudante_id, fecha=dia, tipo_destino="faena",
                              cliente="Prueba", obra="Prueba"),
            self.administrador,
        )
        pendiente, = api.listar_fichajes(ayudante_id, dia, dia, self.administrador)
        self.assertEqual(pendiente["estado_revision"], "Pendiente de revisar")
        api.validar_fichaje(fichaje["id"], api.ValidacionTrabajo(estado="Validado"), self.administrador)
        validado, = api.listar_fichajes(ayudante_id, dia, dia, self.administrador)
        self.assertEqual(validado["estado_revision"], "Validado")
        self.assertFalse(validado["pagado"])

    def test_gastos_y_pagos_se_conservan_con_tablas_alternativas(self):
        api = self.api
        with api.conexion() as db:
            faena_id = db.execute(
                "INSERT INTO faenas (cliente,obra) VALUES ('Prueba','Prueba') RETURNING id"
            ).fetchone()["id"]
            db.execute(
                "INSERT INTO presupuestos (cliente,num_presupuesto) VALUES ('Prueba','P-PRUEBA')"
            )
        for tipo, referencia, tabla, alternativa in (
            ("faena", {"faena_id": faena_id}, "gastos_faenas_extras", "gasto_faenas"),
            ("presupuesto", {"num_presupuesto": "P-PRUEBA"}, "gastos_presupuestos", "gasto_presupuesto"),
        ):
            with self.subTest(tipo=tipo):
                gasto = api.crear_gasto(
                    api.GastoCreate(tipo=tipo, concepto="Prueba", importe=100, **referencia),
                    self.administrador,
                )
                api.registrar_pago_gasto(
                    tipo, gasto["id"], api.PagoGastoCreate(importe=40), self.administrador,
                )
                pagos = api.listar_pagos_gasto(tipo, gasto["id"], self.administrador)
                self.assertEqual([pago["importe"] for pago in pagos], [40])
                with api.conexion() as db:
                    db.execute(f"ALTER TABLE {tabla} RENAME TO {alternativa}")

        api.startup()
        gastos = api.listar_gastos(None, self.administrador)
        self.assertCountEqual(
            [(gasto["tipo"], gasto["pendiente"]) for gasto in gastos],
            [("faena", 60), ("presupuesto", 60)],
        )
