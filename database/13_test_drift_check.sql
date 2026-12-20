-- Тестовый запуск проверки с просмотром сохранённых решений.
BEGIN TRANSACTION ISOLATION LEVEL REPEATABLE READ;

SELECT run_drift_check(
    1,
    '2026-01-05 00:00:00+03',
    '2026-01-06 00:00:00+03'
) AS run_id;

COMMIT;

SELECT

    cr.run_id,

    f.value_column AS feature_name,

    cr.start_at::DATE AS check_date,

    cr.actual_n,

    ROUND(
        cr.psi::NUMERIC,
        8
    ) AS psi,

    ROUND(
        cr.jsd::NUMERIC,
        8
    ) AS jsd,

    CASE cr.status

        WHEN 'completed'
            THEN 'Выполнено'

        WHEN 'insufficient_data'
            THEN 'Нет данных'

        WHEN 'size_mismatch'
            THEN 'Другой размер выборки'

    END AS check_status,

    CASE

        WHEN cr.psi_flag IS TRUE
            THEN 'ДРЕЙФ'

        WHEN cr.psi_flag IS FALSE
            THEN 'НОРМА'

        ELSE 'НЕТ РЕШЕНИЯ'

    END AS psi_result,

    CASE

        WHEN cr.jsd_flag IS TRUE
            THEN 'ДРЕЙФ'

        WHEN cr.jsd_flag IS FALSE
            THEN 'НОРМА'

        ELSE 'НЕТ РЕШЕНИЯ'

    END AS jsd_result

FROM check_run cr

JOIN profile p
    ON cr.profile_id = p.profile_id

JOIN baseline b
    ON p.baseline_id = b.baseline_id

JOIN feature f
    ON b.feature_id = f.feature_id

ORDER BY cr.run_id;