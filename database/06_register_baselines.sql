-- Создание эталонов суммы заказа и канала продаж за один период.
BEGIN TRANSACTION ISOLATION LEVEL REPEATABLE READ;



SELECT create_baseline(
    1,
    '2026-01-01 00:00:00+03',
    '2026-01-02 00:00:00+03'
) AS amount_baseline_id;
SELECT create_baseline(
    2,
    '2026-01-01 00:00:00+03',
    '2026-01-02 00:00:00+03'
) AS channel_baseline_id;
COMMIT;