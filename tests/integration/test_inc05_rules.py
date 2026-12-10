"""Regras do INC-05 sobre o cenário sintético (classificação, áreas, períodos, eventos)."""

from __future__ import annotations

import pytest

from fixtures import inc05
from inc02_helpers import filters, imported, model_for, person_id
from lattes_analytics.analytics import indicators, research, trajectory
from lattes_analytics.analytics.model import EDUCATION_CATEGORIES

DASH = "\u2013"


@pytest.fixture
def model(data_dir):
    inc05.write_inc05_dataset(data_dir)
    settings = imported(data_dir, inc05.REFERENCE)
    return model_for(settings, inc05.REFERENCE)


def test_mba_and_professional_doctorate_are_integrated(model):
    assert (
        "MBA" not in EDUCATION_CATEGORIES and "DOUTORADO-PROFISSIONAL" not in EDUCATION_CATEGORIES
    )
    view = indicators.education_view(model, filters(model))
    rows = {r["category"]: r for r in view["matrix"]}
    # 2 doutorados acadêmicos + 1 profissional por tag + 1 profissional pelo nome do curso.
    assert rows["DOUTORADO"]["occurrences"] == 4 and rows["DOUTORADO"]["professional"] == 2
    assert rows["ESPECIALIZACAO"]["occurrences"] == 1 and rows["ESPECIALIZACAO"]["mba"] == 1
    assert view["total"] == 9  # ensino médio e aperfeiçoamento fora do universo
    mba = next(e for e in model.academic_educations if e.course_name == inc05.MBA_COURSE)
    assert (mba.tag, mba.category) == ("MBA", "ESPECIALIZACAO")  # original preservado
    pro = filters(model, form_categoria="DOUTORADO")
    assert indicators.education_view(model, pro)["total"] == 4
    assert "form_categoria" in filters(model, form_categoria="MBA").errors


def test_areas_only_when_declared_and_general_area_kept_apart(model):
    view = indicators.education_view(model, filters(model))
    areas = {r["key"]: r["occurrences"] for r in view["by_area"]}
    assert areas == {"ENGENHARIAS": 1, "CIENCIAS_SOCIAIS_APLICADAS": 1, "AREA_NAO_INFORMADA": 7}
    assert view["area_from_course"] == 1  # mestrado pelo registro do curso (código local)
    t1 = person_id(model, inc05.T1)
    t1_areas = {a for e in model.academic_educations if e.researcher_id == t1 for a in e.areas}
    assert t1_areas == {("ENGENHARIAS", "Engenharia de Produção")}  # área geral não copiada
    assert [r["key"] for r in view["general_areas"]] == ["CIENCIAS_EXATAS_E_DA_TERRA"]


def test_partner_institution_country_makes_formation_international(model):
    view = indicators.education_view(model, filters(model))
    origins = {r["key"]: r["count"] for r in view["origins"]}
    assert origins == {"BRASIL": 1, "EXTERIOR": 2, "PAIS_NAO_INFORMADO": 6}
    intl = trajectory.international_view(model, filters(model, intl_natureza="FORMACAO"))
    assert intl["cards"]["foreign"] == 2 and "Alemanha" in {r["key"] for r in intl["by_country"]}
    assert any(r["key"] == inc05.PARTNER for r in intl["institutions"])


def test_examination_boards_excluded_from_events_and_internationalization(model):
    view = trajectory.events_view(model, filters(model))
    assert view["cards"]["boards_excluded"] == 1
    assert all(r["event"].name != inc05.BOARD for r in view["records"])
    assert view["cards"]["records"] == 6 and view["cards"]["participations"] == 5
    intl = trajectory.international_view(model, filters(model))
    assert all(inc05.BOARD not in a.description for a in intl["activities"])
    assert any(e.name == inc05.BOARD for e in model.career.events)  # persistido


def test_default_period_and_undated_records(model):
    last5 = filters(model, periodo="ultimos5")
    events = trajectory.events_view(model, last5)
    assert events["period"] == {
        "label": f"Últimos 5 anos (2027{DASH}2031)",
        "active": True,
        "included": 5,
        "total": 6,
        "undated": 1,
    }
    # Sem término e sem indicador ATUAL: vínculo conta só no ano de início (fora de 2027-2031).
    career = trajectory.career_view(model, last5)
    assert career["cards"]["occurrences"] == 1 and career["period"]["total"] == 4
    # Bolsas: vigência declarada da formação (em andamento até a referência).
    assert trajectory.scholarship_view(model, last5)["period"]["included"] == 3
    years = [r["key"] for r in research.production_view(model, last5)["segment"]["by_year"]]
    assert years[:5] == [2027, 2028, 2029, 2030, 2031]  # todos os anos do período


def test_education_year_base_and_supervisions_keep_all_categories(model):
    concl = filters(model, periodo="personalizado", ano_ini="2010", ano_fim="2010")
    assert indicators.education_view(model, concl)["total"] == 0
    by_end = filters(
        model, periodo="personalizado", ano_ini="2010", ano_fim="2010", base_ano="conclusao"
    )
    assert indicators.education_view(model, by_end)["total"] == 2  # doutorado T1, mestrado T2
    all_time = indicators.supervision_view(model, filters(model))
    assert all_time["occurrences"]["total"] == len(model.supervisions)
    groups = {s.category_group for s in model.supervisions}
    assert groups <= {r["category"] for r in all_time["occurrences"]["matrix"]}


def test_listing_summaries(model):
    rows = {r["person"].lattes_id: r for r in indicators.faculty_rows(model, filters(model))}
    assert rows[inc05.T1]["highest"].category == "DOUTORADO"
    students = {r["person"].lattes_id: r for r in indicators.student_rows(model, filters(model))}
    assert students[inc05.S1]["highest"].category == "GRADUACAO"  # mestrado em andamento
