-- Индексы для поиска заказов, профилей и проверок.
-- ============================================
-- Индексы системы мониторинга дрейфа данных
-- ============================================

-- Поиск заказов за определённый период
CREATE INDEX idx_orders_created_at
    ON orders (created_at);

-- Поиск профилей по эталонной выборке
CREATE INDEX idx_profile_baseline_id
    ON profile (baseline_id);

-- Поиск истории проверок по профилю и периоду
CREATE INDEX idx_check_run_profile_period
    ON check_run (profile_id, start_at, end_at);

-- Поиск проверок за определённый период
CREATE INDEX idx_check_run_start_at
    ON check_run (start_at);