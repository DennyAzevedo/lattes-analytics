"""Paginação server-side (INC-04 §7), sem dependências.

Cada tabela tem uma chave própria (`p_<chave>` = página, `n_<chave>` = registros por página), de
modo que várias tabelas na mesma página paginam de forma independente. Links preservam todos os
demais parâmetros (filtros, ordenação e páginas das outras tabelas). O formulário de filtros não
reenvia esses parâmetros: alterar filtros reinicia a paginação.

A paginação recorta somente a apresentação: indicadores e gráficos usam a coleção completa.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlencode

from jinja2 import pass_context

PAGE_SIZES = (10, 25, 50, 100)
DEFAULT_PAGE_SIZE = 25
PROFILE_PAGE_SIZE = 10


@dataclass
class Page:
    key: str
    total: int
    page: int
    pages: int
    per_page: int
    default: int
    base: list[tuple[str, str]]
    items: Sequence[Any] = field(default_factory=list)

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.per_page

    @property
    def start(self) -> int:
        return self.offset + 1 if self.total else 0

    @property
    def end(self) -> int:
        return min(self.offset + self.per_page, self.total)

    @property
    def sizes(self) -> tuple[int, ...]:
        return PAGE_SIZES

    def url(self, page: int | None = None, per_page: int | None = None) -> str:
        page = self.page if page is None else page
        per_page = self.per_page if per_page is None else per_page
        params = list(self.base)
        if per_page != self.default:
            params.append((f"n_{self.key}", str(per_page)))
        if page > 1:
            params.append((f"p_{self.key}", str(page)))
        return f"?{urlencode(params)}#tabela-{self.key}" if params else f"?#tabela-{self.key}"


def _positive(raw: str | None) -> int | None:
    raw = (raw or "").strip()
    return int(raw) if raw.isascii() and raw.isdigit() and 0 < len(raw) < 7 else None


def page_for(params: Any, key: str, total: int, default: int = DEFAULT_PAGE_SIZE) -> Page:
    """Página solicitada, validada e limitada ao intervalo existente (valores inválidos -> 1)."""
    if hasattr(params, "multi_items"):
        items = list(params.multi_items())
    elif isinstance(params, Mapping):
        items = list(params.items())
    else:
        items = list(params)
    own = {f"p_{key}", f"n_{key}"}
    values = dict(items)
    per_page = _positive(values.get(f"n_{key}"))
    if per_page not in PAGE_SIZES:
        per_page = default
    pages = max(1, -(-total // per_page))
    page = min(_positive(values.get(f"p_{key}")) or 1, pages)
    base = [(k, v) for k, v in items if k not in own]
    return Page(key, total, page, pages, per_page, default, base)


def paginate_list(params: Any, items: Sequence[Any], key: str, default: int) -> Page:
    page = page_for(params, key, len(items), default)
    page.items = items[page.offset : page.offset + page.per_page]
    return page


@pass_context
def paginate(
    context: Mapping[str, Any], items: Sequence[Any], key: str, default: int = DEFAULT_PAGE_SIZE
) -> Page:
    """Global Jinja2: pagina uma coleção já filtrada/deduplicada usando a URL da requisição."""
    request = context.get("request")
    params = request.query_params if request is not None else {}
    return paginate_list(params, list(items), key, default)
