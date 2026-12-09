"""Rotas do INC-02: painel, perfis, orientações, formação e qualidade/atualização.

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
from lattes_analytics.analytics import indicators
from lattes_analytics.analytics.filters import NO_YEAR, Filters, parse_filters
from lattes_analytics.analytics.model import (
    EDUCATION_CATEGORIES,
    EDUCATION_STATUSES,
    LEVELS,
    OTHER_EDUCATION,
    SITUATIONS,
    UPDATE_BANDS,
    Model,
)
from lattes_analytics.analytics.service import analytics_context, get_model
from lattes_analytics.database.connection import SCHEMA_VERSION, read_connection
from lattes_analytics.ingestion.xml_parser import SUPERVISION_GROUPS
from lattes_analytics.web.labels import label
from lattes_analytics.web.routes import templates

logger = logging.getLogger(__name__)
router = APIRouter()
templates.env.globals["label"] = label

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
        "education_categories": (*EDUCATION_CATEGORIES, OTHER_EDUCATION),
        "education_statuses": EDUCATION_STATUSES,
        "supervision_groups": SUPERVISION_GROUPS,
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
        return {"profile": profile}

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
