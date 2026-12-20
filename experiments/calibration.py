# Оценка порогов PSI и JSD на выборках без дрейфа.
from datetime import datetime, timedelta
from pathlib import Path
from time import perf_counter

import numpy as np
import pandas as pd

from app.database import get_connection

from experiments.generate_data import (
    generate_orders,
    insert_orders,
    SCENARIOS,
    SAMPLE_SIZE,
    START_DATE,
    MOSCOW_TZ
)


# Количество калибровочных выборок
CALIBRATION_RUNS = 200

# Отдельное начальное значение генератора
CALIBRATION_SEED = 2026

ALPHA = 0.5

# Идентификаторы эталонных распределений
BASELINE_IDS = [1, 2]

# Идентификатор эксперимента
CALIBRATION_ID = "calibration_10000_v1"

# Начало периода временных данных
CALIBRATION_START = datetime(
    2030, 1, 1,
    tzinfo=MOSCOW_TZ
)

# Директория сохранения результатов
BASE_DIR = Path(__file__).resolve().parent.parent

RESULTS_DIR = BASE_DIR / "results"

RESULTS_DIR.mkdir(exist_ok=True)

# Собирает значения метрик на повторных выборках без дрейфа.
def run_calibration():
    """
    Выполнение калибровочных экспериментов.
    """

    rng = np.random.default_rng(CALIBRATION_SEED)

    results = []

    print("=" * 65)
    print("КАЛИБРОВКА ПОРОГОВ PSI И JSD")
    print("=" * 65)

    print(f"Количество выборок: {CALIBRATION_RUNS}")
    
    print(f"Размер выборки: {SAMPLE_SIZE}")
    
    print(f"Параметр сглаживания: {ALPHA}")

    print()

    start_time = perf_counter()

    with get_connection() as conn:

        conn.autocommit = True

        with conn.transaction(force_rollback=True):

            with conn.cursor() as cur:

                calibration_end = (
                    CALIBRATION_START
                    + timedelta(days=CALIBRATION_RUNS)
                )

                cur.execute("""
                    SELECT COUNT(*)
                    FROM public.orders
                    WHERE created_at >= %s
                      AND created_at < %s
                """, (
                    CALIBRATION_START,
                    calibration_end
                ))

                existing_count = cur.fetchone()[0]

                if existing_count != 0:
                    raise RuntimeError(
                        "Период калибровки уже содержит данные."
                    )

                for run_number in range(CALIBRATION_RUNS):

                    current_date = (
                        CALIBRATION_START
                        + timedelta(days=run_number)
                    )

                    next_date = (
                        current_date
                        + timedelta(days=1)
                    )


                    scenario = SCENARIOS[0].copy()

                    scenario["day"] = (
                        current_date - START_DATE
                    ).days

                    orders = generate_orders(
                        scenario,
                        rng
                    )

                    insert_orders(cur, orders)

                    for baseline_id in BASELINE_IDS:

                        cur.execute("""
                            SELECT
                                feature_name,
                                current_size,
                                psi,
                                jsd

                            FROM public.calculate_drift_metrics(
                                %s,
                                %s,
                                %s,
                                %s
                            )
                        """, (
                            baseline_id,
                            current_date,
                            next_date,
                            ALPHA
                        ))

                        row = cur.fetchone()

                        feature_name = row[0]
                        current_size = row[1]
                        psi = row[2]
                        jsd = row[3]

                        if current_size != SAMPLE_SIZE:
                            raise RuntimeError(
                                "Некорректный размер выборки"
                            )

                        if (
                            psi is None
                            or jsd is None
                            or not np.isfinite(psi)
                            or not np.isfinite(jsd)
                        ):
                            raise RuntimeError(
                                "Некорректное значение метрики"
                            )

                        results.append({
                            "run_number": run_number + 1,
                            "baseline_id": baseline_id,
                            "feature_name": feature_name,
                            "window_n": current_size,
                            "alpha": ALPHA,
                            "psi": psi,
                            "jsd": jsd
                        })

                    if (
                        (run_number + 1) % 10 == 0
                        or run_number == 0
                    ):

                        elapsed = perf_counter() - start_time

                        print(
                            f"Выполнено: "
                            f"{run_number + 1}/"
                            f"{CALIBRATION_RUNS} | "
                            f"Время: {elapsed:.2f} сек."
                        )

        with conn.cursor() as cur:

            cur.execute("""
                SELECT COUNT(*)
                FROM public.orders
                WHERE created_at >= %s
                  AND created_at < %s
            """, (
                CALIBRATION_START,
                calibration_end
            ))

            remaining_count = cur.fetchone()[0]

            if remaining_count != 0:
                raise RuntimeError(
                    "Временные данные не были удалены."
                )

    total_time = perf_counter() - start_time

    print()
    print("Калибровочные выборки обработаны.")
    print("Временная транзакция отменена.")

    print(
        f"Общее время: {total_time:.2f} сек."
    )

    return pd.DataFrame(results)

# Определяет пороги по 95-му процентилю каждой метрики
def calculate_thresholds(df):
    """
    Вычисление пороговых значений
    по дискретному 95-му процентилю.
    """

    thresholds = []

    for baseline_id in BASELINE_IDS:

        feature_data = df[
            df["baseline_id"] == baseline_id
        ]

        if len(feature_data) != CALIBRATION_RUNS:
            raise RuntimeError(
                "Недостаточно результатов калибровки."
            )

        feature_name = feature_data[
            "feature_name"
        ].iloc[0]

        psi_values = np.sort(
            feature_data["psi"].to_numpy()
        )

        jsd_values = np.sort(
            feature_data["jsd"].to_numpy()
        )

        position = int(
            np.ceil(0.95 * len(feature_data))
        ) - 1

        psi_limit = float(
            psi_values[position]
        )

        jsd_limit = float(
            jsd_values[position]
        )

        thresholds.append({
            "baseline_id": baseline_id,
            "feature_name": feature_name,
            "window_n": SAMPLE_SIZE,
            "alpha": ALPHA,
            "psi_limit": psi_limit,
            "jsd_limit": jsd_limit,
            "calibration_id": CALIBRATION_ID
        })

    return pd.DataFrame(thresholds)

# Сохраняет значения метрик и рассчитанные пороги в CSV
def save_results(df, thresholds):
    """
    Сохранение результатов эксперимента в CSV.
    """

    metrics_path = (
        RESULTS_DIR / "calibration_metrics.csv"
    )

    thresholds_path = (
        RESULTS_DIR / "calibration_thresholds.csv"
    )

    df.to_csv(
        metrics_path,
        index=False,
        encoding="utf-8-sig"
    )

    thresholds.to_csv(
        thresholds_path,
        index=False,
        encoding="utf-8-sig"
    )

    print()
    print("Результаты сохранены:")

    print(metrics_path)
    print(thresholds_path)

# Сверяет пороги с PostgreSQL и регистрирует профили мониторинга
def save_profiles(df, thresholds):
    """
    Расчёт порогов в PostgreSQL
    и сохранение профилей мониторинга.
    """

    with get_connection() as conn:
        with conn.cursor() as cur:

            cur.execute("""
                SELECT COUNT(*)
                FROM public.profile
                WHERE calibration_id = %s
            """, (CALIBRATION_ID,))

            existing = cur.fetchone()[0]

            if existing > 0:

                print()
                print(
                    "Профили данной калибровки "
                    "уже зарегистрированы."
                )

                return

            cur.execute("""
                CREATE TEMP TABLE calibration_temp (
                    baseline_id BIGINT NOT NULL,
                    psi DOUBLE PRECISION NOT NULL,
                    jsd DOUBLE PRECISION NOT NULL
                ) ON COMMIT DROP;
            """)

            with cur.copy("""
                COPY calibration_temp (
                    baseline_id,
                    psi,
                    jsd
                )
                FROM STDIN
            """) as copy:

                for row in df.itertuples(index=False):

                    copy.write_row((
                        int(row.baseline_id),
                        float(row.psi),
                        float(row.jsd)
                    ))

            cur.execute("""
                SELECT
                    baseline_id,

                    percentile_disc(0.95)
                        WITHIN GROUP (
                            ORDER BY psi
                        ) AS psi_limit,

                    percentile_disc(0.95)
                        WITHIN GROUP (
                            ORDER BY jsd
                        ) AS jsd_limit

                FROM calibration_temp

                GROUP BY baseline_id

                ORDER BY baseline_id;
            """)

            sql_thresholds = cur.fetchall()

            if len(sql_thresholds) != len(BASELINE_IDS):
                raise RuntimeError(
                    "Получено неверное количество порогов."
                )
            for baseline_id, psi_limit, jsd_limit in sql_thresholds:

                python_row = thresholds[
                    thresholds["baseline_id"] == baseline_id
                ].iloc[0]

                if not np.isclose(
                    psi_limit,
                    python_row["psi_limit"],
                    atol=1e-12,
                    rtol=0
                ):
                    raise RuntimeError(
                        "Расхождение порогов PSI."
                    )

                if not np.isclose(
                    jsd_limit,
                    python_row["jsd_limit"],
                    atol=1e-12,
                    rtol=0
                ):
                    raise RuntimeError(
                        "Расхождение порогов JSD."
                    )

                cur.execute("""
                    INSERT INTO public.profile (
                        baseline_id,
                        window_n,
                        alpha,
                        psi_limit,
                        jsd_limit,
                        calibration_id
                    )
                    VALUES (
                        %s, %s, %s, %s, %s, %s
                    )
                    RETURNING profile_id;
                """, (
                    baseline_id,
                    SAMPLE_SIZE,
                    ALPHA,
                    psi_limit,
                    jsd_limit,
                    CALIBRATION_ID
                ))

                profile_id = cur.fetchone()[0]

                print()
                print(
                    f"Создан профиль ID: {profile_id}"
                )

                print(
                    f"Baseline ID: {baseline_id}"
                )

                print(
                    f"PSI limit: {psi_limit:.10f}"
                )

                print(
                    f"JSD limit: {jsd_limit:.10f}"
                )

    print()
    print("Пороги SQL и Python совпадают.")
    print("Профили сохранены в PostgreSQL.")

# Выполняет калибровку и сохраняет результаты и профили.
def main():

    with get_connection() as conn:

        with conn.cursor() as cur:

            cur.execute("""
                SELECT COUNT(*)
                FROM public.profile
                WHERE calibration_id = %s
            """, (CALIBRATION_ID,))

            if cur.fetchone()[0] > 0:

                print(
                    "Данная калибровка уже выполнена."
                )

                return


    df = run_calibration()

    thresholds = calculate_thresholds(df)

    print()
    print("=" * 65)
    print("ПОЛУЧЕННЫЕ ПОРОГОВЫЕ ЗНАЧЕНИЯ")
    print("=" * 65)

    print(
        thresholds[
            [
                "feature_name",
                "psi_limit",
                "jsd_limit"
            ]
        ].to_string(index=False)
    )


    save_results(df, thresholds)

    save_profiles(df, thresholds)

    print()
    print("=" * 65)
    print("КАЛИБРОВКА УСПЕШНО ЗАВЕРШЕНА")
    print("=" * 65)

if __name__ == "__main__":
    main()