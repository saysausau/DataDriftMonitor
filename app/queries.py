# Запросы к PostgreSQL для страниц приложения.
import pandas as pd

from app.database import get_connection


# Выполняет запрос с параметрами и возвращает таблицу с именами столбцов
def execute_query(query, params=None):
    """
    Выполнение SQL-запроса и преобразование
    результата в DataFrame.
    """

    with get_connection() as conn:

        with conn.cursor() as cur:

            cur.execute(query, params)

            columns = [
                column.name
                for column in cur.description
            ]

            rows = cur.fetchall()

            return pd.DataFrame(
                rows,
                columns=columns
            )

# Запрашивает сведения о текущем подключении
def check_connection():
    """
    Проверка доступности PostgreSQL.
    """

    query = """
        SELECT
            current_database() AS database_name,
            current_user AS username,
            current_setting('server_version')
                AS server_version;
    """

    return execute_query(query)

# Собирает сводные показатели для главной страницы
def get_dashboard_statistics():
    """
    Получение статистики для главной страницы.
    """

    query = """
        SELECT

            COUNT(*) AS total_checks,

            COUNT(*) FILTER (
                WHERE status = 'completed'
            ) AS completed_checks,

            COUNT(*) FILTER (
                WHERE status = 'completed'
                  AND (
                      psi_flag IS TRUE
                      OR jsd_flag IS TRUE
                  )
            ) AS drift_checks,

            COUNT(*) FILTER (
                WHERE status = 'completed'
                  AND psi_flag IS FALSE
                  AND jsd_flag IS FALSE
            ) AS normal_checks,

            COUNT(*) FILTER (
                WHERE status <> 'completed'
            ) AS incomplete_checks,

            (
                SELECT COUNT(*)
                FROM public.feature
            ) AS features_count,

            (
                SELECT COUNT(*)
                FROM public.profile
            ) AS profiles_count,

            (
                SELECT COUNT(*)
                FROM public.orders
            ) AS orders_count

        FROM public.check_run;
    """

    return execute_query(query).iloc[0]

# Загружает проверки, признаками, пороги и решенияЫ
def get_check_history():
    """
    Получение истории выполненных проверок.
    """

    query = """
        SELECT

            cr.run_id,

            cr.profile_id,

            f.value_column AS feature_name,

            f.data_kind,

            cr.start_at AT TIME ZONE
                'Europe/Moscow' AS start_at,

            cr.end_at AT TIME ZONE
                'Europe/Moscow' AS end_at,

            cr.actual_n,

            cr.psi,

            cr.jsd,

            p.psi_limit,

            p.jsd_limit,

            cr.status,

            cr.psi_flag,

            cr.jsd_flag,

            CASE

                WHEN cr.status = 'insufficient_data'
                    THEN 'Нет данных'

                WHEN cr.status = 'size_mismatch'
                    THEN 'Другой размер выборки'

                WHEN cr.psi_flag IS TRUE
                     OR cr.jsd_flag IS TRUE
                    THEN 'Дрейф'

                ELSE 'Норма'

            END AS result,

            CASE

                WHEN cr.psi_flag IS TRUE
                    THEN 'Дрейф'

                WHEN cr.psi_flag IS FALSE
                    THEN 'Норма'

                ELSE 'Нет решения'

            END AS psi_result,

            CASE

                WHEN cr.jsd_flag IS TRUE
                    THEN 'Дрейф'

                WHEN cr.jsd_flag IS FALSE
                    THEN 'Норма'

                ELSE 'Нет решения'

            END AS jsd_result

        FROM public.check_run cr

        JOIN public.profile p
            ON cr.profile_id = p.profile_id

        JOIN public.baseline b
            ON p.baseline_id = b.baseline_id

        JOIN public.feature f
            ON b.feature_id = f.feature_id

        ORDER BY cr.run_id DESC;
    """

    return execute_query(query)

# Получает настройки профилей и связанных эталонов
def get_profiles():
    """
    Получение профилей мониторинга.
    """

    query = """
        SELECT

            p.profile_id,

            p.baseline_id,

            f.value_column AS feature_name,

            f.data_kind,

            b.version_no,

            b.start_at AT TIME ZONE
                'Europe/Moscow' AS baseline_start,

            b.end_at AT TIME ZONE
                'Europe/Moscow' AS baseline_end,

            b.ref_n,

            p.window_n,

            p.alpha,

            p.psi_limit,

            p.jsd_limit,

            p.calibration_id

        FROM public.profile p

        JOIN public.baseline b
            ON p.baseline_id = b.baseline_id

        JOIN public.feature f
            ON b.feature_id = f.feature_id

        ORDER BY p.profile_id;
    """

    return execute_query(query)

# Запускает проверку в PostgreSQL и возвращает её идентификатор
def run_check(profile_id, start, end):
    """Функция PostgreSQL сохраняет проверку и группы в одной транзакции."""
    result = execute_query(
        """SELECT public.run_drift_check(
            %s, %s::timestamp AT TIME ZONE 'Europe/Moscow',
            %s::timestamp AT TIME ZONE 'Europe/Moscow'
        ) AS run_id""",
        (int(profile_id), start, end)
    )
    return int(result.iloc[0].run_id)


# Загружает частоты по группам для анализа сохранённой проверки
def get_run_bins(run_id):
    return execute_query("""
        WITH source AS (
            SELECT b.baseline_id, b.cut_points
            FROM public.check_run c
            JOIN public.profile p USING (profile_id)
            JOIN public.baseline b USING (baseline_id)
            WHERE c.run_id = %s
        ), ref AS (
            SELECT bin_key, ref_count FROM public.baseline_bin
            JOIN source USING (baseline_id)
        ), cur AS (
            SELECT bin_key, current_count, psi_part, jsd_part
            FROM public.run_bin WHERE run_id = %s
        )
        SELECT bin_key, COALESCE(ref_count, 0) AS ref_n,
               COALESCE(current_count, 0) AS cur_n,
               psi_part, jsd_part, source.cut_points
        FROM (ref FULL JOIN cur USING (bin_key)) CROSS JOIN source
        ORDER BY bin_key = 'M',
            CASE WHEN bin_key LIKE 'I:%%' THEN substr(bin_key, 3)::int
                 WHEN bin_key = 'LT' THEN 1 WHEN bin_key = 'EQ' THEN 2
                 WHEN bin_key = 'GT' THEN 3 END, bin_key
    """, (int(run_id), int(run_id)))