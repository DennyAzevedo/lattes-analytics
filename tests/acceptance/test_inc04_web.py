"""Aceite HTTP do INC-04: novas páginas, navegação, paginação, colaboração e rótulos."""

from __future__ import annotations

import re

from fixtures import inc03, inc04
from inc02_helpers import client, imported, model_for, person_id

DASH = "\u2013"  # travessão do intervalo exibido


def _app(data_dir, module=inc04):
    getattr(module, f"write_{module.__name__.split('.')[-1]}_dataset")(data_dir)
    settings = imported(data_dir, module.REFERENCE)
    return settings, client(settings)


def test_new_pages_render_and_navigation_is_grouped(data_dir):
    _, http = _app(data_dir)
    pages = {
        "/atuacao": (
            "Atual (indicado na fonte)",
            inc04.FOREIGN_UNIVERSITY,
            "Direção e administração",
        ),
        "/eventos": ("Registros de participação", inc04.CONGRESS, "não</strong> são publicações"),
        "/internacionalizacao": ("Espanha", "Estados Unidos", "não</strong> comprova coautoria"),
        "/bolsas": ("Explicitamente sem bolsa", "Bolsa não informada", inc04.AGENCY),
    }
    for path, texts in pages.items():
        page = http.get(path, params={"periodo": "todo"})  # padrão = últimos 5 anos
        assert page.status_code == 200, path
        for text in texts:
            assert text in page.text, (path, text)
    nav = http.get("/painel").text
    assert nav.count('class="dropdown-menu"') == 5
    for href in (
        "/docentes",
        "/estudantes",
        "/orientacoes",
        "/formacao",
        "/producao",
        "/colaboracao",
        "/projetos",
        "/atuacao",
        "/eventos",
        "/internacionalizacao",
        "/bolsas",
        "/qualidade",
        "/importacao/problemas",
    ):
        assert f'href="{href}"' in nav, href
    assert "Fundação Exterior Sintética" not in http.get("/bolsas").text  # projeto ≠ bolsa


def test_filters_on_new_pages_and_invalid_values(data_dir):
    _, http = _app(data_dir)
    page = http.get("/eventos", params={"evt_forma": "ORGANIZACAO"})
    assert inc04.ORGANIZED in page.text and inc04.CONGRESS not in page.text
    assert "Forma: Organização" in page.text
    bad = http.get("/atuacao", params={"instituicao": "<b>x</b>", "vinc_situacao": "ZZ"})
    assert bad.status_code == 200 and "<b>x</b>" not in bad.text
    assert "instituicao, vinc_situacao" in bad.text
    assert "pais" in http.get("/internacionalizacao", params={"pais": "Atlântida"}).text


def test_formation_universe_excludes_non_eligible_categories(data_dir):
    settings, http = _app(data_dir)
    page = http.get("/formacao")
    assert "Ensino médio" not in page.text.split("Universo analítico")[0]
    assert 'value="APERFEICOAMENTO"' not in page.text
    model = model_for(settings, inc04.REFERENCE)
    profile = http.get(f"/docentes/{person_id(model, inc04.T1)}").text
    assert "Trajetória profissional" in profile and "Atual (indicado na fonte)" in profile
    assert "Aperfeiçoamento Exterior" not in profile and "Doutorado Sintético" in profile
    assert inc04.CONGRESS in profile
    # Diagnóstico de importação continua mostrando contagens brutas de todas as categorias.
    assert "APERFEICOAMENTO" in http.get("/").text


def test_pagination_preserves_filters_and_indicators(data_dir):
    _, http = _app(data_dir, inc03)
    first = http.get("/producao", params={"ano_ini": "2000", "n_obras": "10"})
    second = http.get("/producao", params={"ano_ini": "2000", "n_obras": "10", "p_obras": "2"})
    # 18 obras com ano >= 2000 no cenário do INC-03 (3 obras sem ano ficam fora do período; o
    # aceito com publicação correspondente é representado pela publicação).
    assert f"Exibindo 1{DASH}10 de 18 registros" in first.text
    assert f"Exibindo 11{DASH}18 de 18 registros · página 2 de 2" in second.text
    links = re.findall(r'href="(\?[^"]*#tabela-obras)"', second.text)
    assert links and all("ano_ini=2000" in link for link in links)
    assert any("p_obras" not in link and "n_obras=10" in link for link in links)  # primeira

    def unique(text: str) -> str:
        return re.search(r"Obras únicas no recorte</div>\s*<div[^>]*>([^<]*)", text).group(1)

    assert unique(first.text) == unique(second.text)  # indicadores não dependem da página
    clamp = http.get("/producao", params={"p_obras": "999", "n_obras": "abc"})
    assert clamp.status_code == 200 and "página 1 de 1" in clamp.text


def test_collaboration_uses_matrix_distribution_and_ranking(data_dir):
    _, http = _app(data_dir, inc03)
    page = http.get("/colaboracao")
    assert page.status_code == 200
    assert "collab-graph" not in page.text and "<circle" not in page.text
    for text in ("Distribuição por perfil", "Matriz de colaboração", "Ranking de colaboração"):
        assert text in page.text
    assert 'class="heat-' in page.text and "Escala (obras compartilhadas" in page.text
    assert "matriz" in http.get("/colaboracao", params={"matriz": "7"}).text
    ten = http.get("/colaboracao", params={"matriz": "10"})
    assert 'value="10" selected' in ten.text


def test_issue_codes_are_translated_and_paginated(data_dir):
    _, http = _app(data_dir)
    page = http.get("/importacao/problemas")
    assert page.status_code == 200
    assert "Currículo ausente" in page.text and "(missing_curriculum)" in page.text
    assert f"Exibindo 1{DASH}" in page.text
