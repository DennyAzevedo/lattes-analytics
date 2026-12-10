"""Rotas analíticas (INC-02 a INC-05): páginas, exportações CSV/XLSX e relatório consolidado.

Somente leitura. Parâmetros são validados em `parse_filters`; regras ficam em `analytics/`.
Cada módulo é declarado uma única vez em `MODULES` (campos, período padrão e indicadores), de
modo que página, impressão e exportações usam exatamente o mesmo recorte.
"""

from __future__ import annotations

import logging
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import Response

from lattes_analytics import __version__
from lattes_analytics.analytics import indicators, research, trajectory
from lattes_analytics.analytics.career import JOB_SITUATIONS, is_foreign
from lattes_analytics.analytics.filters import (
    CHART_SIZES,
    EDUCATION_YEAR_BASES,
    INTERNATIONAL_NATURES,
    NO_YEAR,
    PERIOD_ALL,
    PERIOD_LAST5,
    PERIOD_NAMES,
    PERIODS,
    Filters,
    known_countries,
    parse_filters,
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
from lattes_analytics.analytics.service import AnalyticsContext, analytics_context, get_model
from lattes_analytics.database.connection import SCHEMA_VERSION, read_connection
from lattes_analytics.ingestion.xml_parser import EVENT_PARTICIPATION_TAGS, SUPERVISION_GROUPS
from lattes_analytics.reporting import exports
from lattes_analytics.web.routes import templates

logger = logging.getLogger(__name__)
router = APIRouter()

Builder = Callable[[Model, Filters, sqlite3.Connection], dict[str, Any]]

_ENROLLMENT_FIELDS = ("ano", "nivel", "orientador")


@dataclass(frozen=True)
class Module:
    key: str
    template: str
    title: str
    fields: tuple[str, ...]
    build: Builder
    default_period: str = PERIOD_ALL
    exportable: bool = True


def _quality(model: Model, f: Filters, conn: sqlite3.Connection) -> dict[str, Any]:
    persons = indicators.profile_persons(model, f, use_update=False)
    return {
        "update": indicators.update_distribution(model, persons),
        "dates": indicators.registry_date_comparison(model, f),
        "quality": indicators.quality_counts(conn, model),
    }


MODULES: dict[str, Module] = {
    m.key: m
    for m in (
        Module(
            "painel",
            "painel.html",
            "Painel institucional",
            ("perfil", "atualizacao", "ano", "nivel", "situacao", "orientador", "referencia"),
            lambda m, f, c: {
                "dash": indicators.dashboard(m, f),
                "quality": indicators.quality_counts(c, m),
            },
        ),
        Module(
            "docentes",
            "docentes.html",
            "Docentes",
            ("q", "atualizacao", "ano", "nivel", "situacao", "orientador", "referencia"),
            lambda m, f, _c: {"rows": indicators.faculty_rows(m, f)},
        ),
        Module(
            "estudantes",
            "estudantes.html",
            "Estudantes",
            ("q", "atualizacao", "ano", "nivel", "situacao", "orientador", "referencia"),
            lambda m, f, _c: {"rows": indicators.student_rows(m, f)},
        ),
        Module(
            "orientacoes",
            "orientacoes.html",
            "Orientações",
            (
                "perfil",
                "ori_categoria",
                "ori_situacao",
                "orientador",
                "periodo",
                "ano",
                "nivel",
                "situacao",
                "referencia",
            ),
            lambda m, f, _c: {"view": indicators.supervision_view(m, f)},
            PERIOD_LAST5,
        ),
        Module(
            "formacao",
            "formacao.html",
            "Formação acadêmica",
            (
                "perfil",
                "pesquisador",
                "form_categoria",
                "form_status",
                "periodo",
                "base_ano",
                "top",
            ),
            lambda m, f, _c: {"view": indicators.education_view(m, f)},
        ),
        Module(
            "qualidade",
            "qualidade.html",
            "Cobertura, atualização e qualidade",
            ("perfil", "referencia"),
            _quality,
            exportable=False,
        ),
        Module(
            "producao",
            "producao.html",
            "Produção científica e técnica",
            (
                "perfil",
                "pesquisador",
                "prod_grupo",
                "prod_categoria",
                "periodo",
                "top",
                *_ENROLLMENT_FIELDS,
            ),
            lambda m, f, _c: {"view": research.production_view(m, f)},
            PERIOD_LAST5,
        ),
        Module(
            "colaboracao",
            "colaboracao.html",
            "Colaboração acadêmica (coautoria)",
            (
                "perfil",
                "colab_tipo",
                "min_obras",
                "matriz",
                "prod_grupo",
                "prod_categoria",
                "periodo",
                *_ENROLLMENT_FIELDS,
            ),
            lambda m, f, _c: {"view": research.collaboration_view(m, f)},
            PERIOD_LAST5,
        ),
        Module(
            "projetos",
            "projetos.html",
            "Projetos e financiamento",
            (
                "perfil",
                "pesquisador",
                "proj_natureza",
                "proj_situacao",
                "financiamento",
                "periodo",
                *_ENROLLMENT_FIELDS,
            ),
            lambda m, f, _c: {"view": research.projects_view(m, f)},
            PERIOD_LAST5,
        ),
        Module(
            "atuacao",
            "atuacao.html",
            "Atuação profissional",
            (
                "pesquisador",
                "perfil",
                "instituicao",
                "vinc_tipo",
                "vinc_situacao",
                "periodo",
                "top",
                "referencia",
            ),
            lambda m, f, _c: {"view": trajectory.career_view(m, f)},
            PERIOD_LAST5,
        ),
        Module(
            "eventos",
            "eventos.html",
            "Participação e organização de eventos",
            ("pesquisador", "perfil", "evt_categoria", "evt_forma", "pais", "periodo", "top"),
            lambda m, f, _c: {"view": trajectory.events_view(m, f)},
            PERIOD_LAST5,
        ),
        Module(
            "internacionalizacao",
            "internacionalizacao.html",
            "Internacionalização",
            ("pesquisador", "perfil", "intl_natureza", "pais", "periodo", "top"),
            lambda m, f, _c: {"view": trajectory.international_view(m, f)},
            PERIOD_LAST5,
        ),
        Module(
            "bolsas",
            "bolsas.html",
            "Bolsas acadêmicas",
            ("pesquisador", "perfil", "form_categoria", "bolsa", "periodo", "top"),
            lambda m, f, _c: {"view": trajectory.scholarship_view(m, f)},
            PERIOD_LAST5,
        ),
    )
}
EXPORT_FORMATS = ("csv", "xlsx")


def _options(model: Model) -> dict[str, Any]:
    years = sorted({e.entry_year for e in model.enrollments if e.entry_year is not None})
    return {
        "years": [str(y) for y in years] + [NO_YEAR],
        "levels": LEVELS,
        "situations": SITUATIONS,
        "bands": UPDATE_BANDS,
        "faculty": sorted(
            (p for p in model.persons.values() if p.is_faculty), key=lambda p: p.sort_key
        ),
        "persons": sorted(model.persons.values(), key=lambda p: p.sort_key),
        "periods": [(p, PERIOD_NAMES[p]) for p in PERIODS],
        "chart_sizes": [int(n) for n in CHART_SIZES],
        "year_bases": EDUCATION_YEAR_BASES,
        "education_categories": EDUCATION_CATEGORIES,
        "education_statuses": EDUCATION_STATUSES,
        "supervision_groups": SUPERVISION_GROUPS,
        "production_groups": research.GROUPS,
        "production_categories": sorted(
            {o.category for o in model.production.occurrences}, key=research.category_sort
        ),
        "project_natures": sorted({p.nature for p in model.projects.projects if p.nature}),
        "project_situations": sorted({p.situation for p in model.projects.projects}),
        "institutions": sorted(
            {j.institution for j in model.career.jobs if j.institution}, key=str.casefold
        ),
        "job_kinds": sorted({j.kind for j in model.career.jobs}),
        "job_situations": JOB_SITUATIONS,
        "event_categories": EVENT_PARTICIPATION_TAGS,
        "international_natures": INTERNATIONAL_NATURES,
        # Brasil e "não informado" primeiro; estrangeiros em ordem alfabética.
        "countries": sorted(known_countries(model), key=lambda c: (is_foreign(c), c.casefold())),
        "scholarship_statuses": SCHOLARSHIP_STATUSES,
    }


def _base_context(request: Request, ctx: AnalyticsContext, title: str) -> dict[str, Any]:
    return {
        "version": __version__,
        "title": title,
        "reference": ctx.reference,
        "config": ctx.config,
        "state": "empty",
        "path": request.url.path,
    }


def _render(
    request: Request,
    template: str,
    builder: Builder,
    fields: tuple[str, ...],
    *,
    title: str,
    default_period: str = PERIOD_ALL,
    export_key: str | None = None,
) -> Response:
    settings = request.app.state.settings
    ctx = analytics_context(settings, request.query_params.get("referencia"))
    context = _base_context(request, ctx, title)
    context.update(
        fields=fields,
        filters=parse_filters(request.query_params, None, default_period),
        export_key=export_key,
        query=request.url.query,
    )
    status_code = 200
    with read_connection(settings.database_path) as conn:
        if conn is not None:
            if conn.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION:
                context["state"] = "outdated"
            else:
                model = get_model(conn, settings, ctx)
                f = parse_filters(request.query_params, model, default_period)
                context.update(state="ready", filters=f, options=_options(model), model=model)
                data = builder(model, f, conn)
                status_code = data.pop("_status", 200)
                context.update(data)
    return templates.TemplateResponse(request, template, context, status_code=status_code)


def _page(request: Request, key: str) -> Response:
    m = MODULES[key]
    return _render(
        request,
        m.template,
        m.build,
        m.fields,
        title=m.title,
        default_period=m.default_period,
        export_key=key if m.exportable else None,
    )


@router.get("/painel")
def dashboard_page(request: Request) -> Response:
    return _page(request, "painel")


@router.get("/docentes")
def faculty_list(request: Request) -> Response:
    return _page(request, "docentes")


@router.get("/estudantes")
def student_list(request: Request) -> Response:
    return _page(request, "estudantes")


def _profile(request: Request, raw_id: str, kind: str) -> Response:
    def build(model: Model, f: Filters, conn: sqlite3.Connection) -> dict[str, Any]:
        pid = int(raw_id) if raw_id.isascii() and raw_id.isdigit() and len(raw_id) < 10 else -1
        fn = indicators.faculty_profile if kind == "docente" else indicators.student_profile
        profile = fn(model, pid)
        if profile is None:
            return {"profile": None, "_status": 404}
        return {
            "profile": profile,
            "research": research.person_research(model, pid),
            "trajectory": trajectory.person_trajectory(model, pid),
        }

    template = "docente.html" if kind == "docente" else "estudante.html"
    return _render(request, template, build, ("referencia",), title="Perfil")


@router.get("/docentes/{person_id}")
def faculty_page(request: Request, person_id: str) -> Response:
    return _profile(request, person_id, "docente")


@router.get("/estudantes/{person_id}")
def student_page(request: Request, person_id: str) -> Response:
    return _profile(request, person_id, "discente")


@router.get("/orientacoes")
def supervisions_page(request: Request) -> Response:
    return _page(request, "orientacoes")


@router.get("/formacao")
def education_page(request: Request) -> Response:
    return _page(request, "formacao")


@router.get("/qualidade")
def quality_page(request: Request) -> Response:
    return _page(request, "qualidade")


@router.get("/producao")
def production_page(request: Request) -> Response:
    return _page(request, "producao")


@router.get("/colaboracao")
def collaboration_page(request: Request) -> Response:
    return _page(request, "colaboracao")


@router.get("/projetos")
def projects_page(request: Request) -> Response:
    return _page(request, "projetos")


@router.get("/atuacao")
def career_page(request: Request) -> Response:
    return _page(request, "atuacao")


@router.get("/eventos")
def events_page(request: Request) -> Response:
    return _page(request, "eventos")


@router.get("/internacionalizacao")
def international_page(request: Request) -> Response:
    return _page(request, "internacionalizacao")


@router.get("/bolsas")
def scholarships_page(request: Request) -> Response:
    return _page(request, "bolsas")


# --- INC-05: exportações ----------------------------------------------------------------------


def _unavailable(status: int, message: str) -> Response:
    return Response(message, status_code=status, media_type="text/plain; charset=utf-8")


def _with_model(request: Request, produce: Callable[[Model, sqlite3.Connection], Response]):
    settings = request.app.state.settings
    ctx = analytics_context(settings, request.query_params.get("referencia"))
    with read_connection(settings.database_path) as conn:
        if conn is None:
            return _unavailable(409, "Nenhuma base importada.")
        if conn.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION:
            return _unavailable(409, "Base de versão anterior: reimporte os dados.")
        return produce(get_model(conn, settings, ctx), conn)


def module_dataset(model: Model, conn: sqlite3.Connection, key: str, params) -> exports.Dataset:
    """Mesmo recorte da página: filtros válidos, período padrão do módulo e coleção completa."""
    m = MODULES[key]
    f = parse_filters(params, model, m.default_period)
    data = m.build(model, f, conn)
    return exports.dataset(key, m.title, m.fields, model, f, data)


@router.get("/exportar/{name}")
def export_module(request: Request, name: str) -> Response:
    key, _, fmt = name.rpartition(".")
    module = MODULES.get(key)
    if module is None or not module.exportable or fmt not in EXPORT_FORMATS:
        return _unavailable(404, "Exportação inexistente.")

    def produce(model: Model, conn: sqlite3.Connection) -> Response:
        data = module_dataset(model, conn, key, request.query_params)
        if fmt == "csv":
            table = data.table(request.query_params.get("tabela"))
            return exports.csv_response(table, f"{key}-{table.key}")
        return exports.xlsx_response([data], key, model)

    return _with_model(request, produce)


@router.get("/relatorio.xlsx")
def consolidated_report(request: Request) -> Response:
    """Relatório institucional: um conjunto de planilhas por módulo, mesmos filtros comuns."""

    def produce(model: Model, conn: sqlite3.Connection) -> Response:
        datasets = [
            module_dataset(model, conn, key, request.query_params)
            for key, m in MODULES.items()
            if m.exportable
        ]
        return exports.xlsx_response(datasets, "relatorio-institucional", model, consolidated=True)

    return _with_model(request, produce)
