"""Rotas/renderização do INC-02: estados vazios, filtros malformados, escape e assets locais."""

from __future__ import annotations

import re
from urllib.parse import urlsplit

import pytest

from fixtures.inc02 import S1, T1, write_normative
from inc02_helpers import client, imported, model_for, person_id, settings_for

PAGES = ("/painel", "/docentes", "/estudantes", "/orientacoes", "/formacao", "/qualidade")


@pytest.mark.parametrize("path", PAGES)
def test_empty_base_pages_are_explicit_ac02_25(data_dir, path):
    response = client(settings_for(data_dir)).get(path)
    assert response.status_code == 200
    assert "Nenhuma base importada" in response.text


@pytest.fixture
def app_client(data_dir):
    write_normative(data_dir)
    settings = imported(data_dir)
    return client(settings), model_for(settings)


@pytest.mark.parametrize("path", PAGES)
def test_malformed_filters_are_ignored_safely_ac02_25(app_client, path):
    c, _ = app_client
    params = {
        "ano": "2027' OR 1=1 --",
        "nivel": "<script>alert(1)</script>",
        "orientador": "1;DROP TABLE researchers",
        "perfil": "../../etc",
        "q": "<b>x</b>" * 20,
        "referencia": "2030-13-45",
        "atualizacao": "x",
        "form_categoria": "x",
        "ori_categoria": "x",
    }
    response = c.get(path, params=params)
    assert response.status_code == 200
    assert "<script>alert(1)</script>" not in response.text
    assert "<b>x</b>" not in response.text
    assert "Filtro(s) inválido(s) ignorado(s)" in response.text


def test_empty_filter_result_and_unavailable_percentage_ac02_25(app_client):
    c, _ = app_client
    page = c.get("/painel", params={"ano": "1999"})
    assert page.status_code == 200
    assert "indisponível" in page.text and "Nenhum registro no recorte" in page.text
    assert "Nenhum estudante corresponde" in c.get("/estudantes", params={"q": "zzz"}).text


@pytest.mark.parametrize("raw", ["999999", "abc", "-1", "1" * 30])
def test_unknown_profile_is_404_not_500(app_client, raw):
    c, _ = app_client
    for kind in ("docentes", "estudantes"):
        response = c.get(f"/{kind}/{raw}")
        assert response.status_code == 404
        assert "não encontrado" in response.text


def test_student_id_is_not_a_faculty_profile(app_client):
    c, model = app_client
    assert c.get(f"/docentes/{person_id(model, S1)}").status_code == 404
    assert c.get(f"/estudantes/{person_id(model, T1)}").status_code == 404


def test_reference_date_query_changes_view_without_reimport(app_client):
    c, _ = app_client
    page = c.get("/qualidade", params={"referencia": "2031-06-30"})
    assert "Data de referência: <strong>2031-06-30</strong>" in page.text
    invalid = c.get("/qualidade", params={"referencia": "30/06/2031"})
    assert "Data de referência inválida ignorada" in invalid.text


def test_combined_filters_reflected_in_page(app_client):
    c, model = app_client
    t1 = person_id(model, T1)
    page = c.get("/estudantes", params={"ano": "2027", "nivel": "DOUTORADO", "orientador": t1})
    assert "Nenhum estudante corresponde" in page.text
    assert "Filtros ativos:</strong>" in page.text and "Ingresso: 2027" in page.text


@pytest.mark.parametrize("path", PAGES)
def test_offline_assets_only_ac02_26(app_client, path):
    c, _ = app_client
    page = c.get(path)
    assert "https://" not in page.text and "cdn" not in page.text.lower()
    assert "default-src 'self'" in page.headers["content-security-policy"]
    urls = re.findall(r'(?:href|src)="(https?://[^"]+)"', page.text)
    assert urls, "assets esperados"
    for url in urls:  # url_for gera URLs absolutas do próprio servidor local
        parts = urlsplit(url)
        assert parts.netloc == "127.0.0.1:8081", url
        assert c.get(parts.path).status_code == 200, url


def test_outdated_schema_asks_for_reimport(data_dir):
    import sqlite3

    settings = settings_for(data_dir)
    settings.storage_dir.mkdir(parents=True)
    conn = sqlite3.connect(settings.database_path)
    conn.execute("PRAGMA user_version = 1")
    conn.close()
    page = client(settings).get("/painel")
    assert page.status_code == 200 and "Reimporte os dados" in page.text
