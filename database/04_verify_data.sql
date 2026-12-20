-- Проверка исходных данных после загрузки в public.orders.
-- Для демонстрационного набора ожидается 8 дней по 10 000 заказов.

SELECT COUNT(*) AS total_orders
FROM public.orders;

SELECT *
FROM public.orders
ORDER BY order_id
LIMIT 10;

-- Суммы заказов и доля пропущенных значений по дням
SELECT
    (created_at AT TIME ZONE 'Europe/Moscow')::DATE AS order_date,
    COUNT(*) AS total_orders,
    COUNT(amount) AS valid_amounts,
    COUNT(*) - COUNT(amount) AS missing_amounts,
    ROUND(100.0 * (COUNT(*) - COUNT(amount)) / COUNT(*), 2) AS missing_percent,
    ROUND(AVG(amount), 2) AS avg_amount,
    ROUND(STDDEV(amount), 2) AS std_amount,
    MIN(amount) AS min_amount,
    MAX(amount) AS max_amount
FROM public.orders
GROUP BY order_date
ORDER BY order_date;

-- Доли каналов оформления заказов по дням (%)
SELECT
    (created_at AT TIME ZONE 'Europe/Moscow')::DATE AS order_date,
    COUNT(*) AS total_orders,
    ROUND(100.0 * COUNT(*) FILTER (WHERE channel = 'website') / COUNT(*), 2)
        AS website_percent,
    ROUND(100.0 * COUNT(*) FILTER (WHERE channel = 'mobile') / COUNT(*), 2)
        AS mobile_percent,
    ROUND(100.0 * COUNT(*) FILTER (WHERE channel = 'partner') / COUNT(*), 2)
        AS partner_percent,
    ROUND(100.0 * COUNT(*) FILTER (WHERE channel = 'marketplace') / COUNT(*), 2)
        AS marketplace_percent
FROM public.orders
GROUP BY order_date
ORDER BY order_date;
