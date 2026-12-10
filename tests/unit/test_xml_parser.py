import pytest

from fixtures.synthetic import CV, Project, Work, curriculum_xml, default_curricula
from lattes_analytics.ingestion.xml_parser import (
    XmlParseError,
    extract_curriculum,
    parse_root,
    to_flag,
    to_int,
)


def _cv(lattes_id: str):
    return next(c for c in default_curricula() if c.lattes_id == lattes_id)


def _parse(cv: CV):
    return extract_curriculum(parse_root(curriculum_xml(cv)))


def test_identity_and_update_timestamp():
    parsed = _parse(_cv("0000000000000101"))
    assert parsed.lattes_id == "0000000000000101"
    assert parsed.updated_at == "2024-11-10T12:30:00"
    assert parsed.citation_names == "ANA SINTÉTICA ALFA"


def test_iso_8859_1_declared_encoding_is_respected():
    cv = _cv("0000000000000203")
    data = curriculum_xml(cv)
    assert b"ISO-8859-1" in data[:60]
    parsed = extract_curriculum(parse_root(data))
    assert parsed.publications[0]["title"] == "Avaliação de inovação tecnológica"
    assert parsed.publications[0]["vehicle"] == "Revista Ação"


def test_production_categories_fields_and_authors():
    parsed = _parse(_cv("0000000000000101"))
    by_cat: dict[str, list] = {}
    for p in parsed.publications:
        by_cat.setdefault(p["category"], []).append(p)
    assert len(by_cat["ARTIGO-PUBLICADO"]) == 2
    assert by_cat["ARTIGO-ACEITO-PARA-PUBLICACAO"][0]["publication_status"] == "accepted"
    article = by_cat["ARTIGO-PUBLICADO"][0]
    assert article["publication_status"] == "published"
    assert article["vehicle"] == "Revista Fictícia"
    assert article["year"] == 2022
    assert article["country"] == "Brasil"
    assert [a["declared_lattes_id"] for a in article["authors"]] == [
        "0000000000000101",
        "0000000000000201",
    ]
    event = by_cat["TRABALHO-EM-EVENTOS"][0]
    assert (event["event_name"], event["event_year"], event["event_classification"]) == (
        "Congresso Fictício",
        2020,
        "NACIONAL",
    )
    chapter = by_cat["CAPITULO-DE-LIVRO-PUBLICADO"][0]
    assert (chapter["title"], chapter["vehicle"], chapter["publisher"]) == (
        "Capítulo sintético",
        "Coletânea Fictícia",
        "Editora Exemplo",
    )
    assert by_cat["LIVRO-PUBLICADO-OU-ORGANIZADO"][0]["vehicle"] == "Editora Exemplo"
    assert by_cat["SOFTWARE"][0]["category_group"] == "technical"
    assert by_cat["TRABALHO-TECNICO"][0]["title"] == "Parecer técnico sintético"


def test_issn_isbn_are_not_extracted_and_doi_is_preserved():
    """INC-03: DOI passa a ser lido (original + normalizado); ISSN e ISBN continuam fora."""
    parsed = _parse(_cv("0000000000000101"))
    for p in parsed.publications:
        flat = " ".join(str(v) for k, v in p.items() if k not in {"doi", "doi_raw"})
        assert "10.0000/ignorado" not in flat
        assert "00000000" not in flat.replace("0000000000000101", "").replace(
            "0000000000000201", ""
        )
    article = next(p for p in parsed.publications if p["category"] == "ARTIGO-PUBLICADO")
    assert (article["doi_raw"], article["doi"]) == ("10.0000/ignorado", "10.0000/ignorado")
    assert article["qualis_raw"] is None  # sem atributo Qualis explícito na fonte


def test_education_levels_including_professional_master_and_scholarship_tristate():
    parsed = _parse(_cv("0000000000000101"))
    levels = {e["level"]: e for e in parsed.education}
    assert set(levels) == {"GRADUACAO", "MESTRADO", "DOUTORADO"}
    assert levels["MESTRADO"]["scholarship"] == 1
    assert levels["GRADUACAO"]["scholarship"] is None  # vazio = desconhecido, não "não"
    prof = _parse(_cv("0000000000000202")).education[0]
    assert prof["level"] == "MESTRADO-PROFISSIONALIZANTE"
    assert prof["scholarship"] == 0
    assert prof["end_year"] is None


def test_professional_links_projects_members_funders():
    parsed = _parse(_cv("0000000000000101"))
    assert len(parsed.professional) == 2
    assert parsed.professional[0]["institution_name"] == "Universidade Fictícia"
    assert parsed.professional[0]["end_year"] is None  # vínculo aberto conforme declaração
    assert parsed.professional[1]["end_year"] == 2009
    project = parsed.projects[0]
    assert project["title"] == "Projeto Sintético Integrado"
    assert [m["is_responsible"] for m in project["members"]] == [1, 0]
    assert [f["funding_nature"] for f in project["funders"]] == ["AUXILIO_FINANCEIRO", "BOLSA"]
    assert project["has_funders_section"] == 1
    assert parsed.section_counts["VINCULOS"] == 2


def test_supervisions_and_event_participations_keep_categories():
    parsed = _parse(_cv("0000000000000101"))
    sup = {s["category"]: s for s in parsed.supervisions}
    done = sup["ORIENTACOES-CONCLUIDAS-PARA-MESTRADO"]
    assert (done["level"], done["situation"], done["scholarship"]) == ("MESTRADO", "CONCLUIDA", 1)
    assert done["supervisee_lattes_id_declared"] == "0000000000000201"
    ongoing = sup["ORIENTACAO-EM-ANDAMENTO-DE-DOUTORADO"]
    assert (ongoing["situation"], ongoing["scholarship"]) == ("EM_ANDAMENTO", None)
    cats = [p["category"] for p in parsed.event_participations]
    assert cats == [
        "PARTICIPACAO-EM-CONGRESSO",
        "PARTICIPACAO-EM-SEMINARIO",
        "ORGANIZACAO-DE-EVENTO",
    ]
    seminar = parsed.event_participations[1]
    assert seminar["country"] is None  # evento sem país: não inventado
    assert seminar["event_name"] == "Seminário Exemplo"


def test_replacement_characters_are_counted():
    assert _parse(_cv("0000000000000202")).replacement_char_count == 1
    assert _parse(_cv("0000000000000101")).replacement_char_count == 0


def test_minimal_curriculum_without_sections():
    parsed = _parse(CV("0000000000000999", "Pessoa Vazia"))
    assert parsed.publications == [] and parsed.projects == [] and parsed.professional == []


def test_project_without_funders():
    cv = CV(
        "0000000000000998",
        "Pessoa Projeto",
        jobs=[("Inst", [("CLT", 2020, "")])],
        projects=[Project("Sem financiamento", members=[("Pessoa Projeto", "", "SIM")])],
    )
    project = _parse(cv).projects[0]
    assert project["has_funders_section"] == 0 and project["funders"] == []
    assert project["members"][0]["declared_lattes_id"] is None


def test_malformed_xml_raises_categorized_error():
    with pytest.raises(XmlParseError) as exc:
        parse_root(b"<CURRICULO-VITAE><DADOS-GERAIS></CURRICULO-VITAE>")
    assert exc.value.category == "xml_malformed"


def test_entity_expansion_is_blocked():
    bomb = (
        b'<?xml version="1.0"?><!DOCTYPE r [<!ENTITY a "aaaa"><!ENTITY b "&a;&a;">]>'
        b"<CURRICULO-VITAE>&b;</CURRICULO-VITAE>"
    )
    with pytest.raises(XmlParseError) as exc:
        parse_root(bomb)
    assert exc.value.category == "xml_forbidden_construct"


def test_external_entity_is_blocked():
    xxe = (
        b'<?xml version="1.0"?><!DOCTYPE r [<!ENTITY x SYSTEM "file:///etc/passwd">]>'
        b"<CURRICULO-VITAE>&x;</CURRICULO-VITAE>"
    )
    with pytest.raises(XmlParseError):
        parse_root(xxe)


@pytest.mark.parametrize(
    ("raw", "out"), [("SIM", 1), ("NAO", 0), ("Não", 0), ("", None), (None, None), ("TALVEZ", None)]
)
def test_to_flag_tristate(raw, out):
    assert to_flag(raw) == out


@pytest.mark.parametrize(
    ("raw", "out"), [("2020", 2020), (" 7 ", 7), ("", None), ("20a0", None), ("²", None)]
)
def test_to_int(raw, out):
    assert to_int(raw) == out


def test_work_fixture_title_with_unusual_chars_is_preserved():
    cv = CV("0000000000000997", "X", articles=[Work("<script>alert(1)</script> & ç", 2020, "V")])
    assert _parse(cv).publications[0]["title"] == "<script>alert(1)</script> & ç"
