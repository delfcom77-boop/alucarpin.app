CREATE TABLE IF NOT EXISTS conflictos_sincronizacion (
    id BIGSERIAL PRIMARY KEY,
    tipo_registro TEXT NOT NULL CHECK (
        tipo_registro IN (
            'faena', 'presupuesto', 'gasto_faena', 'gasto_presupuesto',
            'pago_faena', 'pago_ingreso', 'pago_gasto', 'pago_jornada',
            'liquidacion', 'jornada_faena', 'trabajo_propio', 'cita_agenda',
            'seguimiento_agenda', 'fichaje', 'ayudante'
        )
    ),
    id_local TEXT NOT NULL,
    id_remoto BIGINT,
    base_comun JSONB,
    version_escritorio JSONB NOT NULL,
    version_app JSONB NOT NULL,
    estado TEXT NOT NULL DEFAULT 'pendiente' CHECK (
        estado IN ('pendiente', 'resuelto')
    ),
    opcion_resuelta TEXT CHECK (
        opcion_resuelta IN ('escritorio', 'app', 'combinada')
    ),
    version_resuelta JSONB,
    creado_en TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    resuelto_en TIMESTAMPTZ,
    resuelto_por TEXT
);

ALTER TABLE conflictos_sincronizacion
    DROP CONSTRAINT IF EXISTS conflictos_sincronizacion_tipo_registro_check;

ALTER TABLE conflictos_sincronizacion
    ADD CONSTRAINT conflictos_sincronizacion_tipo_registro_check
    CHECK (
        tipo_registro IN (
            'faena', 'presupuesto', 'gasto_faena', 'gasto_presupuesto',
            'pago_faena', 'pago_ingreso', 'pago_gasto', 'pago_jornada',
            'liquidacion', 'jornada_faena', 'trabajo_propio', 'cita_agenda',
            'seguimiento_agenda', 'fichaje', 'ayudante'
        )
    );

ALTER TABLE conflictos_sincronizacion
    ADD COLUMN IF NOT EXISTS opcion_solicitada TEXT
    CHECK (opcion_solicitada IN ('escritorio', 'app'));

ALTER TABLE conflictos_sincronizacion
    ADD COLUMN IF NOT EXISTS solicitado_en TIMESTAMPTZ;

ALTER TABLE conflictos_sincronizacion
    ADD COLUMN IF NOT EXISTS solicitado_por TEXT;

CREATE UNIQUE INDEX IF NOT EXISTS idx_conflictos_sinc_pendiente_registro
    ON conflictos_sincronizacion (tipo_registro, id_local)
    WHERE estado = 'pendiente';

CREATE INDEX IF NOT EXISTS idx_conflictos_sinc_estado_fecha
    ON conflictos_sincronizacion (estado, creado_en DESC);

ALTER TABLE conflictos_sincronizacion ENABLE ROW LEVEL SECURITY;
