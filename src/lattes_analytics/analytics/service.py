"""Obtenção do modelo analítico com cache por versão do banco, data de referência e configuração.

Um único worker: cache de uma entrada, protegido por lock. A troca atômica do banco altera
inode/mtime, invalidando o cache sem reimportação de nada.
"""

from __future__ import annotations

import sqlite3
import threading
from dataclasses import dataclass

from lattes_analytics.analytics.context import (
    InstitutionConfig,
    ReferenceDate,
    load_institution_config,
    resolve_reference_date,
)
from lattes_analytics.analytics.model import Model, build_model
from lattes_analytics.config import Settings

_lock = threading.Lock()
_cache: dict[tuple[object, ...], Model] = {}


@dataclass(frozen=True)
class AnalyticsContext:
    reference: ReferenceDate
    config: InstitutionConfig


def analytics_context(settings: Settings, reference_query: str | None) -> AnalyticsContext:
    return AnalyticsContext(
        resolve_reference_date(reference_query, settings.reference_date),
        load_institution_config(
            settings.institution_config_path,
            allow_default=settings.institution_config_file is None,
        ),
    )


def get_model(conn: sqlite3.Connection, settings: Settings, ctx: AnalyticsContext) -> Model:
    stat = settings.database_path.stat()
    key = (
        str(settings.database_path),
        stat.st_ino,
        stat.st_mtime_ns,
        stat.st_size,
        ctx.reference.value,
        ctx.config.fingerprint,
        ctx.config.status,
    )
    with _lock:
        cached = _cache.get(key)
        if cached is not None:
            return cached
        model = build_model(conn, ctx.config, ctx.reference.value)
        _cache.clear()
        _cache[key] = model
        return model
