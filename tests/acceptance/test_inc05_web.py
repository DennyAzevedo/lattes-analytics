"""Aceite HTTP do INC-05: períodos, exportações CSV/XLSX, impressão e configuração padrão."""

from __future__ import annotations

import csv
import io
import json

from openpyxl import load_workbook

from fixtures import inc03, inc05
from inc02_helpers import client, imported, model_for, person_id

DASH = "\u2013"
PAGES = (
    "/painel",
    "/docentes",
    "/estudantes",
    "/orientacoes",
    "/formacao",
    "/qualidade",
    "/producao",
    "/colaboracao",
    "/projetos",
    "/atuacao",
    "/eventos",
    "/internacionalizacao",
    "/bolsas",
)
EXPORTS = (
    "docentes",
    "estudantes",
    "orientacoes",
    "formacao",
    "producao",
    "colaboracao",
    "projetos",
    "atuacao",
    "eventos",
    "internacionalizacao",
    "bolsas",
)


def _app(data_dir, **kwargs):
    inc05.write_inc05_dataset(data_dir, **kwargs)
    settings = imported(data_dir, inc05.REFERENCE)
    return settings, client(settings)


def _csv(response) -> list[list[str]]:
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert response.content.startswith("﻿".encode())
    return list(csv.reader(io.StringIO(response.content.decode("utf-8-sig")), delimiter=";"))


def test_pages_render_with_default_periods_and_actions(data_dir):
    _, http = _app(data_dir)
    for path in PAGES:
        page = http.get(path)
        assert page.status_code == 200, path
        assert "data-print" in page.text, path
    assert f"Período: Últimos 5 anos (2027{DASH}2031)" in http.get("/producao").text
    assert "Período: Toda a trajetória" in http.get("/formacao").text
    assert "Sem recorte temporal: população completa" in http.get("/docentes").text
    production = http.get("/producao").text
    assert 'href="/exportar/producao.csv"' in production
    assert 'href="/exportar/producao.xlsx"' in production
    assert 'name="periodo"' in production and 'name="pesquisador"' in production
    # Listagem geral resumida: sem histórico de formação, com acesso ao perfil.
    faculty = http.get("/docentes").text
    assert "Maior titulação (Lattes)" in faculty and ">Perfil</a>" in faculty
    assert "Graduação Sintética" not in faculty
    education = http.get("/formacao").text
    assert "Instituições (nome original" not in education  # ranking removido
    assert inc05.PARTNER in education and "Engenharias" in education
    assert "Bancas examinadoras excluídas" in http.get("/eventos").text


def test_csv_exports_respect_filters_and_full_scope(data_dir):
    settings, http = _app(data_dir)
    model = model_for(settings, inc05.REFERENCE)
    for key in EXPORTS:
        rows = _csv(http.get(f"/exportar/{key}.csv", params={"periodo": "todo"}))
        assert rows and all(h for h in rows[0]), key
    events = _csv(http.get("/exportar/eventos.csv", params={"periodo": "todo", "n_eventos": "10"}))
    assert events[0][:3] == ["Nome", "ID Lattes", "Perfil"]
    assert len(events) - 1 == 6  # todos os registros do recorte, não a página
    assert any(r[6] == "'" + inc05.FORMULA_EVENT for r in events[1:])  # fórmula neutralizada
    assert all(inc05.BOARD not in r for r in events[1:])
    t1 = person_id(model, inc05.T1)
    only = _csv(http.get("/exportar/eventos.csv", params={"periodo": "todo", "pesquisador": t1}))
    assert {r[1] for r in only[1:]} == {inc05.T1}  # ID Lattes preservado como texto
    last5 = _csv(http.get("/exportar/eventos.csv"))
    assert len(last5) - 1 == 5  # período padrão do módulo: últimos 5 anos
    jobs = _csv(
        http.get("/exportar/atuacao.csv", params={"tabela": "atividades", "periodo": "todo"})
    )
    assert jobs[0][0] == "Atividade"
    assert http.get("/exportar/inexistente.csv").status_code == 404
    assert http.get("/exportar/qualidade.csv").status_code == 404
    assert http.get("/exportar/eventos.pdf").status_code == 404


def test_xlsx_module_export_and_consolidated_report(data_dir):
    _, http = _app(data_dir)
    response = http.get("/exportar/formacao.xlsx", params={"form_categoria": "DOUTORADO"})
    assert response.status_code == 200 and "spreadsheetml" in response.headers["content-type"]
    wb = load_workbook(io.BytesIO(response.content))
    assert wb.sheetnames[0] == "Metodologia"
    meta = {r[0]: r[1] for r in wb["Metodologia"].iter_rows(values_only=True) if r[0]}
    assert meta["Data de referência"] == "2031-01-01"
    assert meta["Período considerado"] == "Toda a trajetória"
    assert "Formação: Doutorado" in meta["Filtros aplicados"]
    assert "Global (base completa)" not in {
        r[2] for r in wb["Metodologia"].iter_rows(values_only=True)
    }
    sheet = wb["Formações"]
    assert sheet.freeze_panes == "A2" and sheet.auto_filter.ref
    header = [c.value for c in sheet[1]]
    assert header[:5] == [
        "Nome",
        "ID Lattes",
        "Perfil",
        "Categoria analítica",
        "Categoria original (Lattes)",
    ]
    assert sheet["A1"].font.bold
    rows = list(sheet.iter_rows(min_row=2, values_only=True))
    assert len(rows) == 4 and {r[3] for r in rows} == {"Doutorado"}
    assert {r[4] for r in rows} == {"DOUTORADO", "DOUTORADO-PROFISSIONAL"}
    assert all(isinstance(r[1], str) for r in rows)  # ID Lattes como texto
    assert all(isinstance(r[13], int) for r in rows)  # ano de início numérico
    events = load_workbook(
        io.BytesIO(http.get("/exportar/eventos.xlsx", params={"periodo": "todo"}).content)
    )
    cells = [c for row in events["Registros de eventos"].iter_rows(min_row=2) for c in row]
    formula = next(c for c in cells if c.value == inc05.FORMULA_EVENT)
    assert formula.data_type == "s"  # gravado como texto, nunca como fórmula
    report = http.get("/relatorio.xlsx")
    assert report.status_code == 200
    book = load_workbook(io.BytesIO(report.content))
    assert book.sheetnames[0] == "Resumo" and len(book.sheetnames) > 12
    summary = [r for r in book["Resumo"].iter_rows(values_only=True)]
    universes = {r[2] for r in summary if r[2]}
    assert {"Global (base completa)", "Recorte filtrado"} <= universes
    assert any(r[0] == "Limitações das fontes" for r in summary)


def test_collaboration_matrix_shows_values_and_readable_labels(data_dir):
    inc03.write_inc03_dataset(data_dir)
    http = client(imported(data_dir, inc03.REFERENCE))
    matrix = http.get("/colaboracao", params={"periodo": "todo"}).text
    assert 'class="heat-col"' in matrix and "obra(s)" in matrix
    assert "autorrelação: não se aplica" in matrix
    assert "Período: Toda a trajetória" in matrix


def test_default_institution_config_and_invalid_warning(data_dir):
    settings, http = _app(data_dir, institution_config=False)
    page = http.get("/painel").text
    assert "Universidade Federal de São Paulo (UNIFESP)" in page
    assert "Programa de Pós-Graduação em Inovação Tecnológica (PPG-PIT)" in page
    assert "Configuração institucional padrão em uso" in page
    (settings.input_dir / "instituicao.json").write_text(json.dumps({"institution": {}}), "utf-8")
    invalid = http.get("/painel").text
    assert "Configuração institucional inválida" in invalid and "alert-warning" in invalid


def test_print_styles_and_matrix_labels(data_dir):
    _, http = _app(data_dir)
    css = http.get("/static/css/app.css").text
    assert "@media print" in css and ".filters" in css and ".pagination" in css
    assert "window.print" in http.get("/static/js/app.js").text
    paged = http.get("/eventos", params={"periodo": "todo", "n_eventos": "10"}).text
    assert "Impressão mostra somente a página atual" not in paged  # uma página só
    nav = http.get("/painel").text
    assert 'href="/relatorio.xlsx"' in nav


def test_charts_use_local_chartjs_and_table_values(data_dir):
    """LAT-06.2: Chart.js local (sem CDN) e gráficos com os mesmos dados das tabelas."""
    _, http = _app(data_dir)
    page = http.get("/formacao").text
    assert "/static/vendor/chartjs/chart.umd.min.js" in page and "cdn" not in page.lower()
    assert "data-chart='" in page and "Tabela de dados" in page
    lib = http.get("/static/vendor/chartjs/chart.umd.min.js")
    assert lib.status_code == 200 and "Chart.js v4.6.3" in lib.text[:200]
    assert http.get("/static/vendor/chartjs/LICENSE.md").status_code == 200
    assert "initCharts" in http.get("/static/js/charts.js").text
    for path in PAGES:
        if path not in ("/docentes", "/estudantes"):  # listagens simplificadas (só tabela)
            text = http.get(path, params={"periodo": "todo"}).text
            assert "data-chart='" in text or "chart-empty" in text, path
    issues = http.get("/importacao/problemas").text
    assert "Problemas por categoria e gravidade" in issues
    profile = http.get("/docentes/1").text
    assert 'data-bs-toggle="tab"' in profile and "Produção (obras únicas)" in profile
