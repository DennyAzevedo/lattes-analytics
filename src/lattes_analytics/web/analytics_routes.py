"""Rotas do INC-02 a INC-04: painel, perfis, orientações, formação, qualidade, produção,
colaboração, projetos, atuação profissional, eventos, internacionalização e bolsas.

Somente leitura. Parâmetros são validados em `parse_filters`; regras ficam em `analytics/`.
"""

from __future__ import annotations

import logging
import sqlite3
from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import Response

from lattes_analytics import __version__
from lattes_analytics.analytics import indicators, research, trajectory
from lattes_analytics.analytics.career import JOB_SITUATIONS, is_foreign
from lattes_analytics.analytics.filters import (
    INTERNATIONAL_NATURES,
    NO_YEAR,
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
from lattes_analytics.analytics.service import analytics_context, get_model
from lattes_analytics.database.connection import SCHEMA_VERSION, read_connection
from lattes_analytics.ingestion.xml_parser import EVENT_PARTICIPATION_TAGS, SUPERVISION_GROUPS
from lattes_analytics.web.routes import templates

logger = logging.getLogger(__name__)
router = APIRouter()

Builder = Callable[[Model, Filters, sqlite3.Connection], dict[str, Any]]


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


def _render(
    request: Request,
    template: str,
    builder: Builder,
    fields: tuple[str, ...],
    *,
    title: str,
) -> Response:
    settings = request.app.state.settings
    ctx = analytics_context(settings, request.query_params.get("referencia"))
    context: dict[str, Any] = {
        "version": __version__,
        "title": title,
        "reference": ctx.reference,
        "config": ctx.config,
        "fields": fields,
        "state": "empty",
        "filters": parse_filters(request.query_params, None),
        "path": request.url.path,
    }
    status_code = 200
    with read_connection(settings.database_path) as conn:
        if conn is not None:
            if conn.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION:
                context["state"] = "outdated"
            else:
                model = get_model(conn, settings, ctx)
                f = parse_filters(request.query_params, model)
                context.update(state="ready", filters=f, options=_options(model), model=model)
                data = builder(model, f, conn)
                status_code = data.pop("_status", 200)
                context.update(data)
    return templates.TemplateResponse(request, template, context, status_code=status_code)


@router.get("/painel")
def dashboard_page(request: Request) -> Response:
    def build(model: Model, f: Filters, conn: sqlite3.Connection) -> dict[str, Any]:
        return {
            "dash": indicators.dashboard(model, f),
            "quality": indicators.quality_counts(conn, model),
        }

    return _render(
        request,
        "painel.html",
        build,
        ("perfil", "atualizacao", "ano", "nivel", "situacao", "orientador", "referencia"),
        title="Painel institucional",
    )


@router.get("/docentes")
def faculty_list(request: Request) -> Response:
    return _render(
        request,
        "docentes.html",
        lambda m, f, _c: {"rows": indicators.faculty_rows(m, f)},
        ("q", "atualizacao", "ano", "nivel", "situacao", "orientador", "referencia"),
        title="Docentes",
    )


@router.get("/estudantes")
def student_list(request: Request) -> Response:
    return _render(
        request,
        "estudantes.html",
        lambda m, f, _c: {"rows": indicators.student_rows(m, f)},
        ("q", "atualizacao", "ano", "nivel", "situacao", "orientador", "referencia"),
        title="Estudantes",
    )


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
    return _render(
        request,
        "orientacoes.html",
        lambda m, f, _c: {"view": indicators.supervision_view(m, f)},
        (
            "perfil",
            "ori_categoria",
            "ori_situacao",
            "orientador",
            "ano",
            "nivel",
            "situacao",
            "referencia",
        ),
        title="Orientações",
    )


@router.get("/formacao")
def education_page(request: Request) -> Response:
    return _render(
        request,
        "formacao.html",
        lambda m, f, _c: {"view": indicators.education_view(m, f)},
        ("perfil", "form_categoria", "form_status"),
        title="Formação acadêmica",
    )


@router.get("/qualidade")
def quality_page(request: Request) -> Response:
    def build(model: Model, f: Filters, conn: sqlite3.Connection) -> dict[str, Any]:
        persons = indicators.profile_persons(model, f, use_update=False)
        return {
            "update": indicators.update_distribution(model, persons),
            "dates": indicators.registry_date_comparison(model, f),
            "quality": indicators.quality_counts(conn, model),
        }

    return _render(
        request,
        "qualidade.html",
        build,
        ("perfil", "referencia"),
        title="Cobertura, atualização e qualidade",
    )


# --- INC-03 -----------------------------------------------------------------------------------

_ENROLLMENT_FIELDS = ("ano", "nivel", "orientador")


@router.get("/producao")
def production_page(request: Request) -> Response:
    return _render(
        request,
        "producao.html",
        lambda m, f, _c: {"view": research.production_view(m, f)},
        (
            "perfil",
            "prod_grupo",
            "prod_categoria",
            "periodo",
            *_ENROLLMENT_FIELDS,
        ),
        title="Produção científica e técnica",
    )


@router.get("/colaboracao")
def collaboration_page(request: Request) -> Response:
    return _render(
        request,
        "colaboracao.html",
        lambda m, f, _c: {"view": research.collaboration_view(m, f)},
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
        title="Colaboração acadêmica (coautoria)",
    )


@router.get("/projetos")
def projects_page(request: Request) -> Response:
    return _render(
        request,
        "projetos.html",
        lambda m, f, _c: {"view": research.projects_view(m, f)},
        (
            "perfil",
            "proj_natureza",
            "proj_situacao",
            "financiamento",
            "periodo",
            *_ENROLLMENT_FIELDS,
        ),
        title="Projetos e financiamento",
    )


# --- INC-04 -----------------------------------------------------------------------------------


@router.get("/atuacao")
def career_page(request: Request) -> Response:
    return _render(
        request,
        "atuacao.html",
        lambda m, f, _c: {"view": trajectory.career_view(m, f)},
        ("q", "perfil", "instituicao", "vinc_tipo", "vinc_situacao", "periodo", "referencia"),
        title="Atuação profissional",
    )


@router.get("/eventos")
def events_page(request: Request) -> Response:
    return _render(
        request,
        "eventos.html",
        lambda m, f, _c: {"view": trajectory.events_view(m, f)},
        ("q", "perfil", "evt_categoria", "evt_forma", "pais", "periodo"),
        title="Participação e organização de eventos",
    )


@router.get("/internacionalizacao")
def international_page(request: Request) -> Response:
    return _render(
        request,
        "internacionalizacao.html",
        lambda m, f, _c: {"view": trajectory.international_view(m, f)},
        ("q", "perfil", "intl_natureza", "pais", "periodo"),
        title="Internacionalização",
    )


@router.get("/bolsas")
def scholarships_page(request: Request) -> Response:
    return _render(
        request,
        "bolsas.html",
        lambda m, f, _c: {"view": trajectory.scholarship_view(m, f)},
        ("q", "perfil", "form_categoria", "bolsa", "periodo"),
        title="Bolsas acadêmicas",
    )
