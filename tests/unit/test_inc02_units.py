from datetime import date

import pytest

from fixtures.inc02 import Cv, curriculum_xml, sup
from lattes_analytics.analytics.context import (
    load_institution_config,
    parse_reference_date,
    resolve_reference_date,
)
from lattes_analytics.analytics.indicators import Ratio
from lattes_analytics.analytics.model import name_key, parse_xml_update
from lattes_analytics.ingestion.loader import normalize_level, parse_registry_date
from lattes_analytics.ingestion.xml_parser import (
    extract_curriculum,
    normalize_role,
    parse_root,
    supervision_level,
)


@pytest.mark.parametrize(
    ("raw", "level"),
    [
        ("Mestrado Profissional", "MESTRADO_PROFISSIONAL"),
        ("Mestrado Acadêmico", "MESTRADO_ACADEMICO"),
        ("Mestrado", "MESTRADO"),
        ("Doutorado Profissional", "DOUTORADO_PROFISSIONAL"),
        ("Doutorado", "DOUTORADO"),
        ("Pós-Doutorado", "POS_DOUTORADO"),
    ],
)
def test_levels_preserve_modality_without_inference(raw, level):
    assert normalize_level(raw) == level


@pytest.mark.parametrize(
    ("tag", "level"),
    [
        ("ORIENTACAO-EM-ANDAMENTO-DE-MESTRADO", "MESTRADO"),
        ("ORIENTACOES-CONCLUIDAS-PARA-POS-DOUTORADO", "POS-DOUTORADO"),
        (
            "ORIENTACAO-EM-ANDAMENTO-DE-APERFEICOAMENTO-ESPECIALIZACAO",
            "APERFEICOAMENTO-ESPECIALIZACAO",
        ),
        ("OUTRAS-ORIENTACOES-CONCLUIDAS", "OUTRA"),
        ("ORIENTACOES-CONCLUIDAS-PARA-NOVIDADE", "DESCONHECIDA"),
    ],
)
def test_supervision_tag_mapping(tag, level):
    assert supervision_level(tag) == level


@pytest.mark.parametrize(
    ("raw", "role"),
    [
        ("ORIENTADOR_PRINCIPAL", "ORIENTADOR"),
        ("CO_ORIENTADOR", "COORIENTADOR"),
        ("Coorientador", "COORIENTADOR"),
        ("", "DESCONHECIDO"),
        (None, "DESCONHECIDO"),
        ("SUPERVISOR", "DESCONHECIDO"),
    ],
)
def test_role_only_explicit_values(raw, role):
    assert normalize_role(raw) == role


def test_parser_counts_only_direct_children():
    cv = Cv(
        "1000000000000009",
        "X",
        supervisions=[sup(), sup("OUTRAS-ORIENTACOES-CONCLUIDAS")],
        metadata_children=3,
    )
    parsed = extract_curriculum(parse_root(curriculum_xml(cv)))
    assert len(parsed.supervisions) == 2
    assert parsed.ignored_supervision_children == 3
    assert {s["container"] for s in parsed.supervisions} == {
        "ORIENTACOES-EM-ANDAMENTO",
        "ORIENTACOES-CONCLUIDAS",
    }


def test_supervision_outside_expected_path_is_not_counted():
    xml = (
        b"<CURRICULO-VITAE NUMERO-IDENTIFICADOR='1000000000000009'>"
        b"<PRODUCAO-TECNICA><ORIENTACOES-CONCLUIDAS><ORIENTACOES-CONCLUIDAS-PARA-MESTRADO/>"
        b"</ORIENTACOES-CONCLUIDAS></PRODUCAO-TECNICA></CURRICULO-VITAE>"
    )
    assert extract_curriculum(parse_root(xml)).supervisions == []


@pytest.mark.parametrize(
    ("raw", "out"),
    [
        ("10/11/2029", "2029-11-10"),
        ("2029-11-10", "2029-11-10"),
        ("10112029", "2029-11-10"),
        ("31/02/2029", None),
        ("", None),
        (None, None),
        ("ontem", None),
    ],
)
def test_registry_dates(raw, out):
    assert parse_registry_date(raw) == out


@pytest.mark.parametrize(
    ("raw", "state"),
    [
        ("10112029 080000", "valid"),
        ("31022029", "invalid"),
        ("2029-11-10", "invalid"),
        (None, "missing"),
    ],
)
def test_xml_update_dates(raw, state):
    assert parse_xml_update(raw)[1] == state


def test_reference_date_resolution():
    assert parse_reference_date("2030-01-01") == date(2030, 1, 1)
    assert parse_reference_date("2030-1-1") is None
    ref = resolve_reference_date(None, "2030-01-01", today=date(2026, 1, 1))
    assert (ref.value, ref.source) == (date(2030, 1, 1), "LATTES_REFERENCE_DATE")
    bad = resolve_reference_date("xx", None, today=date(2026, 1, 1))
    assert bad.value == date(2026, 1, 1) and bad.warning


def test_institution_config_states(tmp_path):
    # INC-05: sem arquivo no local padrão vale a configuração padrão (UNIFESP); caminho
    # explicitamente exigido e ausente continua sinalizado como ausente.
    missing = load_institution_config(tmp_path / "nao-existe.json", allow_default=False)
    assert missing.status == "missing" and not missing.loaded
    default = load_institution_config(tmp_path / "nao-existe.json")
    assert default.loaded and default.source == "padrão"
    assert default.institution_matches("UNIFESP") and default.program_acronym == "PPG-PIT"
    bad = tmp_path / "bad.json"
    bad.write_text('{"institution": {}}')
    assert load_institution_config(bad).status == "invalid"
    ok = tmp_path / "ok.json"
    ok.write_text(
        '{"institution": {"official_name": "Universidade Alfa", "aliases": ["UALFA"]},'
        ' "courses": {"Mestrado Beta": ["Mestrado Profissional em Beta"]}}'
    )
    cfg = load_institution_config(ok)
    assert cfg.institution_matches("UNIVERSIDADE ALFA") and cfg.institution_matches("ualfa")
    assert not cfg.institution_matches("Universidade Alfa Beta")
    assert cfg.course_matches("Mestrado Profissional em Beta", "Mestrado Beta")
    assert not cfg.course_matches("Mestrado", "Mestrado Beta")


def test_name_key_rejects_replacement_char():
    assert name_key("  Ána-Maria  DA silva ") == "ana maria da silva"
    assert name_key("An�") is None and name_key("") is None and name_key("...") is None


@pytest.mark.parametrize(
    ("num", "den", "pct"), [(1, 2, "50,00%"), (2, 3, "66,67%"), (0, 5, "0,00%"), (0, 0, None)]
)
def test_ratio_two_decimals_and_zero_denominator(num, den, pct):
    assert Ratio(num, den).pct == pct
