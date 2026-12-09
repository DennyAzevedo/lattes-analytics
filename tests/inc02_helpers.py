"""Auxiliares dos testes do INC-02 (somente dados sintéticos)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient

from fixtures.inc02 import REFERENCE
from lattes_analytics.analytics.context import load_institution_config
from lattes_analytics.analytics.filters import Filters, parse_filters
from lattes_analytics.analytics.model import Model, build_model
from lattes_analytics.config import Settings
from lattes_analytics.database.connection import read_connection
from lattes_analytics.ingestion.importer import run_import
from lattes_analytics.main import create_app


def settings_for(data_dir: Path, reference: str | None = REFERENCE) -> Settings:
    return Settings.from_data_dir(data_dir, reference_date=reference)


def imported(data_dir: Path, reference: str | None = REFERENCE) -> Settings:
    settings = settings_for(data_dir, reference)
    result = run_import(settings)
    assert result.status == "success", result.message
    return settings


def model_for(settings: Settings, reference: str = REFERENCE) -> Model:
    with read_connection(settings.database_path) as conn:
        assert conn is not None
        return build_model(
            conn,
            load_institution_config(settings.institution_config_path),
            date.fromisoformat(reference),
        )


def filters(model: Model | None, **params: str) -> Filters:
    return parse_filters(params, model)


def client(settings: Settings) -> TestClient:
    return TestClient(create_app(settings), base_url="http://127.0.0.1:8081")


def person_id(model: Model, lattes_id: str) -> int:
    return next(p.id for p in model.persons.values() if p.lattes_id == lattes_id)
