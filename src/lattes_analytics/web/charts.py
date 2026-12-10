"""Especificações de gráficos (LAT-06.2) a partir das mesmas linhas usadas nas tabelas.

Somente apresentação: recebe linhas já calculadas pela camada analítica, aplica rótulos de
interface e devolve um dicionário serializável lido por ``static/js/charts.js`` (Chart.js
local). Nenhuma contagem é recalculada aqui nem no navegador.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from lattes_analytics.web.labels import label

DOUGHNUT_MAX = 6  # rosca só com poucas categorias; acima disso, barras.
# Chaves de "informação ausente ou indeterminada" recebem cor neutra; divergências, cor de alerta.
_NEUTRAL_HINTS = (
    "NAO_INFORMAD",
    "NAO_IDENTIFICAD",
    "DESCONHECID",
    "AUSENTE",
    "INDETERMINAD",
    "SEM_ANO",
    "SEM-ANO",
    "SEM_CURRICULO",
    "NAO_DECLARAD",
    "INVALIDA",
    "AREA_NAO",
)
_WARNING_HINTS = ("DIVERGENT", "CONFLIT", "FUTURO")


def tone(key: object) -> str:
    """Tom visual de uma categoria (apresentação; não altera a contagem)."""
    if key is None:
        return "neutral"
    text = str(key).upper()
    if any(h in text for h in _WARNING_HINTS):
        return "warning"
    if any(h in text for h in _NEUTRAL_HINTS):
        return "neutral"
    return "base"


def _is_year(key: object) -> bool:
    if key is None:  # ano ausente na série temporal (rotulado "Desconhecido")
        return True
    if isinstance(key, bool):
        return False
    if isinstance(key, int):
        return True
    text = str(key)
    return text == "sem-ano" or (len(text) == 4 and text.isdigit())


AREA_SEPARATOR = " \u203a "  # separa grande área e área, como nas tabelas


def _key_label(key: object, ns: str) -> str:
    if isinstance(key, tuple):
        return AREA_SEPARATOR.join(
            label(k, ns) if i == 0 else str(k) for i, k in enumerate(key) if k
        )
    return label(key, ns)


def chart_spec(
    rows: Iterable[Mapping[str, Any]],
    *,
    key: str = "key",
    value: str = "count",
    ns: str = "",
    value_label: str = "Quantidade",
    series: Sequence[tuple[str, ...]] = (),
    kind: str = "auto",
    stacked: bool = False,
    limit: int | None = None,
) -> dict[str, Any]:
    """Converte linhas ``{key, value, ...}`` em especificação de gráfico.

    ``series`` = pares (campo, rótulo[, tom]) exibidos como barras agrupadas (ou empilhadas,
    quando as séries são partes disjuntas do mesmo total). Sem ``series``, mostra ``value``.
    ``kind``: ``auto`` (anos na vertical, categorias na horizontal), ``bar``, ``hbar``,
    ``doughnut`` (somente até ``DOUGHNUT_MAX`` categorias) ou ``line``.
    """
    items = list(rows)[:limit] if limit else list(rows)
    fields = list(series) or [(value, value_label)]
    temporal = bool(items) and all(_is_year(r[key]) for r in items)
    if kind == "doughnut" and (len(items) > DOUGHNUT_MAX or len(fields) > 1):
        kind = "hbar"
    if kind == "auto":
        kind = "bar" if temporal else "hbar"
    datasets = [
        {
            "label": spec[1],
            "data": [r.get(spec[0]) or 0 for r in items],
            "tone": spec[2] if len(spec) > 2 else None,
        }
        for spec in fields
    ]
    total = sum(v for d in datasets for v in d["data"] if isinstance(v, int | float))
    return {
        "type": "doughnut" if kind == "doughnut" else ("line" if kind == "line" else "bar"),
        "horizontal": kind == "hbar",
        "stacked": stacked,
        "temporal": temporal,
        "labels": [_key_label(r[key], ns) for r in items],
        "tones": [tone(r[key]) for r in items],
        "datasets": datasets,
        "empty": not items or total == 0,
    }
