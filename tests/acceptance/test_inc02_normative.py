"""Fixture mínima integrada do INC-02 (§9) e critérios cobertos por ela.

Valores esperados transcritos da especificação: 5 pessoas, 3 docentes, 2 discentes,
3 vínculos, 4 currículos, cobertura 80% / discente 50%, orientação institucional 2/3, etc.
"""

from __future__ import annotations

import pytest

from fixtures.inc02 import S1, S2, T1, T2, T3, normative_curricula, write_normative
from inc02_helpers import client, filters, imported, model_for, person_id
from lattes_analytics.analytics import indicators
from lattes_analytics.analytics.model import (
    CONCLUDED,
    IN_PROGRESS,
    LINK_CONFIRMED,
    NAME_CANDIDATE,
    UNDETERMINED,
)


@pytest.fixture
def normative(data_dir):
    write_normative(data_dir)
    settings = imported(data_dir)
    return settings, model_for(settings)


def test_normative_dashboard_totals(normative):
    _, model = normative
    dash = indicators.dashboard(model, filters(model))
    g, seg = dash["global"], dash["segment"]
    assert (g["persons"], g["faculty"], g["students"], g["enrollments"], g["curricula"]) == (
        5,
        3,
        2,
        3,
        4,
    )
    assert g["coverage"].pct == "80,00%"
    assert (g["coverage_students"].numerator, g["coverage_students"].denominator) == (1, 2)
    assert g["coverage_students"].pct == "50,00%"
    assert g["coverage_faculty"].pct == "100,00%"
    assert (seg["advisor_coverage"].numerator, seg["advisor_coverage"].denominator) == (2, 3)
    assert seg["advisor_coverage"].pct == "66,67%"


def test_normative_advisees_ac02_05(normative):
    _, model = normative
    rows = {r["person"].lattes_id: r for r in indicators.faculty_rows(model, filters(model))}
    assert (rows[T1]["advisee_persons"], rows[T1]["advisee_enrollments"]) == (1, 2)
    assert (rows[T2]["advisee_persons"], rows[T3]["advisee_persons"]) == (0, 0)


def test_normative_supervision_indicators(normative):
    _, model = normative
    view = indicators.supervision_view(model, filters(model))
    assert view["occurrences"]["faculty"] == 4
    identity = {r["key"]: r["count"] for r in view["identity"]}
    assert identity["ID"] == 3 and identity[NAME_CANDIDATE] == 1
    assert view["pairs"]["by_id"] == 2
    assert view["pairs"]["union"] == 3
    assert view["pairs"]["candidates"] == 1
    rel = view["relations"]
    assert rel["total"] == 3
    origins = {r["key"]: r["count"] for r in rel["by_origin"]}
    assert origins == {
        "INSTITUCIONAL": 1,
        "INSTITUCIONAL_CORROBORADA": 1,
        "CURRICULAR_ADICIONAL": 1,
    }
    assert rel["enrollments_with_multiple"] == 1
    assert rel["coadvising_declared"] == 1
    assert rel["role_conflicts"] == 0
    assert view["multiple_advisors"] == {"institutional": 0, "by_id": 1, "with_candidates": 1}
    keys = {
        (model.persons[r.advisor_id].lattes_id, r.enrollment_id) for r in model.relations.values()
    }
    v1, v2, _ = (e.id for e in model.enrollments)
    assert keys == {(T1, v1), (T1, v2), (T2, v1)}


def test_corroborated_relation_keeps_all_evidence_ac02_12(normative):
    _, model = normative
    v1 = model.enrollments[0].id
    rel = model.relations[(person_id(model, T1), v1)]
    assert rel.origin == "INSTITUCIONAL_CORROBORADA"
    assert len(rel.csv_refs) == 1 and len(rel.supervision_ids) == 2  # ocorrência repetida
    assert rel.declared_role == "ORIENTADOR"


def test_coadvising_declared_ac02_13(normative):
    _, model = normative
    v1 = model.enrollments[0].id
    on_v1 = [r for (_, eid), r in model.relations.items() if eid == v1]
    assert len(on_v1) == 2
    assert {model.enrollment_by_id[r.enrollment_id].researcher_id for r in on_v1} == {
        person_id(model, S1)
    }
    assert sum(1 for r in on_v1 if r.declared_role == "COORIENTADOR") == 1


def test_second_advisor_without_role_is_not_coadvising_ac02_14(data_dir):
    write_normative(data_dir, curricula=normative_curricula(t2_role=None))
    model = model_for(imported(data_dir))
    view = indicators.supervision_view(model, filters(model))
    assert view["relations"]["enrollments_with_multiple"] == 1
    assert view["relations"]["coadvising_declared"] == 0


def test_candidate_stays_separate_ac02_17(normative):
    _, model = normative
    t3 = [s for s in model.supervisions if s.owner_id == person_id(model, T3)]
    assert [(s.identity, s.link) for s in t3] == [(NAME_CANDIDATE, "NAO_APLICAVEL")]
    assert all(r.advisor_id != person_id(model, T3) for r in model.relations.values())


def test_enrollment_situations_ac02_21(normative):
    _, model = normative
    v1, v2, v3 = model.enrollments
    assert (v1.situation, v2.situation, v3.situation) == (CONCLUDED, IN_PROGRESS, UNDETERMINED)
    assert v1.conclusion_year == 2029
    seg = indicators.dashboard(model, filters(model))["segment"]
    assert (seg["degree_persons"], seg["degree_enrollments"], seg["in_progress_persons"]) == (
        1,
        1,
        1,
    )
    assert all(s.year == 2028 for s in model.supervisions if s.link == LINK_CONFIRMED)


def test_education_occurrences_vs_persons_ac02_06(normative):
    _, model = normative
    view = indicators.education_view(model, filters(model, perfil="discente"))
    assert (view["total"], view["persons"]) == (2, 1)


def test_pages_render_with_expected_content(normative):
    settings, model = normative
    c = client(settings)
    painel = c.get("/painel")
    assert painel.status_code == 200
    assert "80,00%" in painel.text and "66,67%" in painel.text
    assert "Data de referência: <strong>01/01/2030</strong>" in painel.text
    s2 = person_id(model, S2)
    profile = c.get(f"/estudantes/{s2}")
    assert profile.status_code == 200 and "sem currículo associado" in profile.text
    s1 = person_id(model, S1)
    page = c.get(f"/estudantes/{s1}")
    assert "Conclusão identificada" in page.text and "Em andamento segundo o Lattes" in page.text
    assert "000.000.000-00" not in page.text  # CPF nunca exibido
    t1 = c.get(f"/docentes/{person_id(model, T1)}")
    assert t1.status_code == 200 and "Institucional corroborada" in t1.text
    for path in ("/docentes", "/estudantes", "/orientacoes", "/formacao", "/qualidade"):
        response = c.get(path)
        assert response.status_code == 200, path
        assert "000.000.000-00" not in response.text
