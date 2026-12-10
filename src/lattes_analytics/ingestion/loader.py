"""Gravação dos registros extraídos no banco em construção (SQL parametrizado)."""

from __future__ import annotations

import json
import re
import sqlite3
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from lattes_analytics.ingestion.csv_sources import CsvTable
from lattes_analytics.ingestion.ids import is_valid_lattes_id, parse_lattes_id
from lattes_analytics.ingestion.issues import Issue
from lattes_analytics.ingestion.text import normalize_person_name, normalize_text
from lattes_analytics.ingestion.xml_parser import ParsedCurriculum

_YEAR = re.compile(r"(?<!\d)(19\d{2}|20\d{2})(?!\d)")


def normalize_level(raw: str | None) -> str | None:
    """Nível do vínculo discente (valor original preservado em level_raw).

    MESTRADO e DOUTORADO sem modalidade explícita permanecem sem modalidade; não se infere
    modalidade. Valores não reconhecidos ficam 'OUTRO'.
    """
    value = normalize_text(raw)
    if not value:
        return None
    if "pos" in value.split() and "doutor" in value:
        return "POS_DOUTORADO"
    if value in {"d", "dr", "dout"} or "doutor" in value:
        return "DOUTORADO_PROFISSIONAL" if "profission" in value else "DOUTORADO"
    if value in {"m", "me", "mest"} or "mestr" in value:
        if "profission" in value:
            return "MESTRADO_PROFISSIONAL"
        return "MESTRADO_ACADEMICO" if "academ" in value else "MESTRADO"
    return "OUTRO"


_DATE_FORMATS = ("%d/%m/%Y", "%Y-%m-%d", "%d%m%Y", "%d-%m-%Y", "%d.%m.%Y")


def parse_registry_date(raw: str | None) -> str | None:
    """Data cadastral do CSV -> ISO YYYY-MM-DD; formatos explícitos, hora ignorada."""
    if not raw:
        return None
    token = raw.strip().split()[0] if raw.strip() else ""
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(token, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def extract_year(raw: str | None) -> int | None:
    """Ano de ingresso somente quando há exatamente um ano plausível no texto."""
    if not raw:
        return None
    years = set(_YEAR.findall(raw))
    return int(years.pop()) if len(years) == 1 else None


def _insert(conn: sqlite3.Connection, table: str, row: dict[str, Any]) -> int:
    columns = ", ".join(row)
    placeholders = ", ".join("?" for _ in row)
    # Tabela e colunas vêm de constantes do código; valores são sempre parâmetros.
    cursor = conn.execute(
        f"INSERT INTO {table} ({columns}) VALUES ({placeholders})",  # noqa: S608
        tuple(row.values()),
    )
    return int(cursor.lastrowid)  # type: ignore[arg-type]


@dataclass
class Registry:
    """Pessoas do cadastro (CSVs) e índices para associação inequívoca."""

    by_lattes_id: dict[str, int] = field(default_factory=dict)
    faculty_by_name: dict[str, list[int]] = field(default_factory=lambda: defaultdict(list))
    faculty_by_code: dict[str, list[int]] = field(default_factory=lambda: defaultdict(list))
    faculty_lattes: dict[str, int] = field(default_factory=dict)


class Loader:
    def __init__(self, conn: sqlite3.Connection, run_id: int) -> None:
        self.conn = conn
        self.run_id = run_id
        self.registry = Registry()
        self._keys: dict[tuple[str, ...], int] = {}
        self._names: dict[int, str] = {}
        self._institutions: dict[str, int] = {}
        self._events: dict[tuple[Any, ...], int] = {}
        self.issue_count = 0

    # -- problemas ---------------------------------------------------------------------------
    def add_issue(self, issue: Issue) -> None:
        _insert(
            self.conn,
            "import_issues",
            {
                "import_run_id": self.run_id,
                "source": issue.source,
                "reference": issue.reference,
                "category": issue.category,
                "severity": issue.severity,
                "description": issue.description,
            },
        )
        self.issue_count += 1

    # -- cadastro ----------------------------------------------------------------------------
    def _researcher(
        self, table: CsvTable, line: int, values: dict[str, str | None], role: str
    ) -> int:
        lattes = parse_lattes_id(values.get("lattes_id"))
        name = values.get("name")
        ref = f"{table.file_name}:{line}"
        if lattes.status == "valid":
            key: tuple[str, ...] = ("id", lattes.value or "")
        else:
            category = "invalid_lattes_id" if lattes.status == "invalid" else "missing_lattes_id"
            self.add_issue(
                Issue(
                    f"csv:{table.key}",
                    ref,
                    category,
                    "warning",
                    "ID Lattes ausente ou inválido (exige 16 dígitos); registro mantido "
                    "sem identificador Lattes.",
                )
            )
            key = ("raw", normalize_text(values.get("lattes_id")), normalize_person_name(name))

        flag = "is_faculty" if role == "faculty" else "is_student"
        if key in self._keys:
            rid = self._keys[key]
            if name and normalize_person_name(name) != normalize_person_name(self._names.get(rid)):
                self.add_issue(
                    Issue(
                        f"csv:{table.key}",
                        ref,
                        "registry_name_divergence",
                        "warning",
                        "Mesmo ID Lattes com nome divergente entre registros cadastrais.",
                    )
                )
            self.conn.execute(f"UPDATE researchers SET {flag} = 1 WHERE id = ?", (rid,))  # noqa: S608
            return rid

        rid = _insert(
            self.conn,
            "researchers",
            {
                "lattes_id": lattes.value,
                "lattes_id_status": lattes.status,
                "name": name,
                "name_normalized": normalize_person_name(name) or None,
                flag: 1,
            },
        )
        self._keys[key] = rid
        self._names[rid] = name or ""
        if lattes.value:
            self.registry.by_lattes_id[lattes.value] = rid
        return rid

    def load_faculty(self, table: CsvTable) -> None:
        for row in table.rows:
            v = row.values
            key_before = len(self._keys)
            rid = self._researcher(table, row.line, v, "faculty")
            if len(self._keys) == key_before:
                self.add_issue(
                    Issue(
                        f"csv:{table.key}",
                        f"{table.file_name}:{row.line}",
                        "duplicate_registry_row",
                        "warning",
                        "Orientador repetido no cadastro; mantido um único pesquisador.",
                    )
                )
            self.conn.execute(
                "UPDATE researchers SET advisor_code = COALESCE(advisor_code, ?), "
                "registry_updated_at = COALESCE(registry_updated_at, ?), "
                "faculty_source_ref = COALESCE(faculty_source_ref, ?) WHERE id = ?",
                (
                    v.get("advisor_code"),
                    v.get("registry_updated_at"),
                    f"{table.file_name}:{row.line}",
                    rid,
                ),
            )
            if "registry_updated_at" in table.columns:
                raw_date = v.get("registry_updated_at")
                _insert(
                    self.conn,
                    "registry_update_dates",
                    {
                        "researcher_id": rid,
                        "value_raw": raw_date,
                        "value_date": parse_registry_date(raw_date),
                        "source_ref": f"{table.file_name}:{row.line}",
                    },
                )
            name_key = normalize_person_name(v.get("name"))
            if name_key and rid not in self.registry.faculty_by_name[name_key]:
                self.registry.faculty_by_name[name_key].append(rid)
            code = v.get("advisor_code")
            if code and rid not in self.registry.faculty_by_code[code]:
                self.registry.faculty_by_code[code].append(rid)
            lattes = parse_lattes_id(v.get("lattes_id"))
            if lattes.value:
                self.registry.faculty_lattes[lattes.value] = rid

    def _resolve_advisor(
        self, table: CsvTable, line: int, v: dict[str, str | None]
    ) -> tuple[int | None, str | None, str]:
        ref = f"{table.file_name}:{line}"
        candidates: list[int]
        lattes_raw, code, name = (
            v.get("advisor_lattes_id"),
            v.get("advisor_code"),
            v.get("advisor_name"),
        )
        if lattes_raw:
            parsed = parse_lattes_id(lattes_raw)
            rid = self.registry.faculty_lattes.get(parsed.value or "")
            method, candidates = "advisor_lattes_id", [rid] if rid else []
        elif code:
            method, candidates = "advisor_code", list(self.registry.faculty_by_code.get(code, []))
        elif name:
            method = "name_exact"
            candidates = list(self.registry.faculty_by_name.get(normalize_person_name(name), []))
        else:
            return None, None, "not_informed"

        if len(candidates) == 1:
            return candidates[0], method, "matched"
        status = "ambiguous" if candidates else "not_found"
        self.add_issue(
            Issue(
                f"csv:{table.key}",
                ref,
                f"advisor_{status}",
                "warning",
                f"Orientador não associado ({method}: "
                f"{'ambíguo' if candidates else 'sem correspondência'} "
                "no cadastro de orientadores).",
            )
        )
        return None, method, status

    def load_csv_quality(self, table: CsvTable) -> None:
        _insert(
            self.conn,
            "csv_quality",
            {
                "source": table.key,
                "file_name": table.file_name,
                "data_rows": len(table.rows),
                "header_replacement_chars": table.header_replacement_chars,
                "rows_with_replacement": table.rows_with_replacement,
                "data_replacement_chars": table.data_replacement_chars,
            },
        )

    def load_students(self, table: CsvTable) -> None:
        seen: dict[tuple[Any, ...], int] = {}
        for row in table.rows:
            v = row.values
            rid = self._researcher(table, row.line, v, "student")
            signature = (
                rid,
                *(normalize_text(v.get(k)) for k in ("enrollment", "level", "course")),
                *(normalize_text(v.get(k)) for k in ("course_code", "entry")),
            )
            if signature in seen:
                self.add_issue(
                    Issue(
                        f"csv:{table.key}",
                        f"{table.file_name}:{row.line}",
                        "indistinguishable_enrollment",
                        "warning",
                        f"Vínculo indistinguível do registro da linha {seen[signature]} "
                        "(mesma pessoa, matrícula, nível, curso e ingresso); ocorrências "
                        "preservadas.",
                    )
                )
            else:
                seen[signature] = row.line
            advisor_id, method, status = self._resolve_advisor(table, row.line, v)
            level = normalize_level(v.get("level"))
            if level == "OUTRO":
                self.add_issue(
                    Issue(
                        f"csv:{table.key}",
                        f"{table.file_name}:{row.line}",
                        "unknown_level",
                        "info",
                        "Nível não reconhecido; valor original mantido.",
                    )
                )
            entry_year = extract_year(v.get("entry"))
            if v.get("entry") and entry_year is None:
                self.add_issue(
                    Issue(
                        f"csv:{table.key}",
                        f"{table.file_name}:{row.line}",
                        "entry_year_undetermined",
                        "info",
                        "Ano de ingresso não determinável sem ambiguidade.",
                    )
                )
            _insert(
                self.conn,
                "academic_enrollments",
                {
                    "researcher_id": rid,
                    "enrollment_number": v.get("enrollment"),
                    "level_raw": v.get("level"),
                    "level": level,
                    "course_name": v.get("course"),
                    "course_code": v.get("course_code"),
                    "entry_raw": v.get("entry"),
                    "entry_year": entry_year,
                    "advisor_id": advisor_id,
                    "advisor_name_original": v.get("advisor_name"),
                    "advisor_match_method": method,
                    "advisor_match_status": status,
                    "lattes_id_raw_status": parse_lattes_id(v.get("lattes_id")).status,
                    "source_file": table.file_name,
                    "source_line": row.line,
                },
            )

    # -- currículos --------------------------------------------------------------------------
    def institution(self, name: str | None) -> int | None:
        if not name:
            return None
        if name not in self._institutions:
            self._institutions[name] = _insert(
                self.conn,
                "institutions",
                {
                    "name_original": name,
                    "name_normalized": normalize_text(name),
                    "country": None,
                },
            )
        return self._institutions[name]

    def associate(self, declared: str | None) -> tuple[int | None, str | None, str]:
        """Associação por ID Lattes válido e conhecido. Nome fica para incremento futuro."""
        if declared and is_valid_lattes_id(declared) and declared in self.registry.by_lattes_id:
            return self.registry.by_lattes_id[declared], "lattes_id", "associated"
        return None, None, "not_associated"

    def _event(self, record: dict[str, Any]) -> int:
        key = (
            record["event_name"],
            record["event_type"],
            record["year"],
            record["country"],
            record["city"],
        )
        if record["event_name"] and key in self._events:
            return self._events[key]
        event_id = _insert(
            self.conn,
            "events",
            {
                "name": record["event_name"],
                "event_type": record["event_type"],
                "year": record["year"],
                "country": record["country"],
                "city": record["city"],
            },
        )
        if record["event_name"]:
            self._events[key] = event_id
        return event_id

    def load_curriculum(self, curriculum_id: int, researcher_id: int, cv: ParsedCurriculum) -> None:
        ids = {"researcher_id": researcher_id, "curriculum_id": curriculum_id}
        if cv.citation_names:
            self.conn.execute(
                "UPDATE researchers SET citation_names = ? WHERE id = ?",
                (cv.citation_names, researcher_id),
            )
        for e in cv.education:
            row = {k: v for k, v in e.items() if k != "institution_name"}
            _insert(
                self.conn,
                "academic_education",
                {**ids, "institution_id": self.institution(e["institution_name"]), **row},
            )
        for area in cv.research_areas:
            _insert(self.conn, "research_areas", {**ids, **area})
        for p in cv.professional:
            row = {k: v for k, v in p.items() if k != "institution_name"}
            _insert(
                self.conn,
                "professional_activities",
                {**ids, "institution_id": self.institution(p["institution_name"]), **row},
            )
        for task in cv.professional_tasks:
            _insert(self.conn, "professional_tasks", {**ids, **task})
        for pub in cv.publications:
            fields = {k: v for k, v in pub.items() if k not in {"authors", "xml_ref", "sequence"}}
            pub_id = _insert(self.conn, "publications", fields)
            _insert(
                self.conn,
                "publication_sources",
                {
                    "publication_id": pub_id,
                    **ids,
                    "xml_ref": pub["xml_ref"],
                    "sequence": pub["sequence"],
                },
            )
            for author in pub["authors"]:
                rid, method, status = self.associate(author["declared_lattes_id"])
                _insert(
                    self.conn,
                    "publication_authors",
                    {
                        "publication_id": pub_id,
                        "researcher_id": rid,
                        **author,
                        "association_method": method,
                        "association_status": status,
                    },
                )
        for proj in cv.projects:
            project_id = _insert(
                self.conn,
                "projects",
                {
                    k: proj[k]
                    for k in (
                        "title",
                        "title_normalized",
                        "nature",
                        "start_year",
                        "end_year",
                        "situation",
                        "has_funders_section",
                        "has_team_section",
                    )
                },
            )
            _insert(
                self.conn,
                "project_sources",
                {
                    "project_id": project_id,
                    **ids,
                    "institution_id": self.institution(proj["institution_name"]),
                    **{
                        k: proj[k]
                        for k in (
                            "institution_country",
                            "participation_start_year",
                            "participation_start_month",
                            "participation_end_year",
                            "participation_end_month",
                            "xml_ref",
                            "sequence",
                        )
                    },
                },
            )
            for member in proj["members"]:
                rid, method, status = self.associate(member["declared_lattes_id"])
                _insert(
                    self.conn,
                    "project_members",
                    {
                        "project_id": project_id,
                        "researcher_id": rid,
                        "curriculum_id": curriculum_id,
                        **member,
                        "association_method": method,
                        "association_status": status,
                    },
                )
            for funder in proj["funders"]:
                _insert(
                    self.conn,
                    "project_funders",
                    {
                        "project_id": project_id,
                        "institution_id": self.institution(funder["institution_name"]),
                        "institution_code_local": funder["institution_code_local"],
                        "institution_country": funder["institution_country"],
                        "funding_nature": funder["funding_nature"],
                        "curriculum_id": curriculum_id,
                        "xml_ref": f"{proj['xml_ref']}/{funder['xml_ref']}",
                    },
                )
        for s in cv.supervisions:
            # Associação bruta por ID (INC-01); a identidade analítica (RN-ORI) é calculada
            # na camada de indicadores.
            supervisee_id, method, _ = self.associate(s["supervisee_lattes_id_declared"])
            _insert(
                self.conn,
                "supervisions",
                {
                    "advisor_id": researcher_id,
                    "curriculum_id": curriculum_id,
                    "supervisee_id": supervisee_id,
                    "supervisee_association_method": method,
                    "institution_id": self.institution(s["institution_name"]),
                    **s,
                    "field_conflicts": json.dumps(s["field_conflicts"])
                    if s["field_conflicts"]
                    else None,
                },
            )
        for ep in cv.event_participations:
            _insert(
                self.conn,
                "event_participations",
                {
                    "event_id": self._event(ep),
                    **ids,
                    **{
                        k: ep[k]
                        for k in (
                            "category",
                            "participation_form",
                            "participation_type",
                            "nature",
                            "title",
                            "xml_ref",
                        )
                    },
                },
            )
