# Графики результатов проверок и значений метрик
import plotly.graph_objects as go

# Показывает распределение проверок по результатам
def create_status_chart(stats):
    """
    Кольцевая диаграмма результатов проверок.
    """

    labels = [
        "Дрейф",
        "Норма",
        "Нет решения"
    ]

    values = [
        int(stats["drift_checks"]),
        int(stats["normal_checks"]),
        int(stats["incomplete_checks"])
    ]

    colors = [
        "#EF4444",
        "#22C55E",
        "#64748B"
    ]

    fig = go.Figure(

        data=[
            go.Pie(
                labels=labels,
                values=values,
                hole=0.72,
                sort=False,

                marker=dict(
                    colors=colors,
                    line=dict(
                        color="#151F32",
                        width=3
                    )
                ),

                textinfo="percent",

                hovertemplate=(
                    "%{label}<br>"
                    "Проверок: %{value}<br>"
                    "Доля: %{percent}"
                    "<extra></extra>"
                )
            )
        ]
    )

    fig.add_annotation(
        text=(
            f"<b>{int(stats['total_checks'])}</b>"
            "<br>проверок"
        ),
        x=0.5,
        y=0.5,
        showarrow=False,
        font=dict(
            size=22,
            color="#E2E8F0"
        )
    )

    fig.update_layout(
        height=330,

        paper_bgcolor="rgba(0,0,0,0)",

        plot_bgcolor="rgba(0,0,0,0)",

        font=dict(
            color="#E2E8F0"
        ),

        legend=dict(
            orientation="h",
            x=0.5,
            xanchor="center",
            y=-0.1
        ),

        margin=dict(
            l=20,
            r=20,
            t=20,
            b=30
        )
    )

    return fig

# Сопоставляет значения выбранной метрики с порогами проверок.
def create_metrics_chart(history, metric):
    """
    Сравнение значений метрики с порогами
    по выполненным проверкам.
    """

    df = history[
        history["status"] == "completed"
    ].copy()

    df = df.sort_values("run_id")

    metric_column = metric.lower()

    limit_column = f"{metric_column}_limit"

    log_scale = (df[[metric_column, limit_column]] > 0).all().all()
    labels = [
        f"№{row.run_id} · {row.feature_name}"
        for row in df.itertuples()
    ]

    colors = [
        "#EF4444"
        if value > limit
        else "#22C55E"

        for value, limit in zip(
            df[metric_column],
            df[limit_column]
        )
    ]

    fig = go.Figure()

    fig.add_trace(
        go.Bar(
            x=labels,
            y=df[metric_column],

            name=metric,

            marker_color=colors,

            hovertemplate=(
                "%{x}<br>"
                + metric
                + ": %{y:.8f}"
                + "<extra></extra>"
            )
        )
    )

    fig.add_trace(
        go.Scatter(
            x=labels,

            y=df[limit_column],

            mode="lines+markers",
            line=dict(color="#FBBF24", width=2, dash="dot"),

            name="Порог",

            marker=dict(
                color="#FBBF24",
                size=8,
                symbol="diamond",
                line=dict(
                    width=3
                )
            ),

            hovertemplate=(
                "Порог: %{y:.8f}"
                "<extra></extra>"
            )
        )
    )

    fig.update_layout(

        height=330,

        paper_bgcolor="rgba(0,0,0,0)",

        plot_bgcolor="rgba(0,0,0,0)",

        font=dict(
            color="#E2E8F0"
        ),

        xaxis=dict(
            title="Проверка",
            showgrid=False
        ),

        yaxis=dict(
            title=metric + (" (лог. шкала)" if log_scale else ""),
            gridcolor="#263449",
            # Логарифмическая шкала сохраняет видимость малых порогов.
            type="log" if log_scale else "linear",
            tickformat=".3~g"
        ),

        legend=dict(
            orientation="h",
            y=1.15
        ),

        margin=dict(
            l=20,
            r=20,
            t=40,
            b=40
        )
    )

    return fig