"""LAT-06.2: especificação dos gráficos a partir das mesmas linhas das tabelas."""

from __future__ import annotations

from lattes_analytics.web.charts import DOUGHNUT_MAX, chart_spec, tone


def test_years_vertical_categories_horizontal_and_values_unchanged():
    years = [{"key": 2020, "count": 0}, {"key": 2021, "count": 3}, {"key": "sem-ano", "count": 1}]
    spec = chart_spec(years)
    assert spec["type"] == "bar" and not spec["horizontal"] and spec["temporal"]
    assert spec["datasets"][0]["data"] == [0, 3, 1]  # todos os anos, inclusive zeros
    cats = chart_spec([{"key": "DOUTORADO", "count": 4}], value_label="Ocorrências")
    assert cats["horizontal"] and cats["labels"] == ["Doutorado"]
    assert cats["datasets"][0]["label"] == "Ocorrências"


def test_doughnut_only_with_few_categories_and_single_series():
    rows = [{"key": f"K{i}", "count": 1} for i in range(DOUGHNUT_MAX + 1)]
    assert chart_spec(rows[:3], kind="doughnut")["type"] == "doughnut"
    assert chart_spec(rows, kind="doughnut")["type"] == "bar"  # muitas categorias: barras
    two = chart_spec(rows[:2], kind="doughnut", series=[("count", "A"), ("count", "B")])
    assert two["type"] == "bar"


def test_grouped_series_tones_and_empty_state():
    rows = [{"key": "X", "count": 5, "raw": 7}]
    spec = chart_spec(
        rows, series=[("count", "Obras únicas"), ("raw", "Registros brutos", "neutral")]
    )
    assert [d["data"] for d in spec["datasets"]] == [[5], [7]] and not spec["stacked"]
    assert spec["datasets"][1]["tone"] == "neutral"
    assert chart_spec([])["empty"] and chart_spec([{"key": 2020, "count": 0}])["empty"]
    assert tone("PAIS_NAO_INFORMADO") == "neutral" and tone("PAIS_DIVERGENTE") == "warning"
    assert tone("EXTERIOR") == "base"
