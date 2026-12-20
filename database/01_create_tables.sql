-- Создание таблиц заказов, эталонов, профилей и результатов проверок.
-- ============================================
-- 1. Исходные данные интернет-магазина
-- ============================================

CREATE TABLE orders (
    order_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at TIMESTAMPTZ NOT NULL,
    amount NUMERIC(12, 2),
    channel VARCHAR(50),

    CONSTRAINT chk_order_amount
        CHECK (amount >= 0)
);
-- ============================================
-- 2. Реестр контролируемых признаков
-- ============================================

CREATE TABLE feature (
    feature_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,

    source_code VARCHAR(100) NOT NULL,
    value_column VARCHAR(100) NOT NULL,
    time_column VARCHAR(100) NOT NULL,
    data_kind VARCHAR(20) NOT NULL,

    CONSTRAINT chk_feature_kind
        CHECK (data_kind IN ('numeric', 'categorical')),

    CONSTRAINT uq_feature
        UNIQUE (source_code, value_column, time_column)
);
-- ============================================
-- 3. Эталонные распределения
-- ============================================

CREATE TABLE baseline (
    baseline_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,

    feature_id BIGINT NOT NULL,
    start_at TIMESTAMPTZ NOT NULL,
    end_at TIMESTAMPTZ NOT NULL,
    ref_n BIGINT NOT NULL,
    version_no INTEGER NOT NULL,
    cut_points DOUBLE PRECISION[],

    CONSTRAINT fk_baseline_feature
        FOREIGN KEY (feature_id)
        REFERENCES feature(feature_id),

    CONSTRAINT chk_baseline_period
        CHECK (end_at > start_at),

    CONSTRAINT chk_baseline_size
        CHECK (ref_n > 0),

    CONSTRAINT chk_baseline_version
        CHECK (version_no > 0),

    CONSTRAINT uq_baseline_version
        UNIQUE (feature_id, version_no)
);
-- ============================================
-- 4. Группы эталонного распределения
-- ============================================

CREATE TABLE baseline_bin (
    baseline_id BIGINT NOT NULL,
    bin_key TEXT NOT NULL,
    ref_count BIGINT NOT NULL,

    CONSTRAINT pk_baseline_bin
        PRIMARY KEY (baseline_id, bin_key),

    CONSTRAINT fk_baseline_bin
        FOREIGN KEY (baseline_id)
        REFERENCES baseline(baseline_id),

    CONSTRAINT chk_ref_count
        CHECK (ref_count >= 0)
);
-- ============================================
-- 5. Профили мониторинга
-- ============================================

CREATE TABLE profile (
    profile_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,

    baseline_id BIGINT NOT NULL,
    window_n BIGINT NOT NULL,
    alpha DOUBLE PRECISION NOT NULL DEFAULT 0.5,
    psi_limit DOUBLE PRECISION NOT NULL,
    jsd_limit DOUBLE PRECISION NOT NULL,
    calibration_id VARCHAR(100) NOT NULL,

    CONSTRAINT fk_profile_baseline
        FOREIGN KEY (baseline_id)
        REFERENCES baseline(baseline_id),

    CONSTRAINT chk_window_n
        CHECK (window_n > 0),

    CONSTRAINT chk_alpha
        CHECK (alpha > 0 AND alpha < 'Infinity'::double precision),

    CONSTRAINT chk_psi_limit
        CHECK (psi_limit >= 0 AND psi_limit < 'Infinity'::double precision),

    CONSTRAINT chk_jsd_limit
        CHECK (jsd_limit >= 0 AND jsd_limit <= LN(2.0))
);
-- ============================================
-- 6. История проверок
-- ============================================

CREATE TABLE check_run (
    run_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,

    profile_id BIGINT NOT NULL,

    start_at TIMESTAMPTZ NOT NULL,
    end_at TIMESTAMPTZ NOT NULL,
    actual_n BIGINT NOT NULL,

    psi DOUBLE PRECISION,
    jsd DOUBLE PRECISION,

    status VARCHAR(30) NOT NULL,

    psi_flag BOOLEAN,
    jsd_flag BOOLEAN,

    CONSTRAINT fk_run_profile
        FOREIGN KEY (profile_id)
        REFERENCES profile(profile_id),

    CONSTRAINT chk_run_period
        CHECK (end_at > start_at),

    CONSTRAINT chk_actual_n
        CHECK (actual_n >= 0),

    CONSTRAINT chk_run_status
        CHECK (
            status IN (
                'completed',
                'insufficient_data',
                'size_mismatch'
            )
        ),

    CONSTRAINT chk_run_result
        CHECK (
            (
                status = 'completed'
                AND actual_n > 0
                AND psi IS NOT NULL
                AND jsd IS NOT NULL
                AND psi_flag IS NOT NULL
                AND jsd_flag IS NOT NULL
            )
            OR
            (
                status = 'insufficient_data'
                AND actual_n = 0
                AND psi IS NULL
                AND jsd IS NULL
                AND psi_flag IS NULL
                AND jsd_flag IS NULL
            )
            OR
            (
                status = 'size_mismatch'
                AND actual_n > 0
                AND psi IS NOT NULL
                AND jsd IS NOT NULL
                AND psi_flag IS NULL
                AND jsd_flag IS NULL
            )
        )
);
-- ============================================
-- 7. Детализация результатов проверок
-- ============================================

CREATE TABLE run_bin (
    run_id BIGINT NOT NULL,
    bin_key TEXT NOT NULL,

    current_count BIGINT NOT NULL,

    psi_part DOUBLE PRECISION NOT NULL,
    jsd_part DOUBLE PRECISION NOT NULL,

    CONSTRAINT pk_run_bin
        PRIMARY KEY (run_id, bin_key),

    CONSTRAINT fk_run_bin
        FOREIGN KEY (run_id)
        REFERENCES check_run(run_id),

    CONSTRAINT chk_current_count
        CHECK (current_count >= 0)
);