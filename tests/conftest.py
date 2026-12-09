"""Fixtures compartilhadas: somente dados sintéticos em diretórios temporários."""

from __future__ import annotations

from pathlib import Path

import pytest

from fixtures.synthetic import CV, write_dataset
from lattes_analytics.config import Settings


@pytest.fixture
def data_dir(tmp_path: Path) -> Path:
    return tmp_path / "data"


@pytest.fixture
def dataset(data_dir: Path) -> tuple[Settings, list[CV]]:
    curricula = write_dataset(data_dir)
    return Settings.from_data_dir(data_dir), curricula
