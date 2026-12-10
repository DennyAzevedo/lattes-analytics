"""Aceite HTTP do INC-03 (páginas, filtros, perfis, estados vazios e escape)."""

from __future__ import annotations

from fixtures import inc03 as fx
from inc02_helpers import client, imported, model_for, person_id
from lattes_analytics.config import Settings
from lattes_analytics.ingestion.importer import run_import

DASH = "\u2013"


def _app(data_dir, cvs=None):
    fx.write_inc03_dataset(data_dir, cvs)
    settings = imported(data_dir, fx.REFERENCE)
    return settings, client(settings)


def test_new_pages_render_indicators_and_navigation(data_dir):
    _, http = _app(data_dir)
    prod = http.get("/producao")
    assert prod.status_code == 200
    for text in (
        "Registros brutos",
        "Obras únicas",
        "Produção por docente",
        "relação com o ingresso",
    ):
        assert text in prod.text
    assert 'href="/colaboracao"' in prod.text and 'href="/projetos"' in prod.text
    assert "CLASSIFICACAO-QUALIS" in prod.text  # Qualis explícito na fonte sintética
    colab = http.get("/colaboracao")
    assert (
        colab.status_code == 200 and "<svg" in colab.text and "Matriz de colaboração" in colab.text
    )
    proj = http.get("/projetos")
    assert proj.status_code == 200 and "Financiamento não informado" in proj.text
    assert "Agência Sintética de Fomento" in proj.text


def test_filters_are_applied_and_invalid_values_ignored(data_dir):
    _, http = _app(data_dir)
    page = http.get(
        "/producao", params={"ano_ini": "2028", "ano_fim": "2029", "prod_grupo": "technical"}
    )
    assert (
        f"Período: Período personalizado (2028{DASH}2029)" in page.text
        and "Tipo: Produção técnica" in page.text
    )
    bad = http.get(
        "/producao",
        params={"ano_ini": "20x8", "prod_categoria": "<script>", "min_obras": "0"},
    )
    assert bad.status_code == 200
    assert "Filtro(s) inválido(s) ignorado(s): ano_ini, min_obras, prod_categoria" in bad.text
    assert "<script>" not in bad.text
    colab = http.get("/colaboracao", params={"min_obras": "abc", "colab_tipo": "XX"})
    assert "min_obras" in colab.text and colab.status_code == 200
    proj = http.get("/projetos", params={"financiamento": "informado"})
    assert "Projeto Compartilhado" in proj.text and "Projeto Sem Financiador" not in proj.text


def test_profiles_show_production_and_projects(data_dir):
    settings, http = _app(data_dir)
    model = model_for(settings, fx.REFERENCE)
    student = http.get(f"/estudantes/{person_id(model, fx.S1)}")
    assert (
        "Produção (obras únicas)" in student.text
        and "Relação com o primeiro ingresso" in student.text
    )
    assert "Projeto Compartilhado" in student.text
    teacher = http.get(f"/docentes/{person_id(model, fx.T1)}")
    assert "Responsável/coordenador(a)" in teacher.text and fx.SHARED3 in teacher.text


def test_titles_are_escaped(data_dir):
    cvs = fx.curricula()
    cvs[0].pubs[0].title = "<img src=x onerror=alert(1)>"
    _, http = _app(data_dir, cvs)
    page = http.get("/producao")
    assert "<img src=x" not in page.text and "&lt;img src=x onerror=alert(1)&gt;" in page.text


def test_qualis_absent_and_empty_states(data_dir, dataset):
    settings, _ = dataset  # conjunto sintético do INC-01: sem atributo Qualis
    http = client(Settings.from_data_dir(settings.data_dir))
    for path in ("/producao", "/colaboracao", "/projetos"):
        assert "Nenhuma base importada" in http.get(path).text
    assert run_import(settings).status == "success"
    page = http.get("/producao")
    assert "Não disponível na fonte" in page.text
