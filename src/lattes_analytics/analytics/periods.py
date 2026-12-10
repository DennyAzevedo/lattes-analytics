"""Auxiliares temporais do INC-05: resumo do recorte e séries anuais completas.

Registros sem informação temporal suficiente nunca entram silenciosamente em um período: são
contados à parte e só aparecem quando selecionada toda a trajetória.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any

from lattes_analytics.analytics.filters import Filters

UNDATED = "sem-ano"
MAX_FILLED_YEARS = 120


def period_summary(f: Filters, scoped: Iterable[Any], included: Iterable[Any], undated) -> dict:
    """Totais do recorte temporal versus o mesmo recorte em toda a trajetória.

    `scoped` = registros que satisfazem os demais filtros (sem período); `included` = os que
    também estão no período; `undated(item)` indica falta de informação temporal suficiente.
    """
    scoped = list(scoped)
    return {
        "label": f.period_label,
        "active": f.has_period,
        "included": len(list(included)),
        "total": len(scoped),
        "undated": sum(1 for i in scoped if undated(i)),
    }


def _undated(key: object) -> bool:
    return key is None or key == UNDATED


def fill_years(
    rows: list[dict[str, Any]], f: Filters, zero: Callable[[], dict[str, Any]] | None = None
) -> list[dict[str, Any]]:
    """Série anual com todos os anos do período (ou do intervalo observado), zeros incluídos.

    Linhas sem ano ficam ao final. Os valores das linhas existentes não são alterados.
    """
    by_year = {r["key"]: r for r in rows if not _undated(r["key"])}
    undated = [r for r in rows if _undated(r["key"])]
    years = [y for y in by_year if isinstance(y, int)]
    low = f.ano_ini if f.ano_ini is not None else min(years, default=None)
    high = f.ano_fim if f.ano_fim is not None else max(years, default=None)
    if low is None or high is None or high < low or high - low > MAX_FILLED_YEARS:
        return sorted(by_year.values(), key=lambda r: r["key"]) + undated
    sample = rows[0] if rows else {"count": 0}
    template = {k: 0 for k, v in sample.items() if k != "key" and isinstance(v, int | float)}
    if zero is not None:
        template.update(zero())
    filled = [by_year.get(y) or {**template, "key": y} for y in range(low, high + 1)]
    outside = [r for y, r in by_year.items() if not (low <= y <= high)]
    return sorted(filled + outside, key=lambda r: r["key"]) + undated
