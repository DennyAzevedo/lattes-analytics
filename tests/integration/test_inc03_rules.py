"""Regras do INC-03 no cenário sintético de fixtures/inc03.py (esperados derivados da fixture)."""

from __future__ import annotations

import pytest

from fixtures import inc03 as fx
from inc02_helpers import filters, imported, model_for, person_id
from lattes_analytics.analytics import research
from lattes_analytics.analytics.model import Model
from lattes_analytics.analytics.production import Work
from lattes_analytics.database.connection import read_connection


@pytest.fixture
def model(data_dir) -> Model:
    fx.write_inc03_dataset(data_dir)
    settings = imported(data_dir, fx.REFERENCE)
    model = model_for(settings, fx.REFERENCE)
    model.settings = settings  # type: ignore[attr-defined]  # acesso ao banco nos testes
    return model


def _works(model: Model, title: str) -> list[Work]:
    return [w for w in model.production.works if w.title == title]


def _pid(model: Model, lattes_id: str) -> int:
    return person_id(model, lattes_id)


def test_raw_records_and_unique_works_ac14(model):
    prod = model.production
    assert len(prod.occurrences) == 25  # registros brutos (ORGANIZACAO-DE-EVENTO excluída)
    assert len(prod.works) == 22  # 3 registros consolidados em 2 obras
    (shared,) = _works(model, fx.SHARED3)
    assert len(shared.occurrences) == 3 and shared.method == "DOI"
    assert shared.doi == "10.1234/tripla"  # prefixos e caixa normalizados
    assert shared.researchers == {_pid(model, i) for i in (fx.T1, fx.T2, fx.S1)}
    (event,) = _works(model, fx.EVENT_NO_DOI)
    assert event.method == "CHAVE_COMPOSTA" and len(event.occurrences) == 2
    methods = {m: sum(1 for w in prod.works if w.method == m) for m in ("DOI", "CHAVE_COMPOSTA")}
    assert methods == {"DOI": 1, "CHAVE_COMPOSTA": 1}


def test_conservative_cases_are_kept_separate(model):
    prod = model.production
    for title in (fx.COLLISION, fx.VEHICLE_CONFLICT, fx.NO_YEAR):
        works = _works(model, title)
        assert len(works) == 2, title
    assert all(w.method == "DADOS_INSUFICIENTES" for w in _works(model, fx.NO_YEAR))
    assert prod.collisions == 2  # autoria disjunta; veículo divergente
    assert prod.doi_conflicts == 1  # mesmo DOI em títulos diferentes: DOI não usado
    conflicted = [w for w in prod.works if w.title in {"Obra DOI Um", "Obra DOI Dois"}]
    assert len(conflicted) == 2 and all(w.doi is None and w.notes for w in conflicted)
    accepted, published = sorted(_works(model, fx.ACCEPTED), key=lambda w: w.category)
    assert accepted.category == "ARTIGO-ACEITO-PARA-PUBLICACAO"
    assert accepted.related_published == published.id  # sinalizado, não unido


def test_categories_are_preserved_and_not_mixed_with_events(model):
    groups = {w.category: w.group for w in model.production.works}
    assert groups["CURSO-DE-CURTA-DURACAO-MINISTRADO"] == "technical"  # tag original
    assert groups["MUSICA"] == "artistic"
    assert groups["PATENTE"] == "technical" and groups["SOFTWARE"] == "technical"
    assert "ORGANIZACAO-DE-EVENTO" not in groups
    with read_connection(model.settings.database_path) as conn:  # type: ignore[attr-defined]
        assert conn is not None
        events = conn.execute(
            "SELECT COUNT(*) FROM event_participations WHERE category = 'ORGANIZACAO-DE-EVENTO'"
        ).fetchone()[0]
    assert events == 1


def test_author_identity_does_not_promote_names_ac15(model):
    s1, s2, t2 = (_pid(model, i) for i in (fx.S1, fx.S2, fx.T2))
    (candidate,) = _works(model, "Obra Com Candidato")
    assert candidate.researchers == {t2} and candidate.candidates == {s2}
    (homonym,) = _works(model, "Obra Com Homônimo")
    author = homonym.first.authors[1]
    assert author.identity == "AMBIGUO" and author.person_id is None
    assert homonym.candidates == set()
    (conflict,) = _works(model, "Obra Com ID Conflitante")
    assert conflict.first.authors[1].identity == "EXTERNO_POR_ID"
    assert s1 not in conflict.researchers and s1 not in conflict.candidates


def test_collaboration_pairs_and_types_ac15(model):
    t1, t2, s1, s2 = (_pid(model, i) for i in (fx.T1, fx.T2, fx.S1, fx.S2))
    view = research.collaboration_view(model, filters(model))
    pairs = {frozenset((r["a"].id, r["b"].id)): r["works"] for r in view["pairs"]}
    # Tripla -> 3 pares; T1-T2 também nas 2 obras de veículo divergente e nas 2 sem ano.
    assert pairs == {
        frozenset((t1, t2)): 5,
        frozenset((t1, s1)): 1,
        frozenset((t2, s1)): 1,
        frozenset((t1, s2)): 1,
    }
    assert {r["key"]: r["count"] for r in view["by_type"]} == {"DD": 1, "DE": 3, "EE": 0}
    assert view["candidate_pairs"] == 1  # T2 x S2 somente nominal
    assert view["shared_works"] == 6
    only_dd = research.collaboration_view(model, filters(model, colab_tipo="DD"))
    assert only_dd["pairs_total"] == 1
    strong = research.collaboration_view(model, filters(model, min_obras="2"))
    assert strong["pairs_total"] == 1


def test_student_temporal_relation_and_enrollment_attribution(model):
    s1 = _pid(model, fx.S1)
    data = research.person_research(model, s1)
    temporal = {r["key"]: r["count"] for r in data["temporal"]}
    assert temporal == {
        "POSTERIOR_AO_INGRESSO": 2,  # 2028 e 2030 (primeiro ingresso 2027)
        "MESMO_ANO_DO_INGRESSO": 1,
        "ANTERIOR_AO_INGRESSO": 1,
        "SEM_ANO_DA_PRODUCAO": 1,
        "SEM_ANO_DE_INGRESSO": 0,
    }
    by_title = {r["work"].title: r for r in data["works"]}
    assert by_title[fx.SHARED3]["enrollment"].entry_year == 2027  # único vínculo compatível
    assert by_title["Depois do Doutorado"]["enrollment"] is None  # dois vínculos abertos
    assert "indeterminada" in by_title["No Mesmo Ano do Ingresso"]["attribution"]
    # Recorte por nível: referência passa a ser o ingresso do doutorado (2029).
    view = research.production_view(model, filters(model, nivel="DOUTORADO"))
    (row,) = view["students"]
    assert row["person"].id == s1 and row["count"] == 5
    assert (row["POSTERIOR_AO_INGRESSO"], row["ANTERIOR_AO_INGRESSO"]) == (1, 3)


def test_production_view_segments_and_global_invariance(model):
    full = research.production_view(model, filters(model))
    period = research.production_view(model, filters(model, ano_ini="2028", ano_fim="2029"))
    assert full["global"] == period["global"]  # globais não variam com filtros
    # INC-05 §8: o artigo aceito com publicação correspondente é contado pela publicação
    # (obras únicas 22 -> 21); seu registro continua entre os registros brutos.
    assert full["segment"]["unique"] == 21 and full["segment"]["raw"] == 25
    assert full["segment"]["accepted_linked"] == 1 and full["global"]["superseded"] == 1
    assert period["segment"]["unique"] == 12
    assert period["segment"]["excluded_without_year"] is True
    students = research.production_view(model, filters(model, perfil="discente"))
    assert students["segment"]["unique"] == 6  # 5 de S1 + 1 de S2; candidatura não conta
    levels = {r["key"]: r for r in full["by_level"]}
    assert levels["MESTRADO_PROFISSIONAL"]["students"] == 3
    assert levels["MESTRADO_PROFISSIONAL"]["count"] == 6  # obras únicas, sem duplicar
    assert levels["DOUTORADO"]["count"] == 5
    assert full["qualis"] == [{"key": "A1", "context": "CLASSIFICACAO-QUALIS", "count": 1}]


def test_projects_are_consolidated_conservatively(model):
    data = model.projects
    assert len(data.records) == 8 and len(data.projects) == 7
    assert data.collisions == 2  # sem integrante comum; fim divergente
    (shared,) = [
        p for p in data.projects if p.title == "Projeto Compartilhado" and p.nature == "PESQUISA"
    ]
    assert len(shared.records) == 2 and shared.funding_informed
    roles = {r["member"].person_id: r["role"] for r in shared.member_rows()}
    assert roles == {_pid(model, fx.T1): "RESPONSAVEL", _pid(model, fx.S1): "INTEGRANTE"}
    view = research.projects_view(model, filters(model))
    seg = view["segment"]
    assert (seg["unique"], seg["raw"], seg["funded"], seg["not_informed"], seg["mixed"]) == (
        7,
        8,
        1,
        6,
        1,
    )
    per_faculty = {r["person"].id: r["count"] for r in view["faculty"]}
    assert per_faculty == {_pid(model, fx.T1): 4, _pid(model, fx.T2): 5}
    not_informed = research.projects_view(model, filters(model, financiamento="nao_informado"))
    assert not_informed["segment"]["unique"] == 6 and not_informed["funders"] == []
