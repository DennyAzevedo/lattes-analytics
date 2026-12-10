"""Configuração institucional explícita e data de referência (INC-02).

As regras do domínio não codificam instituições: os nomes autorizados vêm da configuração.
INC-05: sem arquivo no local padrão (input/instituicao.json), vale a configuração institucional
padrão da entrega (UNIFESP, PPG-PIT), sem exigir que o usuário crie arquivos. Um arquivo
fornecido (no local padrão ou via LATTES_INSTITUTION_CONFIG_FILE) substitui o padrão; se for
inválido, ou se o caminho explicitamente configurado não existir, o aviso é exibido e as
classificações que dependem da configuração ficam indeterminadas (nunca há recuo silencioso).

Formato (todas as chaves opcionais, exceto ``institution.official_name``)::

    {"institution": {"official_name": "Universidade X", "acronym": "UX", "aliases": ["UX"]},
     "program": {"name": "Programa de Pós-Graduação em Y", "acronym": "PPG-Y"},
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

DEFAULT_INSTITUTION: dict[str, object] = {
    "institution": {
        "official_name": "Universidade Federal de São Paulo",
        "acronym": "UNIFESP",
        "aliases": ["UNIFESP"],
    },
    "program": {
        "name": "Programa de Pós-Graduação em Inovação Tecnológica",
        "acronym": "PPG-PIT",
    },
}


@dataclass(frozen=True)
class InstitutionConfig:
    official_name: str | None = None
    institution_names: frozenset[str] = frozenset()  # normalizados (oficial + aliases)
    course_aliases: dict[str, frozenset[str]] = field(default_factory=dict)
    status: str = "missing"  # missing | invalid | loaded
    message: str = "Configuração institucional ausente."
    fingerprint: str = ""
    acronym: str | None = None
    program_name: str | None = None
    program_acronym: str | None = None
    source: str = "arquivo"  # arquivo | padrão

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


def _optional_text(section: object, key: str) -> str | None:
    if section is None:
        return None
    if not isinstance(section, dict):
        raise ValueError("seção deve ser objeto")
    value = section.get(key)
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"'{key}' deve ser texto")
    return value.strip() or None


def parse_institution_config(data: object, origin: str, fingerprint: str) -> InstitutionConfig:
    """Valida o conteúdo; levanta ValueError com mensagem compreensível."""
    inst = data.get("institution") if isinstance(data, dict) else None
    if not isinstance(inst, dict):
        raise ValueError("chave 'institution' ausente")
    official = inst.get("official_name")
    if not isinstance(official, str) or not normalize_text(official):
        raise ValueError("'institution.official_name' ausente")
    acronym = _optional_text(inst, "acronym")
    names = [official, *_names(inst.get("aliases", [])), *([acronym] if acronym else [])]
    if any(REPLACEMENT_CHAR in n for n in names):
        raise ValueError("nome com U+FFFD")
    courses_raw = data.get("courses", {})  # type: ignore[union-attr]
    if not isinstance(courses_raw, dict):
        raise ValueError("'courses' deve ser objeto")
    courses = {
        normalize_text(k): frozenset(normalize_text(a) for a in _names(v) if normalize_text(a))
        for k, v in courses_raw.items()
        if normalize_text(k)
    }
    program = data.get("program")  # type: ignore[union-attr]
    return InstitutionConfig(
        official_name=official.strip(),
        institution_names=frozenset(normalize_text(n) for n in names if normalize_text(n)),
        course_aliases=courses,
        status="loaded",
        message=origin,
        fingerprint=fingerprint,
        acronym=acronym,
        program_name=_optional_text(program, "name"),
        program_acronym=_optional_text(program, "acronym"),
    )


def default_institution_config() -> InstitutionConfig:
    raw = json.dumps(DEFAULT_INSTITUTION, sort_keys=True).encode()
    config = parse_institution_config(
        DEFAULT_INSTITUTION,
        "Configuração institucional padrão em uso (UNIFESP).",
        "padrao:" + hashlib.sha256(raw).hexdigest(),
    )
    return InstitutionConfig(**{**config.__dict__, "source": "padrão"})


def load_institution_config(path: Path, *, allow_default: bool = True) -> InstitutionConfig:
    """Arquivo fornecido > configuração padrão (somente se o arquivo não foi exigido)."""
    if not path.is_file():
        if allow_default:
            return default_institution_config()
        return InstitutionConfig(message=f"Configuração institucional ausente ({path.name}).")
    raw = path.read_bytes()
    fingerprint = hashlib.sha256(raw).hexdigest()
    try:
        data = json.loads(raw.decode("utf-8-sig"))
        return parse_institution_config(
            data, f"Configuração institucional carregada ({path.name}).", fingerprint
        )
    except (ValueError, UnicodeDecodeError, AttributeError) as exc:
        return InstitutionConfig(
            status="invalid",
            message=f"Configuração institucional inválida ({path.name}): {exc}",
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
