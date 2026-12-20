-- Сводка метрик дрейфа для двух эталонов по дням эксперимента.
-- Связываем даты с названиями сценариев и выводим значения PSI и JSD.
SELECT

    d.check_date,

    CASE d.check_date

        WHEN DATE '2026-01-02'
            THEN 'Без дрейфа'

        WHEN DATE '2026-01-03'
            THEN 'Числовой дрейф 5%'

        WHEN DATE '2026-01-04'
            THEN 'Числовой дрейф 15%'

        WHEN DATE '2026-01-05'
            THEN 'Числовой дрейф 30%'

        WHEN DATE '2026-01-06'
            THEN 'Категориальный дрейф'

        WHEN DATE '2026-01-07'
            THEN 'Дрейф пропусков'

        WHEN DATE '2026-01-08'
            THEN 'Новая категория'

    END AS scenario,

    m.feature_name,

    m.reference_size,

    m.current_size,

    m.groups_count,

    ROUND(
        m.psi::NUMERIC,
        8
    ) AS psi,

    ROUND(
        m.jsd::NUMERIC,
        8
    ) AS jsd

FROM baseline b

CROSS JOIN (
    SELECT
        DATE '2026-01-02' + i AS check_date
    FROM generate_series(0, 6) AS g(i)
) d

CROSS JOIN LATERAL calculate_drift_metrics(

    b.baseline_id,

    d.check_date::TIMESTAMP
        AT TIME ZONE 'Europe/Moscow',

    (d.check_date + 1)::TIMESTAMP
        AT TIME ZONE 'Europe/Moscow',

    0.5

) m

WHERE b.baseline_id IN (1, 2)

ORDER BY
    d.check_date,
    m.feature_name;