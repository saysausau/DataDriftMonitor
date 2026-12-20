-- Разбиение числовых значений на группы и построение эталонных распределений.
-- ============================================
-- Определение группы числового признака
-- ============================================

CREATE OR REPLACE FUNCTION get_numeric_bin(
    p_value DOUBLE PRECISION,
    p_cut_points DOUBLE PRECISION[],
    p_is_constant BOOLEAN DEFAULT FALSE
)
RETURNS TEXT
LANGUAGE plpgsql
IMMUTABLE
AS $$
BEGIN

    IF p_value IS NULL THEN
        RETURN 'M';
    END IF;

    IF p_is_constant THEN

        IF p_value < p_cut_points[1] THEN
            RETURN 'LT';

        ELSIF p_value = p_cut_points[1] THEN
            RETURN 'EQ';

        ELSE
            RETURN 'GT';
        END IF;

    END IF;
    RETURN 'I:' || (
        width_bucket(
            p_value,
            p_cut_points
        ) + 1
    )::TEXT;

END;
$$;

-- ============================================
-- Создание эталонного распределения
-- ============================================

CREATE OR REPLACE FUNCTION create_baseline(
    p_feature_id BIGINT,
    p_start_at TIMESTAMPTZ,
    p_end_at TIMESTAMPTZ
)
RETURNS BIGINT
LANGUAGE plpgsql
AS $$
DECLARE

    v_feature RECORD;

    v_baseline_id BIGINT;
    v_ref_n BIGINT;
    v_valid_n BIGINT;
    v_version INTEGER;

    v_cut_points DOUBLE PRECISION[];

    v_min DOUBLE PRECISION;
    v_max DOUBLE PRECISION;

    v_is_constant BOOLEAN := FALSE;

    v_total_count BIGINT;

BEGIN

    IF p_start_at IS NULL
       OR p_end_at IS NULL
       OR p_start_at >= p_end_at THEN

        RAISE EXCEPTION
            'Некорректный эталонный период';

    END IF;

    SELECT *
    INTO v_feature
    FROM public.feature
    WHERE feature_id = p_feature_id
    FOR UPDATE;

    IF NOT FOUND THEN

        RAISE EXCEPTION
            'Признак с ID % не найден',
            p_feature_id;

    END IF;

    IF v_feature.source_code <> 'orders'
       OR v_feature.time_column <> 'created_at' THEN

        RAISE EXCEPTION
            'Неподдерживаемый источник данных';

    END IF;

    IF NOT (
        (
            v_feature.value_column = 'amount'
            AND v_feature.data_kind = 'numeric'
        )
        OR
        (
            v_feature.value_column = 'channel'
            AND v_feature.data_kind = 'categorical'
        )
    ) THEN

        RAISE EXCEPTION
            'Неподдерживаемый признак или тип данных';

    END IF;

    SELECT COUNT(*)
    INTO v_ref_n
    FROM public.orders
    WHERE created_at >= p_start_at
      AND created_at < p_end_at;

    IF v_ref_n = 0 THEN

        RAISE EXCEPTION
            'Эталонная выборка пуста';

    END IF;

    SELECT COALESCE(MAX(version_no), 0) + 1
    INTO v_version
    FROM public.baseline
    WHERE feature_id = p_feature_id;

    IF v_feature.data_kind = 'numeric' THEN

        SELECT
            COUNT(amount),
            MIN(amount)::DOUBLE PRECISION,
            MAX(amount)::DOUBLE PRECISION

        INTO
            v_valid_n,
            v_min,
            v_max

        FROM public.orders

        WHERE created_at >= p_start_at
          AND created_at < p_end_at;

        IF v_valid_n = 0 THEN

            RAISE EXCEPTION
                'Все значения признака отсутствуют';

        END IF;

        IF v_min = v_max THEN

            v_is_constant := TRUE;

            v_cut_points := ARRAY[v_min];

        ELSE

            SELECT percentile_disc(
                ARRAY[
                    0.1, 0.2, 0.3,
                    0.4, 0.5, 0.6,
                    0.7, 0.8, 0.9
                ]::DOUBLE PRECISION[]
            )
            WITHIN GROUP (
                ORDER BY amount::DOUBLE PRECISION
            )

            INTO v_cut_points

            FROM public.orders

            WHERE created_at >= p_start_at
              AND created_at < p_end_at
              AND amount IS NOT NULL;

            v_cut_points := ARRAY(
                SELECT DISTINCT x
                FROM unnest(v_cut_points) AS t(x)
                WHERE x > v_min
                ORDER BY x
            );

            IF cardinality(v_cut_points) = 0 THEN

                v_cut_points := ARRAY[v_max];

            END IF;

        END IF;

    ELSE

        SELECT COUNT(channel)
        INTO v_valid_n
        FROM public.orders
        WHERE created_at >= p_start_at
          AND created_at < p_end_at;

        IF v_valid_n = 0 THEN

            RAISE EXCEPTION
                'Все значения признака отсутствуют';

        END IF;

        v_cut_points := NULL;

    END IF;

    INSERT INTO public.baseline (
        feature_id,
        start_at,
        end_at,
        ref_n,
        version_no,
        cut_points
    )
    VALUES (
        p_feature_id,
        p_start_at,
        p_end_at,
        v_ref_n,
        v_version,
        v_cut_points
    )
    RETURNING baseline_id
    INTO v_baseline_id;

    IF v_feature.data_kind = 'numeric' THEN

        INSERT INTO public.baseline_bin (
            baseline_id,
            bin_key,
            ref_count
        )

        SELECT
            v_baseline_id,

            public.get_numeric_bin(
                amount::DOUBLE PRECISION,
                v_cut_points,
                v_is_constant
            ) AS group_key,

            COUNT(*)

        FROM public.orders

        WHERE created_at >= p_start_at
          AND created_at < p_end_at

        GROUP BY group_key;

        IF v_is_constant THEN

            INSERT INTO public.baseline_bin (
                baseline_id,
                bin_key,
                ref_count
            )
            VALUES
                (v_baseline_id, 'LT', 0),
                (v_baseline_id, 'GT', 0)

            ON CONFLICT DO NOTHING;

        END IF;

    ELSE

        INSERT INTO public.baseline_bin (
            baseline_id,
            bin_key,
            ref_count
        )

        SELECT
            v_baseline_id,

            CASE
                WHEN channel IS NULL THEN 'M'
                ELSE 'C:' || channel
            END AS group_key,

            COUNT(*)

        FROM public.orders

        WHERE created_at >= p_start_at
          AND created_at < p_end_at

        GROUP BY group_key;
    END IF;

    SELECT COALESCE(SUM(ref_count), 0)
    INTO v_total_count
    FROM public.baseline_bin
    WHERE baseline_id = v_baseline_id;


    IF v_total_count <> v_ref_n THEN

        RAISE EXCEPTION
            'Ошибка формирования распределения';

    END IF;
    RETURN v_baseline_id;
END;
$$;