"""Indicadores do INC-03: produção, recorte temporal discente, colaboração e projetos.

Cada função devolve estruturas simples usadas igualmente por cards, tabelas e gráficos.
Indicadores globais ignoram filtros; indicadores do recorte usam o mesmo recorte em toda a
página. Obras únicas e registros brutos são sempre rotulados separadamente.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from itertools import combinations
from typing import Any

from lattes_analytics.analytics.filters import Filters
from lattes_analytics.analytics.indicators import filter_enrollments, in_profile
from lattes_analytics.analytics.model import LEVELS, Enrollment, Model, Person
from lattes_analytics.analytics.periods import fill_years, period_summary
from lattes_analytics.analytics.production import (
    AUTHOR_AMBIGUOUS,
    AUTHOR_CANDIDATE,
    AUTHOR_CONFLICT,
    AUTHOR_EXTERNAL_ID,
    AUTHOR_ID,
    AUTHOR_NOT_ASSOCIATED,
    AUTHOR_OWNER,
    GROUPS,
    METHODS,
    Work,
)
from lattes_analytics.analytics.projects import DIVERGENT, UNKNOWN_SITUATION, Project
from lattes_analytics.ingestion.xml_parser import PRODUCTION_CATEGORIES

RANKING_CHART = 10
ONGOING = "EM_ANDAMENTO"  # situação explícita do projeto no Lattes

# Relação temporal (pessoa) entre produção e o ingresso do discente.
POSTERIOR = "POSTERIOR_AO_INGRESSO"
SAME_YEAR = "MESMO_ANO_DO_INGRESSO"
PRIOR = "ANTERIOR_AO_INGRESSO"
NO_WORK_YEAR = "SEM_ANO_DA_PRODUCAO"
NO_ENTRY_YEAR = "SEM_ANO_DE_INGRESSO"
TEMPORAL_CLASSES = (POSTERIOR, SAME_YEAR, PRIOR, NO_WORK_YEAR, NO_ENTRY_YEAR)

AUTHOR_STATUSES = (
    AUTHOR_ID,
    AUTHOR_OWNER,
    AUTHOR_CANDIDATE,
    AUTHOR_AMBIGUOUS,
    AUTHOR_CONFLICT,
    AUTHOR_EXTERNAL_ID,
    AUTHOR_NOT_ASSOCIATED,
)
_CATEGORY_ORDER = {c.tag: i for i, c in enumerate(PRODUCTION_CATEGORIES)}


def category_sort(tag: str) -> tuple[int, str]:
    return (_CATEGORY_ORDER.get(tag, len(_CATEGORY_ORDER)), tag)


# --- Recortes ---------------------------------------------------------------------------------


def population(model: Model, f: Filters) -> set[int]:
    """Pessoas do perfil; filtros de vínculo restringem aos discentes com vínculo compatível."""
    ids = {p.id for p in model.persons.values() if in_profile(p, f.perfil)}
    if f.pesquisador is not None:
        ids &= {f.pesquisador}
    if f.has_enrollment_filter:
        ids &= {e.researcher_id for e in filter_enrollments(model, f)}
    return ids


def entry_years(model: Model, f: Filters) -> dict[int, list[int | None]]:
    """Anos de ingresso por discente (somente vínculos do recorte, se houver filtro de vínculo)."""
    enrollments = filter_enrollments(model, f) if f.has_enrollment_filter else model.enrollments
    years: dict[int, list[int | None]] = defaultdict(list)
    for e in enrollments:
        years[e.researcher_id].append(e.entry_year)
    return years


def temporal_class(work_year: int | None, entries: list[int | None]) -> str:
    """Relação com o PRIMEIRO ingresso conhecido. Não implica produção no âmbito do programa."""
    if work_year is None:
        return NO_WORK_YEAR
    known = [y for y in entries if y is not None]
    if not known:
        return NO_ENTRY_YEAR
    first = min(known)
    if work_year > first:
        return POSTERIOR
    return SAME_YEAR if work_year == first else PRIOR


def enrollment_attribution(
    work_year: int | None, enrollments: list[Enrollment]
) -> tuple[Enrollment | None, str]:
    """Atribui a um vínculo específico somente quando há um único vínculo compatível."""
    if work_year is None:
        return None, "ano da produção ausente"
    if not enrollments or any(e.entry_year is None for e in enrollments):
        return None, "vínculo sem ano de ingresso"
    if any(e.entry_year == work_year or e.conclusion_year == work_year for e in enrollments):
        return None, "mesmo ano de ingresso/conclusão: ordem temporal indeterminada"
    open_ = [
        e
        for e in enrollments
        if e.entry_year < work_year  # type: ignore[operator]
        and (e.conclusion_year is None or work_year < e.conclusion_year)
    ]
    if len(open_) > 1:
        return None, "mais de um vínculo compatível"
    if not open_:
        return None, "fora do intervalo de vínculo identificável"
    e = open_[0]
    tail = "antes da conclusão identificada" if e.conclusion_year else "conclusão não identificada"
    return e, f"posterior ao ingresso ({tail})"


def work_in_scope(w: Work, f: Filters, *, period: bool = True) -> bool:
    return (
        (f.prod_grupo is None or w.group == f.prod_grupo)
        and (f.prod_categoria is None or w.category == f.prod_categoria)
        and (not period or f.in_period(w.year))
    )


def _group_counts(works: list[Work]) -> dict[str, int]:
    counts = Counter(w.group for w in works)
    return {g: counts.get(g, 0) for g in GROUPS}


def _year_rows(items: list[Any], year_of, raw_of) -> list[dict[str, Any]]:
    by_year: dict[int | None, list[Any]] = defaultdict(list)
    for item in items:
        by_year[year_of(item)].append(item)
    rows = []
    for year in sorted(by_year, key=lambda y: (y is None, y or 0)):
        group = by_year[year]
        row: dict[str, Any] = {
            "key": year if year is not None else "sem-ano",
            "count": len(group),
            "raw": sum(raw_of(i) for i in group),
        }
        if group and isinstance(group[0], Work):
            row.update(_group_counts(group))
        rows.append(row)
    return rows


# --- Produção ---------------------------------------------------------------------------------


def _work_row(model: Model, w: Work, pop: set[int] | None = None) -> dict[str, Any]:
    persons = model.persons
    researchers = sorted(
        (persons[p] for p in w.researchers if p in persons), key=lambda p: p.sort_key
    )
    return {
        "work": w,
        "researchers": researchers,
        "candidates": sorted(
            (persons[p] for p in w.candidates if p in persons), key=lambda p: p.sort_key
        ),
        "in_population": [p for p in researchers if pop is None or p.id in pop],
    }


def _segment_rows(
    model: Model, works: list[Work], groups: dict[Any, dict[int, list[int | None]]], order
) -> list[dict[str, Any]]:
    """Por grupo de discentes (nível, coorte): obras únicas e relação temporal por obra."""
    by_person: dict[int, list[Work]] = defaultdict(list)
    for w in works:
        for pid in w.researchers:
            by_person[pid].append(w)
    rows = []
    for key in sorted(groups, key=order):
        students = groups[key]
        classes: dict[str, set[int]] = {c: set() for c in TEMPORAL_CLASSES}
        unique: set[int] = set()
        for pid, entries in students.items():
            for w in by_person.get(pid, []):
                unique.add(w.id)
                classes[temporal_class(w.year, entries)].add(w.id)
        rows.append(
            {
                "key": key,
                "students": len(students),
                "with_production": sum(1 for pid in students if by_person.get(pid)),
                "count": len(unique),
                **{c: len(v) for c, v in classes.items()},
            }
        )
    return rows


def production_view(model: Model, f: Filters) -> dict[str, Any]:
    prod = model.production
    persons = model.persons
    pop = population(model, f)
    scoped = [
        w for w in prod.countable_works if work_in_scope(w, f, period=False) and w.researchers & pop
    ]
    works = [w for w in scoped if f.in_period(w.year)]
    superseded = [w for w in prod.superseded_works if work_in_scope(w, f) and w.researchers & pop]
    # Registros brutos incluem o registro do aceito já publicado (é uma ocorrência curricular).
    raw = [o for w in works + superseded for o in w.occurrences if o.owner_id in pop]

    categories = sorted({w.category for w in works}, key=category_sort)
    by_category = [
        {
            "key": c,
            "group": next(w.group for w in works if w.category == c),
            "count": sum(1 for w in works if w.category == c),
            "raw": sum(1 for o in raw if o.category == c),
        }
        for c in categories
    ]
    by_year = fill_years(
        _year_rows(
            works, lambda w: w.year, lambda w: sum(1 for o in w.occurrences if o.owner_id in pop)
        ),
        f,
    )

    entries = entry_years(model, f)
    by_person: dict[int, list[Work]] = defaultdict(list)
    for w in works:
        for pid in w.researchers & pop:
            by_person[pid].append(w)
    own_raw = Counter(o.owner_id for o in raw)

    def person_row(p: Person) -> dict[str, Any]:
        mine = by_person.get(p.id, [])
        row: dict[str, Any] = {
            "person": p,
            "count": len(mine),
            "raw": own_raw.get(p.id, 0),
            "shared": sum(1 for w in mine if len(w.researchers) > 1),
            **_group_counts(mine),
        }
        if p.is_student:
            classes = Counter(temporal_class(w.year, entries.get(p.id, [])) for w in mine)
            row.update({c: classes.get(c, 0) for c in TEMPORAL_CLASSES})
        return row

    def rows_for(flag: str) -> list[dict[str, Any]]:
        selected = [persons[pid] for pid in pop if getattr(persons[pid], flag)]
        return sorted(
            (person_row(p) for p in selected), key=lambda r: (-r["count"], r["person"].sort_key)
        )

    enrollments = filter_enrollments(model, f) if f.has_enrollment_filter else model.enrollments
    student_ids = {pid for pid in pop if persons[pid].is_student}
    levels: dict[str, dict[int, list[int | None]]] = defaultdict(lambda: defaultdict(list))
    cohorts: dict[Any, dict[int, list[int | None]]] = defaultdict(lambda: defaultdict(list))
    for e in enrollments:
        if e.researcher_id in student_ids:
            levels[e.level][e.researcher_id].append(e.entry_year)
            cohort = e.entry_year if e.entry_year is not None else "sem-ano"
            cohorts[cohort][e.researcher_id].append(e.entry_year)
    level_order = {lv: i for i, lv in enumerate(LEVELS)}

    qualis = Counter((q, ctx) for w in works for q, ctx in w.qualis)
    accepted = [w for w in works if w.category == "ARTIGO-ACEITO-PARA-PUBLICACAO"]
    listed = sorted(works, key=lambda w: (-(w.year or 0), category_sort(w.category), w.id))
    return {
        "global": {
            "raw": len(prod.occurrences),
            "unique": len(prod.countable_works),
            "superseded": len(prod.superseded_works),
            "by_group": _group_counts(prod.countable_works),
            "raw_by_group": dict(Counter(o.group for o in prod.occurrences)),
            "multi_source": sum(1 for w in prod.works if len(w.occurrences) > 1),
            "shared": sum(1 for w in prod.works if len(w.researchers) > 1),
            "without_year": sum(1 for w in prod.works if w.year is None),
            "collisions": prod.collisions,
            "doi_conflicts": prod.doi_conflicts,
            "methods": [
                {"key": m, "count": sum(1 for w in prod.works if w.method == m)} for m in METHODS
            ],
        },
        "segment": {
            "unique": len(works),
            "raw": len(raw),
            "by_group": _group_counts(works),
            "shared": sum(1 for w in works if len(w.researchers) > 1),
            "without_year": sum(1 for w in scoped if w.year is None),
            "excluded_without_year": f.has_period and any(w.year is None for w in scoped),
            "persons_with_production": len(by_person),
            "population": len(pop),
            "by_category": by_category,
            "by_year": by_year,
            "accepted": len(accepted),
            "accepted_linked": len(superseded),
            "period": period_summary(f, scoped, works, lambda w: w.year is None),
        },
        "faculty": rows_for("is_faculty"),
        "students": rows_for("is_student"),
        "by_level": _segment_rows(
            model, works, levels, lambda k: level_order.get(k, len(level_order))
        ),
        "by_cohort": _segment_rows(
            model, works, cohorts, lambda k: (k == "sem-ano", k if k != "sem-ano" else 0)
        ),
        "qualis": [
            {"key": q, "context": ctx, "count": n}
            for (q, ctx), n in sorted(qualis.items(), key=lambda kv: (-kv[1], kv[0]))
        ],
        "qualis_available": any(o.qualis_raw for o in prod.occurrences),
        "works": [_work_row(model, w, pop) for w in listed],
        "works_total": len(listed),
        "temporal_classes": TEMPORAL_CLASSES,
    }


# --- Colaboração ------------------------------------------------------------------------------


def pair_types(a: Person, b: Person) -> set[str]:
    """Categorias podem se sobrepor quando uma pessoa tem os dois papéis (RN-06)."""
    types: set[str] = set()
    if a.is_faculty and b.is_faculty:
        types.add("DD")
    if (a.is_faculty and b.is_student) or (a.is_student and b.is_faculty):
        types.add("DE")
    if a.is_student and b.is_student:
        types.add("EE")
    return types


def collaboration_pairs(
    model: Model, works: list[Work], pop: set[int]
) -> dict[tuple[int, int], set[int]]:
    """Par = duas pessoas cadastradas distintas e confirmadas na mesma obra única."""
    pairs: dict[tuple[int, int], set[int]] = defaultdict(set)
    for w in works:
        members = sorted(w.researchers & pop)
        for a, b in combinations(members, 2):
            pairs[(a, b)].add(w.id)
    return pairs


def short_name(name: str | None) -> str:
    """Rótulo compacto para cabeçalhos da matriz: primeiro e último nome (nome completo na
    linha e na dica). Apenas apresentação; não é usado para identificar pessoas.
    """
    parts = (name or "").split()
    if not parts:
        return "(sem nome)"
    return parts[0] if len(parts) == 1 else f"{parts[0]} {parts[-1]}"


HEAT_LEVELS = 5  # classes de intensidade da escala de cores do heatmap


def _heat_level(value: int, peak: int) -> int:
    """Classe 0..5 proporcional a valor/máximo (0 = sem colaboração)."""
    if value <= 0 or peak <= 0:
        return 0
    return max(1, min(HEAT_LEVELS, -(-value * HEAT_LEVELS // peak)))


def _heat_legend(peak: int) -> list[dict[str, Any]]:
    """Faixas de valores de cada classe (para a legenda da escala)."""
    rows = []
    for level in range(1, HEAT_LEVELS + 1):
        low = (level - 1) * peak // HEAT_LEVELS + 1
        high = level * peak // HEAT_LEVELS
        if low <= high:
            rows.append({"level": level, "low": low, "high": high})
    return rows


def collaboration_view(model: Model, f: Filters) -> dict[str, Any]:
    persons = model.persons
    pop = population(model, f)
    scoped = [w for w in model.production.countable_works if work_in_scope(w, f, period=False)]
    works = [w for w in scoped if f.in_period(w.year)]
    all_pairs = collaboration_pairs(model, works, pop)
    types = {k: pair_types(persons[k[0]], persons[k[1]]) for k in all_pairs}
    pairs = {
        k: v
        for k, v in all_pairs.items()
        if len(v) >= f.min_obras and (f.colab_tipo is None or f.colab_tipo in types[k])
    }
    by_type = []
    for t in ("DD", "DE", "EE"):
        selected = [k for k in pairs if t in types[k]]
        by_type.append(
            {
                "key": t,
                "count": len(selected),
                "works": len(set().union(*(pairs[k] for k in selected))) if selected else 0,
            }
        )
    partners: dict[int, set[int]] = defaultdict(set)
    shared: dict[int, set[int]] = defaultdict(set)
    for (a, b), v in pairs.items():
        partners[a].add(b)
        partners[b].add(a)
        shared[a] |= v
        shared[b] |= v
    # Seleção determinística: mais produções únicas compartilhadas, depois mais parceiros, nome.
    top = sorted(partners, key=lambda p: (-len(shared[p]), -len(partners[p]), persons[p].sort_key))
    matrix_people = top[: f.matriz]
    cells = {
        (a, b): len(pairs.get((min(a, b), max(a, b)), ()))
        for a in matrix_people
        for b in matrix_people
        if a != b
    }
    peak = max(cells.values(), default=0)
    matrix = [
        {
            "person": persons[a],
            "short": short_name(persons[a].name),
            "cells": [
                None
                if a == b
                else {
                    "value": cells[(a, b)],
                    "level": _heat_level(cells[(a, b)], peak),
                    "pair": f"{persons[a].name or '?'} / {persons[b].name or '?'}",
                }
                for b in matrix_people
            ],
        }
        for a in matrix_people
    ]
    ranking = [
        {
            "person": persons[p],
            "partners": len(partners[p]),
            "works": len(shared[p]),
            "profiles": [
                k
                for k, flag in (
                    ("docente", persons[p].is_faculty),
                    ("discente", persons[p].is_student),
                )
                if flag
            ],
        }
        for p in sorted(
            partners, key=lambda p: (-len(partners[p]), -len(shared[p]), persons[p].sort_key)
        )
    ]
    # Candidatos nominais: confirmado + candidato; nunca promovidos a pares confirmados.
    candidate_pairs: dict[tuple[int, int], set[int]] = defaultdict(set)
    for w in works:
        for c in w.candidates:
            if c not in pop:
                continue
            for r in w.researchers & pop:
                key = (min(r, c), max(r, c))
                if key not in all_pairs:
                    candidate_pairs[key].add(w.id)
    shared_works = {wid for v in pairs.values() for wid in v}
    return {
        "period": period_summary(f, scoped, works, lambda w: w.year is None),
        "works_in_scope": len(works),
        "shared_works": len(shared_works),
        "pairs_total": len(pairs),
        "by_type": by_type,
        "ranking": ranking,
        "ranking_chart": [
            {"key": r["person"].name or "(sem nome)", "count": r["partners"], "works": r["works"]}
            for r in ranking[:RANKING_CHART]
        ],
        "matrix_people": [persons[p] for p in matrix_people],
        "matrix": matrix,
        "matrix_subset": len(top) > len(matrix_people),
        "matrix_candidates": len(top),
        "heat_legend": _heat_legend(peak),
        "heat_peak": peak,
        "pairs": [
            {
                "a": persons[a],
                "b": persons[b],
                "works": len(v),
                "types": sorted(types[(a, b)]),
            }
            for (a, b), v in sorted(
                pairs.items(),
                key=lambda kv: (
                    -len(kv[1]),
                    persons[kv[0][0]].sort_key,
                    persons[kv[0][1]].sort_key,
                ),
            )
        ],
        "candidate_pairs": len(candidate_pairs),
        "candidate_rows": [
            {"a": persons[a], "b": persons[b], "works": len(v)}
            for (a, b), v in sorted(candidate_pairs.items())
        ],
    }


# --- Projetos ---------------------------------------------------------------------------------


def project_span(p: Project, reference_year: int) -> tuple[int | None, int | None]:
    """Período declarado; sem término, só "em andamento" explícito estende até a referência."""
    if p.start_year is None:
        return None, None
    end = p.end_year
    if end is None:
        end = reference_year if p.situation == ONGOING else p.start_year
    return p.start_year, end


def project_in_scope(p: Project, f: Filters) -> bool:
    """Filtros não temporais; o período usa `project_span` (compatibilidade de vigência)."""
    return (
        (f.proj_natureza is None or p.nature == f.proj_natureza)
        and (f.proj_situacao is None or p.situation == f.proj_situacao)
        and (f.financiamento is None or (f.financiamento == "informado") == p.funding_informed)
    )


def _distribution(projects: list[Project], key) -> list[dict[str, Any]]:
    counts = Counter(key(p) for p in projects)
    return [
        {"key": k, "count": n}
        for k, n in sorted(counts.items(), key=lambda kv: (-kv[1], str(kv[0])))
    ]


def projects_view(model: Model, f: Filters) -> dict[str, Any]:
    data = model.projects
    persons = model.persons
    pop = population(model, f)
    scoped = [p for p in data.projects if project_in_scope(p, f) and p.researchers & pop]
    ref_year = model.reference.year
    projects = [p for p in scoped if f.overlaps(*project_span(p, ref_year))]
    raw = [r for p in projects for r in p.records if r.owner_id in pop]

    funders: dict[str, dict[str, Any]] = {}
    for p in projects:
        for key, fu in p.funders.items():
            row = funders.setdefault(
                key,
                {
                    "key": fu.institution or "Instituição não informada",
                    "count": 0,
                    "natures": set(),
                },
            )
            row["count"] += 1
            if fu.nature:
                row["natures"].add(fu.nature)
    members = Counter()
    roles = Counter()
    for p in projects:
        for row in p.member_rows():
            identity = row["identity"]
            members["interno" if identity in (AUTHOR_ID, AUTHOR_OWNER) else identity] += 1
            roles[row["role"]] += 1

    def person_rows(flag: str) -> list[dict[str, Any]]:
        rows = []
        for pid in pop:
            person = persons[pid]
            if not getattr(person, flag):
                continue
            mine = [p for p in projects if pid in p.researchers]
            if not mine:
                continue
            rows.append(
                {
                    "person": person,
                    "count": len(mine),
                    "funded": sum(1 for p in mine if p.funding_informed),
                    "with_students": sum(
                        1 for p in mine if any(persons[x].is_student for x in p.researchers - {pid})
                    ),
                }
            )
        return sorted(rows, key=lambda r: (-r["count"], r["person"].sort_key))

    mixed = [
        p
        for p in projects
        if any(persons[x].is_faculty for x in p.researchers)
        and any(persons[x].is_student for x in p.researchers)
        and len(p.researchers) > 1
    ]
    listed = sorted(projects, key=lambda p: (-(p.start_year or 0), p.id))
    return {
        "global": {
            "raw": len(data.records),
            "unique": len(data.projects),
            "shared": sum(1 for p in data.projects if len(p.records) > 1),
            "collisions": data.collisions,
        },
        "segment": {
            "unique": len(projects),
            "raw": len(raw),
            "shared_internal": sum(1 for p in projects if len(p.researchers) > 1),
            "mixed": len(mixed),
            "funded": sum(1 for p in projects if p.funding_informed),
            "not_informed": sum(1 for p in projects if not p.funding_informed),
            "without_year": sum(1 for p in scoped if p.start_year is None),
            "excluded_without_year": f.has_period and any(p.start_year is None for p in scoped),
            "period": period_summary(f, scoped, projects, lambda p: p.start_year is None),
        },
        "by_nature": _distribution(projects, lambda p: p.nature or "não informada"),
        "by_situation": _distribution(projects, lambda p: p.situation),
        "by_year": fill_years(
            _year_rows(
                projects,
                lambda p: p.start_year,
                lambda p: sum(1 for r in p.records if r.owner_id in pop),
            ),
            f,
        ),
        "funders": sorted(
            ({**r, "natures": sorted(r["natures"])} for r in funders.values()),
            key=lambda r: (-r["count"], r["key"]),
        ),
        "members": [{"key": k, "count": n} for k, n in members.most_common()],
        "roles": [{"key": k, "count": n} for k, n in roles.most_common()],
        "faculty": person_rows("is_faculty"),
        "students": person_rows("is_student"),
        "projects": [
            {
                "project": p,
                "researchers": sorted(
                    (persons[x] for x in p.researchers), key=lambda x: x.sort_key
                ),
                "candidates": sorted((persons[x] for x in p.candidates), key=lambda x: x.sort_key),
            }
            for p in listed
        ],
        "projects_total": len(listed),
        "situations": (UNKNOWN_SITUATION, DIVERGENT),
    }


# --- Perfis -----------------------------------------------------------------------------------


def person_research(model: Model, pid: int) -> dict[str, Any]:
    """Produção (obras únicas) e projetos de uma pessoa, com recorte temporal se discente."""
    person = model.persons[pid]
    works = sorted(
        model.production.works_of(pid),
        key=lambda w: (-(w.year or 0), category_sort(w.category), w.id),
    )
    enrollments = [e for e in model.enrollments if e.researcher_id == pid]
    entries = [e.entry_year for e in enrollments]
    rows = []
    for w in works:
        row = _work_row(model, w)
        if person.is_student:
            row["temporal"] = temporal_class(w.year, entries)
            row["enrollment"], row["attribution"] = enrollment_attribution(w.year, enrollments)
        rows.append(row)
    by_category = Counter(w.category for w in works)
    temporal = Counter(r["temporal"] for r in rows) if person.is_student else Counter()
    projects = sorted(model.projects.of(pid), key=lambda p: (-(p.start_year or 0), p.id))
    return {
        "works": rows,
        "raw_own": sum(1 for o in model.production.occurrences if o.owner_id == pid),
        "by_category": [
            {"key": c, "count": by_category[c]} for c in sorted(by_category, key=category_sort)
        ],
        "temporal": [{"key": c, "count": temporal.get(c, 0)} for c in TEMPORAL_CLASSES]
        if person.is_student
        else [],
        "projects": [
            {
                "project": p,
                "researchers": sorted(
                    (model.persons[x] for x in p.researchers), key=lambda x: x.sort_key
                ),
                "role": next(
                    (r["role"] for r in p.member_rows() if r["member"].person_id == pid),
                    "PAPEL_NAO_INFORMADO",
                ),
            }
            for p in projects
        ],
    }
