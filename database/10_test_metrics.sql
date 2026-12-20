-- Проверка метрик на тестовых сценариях и пустой выборке.
-- Определяем значения метрик без внесённого дрейфа.
SELECT
    baseline_id,
    feature_name,
    reference_size,
    current_size,
    groups_count,

    ROUND(psi::NUMERIC, 8) AS psi,

    ROUND(jsd::NUMERIC, 8) AS jsd

FROM calculate_drift_metrics(
    1,
    '2026-01-02 00:00:00+03',
    '2026-01-03 00:00:00+03'
);

-- Оцениваем реакцию метрик на сдвиг сумм на 30 процентов.
SELECT
    baseline_id,
    feature_name,
    reference_size,
    current_size,
    groups_count,

    ROUND(psi::NUMERIC, 8) AS psi,

    ROUND(jsd::NUMERIC, 8) AS jsd

FROM calculate_drift_metrics(
    1,
    '2026-01-05 00:00:00+03',
    '2026-01-06 00:00:00+03'
);

-- Проверяем чувствительность к изменению долей каналов.
SELECT
    baseline_id,
    feature_name,
    reference_size,
    current_size,
    groups_count,

    ROUND(psi::NUMERIC, 8) AS psi,

    ROUND(jsd::NUMERIC, 8) AS jsd

FROM calculate_drift_metrics(
    2,
    '2026-01-06 00:00:00+03',
    '2026-01-07 00:00:00+03'
);

-- Измеряем влияние новой категории.
SELECT
    baseline_id,
    feature_name,
    reference_size,
    current_size,
    groups_count,

    ROUND(psi::NUMERIC, 8) AS psi,

    ROUND(jsd::NUMERIC, 8) AS jsd

FROM calculate_drift_metrics(
    2,
    '2026-01-08 00:00:00+03',
    '2026-01-09 00:00:00+03'
);

-- Сортируем группы по вкладу в PSI при появлении новой категории.
SELECT
    bin_key,

    ref_count,

    current_count,

    ROUND(
        ref_share::NUMERIC,
        6
    ) AS ref_share,

    ROUND(
        current_share::NUMERIC,
        6
    ) AS current_share,

    ROUND(
        ref_smoothed::NUMERIC,
        8
    ) AS ref_smoothed,

    ROUND(
        current_smoothed::NUMERIC,
        8
    ) AS current_smoothed,

    ROUND(
        psi_part::NUMERIC,
        8
    ) AS psi_part,

    ROUND(
        jsd_part::NUMERIC,
        8
    ) AS jsd_part

FROM calculate_drift_details(
    2,
    '2026-01-08 00:00:00+03',
    '2026-01-09 00:00:00+03'
)

ORDER BY psi_part DESC;

-- Проверяем результат для периода без заказов.
SELECT *
FROM calculate_drift_metrics(
    1,
    '2026-02-01 00:00:00+03',
    '2026-02-02 00:00:00+03'
);

-- Сопоставляем метрики обоих признаков по сценариям.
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

-- Формируем даты семи тестовых сценариев.
CROSS JOIN (
    SELECT
        DATE '2026-01-02' + i AS check_date
    FROM generate_series(0, 6) AS g(i)
) d

-- Рассчитываем показатели для каждой пары эталона и даты.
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