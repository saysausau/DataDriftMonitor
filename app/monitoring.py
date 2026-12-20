# Запуск проверок и анализ изменений распределений в Streamlit
"""Запуск мониторинга и просмотр сохранённых распределений."""
from datetime import datetime, timedelta

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from app.queries import get_profiles, get_check_history, get_run_bins, run_check


def count(n):
    return f"{n:,}".replace(",", " ")


def cards(items):
    for col, (name, value) in zip(st.columns(len(items)), items):
        col.metric(name, value)


def period(row):
    return f"{row.start_at:%d.%m.%Y %H:%M} — {row.end_at:%d.%m.%Y %H:%M}"


# Показывает значения метрик и объясняет итог проверки
def summary(row):
    st.subheader(f"Проверка №{row.run_id} · {row.feature_name}")
    st.caption(f"{period(row)} МСК · Профиль №{row.profile_id}")
    cards([
        (f"{metric.upper()} · {row[metric + '_result']}",
         "—" if pd.isna(row[metric]) else f"{row[metric]:.8f}")
        for metric in ("psi", "jsd")
    ] + [("Записей", count(row.actual_n))])
    if row.status == "insufficient_data":
        st.info("Нет данных за выбранный период. Решение не принято.")
    elif row.status == "size_mismatch":
        st.warning("Размер выборки отличается от размера окна. Решение не принято.")
    elif row.psi_flag or row.jsd_flag:
        st.error("Обнаружен дрейф. Превышен порог хотя бы одной метрики.")
    else:
        st.success("Обе метрики в пределах нормы.")


# Сохраняет номер проверки и переключает страницу анализа.
def open_analysis(run_id):
    st.session_state.navigation = "📈 Анализ распределений"
    st.session_state.target_run = int(run_id)


# Принимает параметры проверки и показывает последний результат.
def show_new_check():
    st.title("Новая проверка")
    st.caption("Проверка дрейфа данных за выбранный период")
    st.divider()
    profiles = get_profiles().set_index("profile_id")
    if profiles.empty:
        st.info("Для запуска нужен профиль мониторинга.")
        return
    pid = st.selectbox("Профиль мониторинга", profiles.index.tolist(),
                       format_func=lambda i: f"№{i} — {profiles.loc[i].feature_name}")
    p = profiles.loc[pid]
    cards([("Размер окна", count(p.window_n)), ("Порог PSI", f"{p.psi_limit:.8f}"),
           ("Порог JSD", f"{p.jsd_limit:.8f}"), ("Сглаживание α", p.alpha)])
    st.caption(f"Эталон №{p.baseline_id} · {p.baseline_start:%d.%m.%Y %H:%M} — "
               f"{p.baseline_end:%d.%m.%Y %H:%M} МСК")
    st.subheader("Период проверки")
    st.caption("Московское время. Начало включается, конец исключается. "
               "Для проверки за сутки выберите 00:00 следующего дня как конец.")
    # Собираем границы периода в форме выбранного профиля.
    with st.form(f"check_{pid}"):
        a, b = st.columns(2)
        default = p.baseline_end.to_pydatetime()
        start = datetime.combine(a.date_input("Дата начала", default.date(), format="DD.MM.YYYY"),
                                 a.time_input("Время начала", default.time(), step=60))
        end = datetime.combine(b.date_input("Дата окончания", default.date() + timedelta(days=1),
                                            format="DD.MM.YYYY"),
                               b.time_input("Время окончания", default.time(), step=60))
        st.caption("Результат сохранится в истории, в том числе при пустой выборке "
                   "или несовпадении размера окна.")
        submit = st.form_submit_button("Запустить проверку", type="primary")

    if submit:
        if start >= end:
            st.error("Конец периода должен быть позже начала.")
            return
        if start < p.baseline_end and end > p.baseline_start:
            st.error("Период проверки пересекается с эталонным.")
            return
        with st.spinner("Расчёт PSI и JSD…"):
            st.session_state.last_run = run_check(pid, start, end)
        st.success("Проверка сохранена в истории.")
    if "last_run" in st.session_state:
        history = get_check_history()
        saved = history[history.run_id == st.session_state.last_run]
        if not saved.empty and saved.iloc[0].profile_id == pid:
            st.divider()
            st.caption("Последняя запущенная вами проверка")
            row = saved.iloc[0]
            summary(row)
            if row.actual_n:
                st.button("Перейти к анализу распределений", on_click=open_analysis,
                          args=(row.run_id,))


# Преобразует ключ группы в подпись для графика
def bin_label(key, cuts):
    if key.startswith("I:"):
        i = int(key[2:]) - 1
        left = f"[{cuts[i-1]}" if i else "(−∞"
        right = cuts[i] if i < len(cuts) else "+∞"
        return f"{left}, {right})"
    if key.startswith("C:"):
        return key[2:] or "(пустая строка)"
    if key == "M":
        return "Пропуски"
    sign = {"LT": "<", "EQ": "=", "GT": ">"}.get(key)
    return f"{sign} {cuts[0]}" if sign else key


# Строит диаграмму долей или их изменений
def distribution_plot(df, difference=False):
    fig = go.Figure()
    blue, orange = "#38BDF8", "#F59E0B"
    series = [("Эталон", "Эталон, %", blue), ("Проверка", "Проверка, %", orange)]
    if difference:
        series = [("Изменение", "Δ, п.п.", [blue if v >= 0 else orange for v in df["Δ, п.п."]])]
    for name, column, color in series:
        fig.add_bar(name=name, x=df.index.tolist(), y=df[column].tolist(), marker_color=color,
                    customdata=df["Группа"].tolist(),
                    hovertemplate="%{customdata}<br>" + name + ": %{y:.2f}" +
                    (" п.п." if difference else "%") + "<extra></extra>")
    fig.update_layout(
        barmode="group", height=350 if difference else 420,
        showlegend=not difference, legend=dict(orientation="h", y=1.15),
        margin=dict(t=40, b=30, l=20, r=20),
        xaxis=dict(tickmode="array", tickvals=df.index.tolist(), ticktext=df["Группа"].tolist()),
        yaxis=dict(title="Изменение, п.п." if difference else "Доля, %",
                   gridcolor="#263449", zerolinecolor="#94A3B8"),
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
    st.plotly_chart(fig, width="stretch")


# Сопоставляет распределения выбранной проверки и эталона
def show_analysis():
    st.title("Анализ распределений")
    st.caption("Сравнение эталонного и текущего распределений признака")
    st.divider()
    history = get_check_history()
    if history.empty:
        st.info("Пока нет сохранённых проверок.")
        return
    target = st.session_state.pop("target_run", None)
    selected = history[history.run_id == target]
    if not selected.empty:
        st.session_state.analysis_feature = selected.iloc[0].feature_name
    a, b = st.columns([1, 2])
    feature = a.selectbox("Признак", history.feature_name.unique().tolist(), key="analysis_feature")
    runs = history[history.feature_name == feature].set_index("run_id")
    key = f"analysis_run_{feature}"
    available = runs[runs.actual_n > 0]
    if target in runs.index:
        st.session_state[key] = target
    elif st.session_state.get(key) not in runs.index:
        st.session_state[key] = int((available if not available.empty else runs).index[0])
    rid = b.selectbox("Проверка", runs.index.tolist(), key=key,
                      format_func=lambda i: f"№{i} · {period(runs.loc[i])} · {runs.loc[i].result}")
    row = history[history.run_id == rid].iloc[0]
    summary(row)
    if not row.actual_n:
        return
    bins = get_run_bins(rid)
    if bins.empty or bins.cur_n.sum() != row.actual_n or not bins.ref_n.sum():
        st.warning("Детализация проверки неполна. Сравнение недоступно.")
        return
    df = pd.DataFrame({
        "Группа": [bin_label(r.bin_key, r.cut_points) for r in bins.itertuples()],
        "Эталон, шт.": bins.ref_n, "Проверка, шт.": bins.cur_n,
        "Эталон, %": 100 * bins.ref_n / bins.ref_n.sum(),
        "Проверка, %": 100 * bins.cur_n / bins.cur_n.sum()
    })
    df["Δ, п.п."] = df["Проверка, %"] - df["Эталон, %"]
    df["Вклад PSI"] = bins.psi_part
    df["Вклад JSD"] = bins.jsd_part
    st.divider()
    st.subheader("Сравнение распределений")
    st.caption("Доли рассчитаны по фактическим частотам без сглаживания.")
    distribution_plot(df)
    st.subheader("Отклонения от эталона")
    st.caption("Голубой — рост доли, оранжевый — снижение. Разница указана в процентных пунктах.")
    distribution_plot(df, True)
    st.subheader("Детализация по группам")
    st.dataframe(df, hide_index=True, width="stretch", height="content", column_config={
        "Группа": st.column_config.TextColumn(width=155),
        **{c: st.column_config.NumberColumn(format="%.8f" if "Вклад" in c else "%.2f")
        for c in df.columns[3:]}
    })
    st.download_button("Скачать распределения в CSV",
                       df.to_csv(index=False, sep=";", decimal=",").encode("utf-8-sig"),
                       file_name=f"distribution_{rid}.csv", mime="text/csv")
