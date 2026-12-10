"""Modelo analítico (INC-02/03), construído a partir do banco publicado (somente leitura).

Regras implementadas aqui (uma única vez, usadas por cards, tabelas, gráficos e perfis):
- situação curricular de cada vínculo (§4: CONCLUSAO_IDENTIFICADA, EM_ANDAMENTO_SEGUNDO_LATTES,
  INDETERMINADO, com motivo);
- identidade do orientando em cada ocorrência de orientação (RN-ORI-01/02);
- associação da ocorrência a um vínculo (RN-ORI-03);
- relações lógicas docente x vínculo com evidências CSV/XML (RN-ORI-04/05).

Essas regras dependem da data de referência e da configuração institucional e, por isso, são
calculadas na consulta, sem reimportação. Todo SQL é parametrizado e somente leitura.
"""

from __future__ import annotations

import json
import sqlite3
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime
from functools import cached_property
from typing import Any

from lattes_analytics.analytics.career import Career, build_career
from lattes_analytics.analytics.context import InstitutionConfig
from lattes_analytics.analytics.production import Production, build_production
from lattes_analytics.analytics.projects import Projects, build_projects
from lattes_analytics.ingestion.ids import is_valid_lattes_id
from lattes_analytics.ingestion.text import REPLACEMENT_CHAR, normalize_text

# --- Vocabulários -----------------------------------------------------------------------------

CONCLUDED = "CONCLUSAO_IDENTIFICADA"
IN_PROGRESS = "EM_ANDAMENTO_SEGUNDO_LATTES"
UNDETERMINED = "INDETERMINADO"
SITUATIONS = (CONCLUDED, IN_PROGRESS, UNDETERMINED)

LEVELS = (
    "MESTRADO_PROFISSIONAL",
    "MESTRADO_ACADEMICO",
    "MESTRADO",
    "DOUTORADO_PROFISSIONAL",
    "DOUTORADO",
    "POS_DOUTORADO",
    "OUTRO",
    "DESCONHECIDO",
)
# Nível do vínculo -> tags de formação Lattes aceitas (sem inferir modalidade).
LEVEL_EDUCATION_TAGS: dict[str, frozenset[str]] = {
    "MESTRADO_PROFISSIONAL": frozenset({"MESTRADO-PROFISSIONALIZANTE"}),
    "MESTRADO_ACADEMICO": frozenset({"MESTRADO"}),
    # Modalidade não informada: aceita as duas tags, mas exige correspondência única.
    "MESTRADO": frozenset({"MESTRADO", "MESTRADO-PROFISSIONALIZANTE"}),
    "DOUTORADO_PROFISSIONAL": frozenset({"DOUTORADO", "DOUTORADO-PROFISSIONAL"}),
    "DOUTORADO": frozenset({"DOUTORADO", "DOUTORADO-PROFISSIONAL"}),
    "POS_DOUTORADO": frozenset({"POS-DOUTORADO"}),
}
LEVEL_FAMILY = {
    "MESTRADO_PROFISSIONAL": "MESTRADO",
    "MESTRADO_ACADEMICO": "MESTRADO",
    "MESTRADO": "MESTRADO",
    "DOUTORADO_PROFISSIONAL": "DOUTORADO",
    "DOUTORADO": "DOUTORADO",
    "POS_DOUTORADO": "POS-DOUTORADO",
}
LEVEL_MODALITY = {
    "MESTRADO_PROFISSIONAL": "PROFISSIONAL",
    "MESTRADO_ACADEMICO": "ACADEMICO",
    "DOUTORADO_PROFISSIONAL": "PROFISSIONAL",
}

# INC-05 (§2): classificação analítica definitiva da formação (graduação em diante, por lista
# explícita de tags). MBA integra Especialização e doutorado profissional integra Doutorado; a tag
# original e o nome do curso são preservados para rastreabilidade. As demais tags (ensino
# fundamental/médio, técnico, aperfeiçoamento, desconhecidas) ficam fora das telas acadêmicas,
# mas permanecem no banco e nos diagnósticos de importação.
EDUCATION_CATEGORIES = (
    "GRADUACAO",
    "ESPECIALIZACAO",
    "RESIDENCIA-MEDICA",
    "MESTRADO",
    "MESTRADO-PROFISSIONALIZANTE",
    "DOUTORADO",
    "POS-DOUTORADO",
    "LIVRE-DOCENCIA",
)
EDUCATION_TAG_CATEGORY = {
    **{c: c for c in EDUCATION_CATEGORIES},
    "MBA": "ESPECIALIZACAO",
    "DOUTORADO-PROFISSIONAL": "DOUTORADO",
}
# Ordem de titulação (para "maior titulação" nas listagens).
EDUCATION_RANK = {c: i for i, c in enumerate(EDUCATION_CATEGORIES)}
MODALITY_PROFESSIONAL = "PROFISSIONAL"
MODALITY_MBA = "MBA"
OTHER_EDUCATION = "NAO_ELEGIVEL"
# Bolsa declarada na formação (FLAG-BOLSA): SIM / NAO explícitos; ausência = não informada.
SCHOLARSHIP_YES = "COM_BOLSA"
SCHOLARSHIP_NO = "SEM_BOLSA"
SCHOLARSHIP_UNKNOWN = "BOLSA_NAO_INFORMADA"
SCHOLARSHIP_STATUSES = (SCHOLARSHIP_YES, SCHOLARSHIP_NO, SCHOLARSHIP_UNKNOWN)
EDUCATION_STATUSES = ("CONCLUIDO", "EM_ANDAMENTO", "INCOMPLETO", "INTERROMPIDO", "OUTRO", "AUSENTE")
_EDU_STATUS = {
    "concluido": "CONCLUIDO",
    "em andamento": "EM_ANDAMENTO",
    "incompleto": "INCOMPLETO",
    "interrompido": "INTERROMPIDO",
}

# Identidade do orientando (RN-ORI-01/02).
ID_MATCH = "ID"
EXTERNAL_BY_ID = "EXTERNO_POR_ID"
NAME_CANDIDATE = "CANDIDATO_NOMINAL"
AMBIGUOUS = "AMBIGUO"
CONFLICT = "CONFLITO"
NOT_ASSOCIATED = "NAO_ASSOCIADO"
IDENTITY_STATUSES = (ID_MATCH, EXTERNAL_BY_ID, NAME_CANDIDATE, AMBIGUOUS, CONFLICT, NOT_ASSOCIATED)

# Associação ao vínculo (RN-ORI-03).
LINK_CONFIRMED = "CONFIRMADO"
LINK_AMBIGUOUS = "AMBIGUO"
LINK_INSUFFICIENT = "INSUFICIENTE"
LINK_INCOMPATIBLE = "INCOMPATIVEL"
LINK_CONFLICT = "CONFLITO_DE_CAMPOS"
LINK_NA = "NAO_APLICAVEL"
LINK_STATUSES = (
    LINK_CONFIRMED,
    LINK_AMBIGUOUS,
    LINK_INSUFFICIENT,
    LINK_INCOMPATIBLE,
    LINK_CONFLICT,
    LINK_NA,
)

ORIGIN_INSTITUTIONAL = "INSTITUCIONAL"
ORIGIN_CORROBORATED = "INSTITUCIONAL_CORROBORADA"
ORIGIN_CURRICULAR = "CURRICULAR_ADICIONAL"
ORIGINS = (ORIGIN_INSTITUTIONAL, ORIGIN_CORROBORATED, ORIGIN_CURRICULAR)

UPDATE_BANDS = (
    "0-90",
    "91-180",
    "181-365",
    "366+",
    "futuro",
    "invalida",
    "ausente",
    "sem_curriculo",
)


# --- Entidades --------------------------------------------------------------------------------


@dataclass
class Curriculum:
    id: int
    file_name: str
    updated_raw: str | None
    update_date: date | None
    update_state: str  # valid | invalid | missing


@dataclass
class Person:
    id: int
    name: str | None
    lattes_id: str | None
    lattes_id_status: str
    is_faculty: bool
    is_student: bool
    name_key: str | None  # nome normalizado; None se vazio ou com U+FFFD
    curriculum: Curriculum | None = None
    registry_dates: list[tuple[str | None, str | None, str]] = field(default_factory=list)

    @property
    def sort_key(self) -> tuple[str, int]:
        return (normalize_text(self.name), self.id)


@dataclass
class Education:
    id: int
    researcher_id: int
    tag: str
    category: str
    institution_name: str | None
    course_name: str | None
    start_year: int | None
    end_year: int | None
    status_raw: str | None
    status: str
    institution_country: str | None = None
    scholarship: int | None = None  # 1 / 0 / desconhecido
    agency: str | None = None
    xml_ref: str = ""
    areas: list[tuple[str | None, str | None]] = field(default_factory=list)  # (grande área, área)
    area_source: str | None = None  # FORMACAO | CURSO
    partners: list[dict[str, Any]] = field(default_factory=list)
    type_raw: str | None = None

    @property
    def eligible(self) -> bool:
        return self.category != OTHER_EDUCATION

    @property
    def modality(self) -> str | None:
        """Informação complementar, somente quando explícita na tag, no tipo ou no nome do curso."""
        if self.tag == "MBA":
            return MODALITY_MBA
        if self.category == "DOUTORADO":
            declared = f"{normalize_text(self.type_raw)} {normalize_text(self.course_name)}"
            if self.tag == "DOUTORADO-PROFISSIONAL" or "profissional" in declared.split():
                return MODALITY_PROFESSIONAL
        return None

    @property
    def countries(self) -> list[str | None]:
        """País da instituição principal e das instituições adicionais declaradas."""
        return [self.institution_country] + [p.get("country") for p in self.partners]

    def active_years(self, reference_year: int) -> tuple[int, int] | None:
        """Intervalo curricular: início..conclusão; em andamento declarado vai até a referência.

        Sem término e sem situação "em andamento", só o ano de início é conhecido.
        """
        if self.start_year is None:
            return None
        end = self.end_year
        if end is None:
            end = reference_year if self.status == "EM_ANDAMENTO" else self.start_year
        return self.start_year, max(end, self.start_year)

    @property
    def scholarship_status(self) -> str:
        if self.scholarship == 1:
            return SCHOLARSHIP_YES
        return SCHOLARSHIP_NO if self.scholarship == 0 else SCHOLARSHIP_UNKNOWN


@dataclass
class ResearchArea:
    """Área de atuação geral do currículo (não pertence a uma formação ou vínculo)."""

    researcher_id: int
    major_area: str | None
    area: str | None
    subarea: str | None
    specialty: str | None


@dataclass
class Enrollment:
    id: int
    researcher_id: int
    level_raw: str | None
    level: str
    course_name: str | None
    course_code: str | None
    entry_year: int | None
    entry_raw: str | None
    advisor_id: int | None
    advisor_name_original: str | None
    advisor_status: str
    source_ref: str
    situation: str = UNDETERMINED
    situation_reason: str = ""
    matched_education: Education | None = None
    conclusion_year: int | None = None

    @property
    def is_degree_conclusion(self) -> bool:
        """Conclusão de titulação (pós-doutorado não é titulação)."""
        return self.situation == CONCLUDED and self.level != "POS_DOUTORADO"


@dataclass
class Supervision:
    id: int
    owner_id: int
    curriculum_file: str
    container: str
    category: str
    category_group: str
    situation: str
    year: int | None
    supervisee_name: str | None
    declared_id: str | None
    institution_name: str | None
    course_name: str | None
    course_code: str | None
    modality: str | None
    role: str
    role_raw: str | None
    other_category_raw: str | None
    conflicts: list[str]
    xml_ref: str
    identity: str = NOT_ASSOCIATED
    identity_reason: str = ""
    person_id: int | None = None
    candidate_ids: tuple[int, ...] = ()
    name_divergence: bool = False
    link: str = LINK_NA
    link_reason: str = ""
    enrollment_id: int | None = None


@dataclass
class Relation:
    advisor_id: int
    enrollment_id: int
    csv_refs: list[str] = field(default_factory=list)
    supervision_ids: list[int] = field(default_factory=list)
    roles: set[str] = field(default_factory=set)

    @property
    def origin(self) -> str:
        if self.csv_refs and self.supervision_ids:
            return ORIGIN_CORROBORATED
        return ORIGIN_INSTITUTIONAL if self.csv_refs else ORIGIN_CURRICULAR

    @property
    def role_conflict(self) -> bool:
        return len(self.roles) > 1

    @property
    def declared_role(self) -> str | None:
        return next(iter(self.roles)) if len(self.roles) == 1 else None


@dataclass
class Model:
    reference: date
    config: InstitutionConfig
    persons: dict[int, Person]
    enrollments: list[Enrollment]
    educations: list[Education]
    supervisions: list[Supervision]
    relations: dict[tuple[int, int], Relation]
    production: Production  # INC-03: obras únicas e ocorrências
    projects: Projects  # INC-03: projetos consolidados e registros
    career: Career  # INC-04: atuação profissional e eventos
    research_areas: list[ResearchArea] = field(default_factory=list)  # INC-05

    @cached_property
    def enrollment_by_id(self) -> dict[int, Enrollment]:
        return {e.id: e for e in self.enrollments}

    @cached_property
    def academic_educations(self) -> list[Education]:
        """Formações elegíveis (§6): única fonte para indicadores, filtros e perfis."""
        return [e for e in self.educations if e.eligible]

    @cached_property
    def highest_degree(self) -> dict[int, Education]:
        """Maior formação elegível CONCLUÍDA declarada no Lattes, por pessoa (listagens)."""
        best: dict[int, Education] = {}
        for e in self.academic_educations:
            if e.status != "CONCLUIDO":
                continue
            current = best.get(e.researcher_id)
            if current is None or (EDUCATION_RANK[e.category], e.end_year or 0) > (
                EDUCATION_RANK[current.category],
                current.end_year or 0,
            ):
                best[e.researcher_id] = e
        return best


# --- Utilitários -----------------------------------------------------------------------------


def name_key(raw: str | None) -> str | None:
    """RN-ORI-02: NFKD, sem diacríticos, caixa uniforme, pontuação -> espaço; rejeita U+FFFD."""
    if not raw or REPLACEMENT_CHAR in raw:
        return None
    return normalize_text(raw) or None


def parse_xml_update(raw: str | None) -> tuple[date | None, str]:
    """DATA-ATUALIZACAO (DDMMYYYY) -> (data, estado)."""
    if raw is None or not raw.strip():
        return None, "missing"
    token = raw.split()[0]
    if len(token) != 8 or not (token.isascii() and token.isdigit()):
        return None, "invalid"
    try:
        return datetime.strptime(token, "%d%m%Y").date(), "valid"
    except ValueError:
        return None, "invalid"


def education_status(raw: str | None) -> str:
    value = normalize_text(raw)
    if not value:
        return "AUSENTE"
    return _EDU_STATUS.get(value, "OUTRO")


def update_band(person: Person, reference: date) -> str:
    cv = person.curriculum
    if cv is None:
        return "sem_curriculo"
    if cv.update_state == "missing":
        return "ausente"
    if cv.update_state == "invalid" or cv.update_date is None:
        return "invalida"
    days = (reference - cv.update_date).days
    if days < 0:
        return "futuro"
    if days <= 90:
        return "0-90"
    if days <= 180:
        return "91-180"
    if days <= 365:
        return "181-365"
    return "366+"


def update_age_days(person: Person, reference: date) -> int | None:
    cv = person.curriculum
    if cv is None or cv.update_date is None:
        return None
    return (reference - cv.update_date).days


# --- Carga ------------------------------------------------------------------------------------


def _load(conn: sqlite3.Connection) -> tuple[dict[int, Person], list[Enrollment], list[Education]]:
    persons: dict[int, Person] = {}
    for r in conn.execute(
        "SELECT id, name, lattes_id, lattes_id_status, is_faculty, is_student "
        "FROM researchers ORDER BY id"
    ):
        persons[r["id"]] = Person(
            r["id"],
            r["name"],
            r["lattes_id"],
            r["lattes_id_status"],
            bool(r["is_faculty"]),
            bool(r["is_student"]),
            name_key(r["name"]),
        )
    for r in conn.execute(
        "SELECT id, researcher_id, file_name, updated_raw FROM curricula "
        "WHERE status = 'imported' AND researcher_id IS NOT NULL ORDER BY id"
    ):
        day, state = parse_xml_update(r["updated_raw"])
        persons[r["researcher_id"]].curriculum = Curriculum(
            r["id"], r["file_name"], r["updated_raw"], day, state
        )
    for r in conn.execute(
        "SELECT researcher_id, value_raw, value_date, source_ref FROM registry_update_dates "
        "ORDER BY id"
    ):
        persons[r["researcher_id"]].registry_dates.append(
            (r["value_raw"], r["value_date"], r["source_ref"])
        )
    enrollments = [
        Enrollment(
            r["id"],
            r["researcher_id"],
            r["level_raw"],
            r["level"] or "DESCONHECIDO",
            r["course_name"],
            r["course_code"],
            r["entry_year"],
            r["entry_raw"],
            r["advisor_id"],
            r["advisor_name_original"],
            r["advisor_match_status"],
            f"{r['source_file']}:{r['source_line']}",
        )
        for r in conn.execute(
            "SELECT * FROM academic_enrollments ORDER BY source_file, source_line, id"
        )
    ]
    educations = [
        Education(
            r["id"],
            r["researcher_id"],
            r["level"],
            EDUCATION_TAG_CATEGORY.get(r["level"], OTHER_EDUCATION),
            r["institution_name"],
            r["course_name"],
            r["start_year"],
            r["end_year"],
            r["status"],
            education_status(r["status"]),
            r["institution_country"],
            r["scholarship"],
            r["agency"],
            r["xml_ref"],
            [(a.get("major_area"), a.get("area")) for a in _json_list(r["areas"])],
            r["area_source"],
            _json_list(r["partner_institutions"]),
            r["type_raw"],
        )
        for r in conn.execute(
            "SELECT e.*, i.name_original AS institution_name FROM academic_education e "
            "LEFT JOIN institutions i ON i.id = e.institution_id ORDER BY e.researcher_id, e.id"
        )
    ]
    return persons, enrollments, educations


def _json_list(raw: str | None) -> list[dict[str, Any]]:
    if not raw:
        return []
    value = json.loads(raw)
    return [v for v in value if isinstance(v, dict)] if isinstance(value, list) else []


def _load_research_areas(conn: sqlite3.Connection) -> list[ResearchArea]:
    return [
        ResearchArea(r["researcher_id"], r["major_area"], r["area"], r["subarea"], r["specialty"])
        for r in conn.execute("SELECT * FROM research_areas ORDER BY researcher_id, id")
    ]


def _load_supervisions(conn: sqlite3.Connection) -> list[Supervision]:
    return [
        Supervision(
            r["id"],
            r["advisor_id"],
            r["file_name"],
            r["container"],
            r["category"],
            r["category_group"],
            r["situation"],
            r["year"],
            r["supervisee_name"],
            r["supervisee_lattes_id_declared"],
            r["institution_name"],
            r["course_name"],
            r["course_code"],
            r["modality"],
            r["role"],
            r["advisor_role"],
            r["other_category_raw"],
            json.loads(r["field_conflicts"]) if r["field_conflicts"] else [],
            r["xml_ref"],
        )
        for r in conn.execute(
            "SELECT s.*, c.file_name FROM supervisions s "
            "JOIN curricula c ON c.id = s.curriculum_id ORDER BY s.advisor_id, s.id"
        )
    ]


# --- Situação do vínculo (§4) -----------------------------------------------------------------


def classify_enrollment(
    enrollment: Enrollment,
    person: Person,
    educations: list[Education],
    config: InstitutionConfig,
    reference: date,
) -> tuple[str, str, Education | None]:
    """Evidência curricular do próprio estudante; não é status administrativo oficial."""
    if person.curriculum is None:
        reason = (
            "sem ID Lattes válido e sem currículo"
            if person.lattes_id is None
            else "sem currículo elegível associado"
        )
        return UNDETERMINED, reason, None
    if not config.loaded:
        return UNDETERMINED, "configuração institucional ausente ou inválida", None
    tags = LEVEL_EDUCATION_TAGS.get(enrollment.level)
    if tags is None:
        return UNDETERMINED, "nível do vínculo sem correspondência curricular", None
    if enrollment.entry_year is None:
        return UNDETERMINED, "ano de ingresso ausente ou inválido", None
    if not normalize_text(enrollment.course_name):
        return UNDETERMINED, "curso do vínculo ausente", None
    matches = [
        e
        for e in educations
        if e.tag in tags
        and config.institution_matches(e.institution_name)
        and config.course_matches(e.course_name, enrollment.course_name)
        and e.start_year == enrollment.entry_year
    ]
    if not matches:
        return UNDETERMINED, "nenhuma formação com nível, instituição, curso e início", None
    if len(matches) > 1:
        return UNDETERMINED, "múltiplas formações correspondentes", None
    match = matches[0]
    if match.status == "CONCLUIDO":
        end = match.end_year
        if end is not None and enrollment.entry_year <= end <= reference.year:
            what = (
                "estágio pós-doutoral concluído"
                if enrollment.level == "POS_DOUTORADO"
                else ("formação concluída")
            )
            return CONCLUDED, f"{what} em {end}", match
        return UNDETERMINED, "concluída sem ano de conclusão válido no intervalo", match
    if match.status == "EM_ANDAMENTO":
        if match.end_year is None and (match.start_year or 0) <= reference.year:
            return IN_PROGRESS, "formação em andamento no Lattes", match
        return UNDETERMINED, "em andamento com ano de conclusão ou início futuro", match
    return UNDETERMINED, f"status curricular {match.status.lower()}", match


# --- Identidade e vínculo (RN-ORI) ------------------------------------------------------------


@dataclass
class _Index:
    students_by_id: dict[str, int]
    students_by_name: dict[str, set[int]]
    enrollments_by_person: dict[int, list[Enrollment]]


def resolve_identity(s: Supervision, index: _Index) -> None:
    if "supervisee_lattes_id_declared" in s.conflicts:
        s.identity, s.identity_reason = CONFLICT, "aliases de ID do orientando conflitantes"
        return
    declared = (s.declared_id or "").strip()
    key = name_key(s.supervisee_name)
    name_matches = index.students_by_name.get(key, set()) if key else set()
    if is_valid_lattes_id(declared):
        pid = index.students_by_id.get(declared)
        if pid is None:
            s.identity, s.identity_reason = EXTERNAL_BY_ID, "ID válido fora da população discente"
            return
        if name_matches and pid not in name_matches:
            s.identity, s.identity_reason = CONFLICT, "ID e nome indicam pessoas diferentes"
            s.candidate_ids = tuple(sorted(name_matches | {pid}))
            return
        s.identity, s.person_id = ID_MATCH, pid
        s.name_divergence = bool(key) and not name_matches
        s.identity_reason = "identificado por ID" + (
            " (nome declarado diverge do cadastro)" if s.name_divergence else ""
        )
        return
    prefix = "ID inválido; " if declared else ""
    if "supervisee_name" in s.conflicts:
        s.identity, s.identity_reason = NOT_ASSOCIATED, prefix + "nomes declarados conflitantes"
        return
    if not s.supervisee_name:
        s.identity, s.identity_reason = NOT_ASSOCIATED, prefix + "sem ID válido e sem nome"
        return
    if key is None:
        s.identity, s.identity_reason = NOT_ASSOCIATED, prefix + "nome vazio ou com U+FFFD"
        return
    if len(name_matches) == 1:
        s.identity, s.identity_reason = NAME_CANDIDATE, prefix + "nome exato único (candidato)"
        s.person_id = next(iter(name_matches))
        s.candidate_ids = (s.person_id,)
    elif name_matches:
        s.identity, s.identity_reason = AMBIGUOUS, prefix + "nome corresponde a várias pessoas"
        s.candidate_ids = tuple(sorted(name_matches))
    else:
        s.identity, s.identity_reason = NOT_ASSOCIATED, prefix + "nome sem correspondência"


_BLOCKING_CONFLICTS = {"institution_name", "institution_code", "course_name", "course_code"}
_BLOCKING_CONFLICTS |= {"supervisee_name", "supervision_type"}


def _enrollment_check(
    s: Supervision, e: Enrollment, config: InstitutionConfig, reference: date
) -> str | None:
    """None se compatível; senão motivo. 'ingresso' sinaliza informação insuficiente."""
    family = LEVEL_FAMILY.get(e.level)
    if family is None or family != s.category_group:
        return "nível incompatível"
    expected = LEVEL_MODALITY.get(e.level)
    if s.modality and expected and s.modality != expected:
        return "modalidade incompatível"
    if not config.course_matches(s.course_name, e.course_name):
        return "curso incompatível"
    if e.entry_year is None:
        return "ingresso"
    if s.year is None:  # verificado pelo chamador; mantido por segurança de tipos
        return "ano ausente"
    if s.year < e.entry_year:
        return "ano anterior ao ingresso"
    if s.year > reference.year:
        return "ano posterior à data de referência"
    if e.situation == CONCLUDED and e.conclusion_year is not None and s.year > e.conclusion_year:
        return "ano posterior à conclusão identificada"
    return None


def resolve_link(
    s: Supervision, owner: Person, index: _Index, config: InstitutionConfig, reference: date
) -> None:
    if s.identity != ID_MATCH or s.person_id is None:
        s.link, s.link_reason = LINK_NA, "identidade não confirmada por ID"
        return
    if not owner.is_faculty:
        s.link, s.link_reason = LINK_NA, "titular do currículo não é docente"
        return
    if s.person_id == owner.id:
        s.link, s.link_reason = LINK_NA, "orientando coincide com o titular"
        return
    blocking = sorted(_BLOCKING_CONFLICTS & set(s.conflicts))
    if blocking:
        s.link, s.link_reason = LINK_CONFLICT, "campos conflitantes: " + ", ".join(blocking)
        return
    if not config.loaded:
        s.link, s.link_reason = LINK_INSUFFICIENT, "configuração institucional ausente"
        return
    missing = [
        label
        for label, value in (
            ("instituição", s.institution_name),
            ("curso", s.course_name),
            ("ano", s.year),
        )
        if value in (None, "")
    ]
    if missing:
        s.link, s.link_reason = LINK_INSUFFICIENT, "sem " + ", ".join(missing)
        return
    if not config.institution_matches(s.institution_name):
        s.link, s.link_reason = LINK_INCOMPATIBLE, "instituição não autorizada na configuração"
        return
    compatible: list[Enrollment] = []
    undetermined: list[Enrollment] = []
    reasons: list[str] = []
    for e in index.enrollments_by_person.get(s.person_id, []):
        reason = _enrollment_check(s, e, config, reference)
        if reason is None:
            compatible.append(e)
        elif reason == "ingresso":
            undetermined.append(e)
        else:
            reasons.append(reason)
    if len(compatible) == 1 and not undetermined:
        s.link, s.enrollment_id = LINK_CONFIRMED, compatible[0].id
        s.link_reason = "vínculo único compatível"
    elif len(compatible) + len(undetermined) > 1:
        s.link, s.link_reason = LINK_AMBIGUOUS, "mais de um vínculo compatível"
    elif undetermined:
        s.link, s.link_reason = LINK_INSUFFICIENT, "vínculo sem ano de ingresso"
    else:
        s.link = LINK_INCOMPATIBLE
        s.link_reason = "; ".join(sorted(set(reasons))) or "pessoa sem vínculo"


# --- Construção -------------------------------------------------------------------------------


def build_model(conn: sqlite3.Connection, config: InstitutionConfig, reference: date) -> Model:
    persons, enrollments, educations = _load(conn)
    supervisions = _load_supervisions(conn)

    educations_by_person: dict[int, list[Education]] = defaultdict(list)
    for edu in educations:
        educations_by_person[edu.researcher_id].append(edu)
    for e in enrollments:
        e.situation, e.situation_reason, e.matched_education = classify_enrollment(
            e, persons[e.researcher_id], educations_by_person[e.researcher_id], config, reference
        )
        if e.situation == CONCLUDED and e.matched_education is not None:
            e.conclusion_year = e.matched_education.end_year

    index = _Index({}, defaultdict(set), defaultdict(list))
    for p in persons.values():
        if p.is_student:
            if p.lattes_id:
                index.students_by_id[p.lattes_id] = p.id
            if p.name_key:
                index.students_by_name[p.name_key].add(p.id)
    for e in enrollments:
        index.enrollments_by_person[e.researcher_id].append(e)

    relations: dict[tuple[int, int], Relation] = {}

    def relation(advisor_id: int, enrollment_id: int) -> Relation:
        key = (advisor_id, enrollment_id)
        if key not in relations:
            relations[key] = Relation(advisor_id, enrollment_id)
        return relations[key]

    for e in enrollments:
        if e.advisor_id is not None:
            relation(e.advisor_id, e.id).csv_refs.append(e.source_ref)
    for s in supervisions:
        owner = persons[s.owner_id]
        resolve_identity(s, index)
        resolve_link(s, owner, index, config, reference)
        if s.link == LINK_CONFIRMED and s.enrollment_id is not None:
            rel = relation(s.owner_id, s.enrollment_id)
            rel.supervision_ids.append(s.id)
            if s.role != "DESCONHECIDO":
                rel.roles.add(s.role)
    return Model(
        reference,
        config,
        persons,
        enrollments,
        educations,
        supervisions,
        relations,
        build_production(conn, persons),
        build_projects(conn, persons),
        build_career(conn),
        _load_research_areas(conn),
    )
