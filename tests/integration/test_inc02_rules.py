"""Critérios AC02 com fixtures sintéticas isoladas (ingestão + camada analítica)."""

from __future__ import annotations

import hashlib
import shutil
import sqlite3
from datetime import date, timedelta

import pytest

from fixtures.inc02 import (
    BETA,
    GAMA,
    INSTITUTION,
    REFERENCE,
    S1,
    S1_NAME,
    S2,
    S2_NAME,
    STUDENT_HEADER,
    T1,
    T1_NAME,
    T2,
    T2_NAME,
    Cv,
    Edu,
    curriculum_xml,
    faculty_row,
    normative_curricula,
    normative_faculty,
    normative_students,
    student_row,
    sup,
    write_inc02_dataset,
    write_normative,
)
from inc02_helpers import filters, imported, model_for, person_id, settings_for
from lattes_analytics.analytics import indicators
from lattes_analytics.analytics.model import (
    AMBIGUOUS,
    CONFLICT,
    EXTERNAL_BY_ID,
    ID_MATCH,
    LINK_AMBIGUOUS,
    LINK_CONFIRMED,
    LINK_INCOMPATIBLE,
    LINK_INSUFFICIENT,
    NAME_CANDIDATE,
    NOT_ASSOCIATED,
)
from lattes_analytics.database.connection import read_connection
from lattes_analytics.ingestion.importer import run_import


def _sha(path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _faculty_one() -> list[list[str]]:
    return [faculty_row("T1", T1_NAME, T1, "")]


# --- AC02-01 / AC02-02 ------------------------------------------------------------------------


def test_two_people_three_enrollments_half_coverage_ac02_01(data_dir):
    students = [
        student_row("Mestrado Profissional", BETA, "M1", S1_NAME, T1_NAME, "2027", S1),
        student_row("Doutorado", GAMA, "D1", S1_NAME, T1_NAME, "2029", S1),
        student_row("Mestrado Profissional", BETA, "M2", "Pessoa Id Inválido", "", "2027", "123"),
    ]
    write_inc02_dataset(data_dir, _faculty_one(), students, [Cv(T1, T1_NAME), Cv(S1, S1_NAME)])
    model = model_for(imported(data_dir))
    g = indicators.dashboard(model, filters(model))["global"]
    assert (g["students"], g["enrollments"]) == (2, 3)
    assert g["coverage_students"].pct == "50,00%"
    invalid = next(p for p in model.persons.values() if p.lattes_id is None)
    assert invalid.lattes_id_status == "invalid" and invalid.curriculum is None


def test_person_with_both_roles_counted_once_ac02_02(data_dir):
    faculty = [faculty_row("T1", T1_NAME, T1, ""), faculty_row("S1", S1_NAME, S1, "")]
    students = [student_row("Doutorado", GAMA, "D1", S1_NAME, T1_NAME, "2029", S1)]
    write_inc02_dataset(data_dir, faculty, students, [Cv(T1, T1_NAME), Cv(S1, S1_NAME)])
    model = model_for(imported(data_dir))
    g = indicators.dashboard(model, filters(model))["global"]
    assert (g["persons"], g["faculty"], g["students"], g["both"]) == (2, 2, 1, 1)
    assert g["coverage"].pct == "100,00%"
    both = model.persons[person_id(model, S1)]
    rows_f = indicators.faculty_rows(model, filters(model))
    rows_s = indicators.student_rows(model, filters(model))
    assert both.id in {r["person"].id for r in rows_f} & {r["person"].id for r in rows_s}


# --- AC02-03 ----------------------------------------------------------------------------------


def test_invalid_xml_files_do_not_inflate_indicators_ac02_03(data_dir, tmp_path):
    write_normative(data_dir)
    baseline_model = model_for(imported(data_dir))
    base_dash = indicators.dashboard(baseline_model, filters(baseline_model))
    base_sup = indicators.supervision_view(baseline_model, filters(baseline_model))
    xml_dir = data_dir / "input" / "curriculos"
    extra = sup(name=S1_NAME, lattes_id=S1)
    (xml_dir / "9000000000000009.xml").write_bytes(
        curriculum_xml(Cv("9000000000000009", "Órfão Sintético", supervisions=[extra]))
    )
    shutil.copy(xml_dir / f"{T1}.xml", xml_dir / "copia.xml")
    (xml_dir / "9000000000000008.xml").write_bytes(
        curriculum_xml(Cv(T2, "Diverge", supervisions=[extra]))
    )
    (xml_dir / "9000000000000007.xml").write_bytes(b"<CURRICULO-VITAE><quebrado>")
    settings = imported(data_dir)
    model = model_for(settings)
    dash = indicators.dashboard(model, filters(model))
    view = indicators.supervision_view(model, filters(model))
    assert dash["global"] == base_dash["global"]
    assert view["occurrences"] == base_sup["occurrences"]
    assert view["relations"]["total"] == base_sup["relations"]["total"]
    with read_connection(settings.database_path) as conn:
        status = indicators.quality_counts(conn, model)["xml_status"]
    assert status == {
        "imported": 4,
        "orphan": 1,
        "duplicate_file": 1,
        "id_mismatch": 1,
        "parse_error": 1,
    }


# --- AC02-04 ----------------------------------------------------------------------------------


def test_level_and_year_distributions_ac02_04(data_dir):
    students = [
        student_row("Mestrado Profissional", BETA, "1", S1_NAME, "", "2027", S1),
        student_row("Mestrado Acadêmico", "Mestrado X", "2", S1_NAME, "", "2027", S1),
        student_row("Doutorado Profissional", "Doutorado Y", "3", S2_NAME, "", "2028", S2),
        student_row("Doutorado", GAMA, "4", "Terceira Pessoa", "", "2028", "3000000000000003"),
        student_row("Pós-Doutorado", "PD", "5", "Quarta Pessoa", "", "2029", "3000000000000004"),
        student_row(
            "Especialização", "E", "6", "Quinta Pessoa", "", "sem data", "3000000000000005"
        ),
    ]
    write_inc02_dataset(data_dir, _faculty_one(), students, [Cv(T1, T1_NAME)])
    model = model_for(imported(data_dir))
    seg = indicators.dashboard(model, filters(model))["segment"]
    by_level = {r["key"]: (r["enrollments"], r["persons"]) for r in seg["by_level"]}
    assert by_level == {
        "MESTRADO_PROFISSIONAL": (1, 1),
        "MESTRADO_ACADEMICO": (1, 1),
        "DOUTORADO_PROFISSIONAL": (1, 1),
        "DOUTORADO": (1, 1),
        "POS_DOUTORADO": (1, 1),
        "OUTRO": (1, 1),
    }
    originals = {r["key"]: r["originals"] for r in seg["by_level"]}
    assert originals["MESTRADO_PROFISSIONAL"] == ["Mestrado Profissional"]
    by_year = {r["key"]: (r["enrollments"], r["persons"]) for r in seg["by_year"]}
    assert by_year == {"2027": (2, 1), "2028": (2, 2), "2029": (1, 1), "sem-ano": (1, 1)}
    assert seg["students"] == 5 and seg["enrollments"] == 6


# --- AC02-07 / AC02-08 / AC02-09 --------------------------------------------------------------


def test_supervision_containers_and_unknown_category_ac02_07(data_dir):
    sups = [
        sup("ORIENTACOES-CONCLUIDAS-PARA-DOUTORADO", name="Externo A", year="2010"),
        sup("ORIENTACAO-EM-ANDAMENTO-DE-INICIACAO-CIENTIFICA", name="Externo B"),
        sup("ORIENTACAO-EM-ANDAMENTO-DE-CATEGORIA-SINTETICA", name="Externo C"),
        sup("OUTRAS-ORIENTACOES-CONCLUIDAS", name="Externo D", nature="INICIACAO_CIENTIFICA"),
        sup("OUTRAS-ORIENTACOES-EM-ANDAMENTO", name="Externo E", nature="NATUREZA_NOVA"),
    ]
    write_inc02_dataset(
        data_dir,
        _faculty_one(),
        normative_students()[:1],
        [Cv(T1, T1_NAME, supervisions=sups, metadata_children=2)],
    )
    settings = imported(data_dir)
    model = model_for(settings)
    got = sorted((s.category, s.category_group, s.situation) for s in model.supervisions)
    assert got == sorted(
        [
            ("ORIENTACOES-CONCLUIDAS-PARA-DOUTORADO", "DOUTORADO", "CONCLUIDA"),
            (
                "ORIENTACAO-EM-ANDAMENTO-DE-INICIACAO-CIENTIFICA",
                "INICIACAO-CIENTIFICA",
                "EM_ANDAMENTO",
            ),
            ("ORIENTACAO-EM-ANDAMENTO-DE-CATEGORIA-SINTETICA", "DESCONHECIDA", "EM_ANDAMENTO"),
            ("OUTRAS-ORIENTACOES-CONCLUIDAS", "INICIACAO-CIENTIFICA", "CONCLUIDA"),
            ("OUTRAS-ORIENTACOES-EM-ANDAMENTO", "OUTRA", "EM_ANDAMENTO"),
        ]
    )  # 5 registros; agrupadores, detalhes aninhados e metadados não contam
    view = indicators.supervision_view(model, filters(model))
    assert view["occurrences"]["total"] == 5


def test_student_owner_supervision_is_not_institutional_ac02_08(data_dir):
    curricula = normative_curricula()
    curricula[3].supervisions = [sup(name=S2_NAME, lattes_id=S2, course=BETA, year="2028")]
    write_normative(data_dir, curricula=curricula)
    model = model_for(imported(data_dir))
    own = [s for s in model.supervisions if s.owner_id == person_id(model, S1)]
    assert len(own) == 1 and own[0].identity == ID_MATCH and own[0].link == "NAO_APLICAVEL"
    view = indicators.supervision_view(model, filters(model))
    assert view["occurrences"]["students"] == 1
    assert view["relations"]["total"] == 3  # inalterado: discente não gera relação


def test_aliases_equivalent_and_conflicts_ac02_09(data_dir):
    variant_a = sup(name=S1_NAME, lattes_id=S1)
    variant_b = sup(name=None, lattes_id=None, institution=None, course=None)
    variant_b.detail.update(
        {
            "NOME-DO-ORIENTANDO": S1_NAME,
            "NUMERO-ID-ORIENTANDO": S1,
            "NOME-DA-INSTITUICAO": INSTITUTION,
            "NOME-DO-CURSO": BETA,
        }
    )
    variant_b.basic.pop("TITULO")
    variant_b.basic["TITULO-DO-TRABALHO"] = "Trabalho sintético"
    empty_alias = sup(name=S1_NAME, lattes_id=S1)
    empty_alias.detail["NOME-DO-ORIENTANDO"] = ""  # vazio = desconhecido, não conflito
    conflicting = sup(name=S1_NAME, lattes_id=S1)
    conflicting.detail["NOME-DA-INSTITUICAO"] = "Outra Universidade Sintética"
    write_inc02_dataset(
        data_dir,
        _faculty_one(),
        normative_students()[:1],
        [Cv(T1, T1_NAME, supervisions=[variant_a, variant_b, empty_alias, conflicting])],
    )
    settings = imported(data_dir)
    model = model_for(settings)
    a, b, empty, conflict = sorted(model.supervisions, key=lambda s: s.id)
    fields = ("supervisee_name", "declared_id", "institution_name", "course_name", "year")
    assert [getattr(a, f) for f in fields] == [getattr(b, f) for f in fields]
    assert [getattr(a, f) for f in fields] == [getattr(empty, f) for f in fields]
    assert (a.conflicts, b.conflicts, empty.conflicts) == ([], [], [])
    assert conflict.conflicts == ["institution_name"] and conflict.institution_name is None
    assert conflict.link == "CONFLITO_DE_CAMPOS"
    assert (a.link, b.link) == (LINK_CONFIRMED, LINK_CONFIRMED)
    with read_connection(settings.database_path) as conn:
        n = conn.execute(
            "SELECT COUNT(*) FROM import_issues WHERE category = 'supervision_field_conflict'"
        ).fetchone()[0]
    assert n == 1


# --- AC02-10 / AC02-11 ------------------------------------------------------------------------


def _identity_dataset(data_dir, supervisions):
    students = [
        *normative_students(),
        student_row("Doutorado", GAMA, "H1", "Homônimo Sintético", "", "2028", "3000000000000001"),
        student_row("Doutorado", GAMA, "H2", "Homônimo Sintético", "", "2028", "3000000000000002"),
        student_row("Doutorado", GAMA, "I1", "Pessoa Id Inválido", "", "2028", "12345"),
    ]
    write_inc02_dataset(
        data_dir, normative_faculty()[:1], students, [Cv(T1, T1_NAME, supervisions=supervisions)]
    )
    model = model_for(imported(data_dir))
    return model, sorted(model.supervisions, key=lambda s: s.id)


def test_identity_resolution_ac02_10(data_dir):
    model, sups = _identity_dataset(
        data_dir,
        [
            sup(name=S1_NAME, lattes_id=S1),
            sup(name=S1_NAME, lattes_id="9999999999999999"),
            sup(name=S2_NAME, lattes_id=None),
            sup(name="Homônimo Sintético", lattes_id=None),
            sup(name=S2_NAME, lattes_id=S1),
        ],
    )
    assert [s.identity for s in sups] == [
        ID_MATCH,
        EXTERNAL_BY_ID,
        NAME_CANDIDATE,
        AMBIGUOUS,
        CONFLICT,
    ]
    assert sups[0].person_id == person_id(model, S1)
    assert sups[1].person_id is None  # sem fallback nominal
    assert sups[2].person_id == person_id(model, S2)


def test_name_normalization_rules_ac02_11(data_dir):
    model, sups = _identity_dataset(
        data_dir,
        [
            sup(name="  ESTUDANTE   sintetica-um. ", lattes_id=None),
            sup(name="Estudante Sintética", lattes_id=None),
            sup(name="Estudante Sint\ufffdtica Um", lattes_id=None),
            sup(name="pessoa id invalido", lattes_id=None),
            sup(name=S1_NAME, lattes_id="123"),  # ID inválido -> caminho nominal
        ],
    )
    assert [s.identity for s in sups] == [
        NAME_CANDIDATE,
        NOT_ASSOCIATED,
        NOT_ASSOCIATED,
        NAME_CANDIDATE,
        NAME_CANDIDATE,
    ]
    assert sups[0].person_id == person_id(model, S1)
    invalid = next(p for p in model.persons.values() if p.lattes_id_status == "invalid")
    assert sups[3].person_id == invalid.id


def test_name_with_id_but_unknown_name_associates_by_id(data_dir):
    _, sups = _identity_dataset(
        data_dir, [sup(name=None, lattes_id=S1), sup(name="Nome Livre", lattes_id=S1)]
    )
    assert [s.identity for s in sups] == [ID_MATCH, ID_MATCH]
    assert (sups[0].name_divergence, sups[1].name_divergence) == (False, True)


# --- AC02-15 / AC02-16 / AC02-17 / AC02-18 ----------------------------------------------------


def test_pairs_and_relations_distinct_ac02_15(data_dir):
    curricula = [
        Cv(
            T1,
            T1_NAME,
            supervisions=[
                sup(name=S1_NAME, lattes_id=S1),
                sup(
                    "ORIENTACAO-EM-ANDAMENTO-DE-DOUTORADO",
                    name=S1_NAME,
                    lattes_id=S1,
                    course=GAMA,
                    year="2029",
                ),
            ],
        ),
        Cv(T2, T2_NAME, supervisions=[sup(name=S2_NAME, lattes_id=S2)]),
    ]
    students = [
        student_row("Mestrado Profissional", BETA, "M-0001", S1_NAME, "", "2027", S1),
        student_row("Doutorado", GAMA, "D-0001", S1_NAME, "", "2029", S1),
        student_row("Mestrado Profissional", BETA, "M-0002", S2_NAME, "", "2027", S2),
    ]
    write_inc02_dataset(data_dir, normative_faculty()[:2], students, curricula)
    model = model_for(imported(data_dir))
    view = indicators.supervision_view(model, filters(model))
    assert view["pairs"]["by_id"] == 2
    assert view["relations"]["total"] == 3
    assert view["relations"]["enrollments_with_multiple"] == 0
    assert view["relations"]["coadvising_declared"] == 0
    assert view["multiple_advisors"]["by_id"] == 0


@pytest.mark.parametrize(
    ("override", "reason"),
    [
        ({"course": "Curso Alheio"}, "curso incompatível"),
        ({"institution": "Universidade Externa"}, "instituição não autorizada"),
        ({"year": "2026"}, "ano anterior ao ingresso"),
        ({"year": "2031"}, "ano posterior à data de referência"),
    ],
)
def test_incompatible_context_is_not_confirmed_ac02_16(data_dir, override, reason):
    write_inc02_dataset(
        data_dir,
        _faculty_one(),
        [student_row("Mestrado Profissional", BETA, "M1", S1_NAME, "", "2027", S1)],
        [Cv(T1, T1_NAME, supervisions=[sup(name=S1_NAME, lattes_id=S1, **override)])],
    )
    model = model_for(imported(data_dir))
    (s,) = model.supervisions
    assert s.identity == ID_MATCH and s.link == LINK_INCOMPATIBLE and reason in s.link_reason
    assert model.relations == {}


def test_ambiguous_or_insufficient_link_ac02_17(data_dir):
    students = [
        student_row("Mestrado Profissional", BETA, "M1", S1_NAME, "", "2027", S1),
        student_row("Mestrado Profissional", BETA, "M2", S1_NAME, "", "2028", S1),
        student_row("Doutorado", GAMA, "D1", S2_NAME, "", "2027", S2),
    ]
    curricula = [
        Cv(
            T1,
            T1_NAME,
            supervisions=[
                sup(name=S1_NAME, lattes_id=S1, year="2029"),
                sup(
                    "ORIENTACAO-EM-ANDAMENTO-DE-DOUTORADO",
                    name=S2_NAME,
                    lattes_id=S2,
                    course=GAMA,
                    year=None,
                ),
                sup(
                    "ORIENTACAO-EM-ANDAMENTO-DE-DOUTORADO",
                    name=S2_NAME,
                    lattes_id=None,
                    course=GAMA,
                ),
            ],
        )
    ]
    write_inc02_dataset(data_dir, _faculty_one(), students, curricula)
    model = model_for(imported(data_dir))
    ambiguous, no_year, nominal = sorted(model.supervisions, key=lambda s: s.id)
    assert ambiguous.link == LINK_AMBIGUOUS
    assert no_year.link == LINK_INSUFFICIENT
    assert nominal.identity == NAME_CANDIDATE and nominal.link == "NAO_APLICAVEL"
    assert model.relations == {}
    dash = indicators.dashboard(model, filters(model))["segment"]
    assert dash["with_advisor"] == 0  # totais institucionais não inflados


def test_roles_unknown_conflicting_or_other_category_ac02_18(data_dir):
    curricula = [
        Cv(
            T1,
            T1_NAME,
            supervisions=[
                sup(name=S1_NAME, lattes_id=S1, role="ORIENTADOR_PRINCIPAL"),
                sup(name=S1_NAME, lattes_id=S1, role="CO_ORIENTADOR"),
            ],
        ),
        Cv(T2, T2_NAME, supervisions=[sup(name=S1_NAME, lattes_id=S1, role="PAPEL_SINTETICO")]),
    ]
    students = [student_row("Mestrado Profissional", BETA, "M1", S1_NAME, "", "2027", S1)]
    extra = sup(
        "ORIENTACOES-CONCLUIDAS-PARA-MESTRADO",
        name="Externo",
        role=None,
        other_category="CO_ORIENTADOR",
    )
    curricula[1].supervisions.append(extra)
    write_inc02_dataset(data_dir, normative_faculty()[:2], students, curricula)
    model = model_for(imported(data_dir))
    t1 = model.relations[(person_id(model, T1), model.enrollments[0].id)]
    t2 = model.relations[(person_id(model, T2), model.enrollments[0].id)]
    assert t1.role_conflict and t1.declared_role is None
    assert t2.declared_role is None
    unknown = next(s for s in model.supervisions if s.role_raw == "PAPEL_SINTETICO")
    assert unknown.role == "DESCONHECIDO"
    other = next(s for s in model.supervisions if s.other_category_raw)
    assert (other.role, other.other_category_raw) == ("DESCONHECIDO", "CO_ORIENTADOR")
    view = indicators.supervision_view(model, filters(model))
    assert view["relations"]["coadvising_declared"] == 0
    assert view["relations"]["role_conflicts"] == 1


# --- AC02-19 ----------------------------------------------------------------------------------


def test_all_education_categories_ac02_19(data_dir):
    """AC02-19 revisado pelo INC-04 §6: só categorias elegíveis entram nas análises; as demais
    permanecem importadas (diagnóstico bruto) sem aparecer nas telas acadêmicas."""
    eligible = [
        "GRADUACAO",
        "ESPECIALIZACAO",
        "MESTRADO",
        "MESTRADO-PROFISSIONALIZANTE",
        "DOUTORADO",
        "POS-DOUTORADO",
        "LIVRE-DOCENCIA",
        "RESIDENCIA-MEDICA",
    ]
    excluded = [
        "ENSINO-FUNDAMENTAL-PRIMEIRO-GRAU",
        "ENSINO-MEDIO-SEGUNDO-GRAU",
        "CURSO-TECNICO-PROFISSIONALIZANTE",
        "APERFEICOAMENTO",
        "FORMACAO-SINTETICA-ADICIONAL",
    ]
    edus = [Edu(t, "Curso", start="2000", end="2001") for t in eligible + excluded]
    edus.append(Edu("GRADUACAO", "Outro curso", status="INCOMPLETO", start="2003"))
    edus.append(Edu("GRADUACAO", "Terceiro", status=None, start="2004"))
    write_inc02_dataset(
        data_dir,
        [faculty_row("T1", T1_NAME, T1, "")],
        normative_students()[:1],
        [Cv(T1, T1_NAME, educations=edus)],
    )
    db = imported(data_dir)
    model = model_for(db)
    view = indicators.education_view(model, filters(model))
    matrix = {r["category"]: r for r in view["matrix"]}
    for t in eligible:
        assert matrix[t]["occurrences"] >= 1, t
    for t in excluded:
        assert t not in matrix, t
    assert matrix["GRADUACAO"]["occurrences"] == 3 and matrix["GRADUACAO"]["persons"] == 1
    assert (matrix["GRADUACAO"]["INCOMPLETO"], matrix["GRADUACAO"]["EM_ANDAMENTO"]) == (1, 0)
    assert matrix["GRADUACAO"]["AUSENTE"] == 1
    assert view["total"] == len(edus) - len(excluded)
    # Importação preserva todos os registros (nada é descartado na carga).
    with sqlite3.connect(db.database_path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM academic_education").fetchone()[0] == len(edus)
    # Categoria excluída não é opção de filtro.
    assert "form_categoria" in filters(model, form_categoria="APERFEICOAMENTO").errors


# --- AC02-20 / AC02-21 ------------------------------------------------------------------------


def test_enrollment_situation_cases_ac02_20(data_dir):
    people = [(f"400000000000000{i}", f"Caso Sintético {i}") for i in range(1, 6)]
    students = [
        student_row("Mestrado Profissional", BETA, f"C{i}", n, "", "2027", lid)
        for i, (lid, n) in enumerate(people)
    ]
    mp = "MESTRADO-PROFISSIONALIZANTE"
    edus = [
        [Edu(mp, BETA, start="2027", end="2029")],
        [Edu(mp, BETA, status="EM_ANDAMENTO", start="2027")],
        [Edu(mp, "Curso Diferente", start="2027", end="2029")],
        [Edu(mp, BETA, start="2027", end="2029"), Edu(mp, BETA, start="2027", end="2028")],
        [Edu(mp, BETA, start="2027", end="2031")],
    ]
    curricula = [Cv(lid, n, educations=e) for (lid, n), e in zip(people, edus, strict=True)]
    write_inc02_dataset(data_dir, _faculty_one(), students, [Cv(T1, T1_NAME), *curricula])
    model = model_for(imported(data_dir))
    assert [e.situation for e in model.enrollments] == [
        "CONCLUSAO_IDENTIFICADA",
        "EM_ANDAMENTO_SEGUNDO_LATTES",
        "INDETERMINADO",
        "INDETERMINADO",
        "INDETERMINADO",
    ]
    assert "múltiplas" in model.enrollments[3].situation_reason


def test_postdoc_is_not_degree_conclusion_ac02_21(data_dir):
    students = [
        *normative_students()[:2],
        student_row("Pós-Doutorado", "Pós-Doutorado Delta", "P1", S2_NAME, "", "2027", S2),
    ]
    curricula = [
        *normative_curricula()[:4],
        Cv(
            S2,
            S2_NAME,
            educations=[Edu("POS-DOUTORADO", "Pós-Doutorado Delta", start="2027", end="2028")],
        ),
    ]
    write_inc02_dataset(data_dir, normative_faculty(), students, curricula)
    model = model_for(imported(data_dir))
    seg = indicators.dashboard(model, filters(model))["segment"]
    assert seg["postdoc_concluded"] == 1
    assert (seg["degree_enrollments"], seg["degree_persons"]) == (1, 1)
    s1 = person_id(model, S1)
    sits = {e.situation for e in model.enrollments if e.researcher_id == s1}
    assert sits == {"CONCLUSAO_IDENTIFICADA", "EM_ANDAMENTO_SEGUNDO_LATTES"}


def test_without_institution_config_everything_is_undetermined(data_dir):
    write_normative(data_dir, institution=None)
    model = model_for(imported(data_dir))
    assert {e.situation for e in model.enrollments} == {"INDETERMINADO"}
    assert all(s.link != LINK_CONFIRMED for s in model.supervisions)
    origins = {r.origin for r in model.relations.values()}
    assert origins == {"INSTITUCIONAL"}  # CSV permanece fonte institucional


# --- AC02-22 / AC02-23 ------------------------------------------------------------------------


def test_update_bands_boundaries_and_reference_change_ac02_22(data_dir):
    ref = date.fromisoformat(REFERENCE)
    ages = [0, 90, 91, 180, 181, 365, 366]
    people = [(f"50000000000000{i:02d}", f"Atualização {i}") for i in range(len(ages) + 4)]
    updates = [(ref - timedelta(days=a)).strftime("%d%m%Y") for a in ages]
    updates += [(ref + timedelta(days=1)).strftime("%d%m%Y"), "31022029", None]
    faculty = [faculty_row(f"F{i}", n, lid, "") for i, (lid, n) in enumerate(people)]
    curricula = [Cv(lid, n, updated=u) for (lid, n), u in zip(people, updates, strict=False)]
    write_inc02_dataset(data_dir, faculty, normative_students()[:1], curricula)
    settings = imported(data_dir)
    model = model_for(settings)
    rows = {
        r["key"]: r
        for r in indicators.dashboard(model, filters(model, perfil="docente"))["updates"]["rows"]
    }
    expected = {
        "0-90": 2,
        "91-180": 2,
        "181-365": 2,
        "366+": 1,
        "futuro": 1,
        "invalida": 1,
        "ausente": 1,
        "sem_curriculo": 1,
    }
    assert {k: rows[k]["faculty"] for k in expected} == expected
    assert rows["0-90"]["share"].pct == "20,00%"  # 2 de 10 currículos associados
    before = _sha(settings.database_path)
    later = model_for(settings, "2030-04-01")  # nova referência sem reimportar
    rows2 = {
        r["key"]: r["faculty"]
        for r in indicators.dashboard(later, filters(later, perfil="docente"))["updates"]["rows"]
    }
    # +90 dias: idades 90/180/181/270/271/455/456 e a data antes futura passa a 89 dias.
    assert {k: rows2[k] for k in ("0-90", "91-180", "181-365", "366+", "futuro")} == {
        "0-90": 2,
        "91-180": 1,
        "181-365": 3,
        "366+": 2,
        "futuro": 0,
    }
    assert _sha(settings.database_path) == before


def test_csv_replacement_chars_in_unused_columns_are_persisted_def_claude_02(data_dir):
    header = [*STUDENT_HEADER, "OBSERVA�AO"]
    students = [
        [
            *student_row("Mestrado Profissional", BETA, "M1", "Est�dante", "", "2027", S1),
            "obs ��",
        ],  # usada + não usada na mesma linha: 3 ocorrências, 1 linha
        [*student_row("Doutorado", GAMA, "D1", S2_NAME, "", "2027", S2), "�"],
    ]
    write_inc02_dataset(
        data_dir,
        [faculty_row("T1", T1_NAME, T1, "01/01/2029")],
        students,
        [Cv(T1, T1_NAME, updated="10112029")],
        student_header=header,
    )
    settings = imported(data_dir)
    model = model_for(settings)
    with read_connection(settings.database_path) as conn:
        q = indicators.quality_counts(conn, model)
    est = next(r for r in q["csv"] if r["source"] == "estudantes")
    assert (
        est["header_replacement_chars"],
        est["rows_with_replacement"],
        est["data_replacement_chars"],
    ) == (1, 2, 4)


def test_csv_replacement_chars_and_date_divergence_ac02_23(data_dir):
    header = [*STUDENT_HEADER, "OBSERVA\ufffd\ufffdO"]
    students = [
        [
            *student_row(
                "Mestrado Profissional", BETA, "M1", "Est\ufffddante Sint\ufffdtica", "", "2027", S1
            ),
            "x",
        ],
        [*student_row("Doutorado", GAMA, "D1", S2_NAME, "", "2027", S2), "y"],
    ]
    write_inc02_dataset(
        data_dir,
        [faculty_row("T1", T1_NAME, T1, "01/01/2029")],
        students,
        [Cv(T1, T1_NAME, updated="10112029")],
        student_header=header,
    )
    settings = imported(data_dir)
    model = model_for(settings)
    with read_connection(settings.database_path) as conn:
        q = indicators.quality_counts(conn, model)
    est = next(r for r in q["csv"] if r["source"] == "estudantes")
    assert (
        est["header_replacement_chars"],
        est["rows_with_replacement"],
        est["data_replacement_chars"],
    ) == (2, 1, 2)
    assert q["csv_files_affected"] == 1
    dates = {
        r["key"]: r["count"] for r in indicators.registry_date_comparison(model, filters(model))
    }
    assert dates["divergente"] == 1
    t1 = model.persons[person_id(model, T1)]
    assert t1.curriculum.update_date.isoformat() == "2029-11-10"  # XML primário


# --- AC02-24 / AC02-25 ------------------------------------------------------------------------


def test_combined_filters_same_enrollment_ac02_24(data_dir):
    write_normative(data_dir)
    model = model_for(imported(data_dir))
    t1 = str(person_id(model, T1))
    crossed = filters(model, ano="2027", nivel="DOUTORADO", orientador=t1)
    assert indicators.filter_enrollments(model, crossed) == []
    assert indicators.student_rows(model, crossed) == []
    same = filters(model, ano="2027", nivel="MESTRADO_PROFISSIONAL", orientador=t1)
    dash = indicators.dashboard(model, same)
    assert (dash["segment"]["enrollments"], dash["segment"]["students"]) == (1, 1)
    assert dash["global"]["faculty"] == 3  # total institucional de docentes preservado


def test_empty_filter_result_and_zero_denominator_ac02_25(data_dir):
    write_normative(data_dir)
    model = model_for(imported(data_dir))
    f = filters(model, ano="1999")
    seg = indicators.dashboard(model, f)["segment"]
    assert seg["enrollments"] == 0 and seg["advisor_coverage"].pct is None
    bad = filters(model, ano="2027' OR 1=1", orientador="abc", nivel="<script>", perfil="x")
    assert set(bad.errors) == {"ano", "orientador", "nivel", "perfil"}
    assert bad.ano is None and bad.orientador is None and bad.perfil == "todos"


# --- AC02-27 / AC02-28 ------------------------------------------------------------------------


def test_reimport_and_fatal_failure_keep_indicators_ac02_27(data_dir):
    write_normative(data_dir)
    settings = imported(data_dir)
    first = indicators.dashboard(model_for(settings), filters(None))
    assert run_import(settings).status == "success"
    second_model = model_for(settings)
    assert indicators.dashboard(second_model, filters(second_model))["global"] == first["global"]
    before = _sha(settings.database_path)

    def boom(stage: str) -> None:
        if stage == "curricula_loaded":
            raise RuntimeError("falha simulada")

    assert run_import(settings, hook=boom).status == "failed"
    assert _sha(settings.database_path) == before
    third = model_for(settings_for(data_dir))
    assert indicators.dashboard(third, filters(third))["global"] == first["global"]


def test_logs_and_summary_have_no_personal_data_ac02_28(data_dir):
    write_normative(data_dir)
    settings = imported(data_dir)
    log = settings.import_log_path.read_text("utf-8")
    for token in (T1, S1, S1_NAME, T1_NAME, "000.000.000-00"):
        assert token not in log
