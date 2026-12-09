"""Validação de identificadores Lattes (RN-01): exatamente 16 dígitos ASCII, sempre TEXT."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

_PLAIN = re.compile(r"[0-9]{16}")
_URL = re.compile(r"(?:https?://)?(?:www\.)?lattes\.cnpq\.br/([0-9]{16})/?", re.IGNORECASE)

IdStatus = Literal["valid", "invalid", "missing"]


@dataclass(frozen=True)
class LattesId:
    value: str | None
    status: IdStatus
    method: str | None = None  # "plain" ou "url"


def is_valid_lattes_id(value: str | None) -> bool:
    return value is not None and _PLAIN.fullmatch(value) is not None


def parse_lattes_id(raw: str | None) -> LattesId:
    """Aceita 16 dígitos ou a URL canônica lattes.cnpq.br/<16 dígitos>. Não corrige valores."""
    if raw is None or not raw.strip():
        return LattesId(None, "missing")
    candidate = raw.strip()
    if _PLAIN.fullmatch(candidate):
        return LattesId(candidate, "valid", "plain")
    match = _URL.fullmatch(candidate)
    if match:
        return LattesId(match.group(1), "valid", "url")
    return LattesId(None, "invalid")
