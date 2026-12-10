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


# --- DOI (INC-03): somente normalização sintática; nenhuma consulta externa -------------------

_DOI = re.compile(r"10\.[0-9]{4,9}/\S+")
_DOI_PREFIXES = (
    "https://doi.org/",
    "http://doi.org/",
    "https://dx.doi.org/",
    "http://dx.doi.org/",
    "doi.org/",
    "doi:",
)


def normalize_doi(raw: str | None) -> str | None:
    """DOI válido normalizado (minúsculas, sem prefixo de resolvedor) ou None.

    O valor original é preservado à parte; valores fora do padrão `10.<registrante>/<sufixo>`
    são inválidos e nunca usados como evidência de identidade.
    """
    if raw is None:
        return None
    value = raw.strip().casefold()
    for prefix in _DOI_PREFIXES:
        if value.startswith(prefix):
            value = value[len(prefix) :].strip()
            break
    return value if _DOI.fullmatch(value) else None
