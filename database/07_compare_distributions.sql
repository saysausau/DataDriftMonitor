-- Сопоставление частот и долей по группам эталонной и текущей выборок.

CREATE OR REPLACE FUNCTION compare_distributions(
    p_baseline_id BIGINT,
    p_start_at TIMESTAMPTZ,
    p_end_at TIMESTAMPTZ
)
RETURNS TABLE (
    bin_key TEXT,
    ref_count BIGINT,
    current_count BIGINT,
    ref_share DOUBLE PRECISION,
    current_share DOUBLE PRECISION,
    difference DOUBLE PRECISION
)
LANGUAGE plpgsql
STABLE
AS $$
DECLARE
    v_baseline RECORD;
    v_is_constant BOOLEAN := FALSE;

BEGIN

    IF p_start_at IS NULL
       OR p_end_at IS NULL
       OR p_start_at >= p_end_at THEN

        RAISE EXCEPTION
            'Некорректный период проверки';

    END IF;

    SELECT
        b.baseline_id,
        b.feature_id,
        b.start_at,
        b.end_at,
        b.ref_n,
        b.cut_points,
        f.source_code,
        f.value_column,
        f.time_column,
        f.data_kind

    INTO v_baseline

    FROM public.baseline b

    JOIN public.feature f
        ON b.feature_id = f.feature_id

    WHERE b.baseline_id = p_baseline_id;

    IF NOT FOUND THEN

        RAISE EXCEPTION
            'Эталон с ID % не найден',
            p_baseline_id;

    END IF;

    IF v_baseline.source_code <> 'orders'
       OR v_baseline.time_column <> 'created_at'
       OR NOT (
            (
                v_baseline.value_column = 'amount'
                AND v_baseline.data_kind = 'numeric'
            )
            OR
            (
                v_baseline.value_column = 'channel'
                AND v_baseline.data_kind = 'categorical'
            )
       ) THEN

        RAISE EXCEPTION
            'Неподдерживаемый источник или признак';

    END IF;

    IF p_start_at < v_baseline.end_at
       AND p_end_at > v_baseline.start_at THEN

        RAISE EXCEPTION
            'Текущий период пересекается с эталонным';

    END IF;


    IF v_baseline.data_kind = 'numeric' THEN

        SELECT EXISTS (
            SELECT 1

            FROM public.baseline_bin bb

            WHERE bb.baseline_id = p_baseline_id
              AND bb.bin_key = 'EQ'
        )
        INTO v_is_constant;

    END IF;

    RETURN QUERY

    WITH current_data AS (

        SELECT

            CASE
        
                WHEN v_baseline.data_kind = 'numeric'
                THEN public.get_numeric_bin(
                    o.amount::DOUBLE PRECISION,
                    v_baseline.cut_points,
                    v_is_constant
                )

                WHEN v_baseline.data_kind = 'categorical'
                THEN
                    CASE
                        WHEN o.channel IS NULL
                            THEN 'M'
                        ELSE 'C:' || o.channel
                    END

            END AS group_key

        FROM public.orders o

        WHERE o.created_at >= p_start_at
          AND o.created_at < p_end_at
    ),

    current_distribution AS (

        SELECT
            cd.group_key,
            COUNT(*) AS group_count

        FROM current_data cd

        GROUP BY cd.group_key
    ),


    reference_distribution AS (

        SELECT
            bb.bin_key AS group_key,
            bb.ref_count AS group_count

        FROM public.baseline_bin bb

        WHERE bb.baseline_id = p_baseline_id
    ),


    combined_distribution AS (

        SELECT

            COALESCE(
                r.group_key,
                c.group_key
            ) AS group_key,

            COALESCE(
                r.group_count,
                0
            ) AS reference_count,

            COALESCE(
                c.group_count,
                0
            ) AS observed_count

        FROM reference_distribution r

        FULL OUTER JOIN current_distribution c
            ON r.group_key = c.group_key
    ),

    distribution_totals AS (

        SELECT
            d.group_key,
            d.reference_count,
            d.observed_count,

            SUM(d.reference_count)
                OVER () AS total_reference,

            SUM(d.observed_count)
                OVER () AS total_current

        FROM combined_distribution d

        WHERE d.reference_count > 0
           OR d.observed_count > 0
    ),

    shares AS (

        SELECT

            dt.group_key,

            dt.reference_count,

            dt.observed_count,

            dt.reference_count::DOUBLE PRECISION
                / dt.total_reference::DOUBLE PRECISION
                AS reference_share,

            dt.observed_count::DOUBLE PRECISION
                / NULLIF(dt.total_current, 0)::DOUBLE PRECISION
                AS observed_share

        FROM distribution_totals dt
    )


    SELECT

        s.group_key,

        s.reference_count,

        s.observed_count,

        s.reference_share,

        s.observed_share,

        s.observed_share - s.reference_share

    FROM shares s;

END;
$$;