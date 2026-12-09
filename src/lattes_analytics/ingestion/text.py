"""Normalização textual determinística (sem correção de conteúdo)."""

from __future__ import annotations

import re
import unicodedata

_NON_ALNUM = re.compile(r"[\W_]+", re.UNICODE)
_HONORIFICS = frozenset(
    {"prof", "profa", "professor", "professora", "dr", "dra", "doutor", "doutora"}
)

REPLACEMENT_CHAR = "�"


def normalize_text(value: str | None) -> str:
    """Unicode NFKD, remoção de diacríticos, casefold, pontuação e espaços redundantes."""
    if not value:
        return ""
    decomposed = unicodedata.normalize("NFKD", value)
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return _NON_ALNUM.sub(" ", stripped.casefold()).strip()


def normalize_person_name(value: str | None) -> str:
    """Normaliza nome e remove apenas pronomes de tratamento iniciais (ex.: Prof. Dr.)."""
    tokens = normalize_text(value).split()
    while tokens and tokens[0] in _HONORIFICS:
        tokens.pop(0)
    return " ".join(tokens)


def clean(value: str | None) -> str | None:
    """Remove espaços externos; string vazia vira None (ausente, não zero)."""
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


def has_replacement_char(value: str | None) -> bool:
    return bool(value) and REPLACEMENT_CHAR in value  # type: ignore[operator]
