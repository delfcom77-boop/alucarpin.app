import os
import unittest
from pathlib import Path
from uuid import uuid4

import psycopg
from psycopg import sql


@unittest.skipUnless(os.getenv("DATABASE_URL"), "Requiere PostgreSQL; esquema aislado con rollback")
class MigracionConflictosPostgresTests(unittest.TestCase):
    def setUp(self):
        self.migracion = (Path(__file__).resolve().parents[1] / "migracion_conflictos_sincronizacion.sql").read_text(
            encoding="utf-8"
        )
        self.db = psycopg.connect(os.environ["DATABASE_URL"], connect_timeout=15)
        self.addCleanup(self.db.close)
        self.addCleanup(self.db.rollback)
        esquema = "prueba_conflictos_" + uuid4().hex
        self.db.execute("SET LOCAL lock_timeout = '5s'")
        self.db.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(esquema)))
        self.db.execute(sql.SQL("SET LOCAL search_path TO {}").format(sql.Identifier(esquema)))

    def test_instalacion_repetible_conserva_historial_y_protecciones(self):
        db = self.db
        db.execute(self.migracion)
        insertar = (
            "INSERT INTO conflictos_sincronizacion "
            "(tipo_registro,id_local,version_escritorio,version_app) "
            "VALUES ('faena','prueba','{\"precio\":10}','{\"precio\":20}') RETURNING id"
        )
        ident = db.execute(insertar).fetchone()[0]
        db.execute(self.migracion)
        self.assertEqual(
            db.execute("SELECT id,estado FROM conflictos_sincronizacion").fetchall(),
            [(ident, "pendiente")],
        )
        self.assertTrue(db.execute(
            "SELECT relrowsecurity FROM pg_class WHERE oid='conflictos_sincronizacion'::regclass"
        ).fetchone()[0])
        self.assertEqual(
            db.execute(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_schema = current_schema() "
                "AND table_name = 'conflictos_sincronizacion' "
                "AND column_name IN ('opcion_solicitada', 'solicitado_en', 'solicitado_por') "
                "ORDER BY column_name"
            ).fetchall(),
            [("opcion_solicitada",), ("solicitado_en",), ("solicitado_por",)],
        )
        with self.assertRaises(psycopg.errors.UniqueViolation):
            with db.transaction():
                db.execute(insertar)
        with self.assertRaises(psycopg.errors.CheckViolation):
            with db.transaction():
                db.execute(
                    "INSERT INTO conflictos_sincronizacion "
                    "(tipo_registro,id_local,version_escritorio,version_app) "
                    "VALUES ('inventado','otro','{}','{}')"
                )
        db.execute("UPDATE conflictos_sincronizacion SET estado='resuelto'")
        self.assertGreater(db.execute(insertar).fetchone()[0], ident)
        self.assertEqual(db.execute("SELECT COUNT(*) FROM conflictos_sincronizacion").fetchone()[0], 2)

    def test_amplia_tipos_del_esquema_anterior_sin_perder_versiones(self):
        db = self.db
        db.execute(self.migracion)
        db.execute(
            "ALTER TABLE conflictos_sincronizacion "
            "DROP CONSTRAINT conflictos_sincronizacion_tipo_registro_check"
        )
        db.execute(
            "ALTER TABLE conflictos_sincronizacion "
            "ADD CONSTRAINT conflictos_sincronizacion_tipo_registro_check "
            "CHECK (tipo_registro IN ("
            "'faena','presupuesto','gasto_faena','gasto_presupuesto',"
            "'pago_faena','pago_ingreso','pago_gasto','pago_jornada','liquidacion'))"
        )
        db.execute(
            "INSERT INTO conflictos_sincronizacion "
            "(tipo_registro,id_local,base_comun,version_escritorio,version_app,"
            "estado,opcion_resuelta,version_resuelta,resuelto_en,resuelto_por) "
            "VALUES ('faena','anterior','{\"precio\":5}','{\"precio\":10}',"
            "'{\"precio\":20}','resuelto','app','{\"precio\":20}',"
            "CURRENT_TIMESTAMP,'prueba')"
        )
        historial = db.execute("SELECT * FROM conflictos_sincronizacion").fetchall()
        insertar = (
            "INSERT INTO conflictos_sincronizacion "
            "(tipo_registro,id_local,version_escritorio,version_app) "
            "VALUES (%s,'nuevo','{}','{}')"
        )
        with self.assertRaises(psycopg.errors.CheckViolation):
            with db.transaction():
                db.execute(insertar, ("ayudante",))

        db.execute(self.migracion)
        self.assertEqual(
            db.execute("SELECT * FROM conflictos_sincronizacion").fetchall(),
            historial,
        )
        for tipo in (
            "jornada_faena", "trabajo_propio", "cita_agenda",
            "seguimiento_agenda", "fichaje", "ayudante",
        ):
            with self.subTest(tipo=tipo):
                db.execute(insertar, (tipo,))
                self.assertEqual(
                    db.execute(
                        "SELECT estado FROM conflictos_sincronizacion WHERE tipo_registro=%s",
                        (tipo,),
                    ).fetchone()[0],
                    "pendiente",
                )
