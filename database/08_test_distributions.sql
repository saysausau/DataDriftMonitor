-- Проверка распределений на сценариях дрейфа и без него.
-- Сравниваем суммы заказов без внесённого дрейфа.
SELECT
    bin_key,
    ref_count,
    current_count,

    ROUND(
        (ref_share * 100)::NUMERIC,
        2
    ) AS ref_percent,

    ROUND(
        (current_share * 100)::NUMERIC,
        2
    ) AS current_percent,

    ROUND(
        (difference * 100)::NUMERIC,
        2
    ) AS difference_pp

FROM compare_distributions(
    1,
    '2026-01-02 00:00:00+03',
    '2026-01-03 00:00:00+03'
)

ORDER BY
    CASE
        WHEN bin_key LIKE 'I:%'
        THEN split_part(bin_key, ':', 2)::INTEGER
    END,
    bin_key;

-- Проверяем сдвиг сумм заказов на 30 процентов.
SELECT
    bin_key,
    ref_count,
    current_count,

    ROUND(
        (ref_share * 100)::NUMERIC,
        2
    ) AS ref_percent,

    ROUND(
        (current_share * 100)::NUMERIC,
        2
    ) AS current_percent,

    ROUND(
        (difference * 100)::NUMERIC,
        2
    ) AS difference_pp

FROM compare_distributions(
    1,
    '2026-01-05 00:00:00+03',
    '2026-01-06 00:00:00+03'
)

ORDER BY
    CASE
        WHEN bin_key LIKE 'I:%'
        THEN split_part(bin_key, ':', 2)::INTEGER
    END,
    bin_key;

-- Сопоставляем доли каналов при категориальном дрейфе.
SELECT
    bin_key,
    ref_count,
    current_count,

    ROUND(
        (ref_share * 100)::NUMERIC,
        2
    ) AS ref_percent,

    ROUND(
        (current_share * 100)::NUMERIC,
        2
    ) AS current_percent,

    ROUND(
        (difference * 100)::NUMERIC,
        2
    ) AS difference_pp

FROM compare_distributions(
    2,
    '2026-01-06 00:00:00+03',
    '2026-01-07 00:00:00+03'
)

ORDER BY bin_key;

-- Выделяем группу пропусков при изменении их частоты.
SELECT
    bin_key,
    ref_count,
    current_count,

    ROUND(
        (ref_share * 100)::NUMERIC,
        2
    ) AS ref_percent,

    ROUND(
        (current_share * 100)::NUMERIC,
        2
    ) AS current_percent,

    ROUND(
        (difference * 100)::NUMERIC,
        2
    ) AS difference_pp

FROM compare_distributions(
    1,
    '2026-01-07 00:00:00+03',
    '2026-01-08 00:00:00+03'
)

WHERE bin_key = 'M';

-- Проверяем появление нового канала продаж.
SELECT
    bin_key,
    ref_count,
    current_count,

    ROUND(
        (ref_share * 100)::NUMERIC,
        2
    ) AS ref_percent,

    ROUND(
        (current_share * 100)::NUMERIC,
        2
    ) AS current_percent,

    ROUND(
        (difference * 100)::NUMERIC,
        2
    ) AS difference_pp

FROM compare_distributions(
    2,
    '2026-01-08 00:00:00+03',
    '2026-01-09 00:00:00+03'
)

ORDER BY bin_key;

-- Сверяем итоговые частоты и доли по каждому дню и эталону.
SELECT
    b.baseline_id,

    f.value_column,

    d.check_date,

    SUM(c.ref_count) AS reference_size,

    SUM(c.current_count) AS current_size,

    ROUND(
        SUM(c.ref_share)::NUMERIC,
        6
    ) AS reference_sum,

    ROUND(
        SUM(c.current_share)::NUMERIC,
        6
    ) AS current_sum,

    ROUND(
        SUM(c.difference)::NUMERIC,
        6
    ) AS difference_sum

FROM baseline b

JOIN feature f
    ON b.feature_id = f.feature_id

-- Формируем семь дат для каждого эталона.
CROSS JOIN (
    SELECT
        DATE '2026-01-02' + i AS check_date
    FROM generate_series(0, 6) AS g(i)
) d

-- Сравниваем суточное окно с выбранным эталоном.
CROSS JOIN LATERAL compare_distributions(
    b.baseline_id,

    d.check_date::TIMESTAMP
        AT TIME ZONE 'Europe/Moscow',

    (d.check_date + 1)::TIMESTAMP
        AT TIME ZONE 'Europe/Moscow'
) c

WHERE b.baseline_id IN (1, 2)

GROUP BY
    b.baseline_id,
    f.value_column,
    d.check_date

ORDER BY
    b.baseline_id,
    d.check_date;