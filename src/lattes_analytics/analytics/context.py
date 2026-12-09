"""Configuração institucional explícita e data de referência (INC-02).

Nenhuma instituição ou curso é codificado no domínio: nomes autorizados vêm de um JSON
fornecido pelo operador. Sem configuração suficiente, as classificações que dependem dela
ficam indeterminadas.

Formato (todas as chaves opcionais, exceto ``institution.official_name``)::

    {"institution": {"official_name": "Universidade X", "aliases": ["UX"]},
     "courses": {"Nome do curso no CSV": ["Alias autorizado no Lattes"]}}
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from lattes_analytics.ingestion.text import REPLACEMENT_CHAR, normalize_text

_ISO_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


@dataclass(frozen=True)
class InstitutionConfig:
    official_name: str | None = None
    institution_names: frozenset[str] = frozenset()  # normalizados (oficial + aliases)
    course_aliases: dict[str, frozenset[str]] = field(default_factory=dict)
    status: str = "missing"  # missing | invalid | loaded
    message: str = "Configuração institucional ausente."
    fingerprint: str = ""

    @property
    def loaded(self) -> bool:
        return self.status == "loaded"

    def institution_matches(self, name: str | None) -> bool:
        normalized = normalize_text(name)
        return bool(normalized) and normalized in self.institution_names

    def course_matches(self, declared: str | None, institutional: str | None) -> bool:
        """Comparação exata normalizada com o curso do CSV ou alias autorizado para ele."""
        target, value = normalize_text(institutional), normalize_text(declared)
        if not target or not value:
            return False
        return value == target or value in self.course_aliases.get(target, frozenset())


def _names(values: object) -> list[str]:
    if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
        raise ValueError("aliases devem ser lista de textos")
    return values


def load_institution_config(path: Path) -> InstitutionConfig:
    if not path.is_file():
        return InstitutionConfig(message=f"Configuração institucional ausente ({path.name}).")
    raw = path.read_bytes()
    fingerprint = hashlib.sha256(raw).hexdigest()
    try:
        data = json.loads(raw.decode("utf-8-sig"))
        inst = data.get("institution") if isinstance(data, dict) else None
        if not isinstance(inst, dict):
            raise ValueError("chave 'institution' ausente")
        official = inst.get("official_name")
        if not isinstance(official, str) or not normalize_text(official):
            raise ValueError("'institution.official_name' ausente")
        names = [official, *_names(inst.get("aliases", []))]
        if any(REPLACEMENT_CHAR in n for n in names):
            raise ValueError("nome com U+FFFD")
        courses_raw = data.get("courses", {})
        if not isinstance(courses_raw, dict):
            raise ValueError("'courses' deve ser objeto")
        courses = {
            normalize_text(k): frozenset(normalize_text(a) for a in _names(v) if normalize_text(a))
            for k, v in courses_raw.items()
            if normalize_text(k)
        }
    except (ValueError, UnicodeDecodeError, AttributeError) as exc:
        return InstitutionConfig(
            status="invalid",
            message=f"Configuração institucional inválida ({path.name}): {exc}",
            fingerprint=fingerprint,
        )
    return InstitutionConfig(
        official_name=official.strip(),
        institution_names=frozenset(normalize_text(n) for n in names if normalize_text(n)),
        course_aliases=courses,
        status="loaded",
        message=f"Configuração institucional carregada ({path.name}).",
        fingerprint=fingerprint,
    )


def parse_reference_date(raw: str | None) -> date | None:
    """Data ISO estrita YYYY-MM-DD; qualquer outro valor é inválido (None)."""
    if raw is None or not _ISO_DATE.fullmatch(raw.strip()):
        return None
    try:
        return date.fromisoformat(raw.strip())
    except ValueError:
        return None


@dataclass(frozen=True)
class ReferenceDate:
    value: date
    source: str  # parametro | ambiente | data corrente
    warning: str | None = None


def resolve_reference_date(
    query_value: str | None, configured: str | None, today: date | None = None
) -> ReferenceDate:
    """Prioridade: parâmetro da página > LATTES_REFERENCE_DATE > data corrente local."""
    warning = None
    if query_value:
        parsed = parse_reference_date(query_value)
        if parsed:
            return ReferenceDate(parsed, "parâmetro da página")
        warning = "Data de referência inválida ignorada (use AAAA-MM-DD)."
    if configured:
        parsed = parse_reference_date(configured)
        if parsed:
            return ReferenceDate(parsed, "LATTES_REFERENCE_DATE", warning)
        warning = "LATTES_REFERENCE_DATE inválida; usada a data corrente."
    return ReferenceDate(today or date.today(), "data corrente local", warning)
