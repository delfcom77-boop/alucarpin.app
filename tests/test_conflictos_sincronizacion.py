import contextlib
import sqlite3
import unittest
from unittest.mock import patch

from pydantic import ValidationError

import api_central as api


class ConflictosSincronizacionApiTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        api.crear_tabla_conflictos_sqlite(self.db)

        @contextlib.contextmanager
        def conexion_aislada():
            try:
                yield self.db
                self.db.commit()
            except Exception:
                self.db.rollback()
                raise

        self.patches = [
            patch.object(api, "conexion", conexion_aislada),
            patch.object(api, "DATABASE_URL", None),
        ]
        for cambio in self.patches:
            cambio.start()

    def tearDown(self):
        for cambio in reversed(self.patches):
            cambio.stop()
        self.db.close()

    @staticmethod
    def administrador():
        return {"usuario": "administrador", "rol": "administrador"}

    def conflicto(self):
        return api.ConflictoSincronizacionCreate(
            tipo_registro="gasto_faena",
            id_local="12",
            id_remoto=42,
            base_comun={"importe": 50},
            version_escritorio={"importe": 55},
            version_app={"importe": 60},
        )

    def test_guarda_y_muestra_tres_versiones_sin_alterar_registros(self):
        guardado = api.registrar_conflicto_sincronizacion(
            self.conflicto(), self.administrador()
        )
        self.assertEqual(guardado["estado"], "pendiente")
        self.assertEqual(guardado["base_comun"], {"importe": 50})
        self.assertEqual(guardado["version_escritorio"], {"importe": 55})
        self.assertEqual(guardado["version_app"], {"importe": 60})
        self.assertEqual(
            api.listar_conflictos_sincronizacion(
                "pendiente", self.administrador()
            )[0]["id"],
            guardado["id"],
        )

    def test_rechaza_un_segundo_conflicto_pendiente_para_el_mismo_registro(self):
        self.db.execute(
            "INSERT INTO conflictos_sincronizacion "
            "(tipo_registro, id_local, version_escritorio, version_app) "
            "VALUES ('faena', '12', '{}', '{}')"
        )
        self.db.commit()
        with self.assertRaises(api.HTTPException) as error:
            api.registrar_conflicto_sincronizacion(
                api.ConflictoSincronizacionCreate(
                    tipo_registro="faena",
                    id_local="12",
                    version_escritorio={"precio": 55},
                    version_app={"precio": 60},
                ),
                self.administrador(),
            )
        self.assertEqual(error.exception.status_code, 409)
        self.assertEqual(
            self.db.execute("SELECT COUNT(*) FROM conflictos_sincronizacion").fetchone()[0],
            1,
        )

    def test_resolucion_no_se_marca_completa_antes_de_aplicar_la_version(self):
        guardado = api.registrar_conflicto_sincronizacion(
            self.conflicto(), self.administrador()
        )
        with self.assertRaises(api.HTTPException) as error:
            api.resolver_conflicto_sincronizacion(
                guardado["id"],
                api.ConflictoSincronizacionResolucion(
                    opcion="combinada", version_combinada={"importe": 57}
                ),
                self.administrador(),
            )
        fila = self.db.execute(
            "SELECT estado, opcion_resuelta, version_resuelta, resuelto_por "
            "FROM conflictos_sincronizacion WHERE id = ?",
            (guardado["id"],),
        ).fetchone()
        self.assertEqual(error.exception.status_code, 501)
        self.assertEqual(tuple(fila), ("pendiente", None, None, None))

    def test_rechaza_conflicto_de_gasto_sin_id_remoto(self):
        datos = self.conflicto().model_copy(update={"id_remoto": None})
        with self.assertRaises(api.HTTPException) as error:
            api.registrar_conflicto_sincronizacion(datos, self.administrador())
        self.assertEqual(error.exception.status_code, 400)
        self.assertEqual(
            self.db.execute("SELECT COUNT(*) FROM conflictos_sincronizacion").fetchone()[0],
            0,
        )

    def test_resolucion_combinada_exige_version_editada(self):
        with self.assertRaises(ValidationError):
            api.ConflictoSincronizacionResolucion(opcion="combinada")
        with self.assertRaises(ValidationError):
            api.ConflictoSincronizacionResolucion(
                opcion="app", version_combinada={"importe": 60}
            )

    def test_acepta_entidades_protegidas_por_la_descarga(self):
        for tipo in (
            "liquidacion", "jornada_faena", "trabajo_propio",
            "cita_agenda", "seguimiento_agenda", "fichaje", "ayudante",
        ):
            with self.subTest(tipo=tipo):
                datos = api.ConflictoSincronizacionCreate(
                    tipo_registro=tipo,
                    id_local="7",
                    id_remoto=19,
                    version_escritorio={"valor": 1},
                    version_app={"valor": 2},
                )
                guardado = api.registrar_conflicto_sincronizacion(
                    datos, self.administrador()
                )
                self.assertEqual(guardado["tipo_registro"], tipo)
                self.db.execute(
                    "DELETE FROM conflictos_sincronizacion WHERE id = ?",
                    (guardado["id"],),
                )

    def test_migra_sqlite_existente_sin_perder_conflictos(self):
        antiguo = sqlite3.connect(":memory:")
        antiguo.row_factory = sqlite3.Row
        antiguo.execute(
            """
            CREATE TABLE conflictos_sincronizacion (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tipo_registro TEXT NOT NULL CHECK (
                    tipo_registro IN (
                        'faena', 'presupuesto', 'gasto_faena',
                        'gasto_presupuesto', 'pago_faena', 'pago_ingreso',
                        'pago_gasto', 'pago_jornada'
                    )
                ),
                id_local TEXT NOT NULL,
                id_remoto INTEGER,
                base_comun TEXT,
                version_escritorio TEXT NOT NULL,
                version_app TEXT NOT NULL,
                estado TEXT NOT NULL DEFAULT 'pendiente',
                opcion_resuelta TEXT,
                version_resuelta TEXT,
                creado_en TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                resuelto_en TEXT,
                resuelto_por TEXT
            )
            """
        )
        antiguo.execute(
            "INSERT INTO conflictos_sincronizacion "
            "(tipo_registro, id_local, version_escritorio, version_app) "
            "VALUES ('faena', '7', '{}', '{}')"
        )
        antiguo.execute(
            "CREATE UNIQUE INDEX idx_conflictos_sinc_pendiente_registro "
            "ON conflictos_sincronizacion(tipo_registro, id_local) "
            "WHERE estado = 'pendiente'"
        )

        api.crear_tabla_conflictos_sqlite(antiguo)

        filas = antiguo.execute(
            "SELECT tipo_registro, id_local FROM conflictos_sincronizacion"
        ).fetchall()
        self.assertEqual([tuple(fila) for fila in filas], [("faena", "7")])
        antiguo.execute(
            "INSERT INTO conflictos_sincronizacion "
            "(tipo_registro, id_local, version_escritorio, version_app) "
            "VALUES ('fichaje', '8', '{}', '{}')"
        )
        antiguo.commit()
        antiguo.close()

if __name__ == "__main__":
    unittest.main()
