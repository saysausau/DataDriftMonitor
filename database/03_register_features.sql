-- Регистрация суммы заказа и канала продаж как контролируемых признаков.
INSERT INTO feature (
    source_code,
    value_column,
    time_column,
    data_kind
)
VALUES
    (
        'orders',
        'amount',
        'created_at',
        'numeric'
    ),
    (
        'orders',
        'channel',
        'created_at',
        'categorical'
    )
ON CONFLICT (
    source_code,
    value_column,
    time_column
)
DO NOTHING;