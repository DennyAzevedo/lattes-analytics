"""Unidades do INC-05: períodos padronizados, filtros, classificação e neutralização de fórmulas."""

from __future__ import annotations

from datetime import date

from lattes_analytics.analytics.career import EventRecord
from lattes_analytics.analytics.filters import (
    PERIOD_ALL,
    PERIOD_LAST5,
    Filters,
    parse_filters,
    period_bounds,
    quadrennium,
)
from lattes_analytics.analytics.model import Education
from lattes_analytics.analytics.periods import fill_years
from lattes_analytics.reporting.exports import Column, Table, safe_text, to_csv


def test_period_presets_follow_reference_year():
    assert period_bounds("ultimos5", 2026) == (2022, 2026)
    assert period_bounds("ultimos4", 2026) == (2023, 2026)
    assert period_bounds("quadrienio_atual", 2026) == (2025, 2028)
    assert period_bounds("quadrienio_anterior", 2026) == (2021, 2024)
    # Calculados dinamicamente: outra data de referência, outros anos.
    assert period_bounds("ultimos5", 2031) == (2027, 2031)
    assert quadrennium(2029) == (2029, 2032) and quadrennium(2028) == (2025, 2028)
    assert period_bounds("todo", 2026) == (None, None)


def test_parse_period_default_explicit_and_custom():
    default = parse_filters({}, None, PERIOD_LAST5)
    year = date.today().year
    assert default.periodo == PERIOD_LAST5 and (default.ano_ini, default.ano_fim) == (
        year - 4,
        year,
    )
    assert parse_filters({}, None, PERIOD_ALL).has_period is False
    # Período predefinido explícito prevalece sobre anos remanescentes no formulário.
    preset = parse_filters({"periodo": "todo", "ano_ini": "2001"}, None, PERIOD_LAST5)
    assert not preset.has_period
    # Anos sem seletor (links antigos) = personalizado; limites abertos permitidos.
    custom = parse_filters({"ano_ini": "2010"}, None, PERIOD_LAST5)
    assert custom.periodo == "personalizado" and (custom.ano_ini, custom.ano_fim) == (2010, None)
    bad = parse_filters({"periodo": "sempre", "top": "7", "base_ano": "x"}, None)
    assert {"periodo", "top", "base_ano"} <= set(bad.errors) and bad.top == 10
    assert "periodo=personalizado" in custom.query() and "ano_ini=2010" in custom.query()
    assert "ano_ini" not in parse_filters({"periodo": "ultimos4"}, None).query()


def test_overlap_does_not_assume_continuity():
    f = Filters(ano_ini=2020, ano_fim=2022, periodo="personalizado")
    assert f.overlaps(2018, 2021) and f.overlaps(2022, None)
    assert not f.overlaps(2018, None)  # sem término: só o ano de início é conhecido
    assert not f.overlaps(None, 2021)  # sem início: fora do período (contado à parte)
    assert Filters().overlaps(None, None)  # toda a trajetória inclui tudo


def test_fill_years_keeps_all_years_of_period():
    f = Filters(ano_ini=2020, ano_fim=2023, periodo="personalizado")
    rows = fill_years([{"key": 2021, "count": 2}, {"key": "sem-ano", "count": 1}], f)
    assert [r["key"] for r in rows] == [2020, 2021, 2022, 2023, "sem-ano"]
    assert [r["count"] for r in rows] == [0, 2, 0, 0, 1]


def _education(tag: str, category: str, course: str, type_raw: str | None = None) -> Education:
    return Education(1, 1, tag, category, None, course, 2020, None, None, "AUSENTE", None)


def test_modality_is_complementary_and_explicit():
    pro_tag = _education("DOUTORADO-PROFISSIONAL", "DOUTORADO", "Doutorado em X")
    pro_name = _education("DOUTORADO", "DOUTORADO", "Doutorado Profissional em Inovação")
    academic = _education("DOUTORADO", "DOUTORADO", "Doutorado em Profissões da Saúde")
    mba = _education("MBA", "ESPECIALIZACAO", "Gestão")
    assert pro_tag.modality == pro_name.modality == "PROFISSIONAL"
    assert academic.modality is None  # "profissões" não é a palavra "profissional"
    assert mba.modality == "MBA" and mba.category == "ESPECIALIZACAO"


def test_examination_board_is_not_an_event():
    def record(category: str, name: str, nature: str | None = None) -> EventRecord:
        return EventRecord(1, 1, "x.xml", category, name, 2020, "Brasil", None, None, None, "r")

    assert record(
        "OUTRAS-PARTICIPACOES-EM-EVENTOS-CONGRESSOS", "Banca de mestrado"
    ).is_examination_board
    assert record("PARTICIPACAO-EM-BANCA-DE-MESTRADO", "Defesa").is_examination_board
    assert not record(
        "OUTRAS-PARTICIPACOES-EM-EVENTOS-CONGRESSOS", "Feira Bancária"
    ).is_examination_board
    assert not record("PARTICIPACAO-EM-CONGRESSO", "Banca e finanças").is_examination_board


def test_csv_neutralizes_formulas_and_keeps_ids_as_text():
    assert safe_text("=1+1") == "'=1+1" and safe_text("-x") == "'-x" and safe_text("ok") == "ok"
    table = Table(
        "t",
        "T",
        [Column("Nome"), Column("ID Lattes", "id"), Column("Qtd", "int")],
        [['=HYPERLINK("x")', "0000000000000001", 3], ["Ação ç", None, 0]],
    )
    data = to_csv(table)
    assert data.startswith("﻿".encode())
    text = data.decode("utf-8-sig")
    lines = text.split("\r\n")
    assert lines[0] == '"Nome";"ID Lattes";"Qtd"'
    assert lines[1] == '"\'=HYPERLINK(""x"")";"0000000000000001";3'
    assert lines[2] == '"Ação ç";"";0'
