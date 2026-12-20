-- Проверка дрейфа по профилю с записью итогов и частот по группам.
-- ============================================
-- Автоматическое проведение проверки дрейфа
-- с сохранением результатов
-- ============================================

CREATE OR REPLACE FUNCTION run_drift_check(
    p_profile_id BIGINT,
    p_start_at TIMESTAMPTZ,
    p_end_at TIMESTAMPTZ
)
RETURNS BIGINT
LANGUAGE plpgsql
AS $$
DECLARE

    v_profile RECORD;

    v_run_id BIGINT;

    v_actual_n BIGINT;

    v_saved_count BIGINT;

    v_details_count BIGINT;

BEGIN
    IF p_start_at IS NULL
       OR p_end_at IS NULL
       OR p_start_at >= p_end_at THEN

        RAISE EXCEPTION
            'Некорректный период проверки';

    END IF;

    SELECT
        p.profile_id,
        p.baseline_id,
        p.window_n,
        p.alpha,
        p.psi_limit,
        p.jsd_limit

    INTO v_profile

    FROM public.profile p

    WHERE p.profile_id = p_profile_id;

    IF NOT FOUND THEN

        RAISE EXCEPTION
            'Профиль с ID % не найден',
            p_profile_id;

    END IF;

    WITH details AS MATERIALIZED (

        SELECT
            d.bin_key,
            d.ref_count,
            d.current_count,
            d.psi_part,
            d.jsd_part

        FROM public.calculate_drift_details(
            v_profile.baseline_id,
            p_start_at,
            p_end_at,
            v_profile.alpha
        ) d
    ),


    metrics AS (

        SELECT

            COALESCE(
                SUM(d.current_count),
                0
            )::BIGINT AS actual_n,
            SUM(d.psi_part)::DOUBLE PRECISION
                AS psi,
            SUM(d.jsd_part)::DOUBLE PRECISION
                AS jsd

        FROM details d
    ),

    inserted_run AS (
        INSERT INTO public.check_run (
            profile_id,
            start_at,
            end_at,
            actual_n,
            psi,
            jsd,
            status,
            psi_flag,
            jsd_flag
        )

        SELECT
            p_profile_id,
            p_start_at,
            p_end_at,
            m.actual_n,
            m.psi,
            m.jsd,

            CASE

                WHEN m.actual_n = 0 THEN
                    'insufficient_data'

                WHEN m.actual_n <> v_profile.window_n THEN
                    'size_mismatch'

                ELSE
                    'completed'
            END,

            CASE
                WHEN m.actual_n = v_profile.window_n
                     AND m.psi IS NOT NULL
                THEN m.psi > v_profile.psi_limit
                ELSE NULL
            END,
            CASE
                WHEN m.actual_n = v_profile.window_n
                     AND m.jsd IS NOT NULL
                THEN m.jsd > v_profile.jsd_limit
                ELSE NULL
            END

        FROM metrics m

        RETURNING run_id, actual_n
    ),



    inserted_details AS (
        INSERT INTO public.run_bin (
            run_id,
            bin_key,
            current_count,
            psi_part,
            jsd_part
        )

        SELECT
            r.run_id,
            d.bin_key,
            d.current_count,
            d.psi_part,
            d.jsd_part
        FROM inserted_run r
        CROSS JOIN details d
        RETURNING current_count
    )


    SELECT

        r.run_id,
        r.actual_n,
        COALESCE(
            SUM(id.current_count),
            0
        )::BIGINT,

        COUNT(id.current_count)

    INTO
        v_run_id,
        v_actual_n,
        v_saved_count,
        v_details_count

    FROM inserted_run r

    LEFT JOIN inserted_details id
        ON TRUE

    GROUP BY
        r.run_id,
        r.actual_n;


    IF v_saved_count <> v_actual_n THEN
        RAISE EXCEPTION
            'Ошибка сохранения детализации проверки';
    END IF;


    IF v_actual_n > 0
       AND v_details_count = 0 THEN
        RAISE EXCEPTION
            'Отсутствуют группы распределения';
    END IF;

    RETURN v_run_id;
END;
$$;