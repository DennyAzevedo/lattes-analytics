"""Trajetória profissional e eventos (INC-04): ocorrências curriculares, sem inferência.

- Vínculo profissional (VINCULOS em ATUACAO-PROFISSIONAL) não é vínculo acadêmico institucional
  (CSV de estudantes). Cada registro é uma ocorrência; pessoas são contadas à parte.
- "Atual" somente com indicador explícito de continuidade na fonte (FLAG-PERIODO = ATUAL);
  ausência de término nunca significa vínculo ativo.
- País somente quando declarado na fonte; nunca deduzido de nome, cidade ou domínio.
- Eventos distintos só são consolidados com nome, ano e local (país ou cidade) coincidentes.
"""

from __future__ import annotations

import sqlite3
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from functools import cached_property

from lattes_analytics.ingestion.text import normalize_text

# --- Países -----------------------------------------------------------------------------------

BRAZIL = "Brasil"
COUNTRY_NOT_INFORMED = "PAIS_NAO_INFORMADO"
COUNTRY_DIVERGENT = "PAIS_DIVERGENTE"
# Grafias explícitas do país de referência (nome ou sigla), sem consulta externa.
_BRAZIL_SPELLINGS = frozenset({"brasil", "brazil", "bra", "br"})


def country_key(raw: str | None) -> str:
    """Valor declarado -> chave exibível; ausente -> categoria identificável de não informado."""
    if raw is None or not raw.strip():
        return COUNTRY_NOT_INFORMED
    if normalize_text(raw) in _BRAZIL_SPELLINGS:
        return BRAZIL
    return " ".join(raw.split())


def is_foreign(key: str) -> bool:
    return key not in (BRAZIL, COUNTRY_NOT_INFORMED, COUNTRY_DIVERGENT)


# --- Vínculos profissionais -------------------------------------------------------------------

JOB_CURRENT = "ATUAL"
JOB_PREVIOUS = "ANTERIOR"
JOB_ENDS_LATER = "TERMINO_POSTERIOR_A_REFERENCIA"
JOB_NO_END = "SEM_TERMINO_INFORMADO"
JOB_DIVERGENT = "PERIODO_DIVERGENTE"
JOB_SITUATIONS = (JOB_CURRENT, JOB_PREVIOUS, JOB_ENDS_LATER, JOB_NO_END, JOB_DIVERGENT)
TYPE_NOT_INFORMED = "TIPO_NAO_INFORMADO"


@dataclass
class Job:
    id: int
    person_id: int
    curriculum_file: str
    institution: str | None
    country: str  # chave de country_key
    activity_ref: str
    employment_type: str | None
    employment_type_other: str | None
    position: str | None
    is_employment: int | None
    weekly_hours: str | None
    start_year: int | None
    start_month: int | None
    end_year: int | None
    end_month: int | None
    period_flag: str | None
    xml_ref: str

    @property
    def kind(self) -> str:
        """Tipo de vínculo declarado (valor original); OUTRO detalhado quando informado."""
        if self.employment_type and self.employment_type_other:
            return f"{self.employment_type}: {self.employment_type_other}"
        return self.employment_type or self.employment_type_other or TYPE_NOT_INFORMED

    def situation(self, reference: date) -> str:
        flag = normalize_text(self.period_flag)
        ended = None
        if self.end_year is not None:
            ended = (self.end_year, self.end_month or 12) < (reference.year, reference.month)
        if flag == "atual":
            return JOB_DIVERGENT if ended else JOB_CURRENT
        if flag == "anterior" or ended:
            return JOB_PREVIOUS
        if self.end_year is not None:
            return JOB_ENDS_LATER
        return JOB_NO_END

    def active_in(self, start: int | None, end: int | None) -> bool | None:
        """Sobreposição com o período; None quando o início é desconhecido.

        Sem término informado, só o ano de início é ano de atuação conhecido (exceto com
        indicador explícito ATUAL).
        """
        if self.start_year is None:
            return None
        last = self.end_year
        if last is None:
            last = 9999 if normalize_text(self.period_flag) == "atual" else self.start_year
        return (end is None or self.start_year <= end) and (start is None or last >= start)


@dataclass
class Task:
    id: int
    person_id: int
    activity_ref: str
    category: str
    description: str | None
    unit: str | None
    start_year: int | None
    end_year: int | None
    period_flag: str | None


# --- Eventos ----------------------------------------------------------------------------------

ORGANIZATION_TAG = "ORGANIZACAO-DE-EVENTO"
OTHER_EVENT_TAG = "OUTRAS-PARTICIPACOES-EM-EVENTOS-CONGRESSOS"
_BOARD_WORDS = frozenset({"banca", "bancas"})
PARTICIPATION = "PARTICIPACAO"
ORGANIZATION = "ORGANIZACAO"
EVENT_FORMS = (PARTICIPATION, ORGANIZATION)


@dataclass
class EventRecord:
    id: int
    person_id: int
    curriculum_file: str
    category: str
    name: str | None
    year: int | None
    country: str  # chave de country_key
    city: str | None
    title: str | None
    participation_type: str | None
    xml_ref: str
    nature: str | None = None

    @property
    def is_examination_board(self) -> bool:
        """Banca examinadora (não é evento): tag própria de banca ou, no agrupador genérico de
        "outras participações", natureza/tipo/nome/título que declaram explicitamente "banca".
        """
        if "BANCA" in self.category:
            return True
        if self.category != OTHER_EVENT_TAG:
            return False
        declared = " ".join(
            normalize_text(v)
            for v in (self.nature, self.participation_type, self.name, self.title)
            if v
        )
        return bool(_BOARD_WORDS & set(declared.split()))

    @property
    def form(self) -> str:
        return ORGANIZATION if self.category == ORGANIZATION_TAG else PARTICIPATION

    @property
    def event_key(self) -> tuple[object, ...]:
        """Identidade do evento: nome + ano + local; sem dados suficientes, o registro é único."""
        name = normalize_text(self.name)
        city = normalize_text(self.city)
        place = self.country != COUNTRY_NOT_INFORMED or city
        if not name or self.year is None or not place:
            return ("registro", self.id)
        return (name, self.year, normalize_text(self.country), city)


def distinct_events(records: list[EventRecord]) -> int:
    return len({r.event_key for r in records})


@dataclass
class Career:
    jobs: list[Job] = field(default_factory=list)
    tasks: list[Task] = field(default_factory=list)
    events: list[EventRecord] = field(default_factory=list)

    @cached_property
    def tasks_by_activity(self) -> dict[tuple[int, str], list[Task]]:
        index: dict[tuple[int, str], list[Task]] = defaultdict(list)
        for t in self.tasks:
            index[(t.person_id, t.activity_ref)].append(t)
        return index

    @cached_property
    def event_records(self) -> list[EventRecord]:
        """Universo dos indicadores de eventos (INC-05 §6): sem bancas examinadoras."""
        return [e for e in self.events if not e.is_examination_board]

    @cached_property
    def board_records(self) -> list[EventRecord]:
        return [e for e in self.events if e.is_examination_board]

    @cached_property
    def countries(self) -> set[str]:
        return {j.country for j in self.jobs} | {e.country for e in self.event_records}


def build_career(conn: sqlite3.Connection) -> Career:
    jobs = [
        Job(
            id=r["id"],
            person_id=r["researcher_id"],
            curriculum_file=r["file_name"],
            institution=r["institution_name"],
            country=country_key(r["institution_country"]),
            activity_ref=r["activity_ref"],
            employment_type=r["employment_type"],
            employment_type_other=r["employment_type_other"],
            position=r["position"] or r["position_other"],
            is_employment=r["is_employment"],
            weekly_hours=r["weekly_hours"],
            start_year=r["start_year"],
            start_month=r["start_month"],
            end_year=r["end_year"],
            end_month=r["end_month"],
            period_flag=r["period_flag"],
            xml_ref=r["xml_ref"],
        )
        for r in conn.execute(
            "SELECT a.*, i.name_original AS institution_name, c.file_name "
            "FROM professional_activities a JOIN curricula c ON c.id = a.curriculum_id "
            "LEFT JOIN institutions i ON i.id = a.institution_id ORDER BY a.id"
        )
    ]
    tasks = [
        Task(
            r["id"],
            r["researcher_id"],
            r["activity_ref"],
            r["category"],
            r["description"],
            r["unit"],
            r["start_year"],
            r["end_year"],
            r["period_flag"],
        )
        for r in conn.execute("SELECT * FROM professional_tasks ORDER BY id")
    ]
    events = [
        EventRecord(
            id=r["id"],
            person_id=r["researcher_id"],
            curriculum_file=r["file_name"],
            category=r["category"],
            name=r["name"],
            year=r["year"],
            country=country_key(r["country"]),
            city=r["city"],
            title=r["title"],
            participation_type=r["participation_type"],
            xml_ref=r["xml_ref"],
            nature=r["nature"],
        )
        for r in conn.execute(
            "SELECT p.*, e.name, e.year, e.country, e.city, c.file_name "
            "FROM event_participations p JOIN events e ON e.id = p.event_id "
            "JOIN curricula c ON c.id = p.curriculum_id ORDER BY p.id"
        )
    ]
    return Career(jobs, tasks, events)
