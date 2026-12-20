-- Расчёт PSI и JSD по отдельным группам и по выборке в целом.
-- ============================================
-- Расчёт вклада каждой группы в PSI и JSD
-- ============================================

CREATE OR REPLACE FUNCTION calculate_drift_details(
    p_baseline_id BIGINT,
    p_start_at TIMESTAMPTZ,
    p_end_at TIMESTAMPTZ,
    p_alpha DOUBLE PRECISION DEFAULT 0.5
)
RETURNS TABLE (
    bin_key TEXT,
    ref_count BIGINT,
    current_count BIGINT,
    ref_share DOUBLE PRECISION,
    current_share DOUBLE PRECISION,
    ref_smoothed DOUBLE PRECISION,
    current_smoothed DOUBLE PRECISION,
    mean_share DOUBLE PRECISION,
    psi_part DOUBLE PRECISION,
    jsd_part DOUBLE PRECISION
)
LANGUAGE plpgsql
STABLE
AS $$
BEGIN

    IF p_alpha IS NULL
       OR p_alpha <= 0
       OR p_alpha >= 'Infinity'::DOUBLE PRECISION THEN

        RAISE EXCEPTION
            'Параметр сглаживания должен быть положительным и конечным';

    END IF;

    RETURN QUERY

    WITH distributions AS (

        SELECT
            d.bin_key,
            d.ref_count,
            d.current_count,
            d.ref_share,
            d.current_share

        FROM public.compare_distributions(
            p_baseline_id,
            p_start_at,
            p_end_at
        ) d
    ),

    totals AS (

        SELECT
            d.*,

            SUM(d.ref_count)
                OVER ()::DOUBLE PRECISION
                AS total_ref,

            SUM(d.current_count)
                OVER ()::DOUBLE PRECISION
                AS total_current,

            COUNT(*)
                OVER ()::DOUBLE PRECISION
                AS groups_count

        FROM distributions d
    ),

    prepared_data AS (

        SELECT

            t.bin_key,
            t.ref_count,
            t.current_count,
            t.ref_share,
            t.current_share,

            (
                t.ref_count::DOUBLE PRECISION
                + p_alpha
            )
            /
            (
                t.total_ref
                + t.groups_count * p_alpha
            ) AS p_smoothed,

            (
                t.current_count::DOUBLE PRECISION
                + p_alpha
            )
            /
            (
                t.total_current
                + t.groups_count * p_alpha
            ) AS q_smoothed,

            (
                t.ref_share + t.current_share
            ) / 2.0 AS m_share

        FROM totals t

        WHERE t.total_ref > 0
          AND t.total_current > 0
    )

    SELECT

        p.bin_key,

        p.ref_count,

        p.current_count,

        p.ref_share,

        p.current_share,

        p.p_smoothed,

        p.q_smoothed,

        p.m_share,

        (
            p.q_smoothed - p.p_smoothed
        )
        *
        LN(
            p.q_smoothed / p.p_smoothed
        ) AS psi_part,

        0.5 * (

            CASE

                WHEN p.ref_share > 0 THEN

                    p.ref_share
                    * LN(
                        p.ref_share / p.m_share
                    )

                ELSE 0.0

            END

            +

            CASE

                WHEN p.current_share > 0 THEN

                    p.current_share
                    * LN(
                        p.current_share / p.m_share
                    )

                ELSE 0.0

            END

        ) AS jsd_part

    FROM prepared_data p;

END;
$$;

-- ============================================
-- Расчёт итоговых метрик PSI и JSD
-- ============================================

CREATE OR REPLACE FUNCTION calculate_drift_metrics(
    p_baseline_id BIGINT,
    p_start_at TIMESTAMPTZ,
    p_end_at TIMESTAMPTZ,
    p_alpha DOUBLE PRECISION DEFAULT 0.5
)
RETURNS TABLE (
    baseline_id BIGINT,
    feature_name TEXT,
    reference_size BIGINT,
    current_size BIGINT,
    groups_count BIGINT,
    psi DOUBLE PRECISION,
    jsd DOUBLE PRECISION
)
LANGUAGE plpgsql
STABLE
AS $$
DECLARE

    v_feature_name TEXT;
    v_reference_size BIGINT;

BEGIN


    SELECT
        f.value_column::TEXT,
        b.ref_n

    INTO
        v_feature_name,
        v_reference_size

    FROM public.baseline b

    JOIN public.feature f
        ON b.feature_id = f.feature_id

    WHERE b.baseline_id = p_baseline_id;

    IF NOT FOUND THEN

        RAISE EXCEPTION
            'Эталон с ID % не найден',
            p_baseline_id;

    END IF;

    RETURN QUERY

    SELECT
        p_baseline_id,
        v_feature_name,
        v_reference_size,
        COALESCE(
            SUM(d.current_count),
            0
        )::BIGINT,
        COUNT(*)::BIGINT,
        SUM(d.psi_part)::DOUBLE PRECISION,
        SUM(d.jsd_part)::DOUBLE PRECISION

    FROM public.calculate_drift_details(
        p_baseline_id,
        p_start_at,
        p_end_at,
        p_alpha
    ) d;

END;
$$;