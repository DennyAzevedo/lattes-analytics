"""Filtros contextuais (BF-07): validação segura de parâmetros da URL.

Valores inválidos são ignorados e sinalizados; nunca chegam ao SQL (os filtros operam sobre o
modelo analítico carregado por consultas parametrizadas).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from urllib.parse import urlencode

from lattes_analytics.analytics.model import (
    EDUCATION_CATEGORIES,
    EDUCATION_STATUSES,
    LEVELS,
    OTHER_EDUCATION,
    SITUATIONS,
    UPDATE_BANDS,
    Model,
)
from lattes_analytics.ingestion.xml_parser import SUPERVISION_GROUPS

PROFILES = ("todos", "docente", "discente")
PRODUCTION_GROUPS = ("bibliographic", "technical", "artistic")
COLLABORATION_TYPES = ("DD", "DE", "EE")
FUNDING = ("informado", "nao_informado")
MAX_MIN_WORKS = 999
NO_YEAR = "sem-ano"
SUPERVISION_SITUATIONS = ("CONCLUIDA", "EM_ANDAMENTO")
MAX_QUERY = 80


@dataclass(frozen=True)
class Filters:
    perfil: str = "todos"
    ano: str | None = None
    nivel: str | None = None
    situacao: str | None = None
    orientador: int | None = None
    atualizacao: str | None = None
    q: str = ""
    form_categoria: str | None = None
    form_status: str | None = None
    ori_categoria: str | None = None
    ori_situacao: str | None = None
    referencia: str | None = None
    # INC-03
    prod_grupo: str | None = None
    prod_categoria: str | None = None
    ano_ini: int | None = None
    ano_fim: int | None = None
    colab_tipo: str | None = None
    min_obras: int = 1
    proj_natureza: str | None = None
    proj_situacao: str | None = None
    financiamento: str | None = None
    errors: tuple[str, ...] = field(default_factory=tuple)

    @property
    def has_period(self) -> bool:
        return self.ano_ini is not None or self.ano_fim is not None

    def in_period(self, year: int | None) -> bool:
        """Sem período, tudo entra; com período, ano ausente fica fora (contado à parte)."""
        if not self.has_period:
            return True
        if year is None:
            return False
        return (self.ano_ini is None or year >= self.ano_ini) and (
            self.ano_fim is None or year <= self.ano_fim
        )

    @property
    def has_enrollment_filter(self) -> bool:
        return any(v is not None for v in (self.ano, self.nivel, self.situacao, self.orientador))

    def query(self, **changes: object) -> str:
        """Query string preservando os filtros ativos (para links e paginação)."""
        values = {
            "perfil": None if self.perfil == "todos" else self.perfil,
            "ano": self.ano,
            "nivel": self.nivel,
            "situacao": self.situacao,
            "orientador": self.orientador,
            "atualizacao": self.atualizacao,
            "q": self.q or None,
            "form_categoria": self.form_categoria,
            "form_status": self.form_status,
            "ori_categoria": self.ori_categoria,
            "ori_situacao": self.ori_situacao,
            "referencia": self.referencia,
            "prod_grupo": self.prod_grupo,
            "prod_categoria": self.prod_categoria,
            "ano_ini": self.ano_ini,
            "ano_fim": self.ano_fim,
            "colab_tipo": self.colab_tipo,
            "min_obras": None if self.min_obras == 1 else self.min_obras,
            "proj_natureza": self.proj_natureza,
            "proj_situacao": self.proj_situacao,
            "financiamento": self.financiamento,
        }
        values.update(changes)
        return urlencode({k: v for k, v in values.items() if v not in (None, "")})


def _choice(params: Mapping[str, str], key: str, allowed: tuple[str, ...], errors: list[str]):
    raw = (params.get(key) or "").strip()
    if not raw:
        return None
    if raw in allowed:
        return raw
    errors.append(key)
    return None


def _year(params: Mapping[str, str], key: str, errors: list[str]) -> int | None:
    raw = (params.get(key) or "").strip()
    if not raw:
        return None
    if len(raw) == 4 and raw.isascii() and raw.isdigit():
        return int(raw)
    errors.append(key)
    return None


def _known(
    params: Mapping[str, str], key: str, allowed: set[str] | None, errors: list[str]
) -> str | None:
    """Valor livre aceito somente se existir nos dados carregados."""
    raw = (params.get(key) or "").strip()
    if not raw:
        return None
    if len(raw) <= MAX_QUERY and allowed is not None and raw in allowed:
        return raw
    errors.append(key)
    return None


def parse_filters(params: Mapping[str, str], model: Model | None) -> Filters:
    errors: list[str] = []
    perfil = _choice(params, "perfil", PROFILES, errors) or "todos"
    ano_raw = (params.get("ano") or "").strip()
    ano: str | None = None
    if ano_raw:
        if ano_raw == NO_YEAR or (len(ano_raw) == 4 and ano_raw.isascii() and ano_raw.isdigit()):
            ano = ano_raw
        else:
            errors.append("ano")
    orientador: int | None = None
    raw_adv = (params.get("orientador") or "").strip()
    if raw_adv:
        if (
            raw_adv.isascii()
            and raw_adv.isdigit()
            and len(raw_adv) < 10
            and model is not None
            and int(raw_adv) in model.persons
            and model.persons[int(raw_adv)].is_faculty
        ):
            orientador = int(raw_adv)
        else:
            errors.append("orientador")
    q = (params.get("q") or "").strip()
    if len(q) > MAX_QUERY:
        errors.append("q")
        q = q[:MAX_QUERY]
    referencia = (params.get("referencia") or "").strip() or None
    ano_ini, ano_fim = _year(params, "ano_ini", errors), _year(params, "ano_fim", errors)
    if ano_ini is not None and ano_fim is not None and ano_ini > ano_fim:
        errors.append("periodo")
        ano_ini = ano_fim = None
    min_raw = (params.get("min_obras") or "").strip()
    min_obras = 1
    if min_raw:
        if min_raw.isascii() and min_raw.isdigit() and 1 <= int(min_raw) <= MAX_MIN_WORKS:
            min_obras = int(min_raw)
        else:
            errors.append("min_obras")
    categories = natures = situations = None
    if model is not None:
        categories = {o.category for o in model.production.occurrences}
        natures = {p.nature for p in model.projects.projects if p.nature}
        situations = {p.situation for p in model.projects.projects}
    return Filters(
        perfil=perfil,
        ano=ano,
        nivel=_choice(params, "nivel", LEVELS, errors),
        situacao=_choice(params, "situacao", SITUATIONS, errors),
        orientador=orientador,
        atualizacao=_choice(params, "atualizacao", UPDATE_BANDS, errors),
        q=q,
        form_categoria=_choice(
            params, "form_categoria", (*EDUCATION_CATEGORIES, OTHER_EDUCATION), errors
        ),
        form_status=_choice(params, "form_status", EDUCATION_STATUSES, errors),
        ori_categoria=_choice(params, "ori_categoria", SUPERVISION_GROUPS, errors),
        ori_situacao=_choice(params, "ori_situacao", SUPERVISION_SITUATIONS, errors),
        referencia=referencia,
        prod_grupo=_choice(params, "prod_grupo", PRODUCTION_GROUPS, errors),
        prod_categoria=_known(params, "prod_categoria", categories, errors),
        ano_ini=ano_ini,
        ano_fim=ano_fim,
        colab_tipo=_choice(params, "colab_tipo", COLLABORATION_TYPES, errors),
        min_obras=min_obras,
        proj_natureza=_known(params, "proj_natureza", natures, errors),
        proj_situacao=_known(params, "proj_situacao", situations, errors),
        financiamento=_choice(params, "financiamento", FUNDING, errors),
        errors=tuple(errors),
    )
