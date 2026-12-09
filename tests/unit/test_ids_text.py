import pytest

from lattes_analytics.ingestion.ids import is_valid_lattes_id, parse_lattes_id
from lattes_analytics.ingestion.loader import extract_year, normalize_level
from lattes_analytics.ingestion.text import normalize_person_name, normalize_text


@pytest.mark.parametrize(
    ("raw", "value", "status"),
    [
        ("0000000000000101", "0000000000000101", "valid"),
        ("  0123456789012345 ", "0123456789012345", "valid"),
        ("http://lattes.cnpq.br/0123456789012345", "0123456789012345", "valid"),
        ("https://www.lattes.cnpq.br/0123456789012345/", "0123456789012345", "valid"),
        ("012345678901234", None, "invalid"),  # 15 dígitos (limite inferior)
        ("01234567890123456", None, "invalid"),  # 17 dígitos (limite superior)
        ("1.23457E+15", None, "invalid"),  # notação de planilha não é corrigida
        ("\uff10" * 16, None, "invalid"),  # dígitos não ASCII (fullwidth)
        ("abc", None, "invalid"),
        ("", None, "missing"),
        (None, None, "missing"),
    ],
)
def test_parse_lattes_id(raw, value, status):
    parsed = parse_lattes_id(raw)
    assert (parsed.value, parsed.status) == (value, status)


def test_lattes_id_preserves_leading_zeros_as_text():
    assert parse_lattes_id("0000000000000001").value == "0000000000000001"
    assert is_valid_lattes_id("0000000000000001")
    assert not is_valid_lattes_id(None)


def test_normalize_text_removes_diacritics_case_and_punctuation():
    assert normalize_text("  Inovação,  Tecnológica!! ") == "inovacao tecnologica"
    assert normalize_text(None) == ""


def test_normalize_person_name_strips_only_leading_honorifics():
    assert normalize_person_name("Prof. Dr. Ana Sintética") == "ana sintetica"
    assert normalize_person_name("Ana Dra Sintética") == "ana dra sintetica"


@pytest.mark.parametrize(
    ("raw", "level"),
    [
        ("Mestrado", "MESTRADO"),
        ("MESTRADO PROFISSIONAL", "MESTRADO_PROFISSIONAL"),
        ("Doutorado", "DOUTORADO"),
        ("Pós-Doutorado", "POS_DOUTORADO"),
        ("D", "DOUTORADO"),
        ("Especialização", "OUTRO"),
        ("", None),
        (None, None),
    ],
)
def test_normalize_level(raw, level):
    assert normalize_level(raw) == level


@pytest.mark.parametrize(
    ("raw", "year"),
    [
        ("2021/1", 2021),
        ("03/2024", 2024),
        ("2022-03-01", 2022),
        ("01/03/1999", 1999),
        ("2020 a 2021", None),  # ambíguo: não escolhe
        ("21/1", None),
        ("", None),
    ],
)
def test_extract_year(raw, year):
    assert extract_year(raw) == year
