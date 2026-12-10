"""Produção (INC-03): identidade de autores e deduplicação determinística e conservadora.

Calculado na camada analítica sobre as ocorrências brutas do banco (uma por registro
curricular), como as demais regras do INC-02. Nenhum serviço externo, similaridade textual
ou inferência é usado.

Regras (docs/METHODOLOGY.md, RN-05/06 atualizadas no INC-03):
1. DOI válido normalizado é a evidência prioritária. Ocorrências com o mesmo DOI formam uma
   obra somente se forem da mesma categoria, com o mesmo título normalizado e anos
   compatíveis; caso contrário o DOI é marcado como conflitante e não é usado.
2. Sem DOI aplicável: chave composta categoria + situação (publicado/aceito) + título
   normalizado + ano, com veículo compatível (quando a categoria tem veículo) e ao menos um
   autor inequívoco em comum, sem DOIs válidos divergentes.
3. Registros sem título ou ano (ou sem veículo, quando a categoria o exige) ficam separados.
4. Aceitos e publicados nunca são unidos; a correspondência é apenas sinalizada.
5. Toda obra mantém a lista de ocorrências de origem.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from lattes_analytics.ingestion.ids import is_valid_lattes_id
from lattes_analytics.ingestion.text import REPLACEMENT_CHAR, normalize_text

if TYPE_CHECKING:
    import sqlite3

    from lattes_analytics.analytics.model import Person

# Identidade de autor (mesmo vocabulário do INC-02).
AUTHOR_ID = "ID"
AUTHOR_OWNER = "TITULAR"
AUTHOR_EXTERNAL_ID = "EXTERNO_POR_ID"
AUTHOR_CANDIDATE = "CANDIDATO_NOMINAL"
AUTHOR_AMBIGUOUS = "AMBIGUO"
AUTHOR_CONFLICT = "CONFLITO"
AUTHOR_NOT_ASSOCIATED = "NAO_ASSOCIADO"
CONFIRMED_AUTHOR = frozenset({AUTHOR_ID, AUTHOR_OWNER})

# Método de consolidação da obra.
METHOD_DOI = "DOI"
METHOD_DOI_KEY = "DOI_E_CHAVE_COMPOSTA"
METHOD_KEY = "CHAVE_COMPOSTA"
METHOD_SINGLE = "OCORRENCIA_UNICA"
METHOD_INSUFFICIENT = "DADOS_INSUFICIENTES"
METHODS = (METHOD_DOI, METHOD_DOI_KEY, METHOD_KEY, METHOD_SINGLE, METHOD_INSUFFICIENT)

GROUPS = ("bibliographic", "technical", "artistic")


def name_key(raw: str | None) -> str | None:
    if not raw or REPLACEMENT_CHAR in raw:
        return None
    return normalize_text(raw) or None


@dataclass
class Author:
    declared_name: str | None
    order: int | None
    declared_id: str | None
    name_key: str | None
    identity: str = AUTHOR_NOT_ASSOCIATED
    person_id: int | None = None
    candidate_ids: tuple[int, ...] = ()


@dataclass
class Occurrence:
    id: int
    owner_id: int
    curriculum_file: str
    xml_ref: str
    category: str
    group: str
    status: str | None
    nature: str | None
    title: str | None
    title_key: str | None
    year: int | None
    vehicle: str | None
    vehicle_key: str | None
    has_vehicle: bool  # a categoria possui veículo contextual
    doi_raw: str | None
    doi: str | None
    qualis_raw: str | None
    qualis_context: str | None
    authors: list[Author] = field(default_factory=list)
    doi_conflict: bool = False
    country: str | None = None  # INC-04: país de publicação declarado (não indica coautoria)

    @property
    def confirmed(self) -> set[int]:
        return {self.owner_id} | {
            a.person_id for a in self.authors if a.identity == AUTHOR_ID and a.person_id
        }

    @property
    def insufficient(self) -> str | None:
        """Motivo de dados insuficientes para a chave composta (None = suficiente)."""
        missing = [
            label
            for label, ok in (
                ("título", self.title_key),
                ("ano", self.year is not None),
                ("veículo", self.vehicle_key or not self.has_vehicle),
            )
            if not ok
        ]
        return ", ".join(missing) or None


@dataclass
class Work:
    id: int
    occurrences: list[Occurrence]
    method: str
    notes: list[str] = field(default_factory=list)
    related_published: int | None = None  # obra publicada correspondente (só para aceitos)

    @property
    def first(self) -> Occurrence:
        return self.occurrences[0]

    @property
    def category(self) -> str:
        return self.first.category

    @property
    def group(self) -> str:
        return self.first.group

    @property
    def status(self) -> str | None:
        return self.first.status

    @property
    def title(self) -> str | None:
        return next((o.title for o in self.occurrences if o.title), None)

    @property
    def year(self) -> int | None:
        return next((o.year for o in self.occurrences if o.year is not None), None)

    @property
    def vehicle(self) -> str | None:
        return next((o.vehicle for o in self.occurrences if o.vehicle), None)

    @property
    def doi(self) -> str | None:
        return next((o.doi for o in self.occurrences if o.doi and not o.doi_conflict), None)

    @property
    def qualis(self) -> list[tuple[str, str | None]]:
        return sorted({(o.qualis_raw, o.qualis_context) for o in self.occurrences if o.qualis_raw})

    @property
    def owners(self) -> set[int]:
        return {o.owner_id for o in self.occurrences}

    @property
    def researchers(self) -> set[int]:
        """Pesquisadores cadastrados confirmados: titulares das ocorrências e autores por ID."""
        return set().union(*(o.confirmed for o in self.occurrences))

    @property
    def candidates(self) -> set[int]:
        """Candidatos nominais (não confirmados), fora do conjunto confirmado."""
        found = {
            a.person_id
            for o in self.occurrences
            for a in o.authors
            if a.identity == AUTHOR_CANDIDATE and a.person_id
        }
        return found - self.researchers


@dataclass
class Production:
    occurrences: list[Occurrence]
    works: list[Work]
    collisions: int  # grupos de mesma chave composta que permaneceram em obras distintas
    doi_conflicts: int  # DOIs compartilhados por ocorrências incompatíveis

    def works_of(self, pid: int) -> list[Work]:
        return [w for w in self.works if pid in w.researchers]

    @property
    def countable_works(self) -> list[Work]:
        """Obras contadas nos indicadores (INC-05 §8): um artigo aceito associado a uma
        publicação correspondente é representado pela publicação, evitando dupla contagem; o
        registro aceito continua nas tabelas detalhadas e no perfil, sinalizado.
        """
        return [w for w in self.works if w.related_published is None]

    @property
    def superseded_works(self) -> list[Work]:
        return [w for w in self.works if w.related_published is not None]


# --- Identidade de autores ------------------------------------------------------------------


def resolve_author(
    a: Author, owner: Person, by_id: dict[str, int], by_name: dict[str, set[int]]
) -> None:
    """ID válido conhecido tem precedência; nome só gera candidato (nunca confirmação)."""
    declared = (a.declared_id or "").strip()
    matches = by_name.get(a.name_key, set()) if a.name_key else set()
    if is_valid_lattes_id(declared):
        pid = by_id.get(declared)
        if pid is None:
            a.identity = AUTHOR_EXTERNAL_ID  # ID de terceiro: nome não é usado
            return
        if matches and pid not in matches:
            a.identity, a.candidate_ids = AUTHOR_CONFLICT, tuple(sorted(matches | {pid}))
            return
        a.identity, a.person_id = AUTHOR_ID, pid
        return
    if a.name_key and a.name_key == owner.name_key and len(matches) <= 1:
        a.identity, a.person_id = AUTHOR_OWNER, owner.id  # o próprio titular, sem ID
        return
    if len(matches) == 1:
        a.identity, a.person_id = AUTHOR_CANDIDATE, next(iter(matches))
        a.candidate_ids = (a.person_id,)
    elif matches:
        a.identity, a.candidate_ids = AUTHOR_AMBIGUOUS, tuple(sorted(matches))
    else:
        a.identity = AUTHOR_NOT_ASSOCIATED


# --- Compatibilidade ------------------------------------------------------------------------


def _author_keys(o: Occurrence, owner: Person, ambiguous_names: set[str]) -> set[str]:
    """Autores inequívocos: IDs válidos declarados, titular e nomes completos não ambíguos."""
    keys: set[str] = set()
    if owner.lattes_id:
        keys.add("id:" + owner.lattes_id)
    if owner.name_key and owner.name_key not in ambiguous_names:
        keys.add("name:" + owner.name_key)
    for a in o.authors:
        if a.declared_id and is_valid_lattes_id(a.declared_id.strip()):
            keys.add("id:" + a.declared_id.strip())
        if a.name_key and a.name_key not in ambiguous_names:
            keys.add("name:" + a.name_key)
    return keys


def _named_ids(o: Occurrence, owner: Person) -> dict[str, set[str]]:
    named: dict[str, set[str]] = defaultdict(set)
    if owner.name_key and owner.lattes_id:
        named[owner.name_key].add(owner.lattes_id)
    for a in o.authors:
        if a.name_key and a.declared_id and is_valid_lattes_id(a.declared_id.strip()):
            named[a.name_key].add(a.declared_id.strip())
    return named


class _Compat:
    def __init__(self, persons: dict[int, Person], ambiguous_names: set[str]) -> None:
        self.persons = persons
        self.ambiguous = ambiguous_names
        self._keys: dict[int, set[str]] = {}
        self._named: dict[int, dict[str, set[str]]] = {}

    def keys(self, o: Occurrence) -> set[str]:
        if o.id not in self._keys:
            self._keys[o.id] = _author_keys(o, self.persons[o.owner_id], self.ambiguous)
        return self._keys[o.id]

    def named(self, o: Occurrence) -> dict[str, set[str]]:
        if o.id not in self._named:
            self._named[o.id] = _named_ids(o, self.persons[o.owner_id])
        return self._named[o.id]

    def authors_compatible(self, a: Occurrence, b: Occurrence) -> bool:
        if not self.keys(a) & self.keys(b):
            return False
        na, nb = self.named(a), self.named(b)
        # Conflito material: mesmo nome completo com IDs válidos diferentes.
        return all(na[k] == nb[k] for k in na.keys() & nb.keys())

    def composite(self, a: Occurrence, b: Occurrence) -> bool:
        if a.doi and b.doi and a.doi != b.doi:
            return False
        if a.has_vehicle and a.vehicle_key != b.vehicle_key:
            return False
        return self.authors_compatible(a, b)


def _doi_compatible(a: Occurrence, b: Occurrence) -> bool:
    return (
        a.category == b.category
        and bool(a.title_key)
        and a.title_key == b.title_key
        and (a.year is None or b.year is None or a.year == b.year)
    )


def _key(units: list[Occurrence]) -> tuple[str, str | None, str, int] | None:
    first = units[0]
    if any(o.insufficient for o in units):
        return None
    years = {o.year for o in units}
    if len(years) != 1:
        return None
    return (first.category, first.status, first.title_key or "", first.year or 0)


def deduplicate(occurrences: list[Occurrence], persons: dict[int, Person]) -> Production:
    name_index: dict[str, set[int]] = defaultdict(set)
    for p in persons.values():
        if p.name_key:
            name_index[p.name_key].add(p.id)
    ambiguous = {k for k, v in name_index.items() if len(v) > 1}
    compat = _Compat(persons, ambiguous)

    # 1) Unidades por DOI.
    by_doi: dict[str, list[Occurrence]] = defaultdict(list)
    for o in occurrences:
        if o.doi:
            by_doi[o.doi].append(o)
    doi_conflicts = 0
    unit_of: dict[int, list[Occurrence]] = {}
    for group in by_doi.values():
        if len(group) < 2:
            continue
        if all(_doi_compatible(a, b) for i, a in enumerate(group) for b in group[i + 1 :]):
            for o in group:
                unit_of[o.id] = group
        else:
            doi_conflicts += 1
            for o in group:
                o.doi_conflict = True
    units: list[list[Occurrence]] = []
    seen: set[int] = set()
    for o in occurrences:
        if o.id in seen:
            continue
        unit = unit_of.get(o.id, [o])
        seen.update(x.id for x in unit)
        units.append(unit)

    # 2) Chave composta sobre as unidades (agrupamento guloso determinístico, sem transitividade).
    clusters: list[list[list[Occurrence]]] = []
    by_key: dict[tuple[str, str | None, str, int], list[list[list[Occurrence]]]] = defaultdict(list)
    for unit in units:
        key = _key(unit)
        if key is None:
            clusters.append([unit])
            continue
        placed = False
        for cluster in by_key[key]:
            members = [o for u in cluster for o in u]
            if all(compat.composite(a, b) for a in unit for b in members):
                cluster.append(unit)
                placed = True
                break
        if not placed:
            cluster = [unit]
            by_key[key].append(cluster)
            clusters.append(cluster)
    collisions = sum(1 for groups in by_key.values() if len(groups) > 1)
    collided = {id(c) for groups in by_key.values() if len(groups) > 1 for c in groups}

    works: list[Work] = []
    for cluster in clusters:
        members = [o for u in cluster for o in u]
        doi_unit = any(len(u) > 1 for u in cluster)
        if len(members) == 1:
            method = METHOD_INSUFFICIENT if members[0].insufficient else METHOD_SINGLE
        elif doi_unit:
            method = METHOD_DOI if len(cluster) == 1 else METHOD_DOI_KEY
        else:
            method = METHOD_KEY
        notes: list[str] = []
        if any(o.doi_conflict for o in members):
            notes.append("DOI compartilhado por registros incompatíveis (não usado)")
        if id(cluster) in collided:
            notes.append("mesma chave composta de outra obra; mantidas separadas")
        if method == METHOD_INSUFFICIENT:
            notes.append("sem " + (members[0].insufficient or ""))
        works.append(Work(len(works) + 1, members, method, notes))
    _link_accepted(works, compat)
    return Production(occurrences, works, collisions, doi_conflicts)


def _link_accepted(works: list[Work], compat: _Compat) -> None:
    """Aceito -> publicado somente com DOI igual ou título + autoria compatíveis; único."""
    published = [w for w in works if w.category == "ARTIGO-PUBLICADO"]
    by_title: dict[str, list[Work]] = defaultdict(list)
    by_doi: dict[str, list[Work]] = defaultdict(list)
    for w in published:
        if w.first.title_key:
            by_title[w.first.title_key].append(w)
        if w.doi:
            by_doi[w.doi].append(w)
    for w in works:
        if w.category != "ARTIGO-ACEITO-PARA-PUBLICACAO":
            continue
        candidates = by_doi.get(w.doi, []) if w.doi else []
        if not candidates and w.first.title_key:
            candidates = [
                p
                for p in by_title.get(w.first.title_key, [])
                if all(
                    compat.authors_compatible(a, b) for a in w.occurrences for b in p.occurrences
                )
            ]
        if len(candidates) == 1:
            w.related_published = candidates[0].id


# --- Carga ----------------------------------------------------------------------------------


def load_occurrences(conn: sqlite3.Connection) -> list[Occurrence]:
    authors: dict[int, list[Author]] = defaultdict(list)
    for r in conn.execute(
        "SELECT publication_id, declared_name, author_order, declared_lattes_id "
        "FROM publication_authors ORDER BY publication_id, author_order, id"
    ):
        authors[r["publication_id"]].append(
            Author(
                r["declared_name"],
                r["author_order"],
                r["declared_lattes_id"],
                name_key(r["declared_name"]),
            )
        )
    return [
        Occurrence(
            id=r["id"],
            owner_id=r["owner_id"],
            curriculum_file=r["file_name"],
            xml_ref=r["xml_ref"],
            category=r["category"],
            group=r["category_group"],
            status=r["publication_status"],
            nature=r["nature"],
            title=r["title"],
            title_key=name_key(r["title"]),
            year=r["year"],
            vehicle=r["vehicle"],
            vehicle_key=name_key(r["vehicle"]),
            has_vehicle=r["vehicle_type"] is not None,
            doi_raw=r["doi_raw"],
            doi=r["doi"],
            qualis_raw=r["qualis_raw"],
            qualis_context=r["qualis_context"],
            authors=authors.get(r["id"], []),
            country=r["country"],
        )
        for r in conn.execute(
            "SELECT p.*, s.researcher_id AS owner_id, s.xml_ref, c.file_name "
            "FROM publications p JOIN publication_sources s ON s.publication_id = p.id "
            "JOIN curricula c ON c.id = s.curriculum_id ORDER BY p.id"
        )
    ]


def person_indexes(persons: Iterable[Person]) -> tuple[dict[str, int], dict[str, set[int]]]:
    by_id: dict[str, int] = {}
    by_name: dict[str, set[int]] = defaultdict(set)
    for p in persons:
        if p.lattes_id:
            by_id[p.lattes_id] = p.id
        if p.name_key:
            by_name[p.name_key].add(p.id)
    return by_id, by_name


def build_production(conn: sqlite3.Connection, persons: dict[int, Person]) -> Production:
    occurrences = load_occurrences(conn)
    by_id, by_name = person_indexes(persons.values())
    for o in occurrences:
        for a in o.authors:
            resolve_author(a, persons[o.owner_id], by_id, by_name)
    return deduplicate(occurrences, persons)
