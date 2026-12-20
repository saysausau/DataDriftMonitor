-- Проверка настроек профилей и решений по калиброванным порогам.
-- Выводим настройки профилей вместе с эталонами и признаками.
SELECT
    p.profile_id,

    p.baseline_id,

    f.value_column AS feature_name,

    p.window_n,

    p.alpha,

    ROUND(
        p.psi_limit::NUMERIC,
        10
    ) AS psi_limit,

    ROUND(
        p.jsd_limit::NUMERIC,
        10
    ) AS jsd_limit,

    p.calibration_id

FROM profile p

JOIN baseline b
    ON p.baseline_id = b.baseline_id

JOIN feature f
    ON b.feature_id = f.feature_id

ORDER BY p.profile_id;

-- Сравниваем ежедневные значения PSI и JSD с порогами профиля.
SELECT
    d.check_date,

    m.feature_name,

    ROUND(
        m.psi::NUMERIC,
        8
    ) AS psi,

    ROUND(
        p.psi_limit::NUMERIC,
        8
    ) AS psi_limit,

    CASE

        WHEN m.current_size <> p.window_n
            OR m.psi IS NULL
            THEN 'НЕТ РЕШЕНИЯ'

        WHEN m.psi > p.psi_limit
            THEN 'ДРЕЙФ'

        ELSE 'НОРМА'

    END AS psi_status,

    ROUND(
        m.jsd::NUMERIC,
        8
    ) AS jsd,

    ROUND(
        p.jsd_limit::NUMERIC,
        8
    ) AS jsd_limit,

    CASE

        WHEN m.current_size <> p.window_n
            OR m.jsd IS NULL
            THEN 'НЕТ РЕШЕНИЯ'

        WHEN m.jsd > p.jsd_limit
            THEN 'ДРЕЙФ'

        ELSE 'НОРМА'

    END AS jsd_status

FROM profile p

-- Формируем последовательность тестовых дней.
CROSS JOIN (
    SELECT
        DATE '2026-01-02' + i AS check_date
    FROM generate_series(0, 6) AS g(i)
) d

-- Вычисляем метрики за сутки по параметрам профиля.
CROSS JOIN LATERAL calculate_drift_metrics(

    p.baseline_id,

    d.check_date::TIMESTAMP
        AT TIME ZONE 'Europe/Moscow',

    (d.check_date + 1)::TIMESTAMP
        AT TIME ZONE 'Europe/Moscow',

    p.alpha

) m

WHERE p.calibration_id = 'calibration_10000_v1'

ORDER BY
    d.check_date,
    m.feature_name;