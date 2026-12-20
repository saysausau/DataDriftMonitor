# Генерация и загрузка заказов для разных сценариев дрейфа.
from datetime import datetime, timedelta, timezone
import numpy as np
from app.database import get_connection


SAMPLE_SIZE = 10_000
RANDOM_SEED = 42
MOSCOW_TZ = timezone(timedelta(hours=3))

START_DATE = datetime(
    2026, 1, 1,
    tzinfo=MOSCOW_TZ
)

# Сценарии экспериментального исследования
SCENARIOS = [
    {
        "name": "Эталонная выборка",
        "day": 0,
        "amount_factor": 1.00,
        "channels": ["website", "mobile", "partner"],
        "probabilities": [0.60, 0.30, 0.10],
        "missing_rate": 0.02
    },
    {
        "name": "Отсутствие дрейфа",
        "day": 1,
        "amount_factor": 1.00,
        "channels": ["website", "mobile", "partner"],
        "probabilities": [0.60, 0.30, 0.10],
        "missing_rate": 0.02
    },
    {
        "name": "Слабый числовой дрейф",
        "day": 2,
        "amount_factor": 1.05,
        "channels": ["website", "mobile", "partner"],
        "probabilities": [0.60, 0.30, 0.10],
        "missing_rate": 0.02
    },
    {
        "name": "Средний числовой дрейф",
        "day": 3,
        "amount_factor": 1.15,
        "channels": ["website", "mobile", "partner"],
        "probabilities": [0.60, 0.30, 0.10],
        "missing_rate": 0.02
    },
    {
        "name": "Сильный числовой дрейф",
        "day": 4,
        "amount_factor": 1.30,
        "channels": ["website", "mobile", "partner"],
        "probabilities": [0.60, 0.30, 0.10],
        "missing_rate": 0.02
    },
    {
        "name": "Категориальный дрейф",
        "day": 5,
        "amount_factor": 1.00,
        "channels": ["website", "mobile", "partner"],
        "probabilities": [0.25, 0.65, 0.10],
        "missing_rate": 0.02
    },
    {
        "name": "Увеличение количества пропусков",
        "day": 6,
        "amount_factor": 1.00,
        "channels": ["website", "mobile", "partner"],
        "probabilities": [0.60, 0.30, 0.10],
        "missing_rate": 0.20
    },
    {
        "name": "Появление новой категории",
        "day": 7,
        "amount_factor": 1.00,
        "channels": [
            "website",
            "mobile",
            "partner",
            "marketplace"
        ],
        "probabilities": [0.45, 0.30, 0.10, 0.15],
        "missing_rate": 0.02
    }
]

# Создаёт заказы
def generate_orders(scenario, rng):
    """
    Генерация заказов для одного сценария.
    """

    current_date = START_DATE + timedelta(
        days=scenario["day"]
    )

    amounts = rng.lognormal(
        mean=7.5,
        sigma=0.6,
        size=SAMPLE_SIZE
    )

    amounts = amounts * scenario["amount_factor"]

    amounts = np.round(amounts, 2)

    channels = rng.choice(
        scenario["channels"],
        size=SAMPLE_SIZE,
        p=scenario["probabilities"]
    )

    missing_mask = (
        rng.random(SAMPLE_SIZE)
        < scenario["missing_rate"]
    )

    random_seconds = rng.integers(
        0,
        86400,
        size=SAMPLE_SIZE
    )

    orders = []

    for i in range(SAMPLE_SIZE):

        created_at = current_date + timedelta(
            seconds=int(random_seconds[i])
        )

        amount = (
            None
            if missing_mask[i]
            else float(amounts[i])
        )

        channel = str(channels[i])

        orders.append(
            (created_at, amount, channel)
        )

    return orders

# Загружает заказы в PostgreSQL
def insert_orders(cursor, orders):
    """
    Загрузка заказов в PostgreSQL.
    """

    with cursor.copy("""
        COPY public.orders (
            created_at,
            amount,
            channel
        )
        FROM STDIN
    """) as copy:

        for order in orders:
            copy.write_row(order)

# Генерирует данные всех сценариев
def main():
    """
    Генерация и загрузка всех экспериментальных данных.
    """

    rng = np.random.default_rng(RANDOM_SEED)

    print("=" * 60)
    print("ГЕНЕРАЦИЯ ЭКСПЕРИМЕНТАЛЬНЫХ ДАННЫХ")
    print("=" * 60)

    total_orders = 0

    with get_connection() as conn:

        with conn.cursor() as cur:

            cur.execute("""
                SELECT COUNT(*)
                FROM public.orders;
            """)

            existing_count = cur.fetchone()[0]

            if existing_count > 0:
                print(
                    f"В таблице уже есть "
                    f"{existing_count} записей."
                )
                print(
                    "Генерация остановлена "
                    "для предотвращения дубликатов."
                )
                return

            for scenario in SCENARIOS:

                print(f"\nСценарий: {scenario['name']}")

                orders = generate_orders(
                    scenario,
                    rng
                )

                insert_orders(cur, orders)

                total_orders += len(orders)

                print(
                    f"Загружено записей: {len(orders)}"
                )

            cur.execute("""
                SELECT COUNT(*)
                FROM public.orders;
            """)

            actual_count = cur.fetchone()[0]

            expected_count = SAMPLE_SIZE * len(SCENARIOS)

            if actual_count != expected_count:
                raise RuntimeError(
                    "Количество записей не соответствует "
                    "ожидаемому значению."
                )

    print("\n" + "=" * 60)
    print("Генерация успешно завершена!")
    print(f"Всего загружено записей: {total_orders}")
    print("=" * 60)

if __name__ == "__main__":
    main()