"""Problemas de qualidade registrados durante a importação (sem PII desnecessária)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

Severity = Literal["info", "warning", "error"]


@dataclass(frozen=True)
class Issue:
    source: str  # ex.: "csv:estudantes", "xml"
    reference: str | None  # arquivo[:linha[:coluna]] ou referência XML
    category: str
    severity: Severity
    description: str
