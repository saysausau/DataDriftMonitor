# Настройка Streamlit, навигация и обзор результатов мониторинга

import streamlit as st
import pandas as pd
import psycopg

from app.queries import (
    check_connection,
    get_dashboard_statistics,
    get_check_history,
    get_profiles
)

from app.charts import (
    create_status_chart,
    create_metrics_chart
)

from app.styles import apply_styles
from app.monitoring import show_new_check, show_analysis


# Настройки страницы

st.set_page_config(
    page_title="Data Drift Monitor",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded"
)

apply_styles()

# Готовит подписи, даты и решения для таблицы истории.
def format_history(history):
    """
    Подготовка истории проверок к отображению.
    """

    df = history.copy()

    if df.empty:
        return df

    df["start_at"] = pd.to_datetime(
        df["start_at"]
    ).dt.strftime("%d.%m.%Y %H:%M")

    df["end_at"] = pd.to_datetime(
        df["end_at"]
    ).dt.strftime("%d.%m.%Y %H:%M")

    df = df[
        [
            "run_id",
            "feature_name",
            "start_at",
            "end_at",
            "actual_n",
            "psi",
            "jsd",
            "psi_result",
            "jsd_result",
            "result"
        ]
    ]

    df = df.rename(
        columns={
            "run_id": "ID",
            "feature_name": "Признак",
            "start_at": "Начало периода",
            "end_at": "Конец периода",
            "actual_n": "Записей",
            "psi": "PSI",
            "jsd": "JSD",
            "psi_result": "Решение PSI",
            "jsd_result": "Решение JSD",
            "result": "Результат"
        }
    )

    return df

# Настраивает видимость отдельных решений по метрикам
def history_table(df):
    table = df.copy()
    if not st.checkbox("Показать решения по каждой метрике"):
        table = table.drop(columns=["Решение PSI", "Решение JSD"])
    st.dataframe(
        table.style.format({"PSI": "{:.8f}", "JSD": "{:.8f}",
                            "Записей": lambda n: f"{n:,}".replace(",", " ")}, na_rep="—"),
        width="stretch", hide_index=True, placeholder="—",
        column_config={"Результат": st.column_config.TextColumn(width=180)}
    )


# Выводит сводные показатели, графики и последние проверки
def show_dashboard():

    st.title("Мониторинг дрейфа данных")

    st.caption(
        "Контроль распределений признаков "
        "машинного обучения в PostgreSQL"
    )

    stats = get_dashboard_statistics()

    history = get_check_history()

    st.divider()

    # Карточки основных показателей

    col1, col2, col3, col4 = st.columns(4)

    with col1:

        st.metric(
            "Всего проверок",
            int(stats["total_checks"])
        )

    with col2:

        st.metric(
            "🔴 Обнаружен дрейф",
            int(stats["drift_checks"])
        )

    with col3:

        st.metric(
            "🟢 В пределах нормы",
            int(stats["normal_checks"])
        )

    with col4:

        st.metric(
            "⚪ Нет решения",
            int(stats["incomplete_checks"])
        )

    st.write("")

    col1, col2, col3 = st.columns(3)

    with col1:

        st.metric(
            "Исходных записей",
            f"{int(stats['orders_count']):,}".replace(
                ",", " "
            )
        )

    with col2:

        st.metric(
            "Контролируемых признаков",
            int(stats["features_count"])
        )

    with col3:

        st.metric(
            "Профилей мониторинга",
            int(stats["profiles_count"])
        )

    st.divider()

    # Графики

    left, right = st.columns([1, 2])

    with left:

        st.subheader("Результаты проверок")

        if stats["total_checks"] > 0:

            fig = create_status_chart(stats)

            st.plotly_chart(
                fig,
                width="stretch"
            )

        else:

            st.info("Проверки ещё не выполнялись.")

    with right:

        st.subheader("Значения метрик")

        metric = st.radio(
            "Выберите метрику",
            ["PSI", "JSD"],
            horizontal=True
        )

        if stats["completed_checks"] > 0:

            fig = create_metrics_chart(
                history,
                metric
            )

            st.plotly_chart(
                fig,
                width="stretch"
            )

        else:

            st.info("Нет завершённых проверок.")

    st.caption(
        "В сводке дрейф отмечается при превышении "
        "порога хотя бы одной метрики."
    )

    st.divider()

    # Последние проверки

    st.subheader("Последние проверки")

    if not history.empty:

        df = format_history(
            history.head(10)
        )

        history_table(df)

    else:

        st.info("История проверок пуста.")

# Фильтрует историю проверок и предлагает выгрузку в CSV
def show_history():

    st.title("История проверок")

    st.caption(
        "Просмотр и фильтрация сохранённых "
        "результатов мониторинга"
    )

    history = get_check_history()

    if history.empty:

        st.info("История проверок пуста.")

        return

    st.divider()

    col1, col2 = st.columns(2)

    with col1:

        feature = st.selectbox(
            "Признак",
            ["Все"] + sorted(
                history["feature_name"].unique().tolist()
            )
        )

    with col2:

        result = st.selectbox(
            "Результат",
            [
                "Все",
                "Дрейф",
                "Норма",
                "Нет данных",
                "Другой размер выборки"
            ]
        )

    filtered = history.copy()

    if feature != "Все":

        filtered = filtered[
            filtered["feature_name"] == feature
        ]

    if result != "Все":

        filtered = filtered[
            filtered["result"] == result
        ]

    st.write("")

    st.subheader(
        f"Найдено проверок: {len(filtered)}"
    )

    if filtered.empty:

        st.info(
            "По выбранным параметрам "
            "проверки не найдены."
        )

        return

    df = format_history(filtered)

    history_table(df)

    # Экспорт в csv

    csv_data = df.to_csv(
        index=False,
        sep=";"
    ).encode("utf-8-sig")

    st.download_button(
        label="Скачать результаты в CSV",
        data=csv_data,
        file_name="drift_history.csv",
        mime="text/csv"
    )

# Показывает пороги и параметры эталона каждого профиля
def show_profiles():

    st.title("Профили мониторинга")

    st.caption(
        "Настройки эталонных распределений "
        "и пороговых значений"
    )

    profiles = get_profiles()

    if profiles.empty:

        st.info("Профили мониторинга отсутствуют.")

        return

    for row in profiles.itertuples(index=False):

        st.divider()

        st.subheader(
            f"Профиль №{row.profile_id} — "
            f"{row.feature_name}"
        )

        feature_type = (
            "Числовой"
            if row.data_kind == "numeric"
            else "Категориальный"
        )

        st.write(
            f"**Тип признака:** {feature_type}"
        )

        col1, col2, col3, col4 = st.columns(4)

        with col1:

            st.metric(
                "Порог PSI",
                f"{row.psi_limit:.8f}"
            )

        with col2:

            st.metric(
                "Порог JSD",
                f"{row.jsd_limit:.8f}"
            )

        with col3:

            st.metric(
                "Размер окна",
                f"{row.window_n:,}".replace(",", " ")
            )

        with col4:

            st.metric(
                "Сглаживание α",
                row.alpha
            )

        with st.expander("Параметры эталона"):

            st.write(
                f"**ID эталона:** {row.baseline_id}"
            )

            st.write(
                f"**Версия:** {row.version_no}"
            )

            st.write(
                f"**Количество наблюдений:** "
                f"{row.ref_n:,}".replace(",", " ")
            )

            st.write(
                f"**Начало периода:** "
                f"{row.baseline_start:%d.%m.%Y %H:%M} МСК"
            )

            st.write(
                f"**Конец периода:** "
                f"{row.baseline_end:%d.%m.%Y %H:%M} МСК"
            )

            st.write(
                f"**Калибровка:** "
                f"{row.calibration_id}"
            )

# Навигация и обработка ошибок доступа к базе
def main():

    with st.sidebar:

        st.title("Data Drift Monitor")

        st.caption("Система мониторинга данных")

        st.divider()

        page = st.radio(
            "Навигация",
            [
                "📊 Главная",
                "🔍 Новая проверка",
                "📈 Анализ распределений",
                "📋 История проверок",
                "⚙️ Профили мониторинга"
            ], key="navigation"
        )

        st.divider()

        if st.button(
            "Обновить данные",
            width="stretch"
        ):

            st.rerun()

        st.divider()

        try:

            connection = check_connection().iloc[0]

            st.success("PostgreSQL подключён")

            st.caption(
                f"База: {connection['database_name']}"
            )

            st.caption(
                f"Версия: {connection['server_version']}"
            )

        except (psycopg.Error, KeyError, ValueError):

            st.error(
                "Ошибка подключения к PostgreSQL"
            )

            st.stop()

    # Переключение между страницами

    try:

        if page == "📊 Главная":

            show_dashboard()

        elif page == "🔍 Новая проверка":

            show_new_check()

        elif page == "📈 Анализ распределений":

            show_analysis()

        elif page == "📋 История проверок":

            show_history()

        elif page == "⚙️ Профили мониторинга":

            show_profiles()

    except psycopg.Error as error:

        st.error(
            f"Ошибка выполнения запроса: {error}"
        )


# Запуск интерфейса 
if __name__ == "__main__":
    main()