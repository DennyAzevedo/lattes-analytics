"""Filtros contextuais (BF-07): validação segura de parâmetros da URL.

Valores inválidos são ignorados e sinalizados; nunca chegam ao SQL (os filtros operam sobre o
modelo analítico carregado por consultas parametrizadas).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from urllib.parse import urlencode

from lattes_analytics.analytics.career import (
    COUNTRY_NOT_INFORMED,
    EVENT_FORMS,
    JOB_SITUATIONS,
    country_key,
)
from lattes_analytics.analytics.model import (
    EDUCATION_CATEGORIES,
    EDUCATION_STATUSES,
    LEVELS,
    SCHOLARSHIP_STATUSES,
    SITUATIONS,
    UPDATE_BANDS,
    Model,
)
from lattes_analytics.ingestion.xml_parser import EVENT_PARTICIPATION_TAGS, SUPERVISION_GROUPS

PROFILES = ("todos", "docente", "discente")
PRODUCTION_GROUPS = ("bibliographic", "technical", "artistic")
COLLABORATION_TYPES = ("DD", "DE", "EE")
FUNDING = ("informado", "nao_informado")
MAX_MIN_WORKS = 999
NO_YEAR = "sem-ano"
SUPERVISION_SITUATIONS = ("CONCLUIDA", "EM_ANDAMENTO")
MAX_QUERY = 80
MATRIX_SIZES = ("10", "15", "20")
DEFAULT_MATRIX = 15
# INC-05 (§9): gráficos categóricos extensos mostram as N principais categorias.
CHART_SIZES = ("10", "15", "20")
DEFAULT_CHART = 10
# INC-05 (§3): períodos padronizados, calculados a partir da data de referência.
PERIOD_LAST5 = "ultimos5"
PERIOD_LAST4 = "ultimos4"
PERIOD_PREVIOUS_QUADRENNIUM = "quadrienio_anterior"
PERIOD_CURRENT_QUADRENNIUM = "quadrienio_atual"
PERIOD_ALL = "todo"
PERIOD_CUSTOM = "personalizado"
PERIODS = (
    PERIOD_LAST5,
    PERIOD_LAST4,
    PERIOD_PREVIOUS_QUADRENNIUM,
    PERIOD_CURRENT_QUADRENNIUM,
    PERIOD_ALL,
    PERIOD_CUSTOM,
)
PERIOD_NAMES = {
    PERIOD_LAST5: "Últimos 5 anos",
    PERIOD_LAST4: "Últimos 4 anos",
    PERIOD_PREVIOUS_QUADRENNIUM: "Quadriênio anterior",
    PERIOD_CURRENT_QUADRENNIUM: "Quadriênio atual",
    PERIOD_ALL: "Toda a trajetória",
    PERIOD_CUSTOM: "Período personalizado",
}
# Quadriênios de avaliação a partir de 2017 (2017 a 2020, 2021 a 2024, 2025 a 2028...): conveniência
# de seleção, não reprodução dos critérios oficiais de avaliação.
QUADRENNIUM_ORIGIN = 2017
RANGE_DASH = "\u2013"
# Formação: ano que posiciona o registro no período.
EDUCATION_YEAR_BASES = ("inicio", "conclusao", "vigencia")
# Naturezas de atividade para internacionalização (INC-04 §4).
INTERNATIONAL_NATURES = (
    "FORMACAO",
    "ATUACAO",
    "EVENTO_PARTICIPACAO",
    "EVENTO_ORGANIZACAO",
    "PRODUCAO",
    "PROJETO",
)


def quadrennium(year: int) -> tuple[int, int]:
    start = QUADRENNIUM_ORIGIN + 4 * ((year - QUADRENNIUM_ORIGIN) // 4)
    return start, start + 3


def period_bounds(period: str, reference_year: int) -> tuple[int | None, int | None]:
    """Anos inicial e final de um período predefinido (None = sem limite)."""
    if period == PERIOD_LAST5:
        return reference_year - 4, reference_year
    if period == PERIOD_LAST4:
        return reference_year - 3, reference_year
    if period == PERIOD_CURRENT_QUADRENNIUM:
        return quadrennium(reference_year)
    if period == PERIOD_PREVIOUS_QUADRENNIUM:
        start, end = quadrennium(reference_year)
        return start - 4, end - 4
    return None, None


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
    # INC-04
    instituicao: str | None = None
    vinc_tipo: str | None = None
    vinc_situacao: str | None = None
    evt_categoria: str | None = None
    evt_forma: str | None = None
    pais: str | None = None
    intl_natureza: str | None = None
    bolsa: str | None = None
    matriz: int = DEFAULT_MATRIX
    # INC-05
    periodo: str = PERIOD_ALL
    pesquisador: int | None = None
    top: int = DEFAULT_CHART
    base_ano: str = "inicio"
    errors: tuple[str, ...] = field(default_factory=tuple)

    @property
    def period_label(self) -> str:
        name = PERIOD_NAMES.get(self.periodo, self.periodo)
        if not self.has_period:
            return PERIOD_NAMES[PERIOD_ALL] if self.periodo != PERIOD_CUSTOM else name
        return f"{name} ({self.ano_ini or '…'}{RANGE_DASH}{self.ano_fim or '…'})"

    def overlaps(self, start: int | None, end: int | None) -> bool:
        """Intervalo declarado compatível com o período; sem início conhecido, fica fora."""
        if not self.has_period:
            return True
        if start is None:
            return False
        last = start if end is None else max(end, start)
        return (self.ano_fim is None or start <= self.ano_fim) and (
            self.ano_ini is None or last >= self.ano_ini
        )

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
            "instituicao": self.instituicao,
            "vinc_tipo": self.vinc_tipo,
            "vinc_situacao": self.vinc_situacao,
            "evt_categoria": self.evt_categoria,
            "evt_forma": self.evt_forma,
            "pais": self.pais,
            "intl_natureza": self.intl_natureza,
            "bolsa": self.bolsa,
            "matriz": None if self.matriz == DEFAULT_MATRIX else self.matriz,
            "periodo": self.periodo,
            "pesquisador": self.pesquisador,
            "top": None if self.top == DEFAULT_CHART else self.top,
            "base_ano": None if self.base_ano == "inicio" else self.base_ano,
        }
        if self.periodo != PERIOD_CUSTOM:
            values["ano_ini"] = values["ano_fim"] = None
        values.update(changes)
        return urlencode({k: v for k, v in values.items() if v not in (None, "")})


def known_countries(model: Model) -> set[str]:
    """Países presentes nas fontes (chaves de country_key), para validar o filtro."""
    found = set(model.career.countries) | {COUNTRY_NOT_INFORMED}
    found |= {country_key(e.institution_country) for e in model.academic_educations}
    found |= {country_key(o.country) for o in model.production.occurrences}
    for r in model.projects.records:
        found.add(country_key(r.institution_country))
        found |= {country_key(fu.country) for fu in r.funders}
    return found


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


def _period(
    params: Mapping[str, str], default: str, reference_year: int, errors: list[str]
) -> tuple[str, int | None, int | None]:
    """Período efetivo. Anos explícitos sem período = personalizado (links antigos)."""
    ano_ini, ano_fim = _year(params, "ano_ini", errors), _year(params, "ano_fim", errors)
    periodo = _choice(params, "periodo", PERIODS, errors)
    if periodo is None:
        periodo = PERIOD_CUSTOM if (ano_ini or ano_fim) else default
    if periodo != PERIOD_CUSTOM:
        # Período predefinido explícito prevalece; anos só valem no personalizado.
        return (periodo, *period_bounds(periodo, reference_year))
    if ano_ini is not None and ano_fim is not None and ano_ini > ano_fim:
        errors.append("periodo")
        ano_ini = ano_fim = None
    return periodo, ano_ini, ano_fim


def parse_filters(
    params: Mapping[str, str], model: Model | None, default_period: str = PERIOD_ALL
) -> Filters:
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
    reference_year = model.reference.year if model is not None else date.today().year
    periodo, ano_ini, ano_fim = _period(params, default_period, reference_year, errors)
    pesquisador: int | None = None
    raw_person = (params.get("pesquisador") or "").strip()
    if raw_person:
        if (
            raw_person.isascii()
            and raw_person.isdigit()
            and len(raw_person) < 10
            and model is not None
            and int(raw_person) in model.persons
        ):
            pesquisador = int(raw_person)
        else:
            errors.append("pesquisador")
    min_raw = (params.get("min_obras") or "").strip()
    min_obras = 1
    if min_raw:
        if min_raw.isascii() and min_raw.isdigit() and 1 <= int(min_raw) <= MAX_MIN_WORKS:
            min_obras = int(min_raw)
        else:
            errors.append("min_obras")
    categories = natures = situations = institutions = kinds = countries = None
    if model is not None:
        categories = {o.category for o in model.production.occurrences}
        natures = {p.nature for p in model.projects.projects if p.nature}
        situations = {p.situation for p in model.projects.projects}
        institutions = {j.institution for j in model.career.jobs if j.institution}
        kinds = {j.kind for j in model.career.jobs}
        countries = known_countries(model)
    matriz = _choice(params, "matriz", MATRIX_SIZES, errors)
    top = _choice(params, "top", CHART_SIZES, errors)
    return Filters(
        perfil=perfil,
        ano=ano,
        nivel=_choice(params, "nivel", LEVELS, errors),
        situacao=_choice(params, "situacao", SITUATIONS, errors),
        orientador=orientador,
        atualizacao=_choice(params, "atualizacao", UPDATE_BANDS, errors),
        q=q,
        form_categoria=_choice(params, "form_categoria", EDUCATION_CATEGORIES, errors),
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
        instituicao=_known(params, "instituicao", institutions, errors),
        vinc_tipo=_known(params, "vinc_tipo", kinds, errors),
        vinc_situacao=_choice(params, "vinc_situacao", JOB_SITUATIONS, errors),
        evt_categoria=_choice(params, "evt_categoria", EVENT_PARTICIPATION_TAGS, errors),
        evt_forma=_choice(params, "evt_forma", EVENT_FORMS, errors),
        pais=_known(params, "pais", countries, errors),
        intl_natureza=_choice(params, "intl_natureza", INTERNATIONAL_NATURES, errors),
        bolsa=_choice(params, "bolsa", SCHOLARSHIP_STATUSES, errors),
        matriz=int(matriz) if matriz else DEFAULT_MATRIX,
        periodo=periodo,
        pesquisador=pesquisador,
        top=int(top) if top else DEFAULT_CHART,
        base_ano=_choice(params, "base_ano", EDUCATION_YEAR_BASES, errors) or "inicio",
        errors=tuple(errors),
    )
