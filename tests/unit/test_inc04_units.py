"""Unidades do INC-04: paginação, país declarado, situação de vínculo e escala do heatmap."""

from __future__ import annotations

from datetime import date
from urllib.parse import parse_qs, urlsplit

import pytest

from lattes_analytics.analytics.career import (
    COUNTRY_NOT_INFORMED,
    EventRecord,
    Job,
    country_key,
    distinct_events,
    is_foreign,
)
from lattes_analytics.analytics.research import _heat_legend, _heat_level
from lattes_analytics.web.labels import format_number, label
from lattes_analytics.web.pagination import page_for, paginate_list

REF = date(2031, 1, 1)


def _job(**kw) -> Job:
    base = dict(
        id=1,
        person_id=1,
        curriculum_file="x.xml",
        institution="Inst",
        country=COUNTRY_NOT_INFORMED,
        activity_ref="A#1",
        employment_type=None,
        employment_type_other=None,
        position=None,
        is_employment=None,
        weekly_hours=None,
        start_year=2015,
        start_month=None,
        end_year=None,
        end_month=None,
        period_flag=None,
        xml_ref="A#1/V#1",
    )
    base.update(kw)
    return Job(**base)


@pytest.mark.parametrize(
    ("kw", "expected"),
    [
        ({}, "SEM_TERMINO_INFORMADO"),
        ({"period_flag": "ATUAL"}, "ATUAL"),
        ({"period_flag": "ANTERIOR"}, "ANTERIOR"),
        ({"end_year": 2020}, "ANTERIOR"),
        ({"end_year": 2031, "end_month": 1}, "TERMINO_POSTERIOR_A_REFERENCIA"),
        ({"end_year": 2030, "end_month": 12}, "ANTERIOR"),
        ({"end_year": 2032}, "TERMINO_POSTERIOR_A_REFERENCIA"),
        ({"period_flag": "ATUAL", "end_year": 2020}, "PERIODO_DIVERGENTE"),
    ],
)
def test_job_situation_never_infers_active_from_missing_end(kw, expected):
    assert _job(**kw).situation(REF) == expected


def test_job_period_overlap_uses_only_known_years():
    open_job = _job(start_year=2018)
    assert open_job.active_in(2018, 2018) is True
    assert open_job.active_in(2019, 2025) is False  # sem término: só o ano de início
    assert _job(start_year=2018, period_flag="ATUAL").active_in(2025, 2025) is True
    assert _job(start_year=None).active_in(2020, 2020) is None


def test_country_key_only_normalizes_declared_values():
    assert country_key(None) == COUNTRY_NOT_INFORMED
    assert country_key("  ") == COUNTRY_NOT_INFORMED
    assert {country_key(v) for v in ("Brasil", "BRASIL", "Brazil", "BRA")} == {"Brasil"}
    assert country_key(" Estados  Unidos ") == "Estados Unidos"
    assert not is_foreign("Brasil") and not is_foreign(COUNTRY_NOT_INFORMED)
    assert is_foreign("Portugal")


def _event(i: int, name: str | None, year: int | None, country: str, city: str | None):
    return EventRecord(
        i, i, "x.xml", "PARTICIPACAO-EM-CONGRESSO", name, year, country, city, None, None, "r"
    )


def test_event_identity_requires_name_year_and_place():
    same = [
        _event(1, "Congresso X", 2029, "Portugal", None),
        _event(2, "congresso x", 2029, "Portugal", None),
    ]
    assert distinct_events(same) == 1
    other_year = [
        _event(1, "Congresso X", 2029, "Portugal", None),
        _event(2, "Congresso X", 2030, "Portugal", None),
    ]
    assert distinct_events(other_year) == 2
    no_place = [_event(1, "Congresso X", 2029, COUNTRY_NOT_INFORMED, None)] * 1 + [
        _event(2, "Congresso X", 2029, COUNTRY_NOT_INFORMED, None)
    ]
    assert distinct_events(no_place) == 2  # sem local: não consolida


def test_pagination_bounds_defaults_and_links_preserve_filters():
    items = list(range(224))
    page = paginate_list({"perfil": "docente", "p_obras": "2"}, items, "obras", 25)
    assert (page.start, page.end, page.total, page.pages) == (26, 50, 224, 9)
    assert page.items == list(range(25, 50))
    query = parse_qs(urlsplit(page.url(page=3)).query)
    assert query == {"perfil": ["docente"], "p_obras": ["3"]}
    # Mudar o tamanho volta à primeira página e mantém filtros.
    query = parse_qs(urlsplit(page.url(page=1, per_page=50)).query)
    assert query == {"perfil": ["docente"], "n_obras": ["50"]}
    assert page_for({"p_obras": "999"}, "obras", 224).page == 9  # limitado à última
    assert page_for({"p_obras": "-1", "n_obras": "7"}, "obras", 224).per_page == 25
    assert page_for({"n_obras": "100"}, "obras", 224).pages == 3
    assert page_for({}, "obras", 0).start == 0
    # Tabelas independentes: a página de uma não altera a outra.
    other = page_for({"p_obras": "2"}, "pares", 224, 10)
    assert other.page == 1 and ("p_obras", "2") in other.base


def test_heat_scale_is_proportional_and_legend_covers_range():
    assert _heat_level(0, 10) == 0
    assert _heat_level(1, 10) == 1
    assert _heat_level(10, 10) == 5
    assert _heat_level(6, 10) == 3
    legend = _heat_legend(10)
    assert legend[0]["low"] == 1 and legend[-1]["high"] == 10
    assert _heat_legend(2) == [{"level": 3, "low": 1, "high": 1}, {"level": 5, "low": 2, "high": 2}]


def test_labels_translate_technical_codes():
    assert label("warning") == "Atenção" and label("info") == "Informação"
    assert label("advisor_not_found") == "Orientador não associado"
    assert label("invalid_lattes_id") == "Identificador Lattes inválido"
    assert label("replacement_character") == "Caractere inválido na fonte"
    assert label("replacement_character_header") == "Caractere inválido no cabeçalho"
    assert label("indistinguishable_enrollment") == "Vínculo acadêmico indistinguível"
    assert label("csv_column_missing") == "Coluna ausente no arquivo"
    assert label("DOUTORADO_PROFISSIONAL") == "Doutorado profissional"
    assert format_number(1234567) == "1.234.567" and format_number("x") == "x"
