"""Regras do INC-04 no cenário sintético de fixtures/inc04.py (esperados derivados da fixture)."""

from __future__ import annotations

import pytest

from fixtures import inc04 as fx
from inc02_helpers import filters, imported, model_for, person_id
from lattes_analytics.analytics import trajectory
from lattes_analytics.analytics.model import Model


@pytest.fixture
def model(data_dir) -> Model:
    fx.write_inc04_dataset(data_dir)
    return model_for(imported(data_dir, fx.REFERENCE), fx.REFERENCE)


def _by_key(rows):
    return {r["key"]: r for r in rows}


def test_professional_links_are_occurrences_and_current_only_when_explicit(model):
    view = trajectory.career_view(model, filters(model))
    c = view["cards"]
    assert (c["occurrences"], c["persons"], c["institutions"]) == (4, 3, 3)
    situations = {r["key"]: r["count"] for r in view["by_situation"]}
    # Somente o vínculo com FLAG-PERIODO=ATUAL é atual; sem término não é presumido ativo.
    assert situations["ATUAL"] == 1
    assert situations["SEM_TERMINO_INFORMADO"] == 1
    assert situations["ANTERIOR"] == 2
    t2 = next(r for r in view["jobs"] if r["person"].lattes_id == fx.T2)
    assert t2["situation"] == "SEM_TERMINO_INFORMADO"
    assert {r["key"] for r in view["tasks"]} == {
        "ATIVIDADES-DE-ENSINO",
        "ATIVIDADES-DE-DIRECAO-E-ADMINISTRACAO",
    }
    # Participação em projeto não é atividade profissional (permanece em projetos).
    assert all(t.category != "ATIVIDADES-DE-PARTICIPACAO-EM-PROJETO" for t in model.career.tasks)


def test_professional_filters_period_institution_and_profile(model):
    period = trajectory.career_view(model, filters(model, ano_ini="2020", ano_fim="2020"))
    # Atual explícito cobre 2020; sem término (2018) só vale no ano de início.
    assert [r["job"].institution for r in period["jobs"]] == [fx.INSTITUTION]
    inst = trajectory.career_view(model, filters(model, instituicao=fx.FOREIGN_UNIVERSITY))
    assert inst["cards"]["occurrences"] == 1
    students = trajectory.career_view(model, filters(model, perfil="discente"))
    assert [r["job"].institution for r in students["jobs"]] == [fx.COMPANY]
    assert "instituicao" in filters(model, instituicao="Inexistente").errors


def test_events_participation_organization_and_conservative_identity(model):
    view = trajectory.events_view(model, filters(model))
    c = view["cards"]
    assert (c["participations"], c["organizations"], c["records"]) == (4, 1, 5)
    # Congresso de T1 e T2 (mesmo nome, ano e local) = 1 evento; registro sem dados = próprio.
    assert c["events"] == 4
    assert c["persons"] == 3 and c["without_year"] == 1
    # Trabalhos em eventos são produção; não entram nos registros de participação.
    assert c["event_works"] == 0
    # INC-05: o gráfico por país mostra só estrangeiros; Brasil e não informado à parte.
    countries = {r["key"]: r["count"] for r in view["by_country"]}
    assert countries == {"Portugal": 2}
    origins = {r["key"]: r["count"] for r in view["by_origin"]}
    assert origins == {"BRASIL": 2, "EXTERIOR": 2, "PAIS_NAO_INFORMADO": 1, "PAIS_DIVERGENTE": 0}
    org = trajectory.events_view(model, filters(model, evt_forma="ORGANIZACAO"))
    assert org["cards"]["records"] == 1
    pt = trajectory.events_view(model, filters(model, pais="Portugal"))
    assert pt["cards"]["records"] == 2 and pt["cards"]["events"] == 1


def test_internationalization_uses_only_explicit_countries(model):
    view = trajectory.international_view(model, filters(model))
    natures = _by_key(view["natures"])
    assert natures["FORMACAO"]["foreign"] == 1  # doutorado; aperfeiçoamento fora do universo
    assert natures["ATUACAO"]["foreign"] == 1
    assert natures["EVENTO_PARTICIPACAO"]["foreign"] == 2
    assert natures["EVENTO_ORGANIZACAO"]["foreign"] == 0
    assert natures["PRODUCAO"]["foreign"] == 1  # país de publicação, não coautoria
    assert natures["PROJETO"]["foreign"] == 1  # financiador com país declarado
    assert {r["key"] for r in view["by_country"]} == {
        "Espanha",
        "Portugal",
        "Estados Unidos",
        "Alemanha",
    }
    assert view["cards"]["persons"] == 2  # T1 e T2
    # Sem declaração de país, a atividade fica em "não informado" (nada é deduzido).
    assert natures["ATUACAO"]["not_informed"] == 2  # T2 e S1 (instituições sem código/país)
    institutions = {(r["key"], r["country"]) for r in view["institutions"]}
    assert (fx.FOREIGN_UNIVERSITY, "Espanha") in institutions
    assert (fx.FOREIGN_FUNDER, "Alemanha") in institutions
    only_projects = trajectory.international_view(model, filters(model, intl_natureza="PROJETO"))
    assert only_projects["cards"]["foreign"] == 1


def test_scholarships_known_absent_and_unknown_are_distinct(model):
    view = trajectory.scholarship_view(model, filters(model))
    c = view["cards"]
    # Formações elegíveis: T1 (2), T2 (2), S1 (2); ensino médio/aperfeiçoamento excluídos.
    assert c["records"] == 6
    assert (c["COM_BOLSA"], c["SEM_BOLSA"], c["BOLSA_NAO_INFORMADA"]) == (2, 1, 3)
    assert (c["persons_with"], c["persons_explicit"]) == (2, 3)
    agencies = {r["key"]: r["count"] for r in view["by_agency"]}
    assert agencies == {fx.AGENCY: 2}  # financiador de projeto não é bolsa
    levels = _by_key(view["by_level"])
    assert levels["DOUTORADO"]["COM_BOLSA"] == 1 and levels["DOUTORADO"]["BOLSA_NAO_INFORMADA"] == 1
    unknown = trajectory.scholarship_view(model, filters(model, bolsa="BOLSA_NAO_INFORMADA"))
    assert unknown["cards"]["records"] == 3


def test_excluded_education_is_out_of_profiles_but_kept_in_database(model):
    t1 = person_id(model, fx.T1)
    tags = {e.tag for e in model.educations if e.researcher_id == t1}
    assert {"ENSINO-MEDIO-SEGUNDO-GRAU", "APERFEICOAMENTO"} <= tags  # preservados na base
    eligible = {e.category for e in model.academic_educations if e.researcher_id == t1}
    assert eligible == {"GRADUACAO", "DOUTORADO"}
    profile = trajectory.person_trajectory(model, t1)
    assert [r["job"].start_year for r in profile["jobs"]] == [2012, 2015]  # cronológica
    assert profile["scholarships"]["COM_BOLSA"] == 1
