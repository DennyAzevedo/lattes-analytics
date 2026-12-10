"""Unidades do INC-03: DOI e relação temporal (casos-limite)."""

from __future__ import annotations

import pytest

from lattes_analytics.analytics.model import Enrollment
from lattes_analytics.analytics.research import enrollment_attribution, temporal_class
from lattes_analytics.ingestion.ids import normalize_doi


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("10.1234/ABC.def", "10.1234/abc.def"),
        ("https://doi.org/10.1234/X", "10.1234/x"),
        ("http://dx.doi.org/10.1234/X", "10.1234/x"),
        ("doi: 10.1234/X", "10.1234/x"),
        ("  10.12345/x-y  ", "10.12345/x-y"),
        ("", None),
        (None, None),
        ("10.12/curto", None),  # registrante com menos de 4 dígitos
        ("abc", None),
        ("10.1234/", None),
        ("10.1234/com espaço", None),
    ],
)
def test_normalize_doi(raw, expected):
    assert normalize_doi(raw) == expected


@pytest.mark.parametrize(
    ("year", "entries", "expected"),
    [
        (None, [2020], "SEM_ANO_DA_PRODUCAO"),
        (2021, [], "SEM_ANO_DE_INGRESSO"),
        (2021, [None], "SEM_ANO_DE_INGRESSO"),
        (2019, [2020], "ANTERIOR_AO_INGRESSO"),
        (2020, [2020], "MESMO_ANO_DO_INGRESSO"),  # só há o ano: ordem indeterminada
        (2021, [2020], "POSTERIOR_AO_INGRESSO"),
        (2021, [2022, None, 2020], "POSTERIOR_AO_INGRESSO"),  # primeiro ingresso conhecido
    ],
)
def test_temporal_class(year, entries, expected):
    assert temporal_class(year, entries) == expected


def _enrollment(eid: int, entry: int | None, conclusion: int | None = None) -> Enrollment:
    e = Enrollment(eid, 1, None, "MESTRADO", None, None, entry, None, None, None, "", "x:1")
    e.conclusion_year = conclusion
    return e


def test_attribution_requires_single_compatible_enrollment():
    single = [_enrollment(1, 2020)]
    assert enrollment_attribution(2021, single)[0] is single[0]
    assert enrollment_attribution(2020, single)[0] is None  # mesmo ano do ingresso
    concluded = [_enrollment(1, 2020, conclusion=2022)]
    assert enrollment_attribution(2023, concluded)[0] is None  # após a conclusão identificada
    assert enrollment_attribution(2022, concluded)[0] is None  # ano da conclusão: indeterminado
    two = [_enrollment(1, 2018), _enrollment(2, 2020)]
    assert enrollment_attribution(2021, two) == (None, "mais de um vínculo compatível")
    assert enrollment_attribution(2019, two)[0] is two[0]
    assert enrollment_attribution(2021, [_enrollment(1, None)])[0] is None
