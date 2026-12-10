"""Indicadores do INC-02 calculados sobre o modelo analítico.

Cada função devolve estruturas simples consumidas igualmente por cards, tabelas e gráficos,
para que a regra de cálculo exista em um único lugar. Universos sobrepostos nunca são somados.
"""

from __future__ import annotations

import sqlite3
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from lattes_analytics.analytics.career import BRAZIL, country_key, is_foreign
from lattes_analytics.analytics.filters import NO_YEAR, Filters
from lattes_analytics.analytics.model import (
    CONCLUDED,
    EDUCATION_CATEGORIES,
    EDUCATION_RANK,
    EDUCATION_STATUSES,
    ID_MATCH,
    IDENTITY_STATUSES,
    IN_PROGRESS,
    LEVELS,
    LINK_CONFIRMED,
    LINK_STATUSES,
    MODALITY_MBA,
    MODALITY_PROFESSIONAL,
    NAME_CANDIDATE,
    ORIGINS,
    SITUATIONS,
    UPDATE_BANDS,
    Education,
    Enrollment,
    Model,
    Person,
    Supervision,
    update_age_days,
    update_band,
)
from lattes_analytics.analytics.periods import fill_years, period_summary
from lattes_analytics.ingestion.text import normalize_text
from lattes_analytics.ingestion.xml_parser import SUPERVISION_GROUPS

TOP_LIMIT = 25


@dataclass(frozen=True)
class Ratio:
    numerator: int
    denominator: int

    @property
    def pct(self) -> str | None:
        """Duas casas decimais; denominador zero = indisponível (None)."""
        if self.denominator == 0:
            return None
        return f"{100 * self.numerator / self.denominator:.2f}".replace(".", ",") + "%"


# --- Recortes ---------------------------------------------------------------------------------


def in_profile(person: Person, perfil: str) -> bool:
    if perfil == "docente":
        return person.is_faculty
    if perfil == "discente":
        return person.is_student
    return True


def profile_persons(model: Model, f: Filters, *, use_update: bool = True) -> list[Person]:
    return [
        p
        for p in model.persons.values()
        if in_profile(p, f.perfil)
        and (
            not use_update
            or f.atualizacao is None
            or update_band(p, model.reference) == f.atualizacao
        )
    ]


def enrollment_matches(e: Enrollment, f: Filters) -> bool:
    """Todos os filtros de vínculo são satisfeitos pelo MESMO vínculo."""
    if f.ano is not None:
        if f.ano == NO_YEAR:
            if e.entry_year is not None:
                return False
        elif e.entry_year != int(f.ano):
            return False
    if f.nivel is not None and e.level != f.nivel:
        return False
    if f.situacao is not None and e.situation != f.situacao:
        return False
    return f.orientador is None or e.advisor_id == f.orientador


def filter_enrollments(model: Model, f: Filters) -> list[Enrollment]:
    return [e for e in model.enrollments if enrollment_matches(e, f)]


def name_search(persons: Iterable[Person], q: str) -> list[Person]:
    """Busca por substring do nome normalizado (somente listagens; não associa identidades)."""
    needle = normalize_text(q)
    selected = [p for p in persons if not needle or needle in normalize_text(p.name)]
    return sorted(selected, key=lambda p: p.sort_key)


# --- BF-01: visão geral -----------------------------------------------------------------------


def _coverage(persons: Iterable[Person]) -> Ratio:
    items = list(persons)
    return Ratio(sum(1 for p in items if p.curriculum is not None), len(items))


def update_distribution(model: Model, persons: list[Person]) -> dict[str, Any]:
    with_cv = [p for p in persons if p.curriculum is not None]
    rows = []
    for band in UPDATE_BANDS:
        members = [p for p in persons if update_band(p, model.reference) == band]
        rows.append(
            {
                "key": band,
                "faculty": sum(1 for p in members if p.is_faculty),
                "students": sum(1 for p in members if p.is_student),
                "total": len(members),
                "share": None if band == "sem_curriculo" else Ratio(len(members), len(with_cv)),
            }
        )
    return {"rows": rows, "curricula": len(with_cv), "persons": len(persons)}


def dashboard(model: Model, f: Filters) -> dict[str, Any]:
    persons = list(model.persons.values())
    faculty = [p for p in persons if p.is_faculty]
    students = [p for p in persons if p.is_student]
    enrollments = filter_enrollments(model, f)
    student_ids = {e.researcher_id for e in enrollments}

    by_level = []
    for level in LEVELS:
        items = [e for e in enrollments if e.level == level]
        if items:
            by_level.append(
                {
                    "key": level,
                    "enrollments": len(items),
                    "persons": len({e.researcher_id for e in items}),
                    "originals": sorted({e.level_raw for e in items if e.level_raw}),
                }
            )
    years: dict[str, list[Enrollment]] = defaultdict(list)
    for e in enrollments:
        years[str(e.entry_year) if e.entry_year is not None else NO_YEAR].append(e)
    by_year = [
        {
            "key": key,
            "enrollments": len(items),
            "persons": len({e.researcher_id for e in items}),
        }
        for key, items in sorted(years.items(), key=lambda kv: (kv[0] == NO_YEAR, kv[0]))
    ]
    situations = []
    for sit in SITUATIONS:
        items = [e for e in enrollments if e.situation == sit]
        situations.append(
            {
                "key": sit,
                "enrollments": len(items),
                "persons": len({e.researcher_id for e in items}),
            }
        )
    reasons = Counter(
        (e.situation, e.situation_reason) for e in enrollments if e.situation != CONCLUDED
    )
    degree = [e for e in enrollments if e.is_degree_conclusion]
    postdoc = [e for e in enrollments if e.situation == CONCLUDED and e.level == "POS_DOUTORADO"]
    with_advisor = [e for e in enrollments if e.advisor_id is not None]

    advisees: dict[int, set[int]] = {p.id: set() for p in faculty}
    advisee_links: dict[int, int] = dict.fromkeys(advisees, 0)
    for e in with_advisor:
        advisees.setdefault(e.advisor_id, set()).add(e.researcher_id)  # type: ignore[arg-type]
        advisee_links[e.advisor_id] = advisee_links.get(e.advisor_id, 0) + 1  # type: ignore[index]
    histogram = Counter(len(v) for v in advisees.values())

    return {
        "global": {
            "persons": len(persons),
            "faculty": len(faculty),
            "students": len(students),
            "both": sum(1 for p in persons if p.is_faculty and p.is_student),
            "enrollments": len(model.enrollments),
            "curricula": sum(1 for p in persons if p.curriculum is not None),
            "coverage": _coverage(persons),
            "coverage_faculty": _coverage(faculty),
            "coverage_students": _coverage(students),
        },
        "profile": {
            "persons": len(profile_persons(model, f)),
            "coverage": _coverage(profile_persons(model, f)),
        },
        "segment": {
            "enrollments": len(enrollments),
            "students": len(student_ids),
            "with_advisor": len(with_advisor),
            "without_advisor": len(enrollments) - len(with_advisor),
            "advisor_coverage": Ratio(len(with_advisor), len(enrollments)),
            "by_level": by_level,
            "by_year": by_year,
            "situations": situations,
            "reasons": [
                {"situation": s, "reason": r, "enrollments": n}
                for (s, r), n in sorted(reasons.items(), key=lambda kv: (-kv[1], kv[0]))
            ],
            "degree_enrollments": len(degree),
            "degree_persons": len({e.researcher_id for e in degree}),
            "postdoc_concluded": len(postdoc),
            "in_progress_persons": len(
                {e.researcher_id for e in enrollments if e.situation == IN_PROGRESS}
            ),
        },
        "updates": update_distribution(model, profile_persons(model, f, use_update=False)),
        "advisees": {
            "histogram": [{"key": str(n), "faculty": histogram[n]} for n in sorted(histogram)],
            "rows": sorted(
                (
                    {
                        "person": model.persons[pid],
                        "persons": len(students_set),
                        "enrollments": advisee_links.get(pid, 0),
                    }
                    for pid, students_set in advisees.items()
                    if pid in model.persons
                ),
                key=lambda r: (-r["persons"], -r["enrollments"], r["person"].sort_key),
            ),
        },
    }


# --- BF-02/03: listagens e perfis -------------------------------------------------------------


def _person_summary(model: Model, p: Person) -> dict[str, Any]:
    return {
        "person": p,
        "band": update_band(p, model.reference),
        "age_days": update_age_days(p, model.reference),
        "highest": model.highest_degree.get(p.id),
    }


def latest_enrollment(items: list[Enrollment]) -> Enrollment | None:
    """Vínculo mais recente por ano de ingresso (resumo da listagem; detalhes no perfil)."""
    if not items:
        return None
    return max(items, key=lambda e: (e.entry_year or 0, e.id))


def faculty_rows(model: Model, f: Filters) -> list[dict[str, Any]]:
    enrollments = filter_enrollments(model, f)
    occurrences = Counter(s.owner_id for s in model.supervisions)
    rows = []
    for p in name_search((p for p in profile_persons(model, f) if p.is_faculty), f.q):
        mine = [e for e in enrollments if e.advisor_id == p.id]
        rows.append(
            {
                **_person_summary(model, p),
                "advisee_persons": len({e.researcher_id for e in mine}),
                "advisee_enrollments": len(mine),
                "occurrences": occurrences.get(p.id, 0),
            }
        )
    return rows


def student_rows(model: Model, f: Filters) -> list[dict[str, Any]]:
    enrollments = filter_enrollments(model, f)
    by_person: dict[int, list[Enrollment]] = defaultdict(list)
    for e in enrollments:
        by_person[e.researcher_id].append(e)
    rows = []
    for p in name_search((p for p in profile_persons(model, f) if p.is_student), f.q):
        mine = by_person.get(p.id, [])
        if f.has_enrollment_filter and not mine:
            continue
        rows.append(
            {
                **_person_summary(model, p),
                "enrollments": mine,
                "latest": latest_enrollment(mine),
                "levels": sorted({e.level for e in mine}),
                "situations": sorted({e.situation for e in mine}),
            }
        )
    return rows


def _supervision_view(model: Model, s: Supervision) -> dict[str, Any]:
    """Evidência mínima; nome do orientando só quando é pessoa da população discente."""
    shown = s.person_id if s.identity in (ID_MATCH, NAME_CANDIDATE) else None
    return {
        "s": s,
        "owner": model.persons[s.owner_id],
        "person": model.persons.get(shown) if shown else None,
        "candidates": [model.persons[c] for c in s.candidate_ids if c in model.persons],
        "enrollment": model.enrollment_by_id.get(s.enrollment_id) if s.enrollment_id else None,
    }


def _relation_view(model: Model, rel, enrollments: dict[int, Enrollment]) -> dict[str, Any]:
    e = enrollments[rel.enrollment_id]
    return {
        "relation": rel,
        "advisor": model.persons[rel.advisor_id],
        "student": model.persons[e.researcher_id],
        "enrollment": e,
    }


def faculty_profile(model: Model, pid: int) -> dict[str, Any] | None:
    p = model.persons.get(pid)
    if p is None or not p.is_faculty:
        return None
    enrollments = model.enrollment_by_id
    institutional = [e for e in model.enrollments if e.advisor_id == pid]
    relations = [
        _relation_view(model, r, enrollments)
        for (adv, _), r in sorted(model.relations.items())
        if adv == pid
    ]
    sups = [s for s in model.supervisions if s.owner_id == pid]
    matrix = Counter((s.category_group, s.situation) for s in sups)
    return {
        **_person_summary(model, p),
        "educations": [e for e in model.academic_educations if e.researcher_id == pid],
        "institutional": [
            {"enrollment": e, "student": model.persons[e.researcher_id]} for e in institutional
        ],
        "institutional_persons": len({e.researcher_id for e in institutional}),
        "relations": relations,
        "occurrence_matrix": [
            {"category": c, "situation": sit, "count": n} for (c, sit), n in sorted(matrix.items())
        ],
        "occurrences_total": len(sups),
        "confirmed": [_supervision_view(model, s) for s in sups if s.link == LINK_CONFIRMED],
        "others": [_supervision_view(model, s) for s in sups if s.link != LINK_CONFIRMED],
    }


def student_profile(model: Model, pid: int) -> dict[str, Any] | None:
    p = model.persons.get(pid)
    if p is None or not p.is_student:
        return None
    mine = [e for e in model.enrollments if e.researcher_id == pid]
    by_enrollment: dict[int, list[dict[str, Any]]] = defaultdict(list)
    index = model.enrollment_by_id
    for (_, eid), rel in sorted(model.relations.items()):
        if eid in index and index[eid].researcher_id == pid:
            by_enrollment[eid].append(_relation_view(model, rel, index))
    related = [
        _supervision_view(model, s)
        for s in model.supervisions
        if s.link != LINK_CONFIRMED and (s.person_id == pid or pid in s.candidate_ids)
    ]
    return {
        **_person_summary(model, p),
        "educations": [e for e in model.academic_educations if e.researcher_id == pid],
        "enrollments": [{"enrollment": e, "relations": by_enrollment.get(e.id, [])} for e in mine],
        "related": related,
        "own_occurrences": sum(1 for s in model.supervisions if s.owner_id == pid),
    }


# --- BF-04: orientações -----------------------------------------------------------------------


def _students_with_multiple(pairs: set[tuple[int, int]]) -> int:
    advisors: dict[int, set[int]] = defaultdict(set)
    for advisor, student in pairs:
        advisors[student].add(advisor)
    return sum(1 for v in advisors.values() if len(v) > 1)


def supervision_in_period(s: Supervision, f: Filters, reference_year: int) -> bool:
    """Concluída: ano declarado. Em andamento (situação explícita): do ano declarado até a
    data de referência. Sem ano, fica fora de qualquer período (contada à parte).
    """
    if s.situation == "EM_ANDAMENTO":
        return f.overlaps(s.year, reference_year if s.year is not None else None)
    return f.in_period(s.year)


def supervision_view(model: Model, f: Filters) -> dict[str, Any]:
    persons = model.persons
    scoped = [
        s
        for s in model.supervisions
        if in_profile(persons[s.owner_id], f.perfil)
        and (f.ori_categoria is None or s.category_group == f.ori_categoria)
        and (f.ori_situacao is None or s.situation == f.ori_situacao)
        and (f.orientador is None or s.owner_id == f.orientador)
    ]
    occ = [s for s in scoped if supervision_in_period(s, f, model.reference.year)]
    faculty_occ = [s for s in occ if persons[s.owner_id].is_faculty]
    matrix = []
    for profile, flag in (("docente", "is_faculty"), ("discente", "is_student")):
        counts = Counter(
            (s.category_group, s.situation) for s in occ if getattr(persons[s.owner_id], flag)
        )
        for group in SUPERVISION_GROUPS:
            row = {
                "profile": profile,
                "category": group,
                "CONCLUIDA": counts.get((group, "CONCLUIDA"), 0),
                "EM_ANDAMENTO": counts.get((group, "EM_ANDAMENTO"), 0),
            }
            row["total"] = row["CONCLUIDA"] + row["EM_ANDAMENTO"]
            if row["total"]:
                matrix.append(row)

    def pairs(statuses: set[str]) -> set[tuple[int, int]]:
        return {
            (s.owner_id, s.person_id)
            for s in faculty_occ
            if s.identity in statuses and s.person_id is not None and s.person_id != s.owner_id
        }

    id_pairs = pairs({ID_MATCH})
    candidate_pairs = pairs({NAME_CANDIDATE})
    enrollments = filter_enrollments(model, f)
    inst_pairs = {(e.advisor_id, e.researcher_id) for e in enrollments if e.advisor_id}
    allowed = {e.id for e in enrollments}
    relations = [r for (_, eid), r in model.relations.items() if eid in allowed]
    per_enrollment = Counter(r.enrollment_id for r in relations)
    index = model.enrollment_by_id

    per_faculty = []
    occ_by_owner = Counter(s.owner_id for s in faculty_occ)
    for p in sorted((p for p in persons.values() if p.is_faculty), key=lambda p: p.sort_key):
        mine = [e for e in enrollments if e.advisor_id == p.id]
        per_faculty.append(
            {
                "person": p,
                "advisee_persons": len({e.researcher_id for e in mine}),
                "advisee_enrollments": len(mine),
                "relations": sum(1 for r in relations if r.advisor_id == p.id),
                "occurrences": occ_by_owner.get(p.id, 0),
            }
        )

    not_confirmed = [s for s in faculty_occ if s.link != LINK_CONFIRMED]
    return {
        "occurrences": {
            "total": len(occ),
            "faculty": len(faculty_occ),
            "students": sum(1 for s in occ if persons[s.owner_id].is_student),
            "matrix": matrix,
        },
        "identity": [
            {"key": k, "count": sum(1 for s in faculty_occ if s.identity == k)}
            for k in IDENTITY_STATUSES
        ],
        "links": [
            {
                "key": k,
                "count": sum(1 for s in faculty_occ if s.identity == ID_MATCH and s.link == k),
            }
            for k in LINK_STATUSES
        ],
        "pairs": {
            "institutional": len(inst_pairs),
            "by_id": len(id_pairs),
            "candidates": len(candidate_pairs - id_pairs),
            "union": len(id_pairs | candidate_pairs),
        },
        "multiple_advisors": {
            "institutional": _students_with_multiple(inst_pairs),
            "by_id": _students_with_multiple(id_pairs),
            "with_candidates": _students_with_multiple(id_pairs | candidate_pairs),
        },
        "relations": {
            "total": len(relations),
            "by_origin": [
                {"key": o, "count": sum(1 for r in relations if r.origin == o)} for o in ORIGINS
            ],
            "enrollments_with_multiple": sum(1 for n in per_enrollment.values() if n > 1),
            "students": len({index[r.enrollment_id].researcher_id for r in relations}),
            "coadvising_declared": sum(1 for r in relations if r.declared_role == "COORIENTADOR"),
            "role_conflicts": sum(1 for r in relations if r.role_conflict),
            "rows": [
                _relation_view(model, r, index)
                for r in sorted(
                    relations,
                    key=lambda r: (
                        persons[index[r.enrollment_id].researcher_id].sort_key,
                        r.enrollment_id,
                        persons[r.advisor_id].sort_key,
                    ),
                )
            ],
        },
        "per_faculty": per_faculty,
        "not_confirmed": [_supervision_view(model, s) for s in not_confirmed],
        "not_confirmed_total": len(not_confirmed),
        "occurrence_rows": [
            _supervision_view(model, s)
            for s in sorted(
                occ,
                key=lambda s: (persons[s.owner_id].sort_key, -(s.year or 0), s.id),
            )
        ],
        "period": period_summary(f, scoped, occ, lambda s: s.year is None),
        "by_year": fill_years(
            [
                {"key": y if y is not None else "sem-ano", "count": n}
                for y, n in Counter(s.year for s in occ).items()
            ],
            f,
        ),
    }


# --- BF-05: formação --------------------------------------------------------------------------


def _distribution(items: list[Any], key) -> list[dict[str, Any]]:
    groups: dict[Any, list[Any]] = defaultdict(list)
    for item in items:
        groups[key(item)].append(item)
    rows = [
        {
            "key": k,
            "occurrences": len(v),
            "persons": len({i.researcher_id for i in v}),
        }
        for k, v in groups.items()
    ]
    return sorted(rows, key=lambda r: (-r["occurrences"], str(r["key"])))


AREA_NOT_INFORMED = "AREA_NAO_INFORMADA"
ORIGIN_BRAZIL = "BRASIL"
ORIGIN_FOREIGN = "EXTERIOR"
ORIGIN_NOT_INFORMED = "PAIS_NAO_INFORMADO"
ORIGIN_DIVERGENT = "PAIS_DIVERGENTE"


def education_origin(e: Education) -> str:
    """Nacional/internacional somente pelo país declarado da instituição (e das parceiras)."""
    keys = {country_key(c) for c in e.countries if c}
    if any(is_foreign(k) for k in keys):
        return ORIGIN_FOREIGN
    if BRAZIL in keys:
        return ORIGIN_BRAZIL
    return ORIGIN_NOT_INFORMED


def education_in_period(e: Education, f: Filters, reference_year: int) -> bool:
    """Base temporal escolhida: ano de início, ano de conclusão ou vigência declarada."""
    if f.base_ano == "conclusao":
        return f.in_period(e.end_year)
    if f.base_ano == "vigencia":
        span = e.active_years(reference_year)
        return f.overlaps(*span) if span else not f.has_period
    return f.in_period(e.start_year)


def education_year(e: Education, f: Filters) -> int | None:
    return e.end_year if f.base_ano == "conclusao" else e.start_year


def education_scope(model: Model, f: Filters, *, period: bool = True) -> list[Education]:
    persons = model.persons
    return [
        e
        for e in model.academic_educations
        if in_profile(persons[e.researcher_id], f.perfil)
        and (f.pesquisador is None or e.researcher_id == f.pesquisador)
        and (f.form_categoria is None or e.category == f.form_categoria)
        and (f.form_status is None or e.status == f.form_status)
        and (not period or education_in_period(e, f, model.reference.year))
    ]


def _count(items: list[Any], key, person=lambda i: i.researcher_id) -> list[dict[str, Any]]:
    groups: dict[Any, list[Any]] = defaultdict(list)
    for item in items:
        for k in key(item):
            groups[k].append(item)
    rows = [
        {"key": k, "occurrences": len(v), "count": len(v), "persons": len({person(i) for i in v})}
        for k, v in groups.items()
    ]
    return sorted(rows, key=lambda r: (-r["occurrences"], str(r["key"])))


def education_view(model: Model, f: Filters) -> dict[str, Any]:
    scoped = education_scope(model, f, period=False)
    eds = [e for e in scoped if education_in_period(e, f, model.reference.year)]
    matrix = []
    for category in EDUCATION_CATEGORIES:
        items = [e for e in eds if e.category == category]
        row: dict[str, Any] = {
            "category": category,
            "occurrences": len(items),
            "persons": len({e.researcher_id for e in items}),
            "professional": sum(1 for e in items if e.modality == MODALITY_PROFESSIONAL),
            "mba": sum(1 for e in items if e.modality == MODALITY_MBA),
        }
        for status in EDUCATION_STATUSES:
            row[status] = sum(1 for e in items if e.status == status)
        matrix.append(row)

    def year_rows(attr: str) -> list[dict[str, Any]]:
        rows = _distribution(eds, lambda e: getattr(e, attr))
        for r in rows:
            r["count"] = r["occurrences"]
        return fill_years(rows, f)

    def areas(e: Education) -> set[str]:
        return {a[0] or AREA_NOT_INFORMED for a in e.areas} or {AREA_NOT_INFORMED}

    def detailed_areas(e: Education) -> set[tuple[str, str]]:
        return {(a[0] or AREA_NOT_INFORMED, a[1]) for a in e.areas if a[1]}

    origins = Counter(education_origin(e) for e in eds)
    by_area = _count(eds, areas)
    persons_in = {e.researcher_id for e in eds}
    general = [a for a in model.research_areas if a.researcher_id in persons_in]
    return {
        "total": len(eds),
        "persons": len(persons_in),
        "matrix": matrix,
        "by_status": _count(eds, lambda e: {e.status}),
        "by_start_year": year_rows("start_year"),
        "by_end_year": year_rows("end_year"),
        "by_area": by_area,
        "by_area_detail": _count(eds, detailed_areas),
        "area_informed": sum(1 for e in eds if e.areas),
        "area_from_course": sum(1 for e in eds if e.area_source == "CURSO"),
        "origins": [
            {"key": k, "count": origins.get(k, 0)}
            for k in (ORIGIN_BRAZIL, ORIGIN_FOREIGN, ORIGIN_NOT_INFORMED)
        ],
        "general_areas": _count(
            general, lambda a: {a.major_area or AREA_NOT_INFORMED}, lambda a: a.researcher_id
        ),
        "general_persons": len({a.researcher_id for a in general}),
        "rows": [
            {"education": e, "person": model.persons[e.researcher_id]}
            for e in sorted(
                eds,
                key=lambda e: (
                    model.persons[e.researcher_id].sort_key,
                    EDUCATION_RANK.get(e.category, 99),
                    e.start_year or 0,
                    e.id,
                ),
            )
        ],
        "period": period_summary(
            f,
            scoped,
            eds,
            lambda e: (e.end_year if f.base_ano == "conclusao" else e.start_year) is None,
        ),
    }


# --- BF-06: cobertura, atualização e qualidade ------------------------------------------------


def registry_date_comparison(model: Model, f: Filters) -> list[dict[str, Any]]:
    """CSV é evidência secundária: compara com o XML sem substituir data ausente/inválida."""
    counts: Counter[str] = Counter()
    for p in profile_persons(model, f):
        if not p.registry_dates:
            continue
        raw_values = [r for r in p.registry_dates if r[0]]
        valid = {d for _, d, _ in raw_values if d}
        cv = p.curriculum
        if not raw_values:
            key = "csv_ausente"
        elif len(valid) > 1:
            key = "csv_conflitante"
        elif not valid:
            key = "csv_invalida"
        elif cv is None or cv.update_date is None:
            key = "xml_indisponivel"
        elif next(iter(valid)) == cv.update_date.isoformat():
            key = "igual"
        else:
            key = "divergente"
        counts[key] += 1
    order = (
        "igual",
        "divergente",
        "csv_conflitante",
        "csv_invalida",
        "csv_ausente",
        "xml_indisponivel",
    )
    return [{"key": k, "count": counts.get(k, 0)} for k in order]


def quality_counts(conn: sqlite3.Connection, model: Model) -> dict[str, Any]:
    status = {
        r[0]: r[1] for r in conn.execute("SELECT status, COUNT(*) FROM curricula GROUP BY status")
    }
    xml_fffd = conn.execute(
        "SELECT COUNT(*), COALESCE(SUM(replacement_char_count), 0) FROM curricula "
        "WHERE replacement_char_count > 0"
    ).fetchone()
    csv_rows = [dict(r) for r in conn.execute("SELECT * FROM csv_quality ORDER BY source")]
    issue_counts = {
        r[0]: r[1]
        for r in conn.execute(
            "SELECT category, COUNT(*) FROM import_issues WHERE category IN (?, ?, ?) "
            "GROUP BY category",
            ("indistinguishable_enrollment", "supervision_field_conflict", "missing_curriculum"),
        )
    }
    return {
        "xml_status": status,
        "xml_fffd_files": xml_fffd[0],
        "xml_fffd_chars": xml_fffd[1],
        "csv": csv_rows,
        "csv_files_affected": sum(
            1 for r in csv_rows if r["rows_with_replacement"] or r["header_replacement_chars"]
        ),
        "enrollments_without_advisor": sum(1 for e in model.enrollments if e.advisor_id is None),
        "advisor_status": Counter(e.advisor_status for e in model.enrollments),
        "issues": issue_counts,
    }
