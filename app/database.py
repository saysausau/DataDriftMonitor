# Подключение к PostgreSQL и диагностика доступности базы.

import os
from pathlib import Path

import psycopg
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent

load_dotenv(BASE_DIR / ".env")


# Открывает соединение с параметрами из окружения
def get_connection():
    """
    Создание подключения к PostgreSQL.
    """

    return psycopg.connect(
        host=os.environ["DB_HOST"],
        port=int(os.environ["DB_PORT"]),
        dbname=os.environ["DB_NAME"],
        user=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
        connect_timeout=10
    )


# Проверяет доступ к базе и выводит зарегистрированные признаки
def test_connection():
    """
    Проверка подключения и получение списка признаков.
    """

    try:
        with get_connection() as conn:

            print("Подключение к PostgreSQL установлено!")

            with conn.cursor() as cur:

                cur.execute("""
                    SELECT
                        current_database(),
                        current_user,
                        version();
                """)

                database, user, version = cur.fetchone()

                print(f"База данных: {database}")
                print(f"Пользователь: {user}")
                print(f"Версия: {version}")

                print("\nЗарегистрированные признаки:")

                cur.execute("""
                    SELECT
                        feature_id,
                        value_column,
                        data_kind
                    FROM feature
                    ORDER BY feature_id;
                """)

                features = cur.fetchall()

                for feature in features:
                    print(
                        f"ID: {feature[0]} | "
                        f"Признак: {feature[1]} | "
                        f"Тип: {feature[2]}"
                    )

    except psycopg.Error as error:
        print("Ошибка подключения или выполнения SQL:")
        print(error)


# Диагностика
if __name__ == "__main__":
    test_connection()