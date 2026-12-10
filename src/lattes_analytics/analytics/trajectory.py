"""Indicadores do INC-04: atuação profissional, eventos, internacionalização e bolsas.

Cada função devolve coleções completas do recorte (a paginação é aplicada só na apresentação);
cards, gráficos e tabelas usam sempre o universo filtrado. Ocorrências curriculares, pessoas
distintas e países são contados e rotulados separadamente.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Any

from lattes_analytics.analytics.career import (
    BRAZIL,
    COUNTRY_DIVERGENT,
    COUNTRY_NOT_INFORMED,
    JOB_CURRENT,
    JOB_NO_END,
    JOB_SITUATIONS,
    ORGANIZATION,
    PARTICIPATION,
    EventRecord,
    Job,
    country_key,
    distinct_events,
    is_foreign,
)
from lattes_analytics.analytics.filters import INTERNATIONAL_NATURES, Filters
from lattes_analytics.analytics.indicators import in_profile, name_search
from lattes_analytics.analytics.model import (
    EDUCATION_CATEGORIES,
    SCHOLARSHIP_NO,
    SCHOLARSHIP_STATUSES,
    SCHOLARSHIP_UNKNOWN,
    SCHOLARSHIP_YES,
    Education,
    Model,
    Person,
)
from lattes_analytics.ingestion.xml_parser import EVENT_PARTICIPATION_TAGS

TOP_INSTITUTIONS = 15
EVENT_WORK_CATEGORY = "TRABALHO-EM-EVENTOS"
AGENCY_NOT_INFORMED = "AGENCIA_NAO_INFORMADA"
PROFILE_KEYS = ("docente", "discente")


def _persons(model: Model, f: Filters) -> set[int]:
    """Perfil + busca por nome (pesquisador)."""
    selected = (p for p in model.persons.values() if in_profile(p, f.perfil))
    return {p.id for p in name_search(selected, f.q)}


def _count_rows(items: Iterable[Any], key: Callable[[Any], Any], person: Callable[[Any], int]):
    groups: dict[Any, list[Any]] = defaultdict(list)
    for item in items:
        groups[key(item)].append(item)
    rows = [
        {"key": k, "count": len(v), "persons": len({person(i) for i in v})}
        for k, v in groups.items()
    ]
    return sorted(rows, key=lambda r: (-r["count"], str(r["key"])))


def _year_sort(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(
        rows, key=lambda r: (r["key"] == "sem-ano", r["key"] if r["key"] != "sem-ano" else 0)
    )


def _by_profile(model: Model, items: list[Any], person: Callable[[Any], int], **counters):
    """Distribuição por perfil; quem tem os dois papéis aparece nos dois (não aditivo)."""
    rows = []
    for key in PROFILE_KEYS:
        mine = [i for i in items if in_profile(model.persons[person(i)], key)]
        row: dict[str, Any] = {
            "key": key,
            "count": len(mine),
            "persons": len({person(i) for i in mine}),
        }
        for name, fn in counters.items():
            row[name] = sum(1 for i in mine if fn(i))
        rows.append(row)
    return rows


def _person_sort(row: dict[str, Any]) -> tuple[Any, ...]:
    return (-row["count"], row["person"].sort_key)


# --- Atuação profissional ---------------------------------------------------------------------


def job_in_scope(job: Job, f: Filters, reference) -> bool:
    return (
        (f.instituicao is None or job.institution == f.instituicao)
        and (f.vinc_tipo is None or job.kind == f.vinc_tipo)
        and (f.vinc_situacao is None or job.situation(reference) == f.vinc_situacao)
    )


def career_view(model: Model, f: Filters) -> dict[str, Any]:
    persons = model.persons
    pop = _persons(model, f)
    scoped = [
        j for j in model.career.jobs if j.person_id in pop and job_in_scope(j, f, model.reference)
    ]
    # Com período, vínculo sem ano de início fica fora (contado à parte).
    jobs = [j for j in scoped if not f.has_period or j.active_in(f.ano_ini, f.ano_fim)]
    situation = {j.id: j.situation(model.reference) for j in jobs}
    tasks_index = model.career.tasks_by_activity
    activities = {(j.person_id, j.activity_ref) for j in jobs}
    tasks = [t for key in sorted(activities) for t in tasks_index.get(key, [])]

    by_situation = Counter(situation.values())
    institutions = _count_rows(
        jobs, lambda j: j.institution or "Instituição não informada", lambda j: j.person_id
    )
    listed = sorted(
        jobs,
        key=lambda j: (persons[j.person_id].sort_key, j.start_year or 0, j.start_month or 0, j.id),
    )
    by_person: dict[int, list[Job]] = defaultdict(list)
    for j in jobs:
        by_person[j.person_id].append(j)
    return {
        "cards": {
            "occurrences": len(jobs),
            "persons": len(by_person),
            "institutions": len({j.institution for j in jobs if j.institution}),
            "current": by_situation.get(JOB_CURRENT, 0),
            "no_end": by_situation.get(JOB_NO_END, 0),
            "without_start": sum(1 for j in scoped if j.start_year is None),
            "excluded_without_start": f.has_period and any(j.start_year is None for j in scoped),
            "population": len(pop),
        },
        "by_situation": [
            {
                "key": s,
                "count": by_situation.get(s, 0),
                "persons": len({j.person_id for j in jobs if situation[j.id] == s}),
            }
            for s in JOB_SITUATIONS
        ],
        "by_type": _count_rows(jobs, lambda j: j.kind, lambda j: j.person_id),
        "by_institution": institutions[:TOP_INSTITUTIONS],
        "institutions_total": len(institutions),
        "institution_rows": institutions,
        "by_profile": _by_profile(
            model,
            jobs,
            lambda j: j.person_id,
            current=lambda j: situation[j.id] == JOB_CURRENT,
        ),
        "by_start_year": _year_sort(
            _count_rows(
                jobs,
                lambda j: j.start_year if j.start_year is not None else "sem-ano",
                lambda j: j.person_id,
            )
        ),
        "tasks": _count_rows(tasks, lambda t: t.category, lambda t: t.person_id),
        "tasks_total": len(tasks),
        "persons": sorted(
            (
                {
                    "person": persons[pid],
                    "count": len(mine),
                    "institutions": len({j.institution for j in mine if j.institution}),
                    "current": sum(1 for j in mine if situation[j.id] == JOB_CURRENT),
                }
                for pid, mine in by_person.items()
            ),
            key=_person_sort,
        ),
        "jobs": [_job_row(model, j) for j in listed],
    }


def _job_row(model: Model, j: Job) -> dict[str, Any]:
    return {
        "job": j,
        "person": model.persons[j.person_id],
        "situation": j.situation(model.reference),
        "tasks": model.career.tasks_by_activity.get((j.person_id, j.activity_ref), []),
    }


# --- Eventos ----------------------------------------------------------------------------------


def event_in_scope(e: EventRecord, f: Filters, *, period: bool = True) -> bool:
    return (
        (f.evt_categoria is None or e.category == f.evt_categoria)
        and (f.evt_forma is None or e.form == f.evt_forma)
        and (f.pais is None or e.country == f.pais)
        and (not period or f.in_period(e.year))
    )


def events_view(model: Model, f: Filters) -> dict[str, Any]:
    persons = model.persons
    pop = _persons(model, f)
    scoped = [
        e for e in model.career.events if e.person_id in pop and event_in_scope(e, f, period=False)
    ]
    records = [e for e in scoped if f.in_period(e.year)]
    participations = [e for e in records if e.form == PARTICIPATION]
    organizations = [e for e in records if e.form == ORGANIZATION]
    # Trabalhos publicados em eventos pertencem à produção (obras únicas); exibidos à parte.
    event_works = [
        w
        for w in model.production.works
        if w.category == EVENT_WORK_CATEGORY and w.researchers & pop and f.in_period(w.year)
    ]
    categories = [c for c in EVENT_PARTICIPATION_TAGS if any(e.category == c for e in records)]
    by_year: dict[Any, list[EventRecord]] = defaultdict(list)
    for e in records:
        by_year[e.year if e.year is not None else "sem-ano"].append(e)
    by_person: dict[int, list[EventRecord]] = defaultdict(list)
    for e in records:
        by_person[e.person_id].append(e)
    listed = sorted(
        records,
        key=lambda e: (-(e.year or 0), e.category, persons[e.person_id].sort_key, e.id),
    )
    return {
        "cards": {
            "records": len(records),
            "participations": len(participations),
            "organizations": len(organizations),
            "events": distinct_events(records),
            "persons": len(by_person),
            "without_year": sum(1 for e in scoped if e.year is None),
            "excluded_without_year": f.has_period and any(e.year is None for e in scoped),
            "event_works": len(event_works),
            "population": len(pop),
        },
        "by_category": [
            {
                "key": c,
                "count": sum(1 for e in records if e.category == c),
                "persons": len({e.person_id for e in records if e.category == c}),
                "events": distinct_events([e for e in records if e.category == c]),
            }
            for c in categories
        ],
        "by_year": _year_sort(
            [
                {
                    "key": y,
                    "count": len(v),
                    "participations": sum(1 for e in v if e.form == PARTICIPATION),
                    "organizations": sum(1 for e in v if e.form == ORGANIZATION),
                }
                for y, v in by_year.items()
            ]
        ),
        "by_profile": _by_profile(
            model,
            records,
            lambda e: e.person_id,
            participations=lambda e: e.form == PARTICIPATION,
            organizations=lambda e: e.form == ORGANIZATION,
        ),
        "by_country": _count_rows(records, lambda e: e.country, lambda e: e.person_id),
        "persons": sorted(
            (
                {
                    "person": persons[pid],
                    "count": len(mine),
                    "participations": sum(1 for e in mine if e.form == PARTICIPATION),
                    "organizations": sum(1 for e in mine if e.form == ORGANIZATION),
                    "events": distinct_events(mine),
                }
                for pid, mine in by_person.items()
            ),
            key=_person_sort,
        ),
        "records": [{"event": e, "person": persons[e.person_id]} for e in listed],
    }


# --- Internacionalização ----------------------------------------------------------------------


@dataclass
class Activity:
    """Uma ocorrência curricular com país declarado (ou não informado), por natureza."""

    nature: str
    ref: str
    persons: set[int]
    countries: set[str]
    year: int | None
    description: str
    institutions: dict[str, str] = field(default_factory=dict)  # instituição -> país

    @property
    def foreign(self) -> set[str]:
        return {c for c in self.countries if is_foreign(c)}


def _activities(model: Model, pop: set[int]) -> list[Activity]:
    items: list[Activity] = []
    for e in model.academic_educations:
        if e.researcher_id not in pop:
            continue
        c = country_key(e.institution_country)
        items.append(
            Activity(
                "FORMACAO",
                f"edu:{e.id}",
                {e.researcher_id},
                {c},
                e.start_year,
                f"{e.category} — {e.course_name or 'curso não informado'}",
                {e.institution_name: c} if e.institution_name else {},
            )
        )
    for j in model.career.jobs:
        if j.person_id not in pop:
            continue
        items.append(
            Activity(
                "ATUACAO",
                f"job:{j.id}",
                {j.person_id},
                {j.country},
                j.start_year,
                j.kind,
                {j.institution: j.country} if j.institution else {},
            )
        )
    for ev in model.career.events:
        if ev.person_id not in pop:
            continue
        nature = "EVENTO_ORGANIZACAO" if ev.form == ORGANIZATION else "EVENTO_PARTICIPACAO"
        items.append(
            Activity(nature, f"evt:{ev.id}", {ev.person_id}, {ev.country}, ev.year, ev.name or "")
        )
    for w in model.production.works:
        members = w.researchers & pop
        if not members:
            continue
        declared = {country_key(o.country) for o in w.occurrences} - {COUNTRY_NOT_INFORMED}
        # Países distintos entre registros da mesma obra: divergente (não estrangeiro).
        countries = {COUNTRY_DIVERGENT} if len(declared) > 1 else declared or {COUNTRY_NOT_INFORMED}
        items.append(
            Activity("PRODUCAO", f"obra:{w.id}", members, countries, w.year, w.title or "")
        )
    for p in model.projects.projects:
        members = p.researchers & pop
        if not members:
            continue
        institutions: dict[str, str] = {}
        for r in p.records:
            if r.institution:
                institutions[r.institution] = country_key(r.institution_country)
            for fu in r.funders:
                if fu.institution:
                    institutions[fu.institution] = country_key(fu.country)
        countries = set(institutions.values()) - {COUNTRY_NOT_INFORMED}
        items.append(
            Activity(
                "PROJETO",
                f"proj:{p.id}",
                members,
                countries or {COUNTRY_NOT_INFORMED},
                p.start_year,
                p.title or "",
                institutions,
            )
        )
    return items


def international_view(model: Model, f: Filters) -> dict[str, Any]:
    persons = model.persons
    pop = _persons(model, f)
    items = [
        a
        for a in _activities(model, pop)
        if (f.intl_natureza is None or a.nature == f.intl_natureza)
        and (f.pais is None or f.pais in a.countries)
        and f.in_period(a.year)
    ]
    foreign_items = [a for a in items if a.foreign]
    natures = []
    for n in INTERNATIONAL_NATURES:
        mine = [a for a in items if a.nature == n]
        natures.append(
            {
                "key": n,
                "count": len(mine),
                "foreign": sum(1 for a in mine if a.foreign),
                "brazil": sum(1 for a in mine if BRAZIL in a.countries),
                "not_informed": sum(1 for a in mine if a.countries == {COUNTRY_NOT_INFORMED}),
                "divergent": sum(1 for a in mine if COUNTRY_DIVERGENT in a.countries),
                "persons": len({p for a in mine if a.foreign for p in a.persons}),
                "countries": len({c for a in mine for c in a.foreign}),
            }
        )
    by_country: dict[str, dict[str, Any]] = {}
    for a in foreign_items:
        for c in a.foreign:
            row = by_country.setdefault(
                c,
                {"key": c, "count": 0, "people": set(), **dict.fromkeys(INTERNATIONAL_NATURES, 0)},
            )
            row["count"] += 1
            row[a.nature] += 1
            row["people"] |= a.persons
    country_rows = sorted(
        ({**r, "persons": len(r.pop("people"))} for r in by_country.values()),
        key=lambda r: (-r["count"], r["key"]),
    )
    institutions: dict[tuple[str, str], dict[str, Any]] = {}
    for a in foreign_items:
        for name, c in a.institutions.items():
            if not is_foreign(c):
                continue
            row = institutions.setdefault(
                (name, c),
                {"key": name, "country": c, "natures": set(), "people": set(), "count": 0},
            )
            row["natures"].add(a.nature)
            row["people"] |= a.persons
            row["count"] += 1
    institution_rows = sorted(
        (
            {**r, "natures": sorted(r["natures"]), "persons": len(r["people"])}
            for r in institutions.values()
        ),
        key=lambda r: (-r["count"], r["key"]),
    )
    for r in institution_rows:
        r.pop("people")
    person_ids = {p for a in foreign_items for p in a.persons}
    person_rows = sorted(
        (
            {
                "person": persons[pid],
                "count": sum(1 for a in foreign_items if pid in a.persons),
                "countries": sorted(
                    {c for a in foreign_items if pid in a.persons for c in a.foreign}
                ),
                "natures": sorted({a.nature for a in foreign_items if pid in a.persons}),
            }
            for pid in person_ids
        ),
        key=_person_sort,
    )
    return {
        "cards": {
            "records": len(items),
            "foreign": len(foreign_items),
            "not_informed": sum(1 for a in items if a.countries == {COUNTRY_NOT_INFORMED}),
            "countries": len(country_rows),
            "persons": len(person_ids),
            "population": len(pop),
        },
        "natures": natures,
        "by_country": country_rows,
        "institutions": institution_rows,
        "persons": person_rows,
        "natures_order": INTERNATIONAL_NATURES,
    }


# --- Bolsas -----------------------------------------------------------------------------------


def _scholarship_counts(items: list[Education]) -> dict[str, int]:
    counts = Counter(e.scholarship_status for e in items)
    return {s: counts.get(s, 0) for s in SCHOLARSHIP_STATUSES}


def scholarship_view(model: Model, f: Filters) -> dict[str, Any]:
    persons = model.persons
    pop = _persons(model, f)
    scoped = [
        e
        for e in model.academic_educations
        if e.researcher_id in pop
        and (f.form_categoria is None or e.category == f.form_categoria)
        and (f.bolsa is None or e.scholarship_status == f.bolsa)
    ]
    items = [e for e in scoped if f.in_period(e.start_year)]
    with_yes = {e.researcher_id for e in items if e.scholarship_status == SCHOLARSHIP_YES}
    explicit = {e.researcher_id for e in items if e.scholarship_status != SCHOLARSHIP_UNKNOWN}
    by_level = []
    for c in EDUCATION_CATEGORIES:
        mine = [e for e in items if e.category == c]
        if mine:
            by_level.append(
                {
                    "key": c,
                    "count": len(mine),
                    **_scholarship_counts(mine),
                    "persons": len(
                        {e.researcher_id for e in mine if e.scholarship_status == SCHOLARSHIP_YES}
                    ),
                }
            )
    yes_items = [e for e in items if e.scholarship_status == SCHOLARSHIP_YES]
    years: dict[Any, list[Education]] = defaultdict(list)
    for e in items:
        years[e.start_year if e.start_year is not None else "sem-ano"].append(e)
    listed = sorted(
        items,
        key=lambda e: (persons[e.researcher_id].sort_key, e.start_year or 0, e.id),
    )
    return {
        "cards": {
            "records": len(items),
            **_scholarship_counts(items),
            "persons_with": len(with_yes),
            "persons_explicit": len(explicit),
            "persons": len({e.researcher_id for e in items}),
            "without_year": sum(1 for e in scoped if e.start_year is None),
            "excluded_without_year": f.has_period and any(e.start_year is None for e in scoped),
        },
        "by_level": by_level,
        "by_agency": _count_rows(
            yes_items, lambda e: e.agency or AGENCY_NOT_INFORMED, lambda e: e.researcher_id
        ),
        "by_profile": [
            {
                **row,
                "persons_with": len(
                    {
                        e.researcher_id
                        for e in yes_items
                        if in_profile(persons[e.researcher_id], row["key"])
                    }
                ),
            }
            for row in _by_profile(
                model,
                items,
                lambda e: e.researcher_id,
                **{
                    s: (lambda e, s=s: e.scholarship_status == s)
                    for s in (SCHOLARSHIP_YES, SCHOLARSHIP_NO, SCHOLARSHIP_UNKNOWN)
                },
            )
        ],
        "by_year": _year_sort(
            [{"key": y, "count": len(v), **_scholarship_counts(v)} for y, v in years.items()]
        ),
        "rows": [{"education": e, "person": persons[e.researcher_id]} for e in listed],
    }


# --- Perfis -----------------------------------------------------------------------------------


def person_trajectory(model: Model, pid: int) -> dict[str, Any]:
    """Trajetória cronológica resumida, eventos e bolsas de uma pessoa (registros curriculares)."""
    person: Person = model.persons[pid]
    jobs = sorted(
        (j for j in model.career.jobs if j.person_id == pid),
        key=lambda j: (j.start_year is None, j.start_year or 0, j.start_month or 0, j.id),
    )
    events = sorted(
        (e for e in model.career.events if e.person_id == pid),
        key=lambda e: (-(e.year or 0), e.category, e.id),
    )
    educations = [e for e in model.academic_educations if e.researcher_id == pid]
    return {
        "person": person,
        "jobs": [_job_row(model, j) for j in jobs],
        "events": events,
        "participations": sum(1 for e in events if e.form == PARTICIPATION),
        "organizations": sum(1 for e in events if e.form == ORGANIZATION),
        "distinct_events": distinct_events(events),
        "scholarships": _scholarship_counts(educations),
    }
