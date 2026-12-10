"""Rotas HTTP. Lógica de importação e SQL ficam nos módulos de ingestão/relatório."""

from __future__ import annotations

import logging
import threading
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from fastapi import APIRouter, Query, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates

from lattes_analytics import __version__
from lattes_analytics.config import Settings
from lattes_analytics.database.connection import SCHEMA_VERSION, read_connection
from lattes_analytics.ingestion.importer import is_import_running, read_last_attempt, run_import
from lattes_analytics.reporting.summary import collect_summary, latest_run
from lattes_analytics.web.charts import chart_spec
from lattes_analytics.web.labels import format_number, label
from lattes_analytics.web.pagination import PROFILE_PAGE_SIZE, page_for, paginate

logger = logging.getLogger(__name__)
templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))
templates.env.globals.update(
    label=label, paginate=paginate, chart_spec=chart_spec, PROFILE_PAGE=PROFILE_PAGE_SIZE
)
templates.env.filters["num"] = format_number
router = APIRouter()
_ISSUES_COUNT_SQL = (
    "SELECT COUNT(*) FROM import_issues "
    "WHERE (? IS NULL OR severity = ?) AND (? IS NULL OR category = ?)"
)
_ISSUES_SQL = (
    "SELECT severity, category, source, reference, description FROM import_issues "
    "WHERE (? IS NULL OR severity = ?) AND (? IS NULL OR category = ?) "
    "ORDER BY CASE severity WHEN 'error' THEN 0 WHEN 'warning' THEN 1 ELSE 2 END, category, id "
    "LIMIT ? OFFSET ?"
)
_SEVERITIES = ("error", "warning", "info")
_ISSUES_DISTRIBUTION_SQL = (
    "SELECT category, severity, COUNT(*) FROM import_issues GROUP BY category, severity"
)


def _issue_distribution(conn: Any) -> list[dict[str, Any]]:
    """Problemas por categoria e gravidade (toda a última importação, sem filtros)."""
    rows: dict[str, dict[str, Any]] = {}
    for category, severity, count in conn.execute(_ISSUES_DISTRIBUTION_SQL):
        row = rows.setdefault(
            category, {"key": category, "count": 0, **dict.fromkeys(_SEVERITIES, 0)}
        )
        if severity in _SEVERITIES:
            row[severity] += count
        row["count"] += count
    return sorted(rows.values(), key=lambda r: (-r["count"], r["key"]))


STATUS_LABELS = {
    "imported": "Importado",
    "parse_error": "XML malformado/ilegível",
    "invalid_root": "Raiz inválida",
    "invalid_internal_id": "ID interno inválido",
    "id_mismatch": "ID do arquivo diverge do interno",
    "duplicate_file": "Arquivo repetido",
    "duplicate_id": "ID interno repetido",
    "orphan": "Sem correspondência no cadastro",
}


def _settings(request: Request) -> Settings:
    return request.app.state.settings


def _same_origin(request: Request) -> bool:
    """Mitigação simples de CSRF para a única ação de escrita (disparo de importação).

    Recusa apenas sinais explícitos de outro site. Com `Referrer-Policy: no-referrer`
    os navegadores enviam `Origin: null` e nenhum Referer no POST do próprio formulário
    (DEF-CLAUDE-01); esse caso é aceito.
    """
    if request.headers.get("sec-fetch-site") == "cross-site":
        return False
    origin = request.headers.get("origin")
    if not origin or origin == "null":
        return True  # formulário local com no-referrer ou cliente não-navegador
    return urlsplit(origin).netloc == request.headers.get("host", "")


def _status_payload(settings: Settings) -> dict[str, Any]:
    return {"running": is_import_running(settings), "last_attempt": read_last_attempt(settings)}


@router.get("/health")
def health(request: Request) -> JSONResponse:
    settings = _settings(request)
    try:
        with read_connection(settings.database_path) as conn:
            if conn is None:
                database = "empty"
            else:
                conn.execute("SELECT 1").fetchone()
                database = "ready"
    except Exception:
        logger.exception("Falha ao verificar o banco")
        return JSONResponse({"status": "error", "database": "unavailable"}, status_code=503)
    return JSONResponse(
        {
            "status": "ok",
            "version": __version__,
            "schema_version": SCHEMA_VERSION,
            "database": database,
        }
    )


@router.get("/")
def index(request: Request, importacao: str | None = None) -> Response:
    settings = _settings(request)
    context: dict[str, Any] = {
        "version": __version__,
        "import_enabled": settings.web_import_enabled,
        "flash": importacao,
        "status_labels": STATUS_LABELS,
        **_status_payload(settings),
    }
    with read_connection(settings.database_path) as conn:
        if conn is not None:
            context["run"] = latest_run(conn)
            context["summary"] = collect_summary(conn)
    return templates.TemplateResponse(request, "index.html", context)


@router.get("/importacao/problemas")
def issues(
    request: Request,
    severidade: str | None = Query(default=None),
    categoria: str | None = Query(default=None, max_length=80),
) -> Response:
    settings = _settings(request)
    severity = severidade if severidade in _SEVERITIES else None
    page = page_for(request.query_params, "problemas", 0)
    categories: list[str] = []
    distribution: list[dict[str, Any]] = []
    with read_connection(settings.database_path) as conn:
        if conn is not None:
            distribution = _issue_distribution(conn)
            params = (severity, severity, categoria or None, categoria or None)
            total = conn.execute(_ISSUES_COUNT_SQL, params).fetchone()[0]
            page = page_for(request.query_params, "problemas", total)
            page.items = conn.execute(_ISSUES_SQL, (*params, page.per_page, page.offset)).fetchall()
            categories = [
                r[0]
                for r in conn.execute(
                    "SELECT DISTINCT category FROM import_issues ORDER BY category"
                )
            ]
    return templates.TemplateResponse(
        request,
        "issues.html",
        {
            "version": __version__,
            "page": page,
            "severity": severity,
            "category": categoria,
            "categories": categories,
            "severities": _SEVERITIES,
            "distribution": distribution,
            "has_database": settings.database_path.is_file(),
        },
    )


@router.get("/api/importacao/status")
def import_status(request: Request) -> JSONResponse:
    return JSONResponse(_status_payload(_settings(request)))


@router.post("/importacao")
def trigger_import(request: Request) -> Response:
    settings = _settings(request)
    if not settings.web_import_enabled:
        return JSONResponse({"detail": "Importação pela interface desabilitada."}, status_code=403)
    if not _same_origin(request):
        return JSONResponse({"detail": "Origem não permitida."}, status_code=403)
    if is_import_running(settings):
        return RedirectResponse("/?importacao=em-andamento", status_code=303)
    # Uma thread por disparo; o lock de arquivo garante exclusão mútua real.
    threading.Thread(
        target=run_import, args=(settings, "web"), daemon=True, name="lattes-import"
    ).start()
    return RedirectResponse("/?importacao=iniciada", status_code=303)
