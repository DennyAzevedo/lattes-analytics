"""Projetos (INC-03): consolidação conservadora de registros curriculares (RN-07).

Um registro bruto = um PROJETO-DE-PESQUISA em um currículo. Registros de currículos distintos
formam um único projeto somente com título normalizado, natureza e ano de início iguais,
ano de fim e instituição sem conflito (ambos presentes e diferentes = conflito) e ao menos um
integrante inequívoco em comum. Título semelhante não basta; dados insuficientes ficam
separados. Ausência de financiadores significa "não informado", nunca "sem financiamento".
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from lattes_analytics.analytics.production import (
    AUTHOR_CANDIDATE,
    AUTHOR_ID,
    Author,
    name_key,
    person_indexes,
    resolve_author,
)
from lattes_analytics.ingestion.ids import is_valid_lattes_id

if TYPE_CHECKING:
    import sqlite3

    from lattes_analytics.analytics.model import Person

UNKNOWN_SITUATION = "NAO_INFORMADA"
DIVERGENT = "DIVERGENTE"


@dataclass
class Member(Author):
    responsible: int | None = None  # FLAG-RESPONSAVEL: 1 / 0 / desconhecido


@dataclass
class Funder:
    institution: str | None
    institution_key: str | None
    nature: str | None
    country: str | None = None  # INC-04: país declarado da instituição financiadora


@dataclass
class ProjectRecord:
    id: int
    owner_id: int
    curriculum_file: str
    xml_ref: str
    title: str | None
    title_key: str | None
    nature: str | None
    nature_key: str | None
    start_year: int | None
    end_year: int | None
    situation: str | None
    institution: str | None
    institution_key: str | None
    members: list[Member] = field(default_factory=list)
    funders: list[Funder] = field(default_factory=list)
    institution_country: str | None = None  # INC-04: país declarado da instituição da atuação

    @property
    def confirmed(self) -> set[int]:
        return {self.owner_id} | {
            m.person_id for m in self.members if m.identity == AUTHOR_ID and m.person_id
        }

    @property
    def insufficient(self) -> str | None:
        missing = [
            label
            for label, ok in (
                ("título", self.title_key),
                ("natureza", self.nature_key),
                ("ano de início", self.start_year is not None),
            )
            if not ok
        ]
        return ", ".join(missing) or None


@dataclass
class Project:
    id: int
    records: list[ProjectRecord]
    notes: list[str] = field(default_factory=list)

    @property
    def first(self) -> ProjectRecord:
        return self.records[0]

    @property
    def title(self) -> str | None:
        return next((r.title for r in self.records if r.title), None)

    @property
    def nature(self) -> str | None:
        return next((r.nature for r in self.records if r.nature), None)

    @property
    def start_year(self) -> int | None:
        return next((r.start_year for r in self.records if r.start_year is not None), None)

    @property
    def end_year(self) -> int | None:
        return next((r.end_year for r in self.records if r.end_year is not None), None)

    @property
    def situation(self) -> str:
        values = {r.situation for r in self.records if r.situation}
        if not values:
            return UNKNOWN_SITUATION
        return values.pop() if len(values) == 1 else DIVERGENT

    @property
    def researchers(self) -> set[int]:
        return set().union(*(r.confirmed for r in self.records))

    @property
    def candidates(self) -> set[int]:
        found = {
            m.person_id
            for r in self.records
            for m in r.members
            if m.identity == AUTHOR_CANDIDATE and m.person_id
        }
        return found - self.researchers

    @property
    def funders(self) -> dict[str, Funder]:
        """Financiadores distintos por nome normalizado (ou natureza, se sem nome)."""
        found: dict[str, Funder] = {}
        for r in self.records:
            for f in r.funders:
                found.setdefault(f.institution_key or f"?{f.nature or ''}", f)
        return found

    @property
    def funding_informed(self) -> bool:
        return any(r.funders for r in self.records)

    def member_rows(self) -> list[dict[str, object]]:
        """Integrantes distintos (por pessoa cadastrada, ID declarado ou nome normalizado)."""
        merged: dict[str, dict[str, object]] = {}
        for r in self.records:
            for m in r.members:
                if m.identity == AUTHOR_ID and m.person_id:
                    key = f"p:{m.person_id}"
                elif m.declared_id and is_valid_lattes_id(m.declared_id.strip()):
                    key = f"id:{m.declared_id.strip()}"
                else:
                    key = f"n:{m.name_key or m.declared_name or id(m)}"
                row = merged.setdefault(
                    key, {"member": m, "responsible": set(), "identity": m.identity}
                )
                row["responsible"].add(m.responsible)  # type: ignore[union-attr]
        rows = []
        for row in merged.values():
            flags = row["responsible"] - {None}  # type: ignore[operator]
            if len(flags) > 1:
                role = DIVERGENT
            elif flags:
                role = "RESPONSAVEL" if flags.pop() == 1 else "INTEGRANTE"
            else:
                role = "PAPEL_NAO_INFORMADO"
            rows.append({**row, "role": role})
        return rows


@dataclass
class Projects:
    records: list[ProjectRecord]
    projects: list[Project]
    collisions: int

    def of(self, pid: int) -> list[Project]:
        return [p for p in self.projects if pid in p.researchers]


def _member_keys(r: ProjectRecord, owner: Person, ambiguous: set[str]) -> set[str]:
    keys: set[str] = set()
    if owner.lattes_id:
        keys.add("id:" + owner.lattes_id)
    if owner.name_key and owner.name_key not in ambiguous:
        keys.add("name:" + owner.name_key)
    for m in r.members:
        if m.declared_id and is_valid_lattes_id(m.declared_id.strip()):
            keys.add("id:" + m.declared_id.strip())
        if m.name_key and m.name_key not in ambiguous:
            keys.add("name:" + m.name_key)
    return keys


def _compatible(a: ProjectRecord, b: ProjectRecord, keys: dict[int, set[str]]) -> bool:
    if a.end_year is not None and b.end_year is not None and a.end_year != b.end_year:
        return False
    if a.institution_key and b.institution_key and a.institution_key != b.institution_key:
        return False
    return bool(keys[a.id] & keys[b.id])


def consolidate(records: list[ProjectRecord], persons: dict[int, Person]) -> Projects:
    names: dict[str, set[int]] = defaultdict(set)
    for p in persons.values():
        if p.name_key:
            names[p.name_key].add(p.id)
    ambiguous = {k for k, v in names.items() if len(v) > 1}
    keys = {r.id: _member_keys(r, persons[r.owner_id], ambiguous) for r in records}

    clusters: list[list[ProjectRecord]] = []
    by_key: dict[tuple[str, str, int], list[list[ProjectRecord]]] = defaultdict(list)
    for r in records:
        if r.insufficient:
            clusters.append([r])
            continue
        key = (r.title_key or "", r.nature_key or "", r.start_year or 0)
        for cluster in by_key[key]:
            if all(_compatible(r, other, keys) for other in cluster):
                cluster.append(r)
                break
        else:
            cluster = [r]
            by_key[key].append(cluster)
            clusters.append(cluster)
    collided = {id(c) for groups in by_key.values() if len(groups) > 1 for c in groups}
    projects = []
    for cluster in clusters:
        notes = []
        if cluster[0].insufficient:
            notes.append("sem " + (cluster[0].insufficient or "") + "; mantido separado")
        if id(cluster) in collided:
            notes.append("mesmo título/natureza/início de outro projeto; mantidos separados")
        projects.append(Project(len(projects) + 1, cluster, notes))
    return Projects(records, projects, sum(1 for groups in by_key.values() if len(groups) > 1))


def load_records(conn: sqlite3.Connection) -> list[ProjectRecord]:
    members: dict[int, list[Member]] = defaultdict(list)
    for r in conn.execute(
        "SELECT project_id, declared_name, member_order, declared_lattes_id, is_responsible "
        "FROM project_members ORDER BY project_id, member_order, id"
    ):
        members[r["project_id"]].append(
            Member(
                r["declared_name"],
                r["member_order"],
                r["declared_lattes_id"],
                name_key(r["declared_name"]),
                responsible=r["is_responsible"],
            )
        )
    funders: dict[int, list[Funder]] = defaultdict(list)
    for r in conn.execute(
        "SELECT f.project_id, f.funding_nature, f.institution_country, i.name_original, "
        "i.name_normalized "
        "FROM project_funders f LEFT JOIN institutions i ON i.id = f.institution_id "
        "ORDER BY f.project_id, f.id"
    ):
        funders[r["project_id"]].append(
            Funder(
                r["name_original"],
                r["name_normalized"] or None,
                r["funding_nature"],
                r["institution_country"],
            )
        )
    return [
        ProjectRecord(
            id=r["id"],
            owner_id=r["owner_id"],
            curriculum_file=r["file_name"],
            xml_ref=r["xml_ref"],
            title=r["title"],
            title_key=name_key(r["title"]),
            nature=r["nature"],
            nature_key=name_key(r["nature"]),
            start_year=r["start_year"],
            end_year=r["end_year"],
            situation=r["situation"],
            institution=r["institution_name"],
            institution_key=r["institution_key"] or None,
            members=members.get(r["id"], []),
            funders=funders.get(r["id"], []),
            institution_country=r["institution_country"],
        )
        for r in conn.execute(
            "SELECT p.*, s.researcher_id AS owner_id, s.xml_ref, s.institution_country, "
            "c.file_name, "
            "i.name_original AS institution_name, i.name_normalized AS institution_key "
            "FROM projects p JOIN project_sources s ON s.project_id = p.id "
            "JOIN curricula c ON c.id = s.curriculum_id "
            "LEFT JOIN institutions i ON i.id = s.institution_id ORDER BY p.id"
        )
    ]


def build_projects(conn: sqlite3.Connection, persons: dict[int, Person]) -> Projects:
    records = load_records(conn)
    by_id, by_name = person_indexes(persons.values())
    for r in records:
        for m in r.members:
            resolve_author(m, persons[r.owner_id], by_id, by_name)
    return consolidate(records, persons)
