"""Fixtures SINTÉTICAS do INC-04 (nenhum dado real; nomes, instituições e IDs fictícios).

Cobre vínculos profissionais (atual explícito, sem término, encerrado), atividades da atuação,
participação x organização de eventos (consolidação e registro insuficiente), países declarados
(formação, atuação, eventos, publicação, financiador), formação fora do universo analítico e
bolsas (com, sem e não informada). Os esperados dos testes derivam destas definições.
"""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

from defusedxml.ElementTree import fromstring

from fixtures import inc03
from fixtures.inc02 import FACULTY_HEADER, INSTITUTION, INSTITUTION_CONFIG, STUDENT_HEADER
from fixtures.inc03 import (
    S1,
    S1_NAME,
    T1,
    T1_NAME,
    T2,
    T2_NAME,
    Cv3,
    Proj,
    Pub,
)
from fixtures.synthetic import csv_bytes

REFERENCE = inc03.REFERENCE  # 2031-01-01
FOREIGN_UNIVERSITY = "Universidad Exterior Sintética"
COMPANY = "Empresa Sintética"
AGENCY = "Agência Sintética de Fomento"
FOREIGN_FUNDER = "Fundação Exterior Sintética"
CONGRESS = "Congresso Sintético Internacional"
ORGANIZED = "Simpósio Organizado Sintético"
FOREIGN_ARTICLE = "Artigo Com País De Publicação"
FUNDED_PROJECT = "Projeto Com Financiador Exterior"
COUNTRIES = {"UA01": "Brasil", "EX01": "Espanha", "FX01": "Alemanha"}


@dataclass
class Edu4:
    tag: str
    course: str
    start: str
    end: str = ""
    code: str = ""
    institution: str = INSTITUTION
    bolsa: str | None = None  # "SIM" / "NAO" / ausente
    agency: str = ""


@dataclass
class Job4:
    institution: str
    kind: str
    start: str
    end: str = ""
    code: str = ""
    flag: str | None = None  # FLAG-PERIODO explícito
    tasks: list[tuple[str, str, dict[str, str]]] = field(default_factory=list)


@dataclass
class Evt4:
    tag: str
    name: str
    year: str
    country: str = ""
    city: str = ""


@dataclass
class Cv4:
    base: Cv3
    educations: list[Edu4] = field(default_factory=list)
    jobs: list[Job4] = field(default_factory=list)
    events: list[Evt4] = field(default_factory=list)
    pub_countries: dict[str, str] = field(default_factory=dict)  # título -> país
    funder_codes: dict[str, str] = field(default_factory=dict)  # financiador -> código


def curriculum_xml(cv: Cv4) -> bytes:
    root = fromstring(inc03.curriculum_xml(cv.base))
    general = root.find("DADOS-GERAIS")
    assert general is not None
    formation = ET.SubElement(general, "FORMACAO-ACADEMICA-TITULACAO")
    for seq, e in enumerate(cv.educations, start=1):
        attrs = {
            "SEQUENCIA-FORMACAO": str(seq),
            "NOME-INSTITUICAO": e.institution,
            "CODIGO-INSTITUICAO": e.code,
            "NOME-CURSO": e.course,
            "ANO-DE-INICIO": e.start,
            "ANO-DE-CONCLUSAO": e.end,
            "STATUS-DO-CURSO": "CONCLUIDO" if e.end else "EM_ANDAMENTO",
            "NOME-AGENCIA": e.agency,
        }
        if e.bolsa is not None:
            attrs["FLAG-BOLSA"] = e.bolsa
        ET.SubElement(formation, e.tag, attrs)
    atuacoes = general.find("ATUACOES-PROFISSIONAIS")
    assert atuacoes is not None
    for seq, j in enumerate(cv.jobs, start=10):
        atuacao = ET.SubElement(
            atuacoes,
            "ATUACAO-PROFISSIONAL",
            {
                "SEQUENCIA-ATIVIDADE": str(seq),
                "NOME-INSTITUICAO": j.institution,
                "CODIGO-INSTITUICAO": j.code,
            },
        )
        attrs = {
            "TIPO-DE-VINCULO": j.kind,
            "ANO-INICIO": j.start,
            "ANO-FIM": j.end,
            "MES-INICIO": "3",
        }
        if j.flag:
            attrs["FLAG-PERIODO"] = j.flag
        ET.SubElement(atuacao, "VINCULOS", attrs)
        for container, child, task_attrs in j.tasks:
            ET.SubElement(ET.SubElement(atuacao, container), child, task_attrs)
    complementary = ET.SubElement(root, "DADOS-COMPLEMENTARES")
    info = ET.SubElement(complementary, "INFORMACOES-ADICIONAIS-INSTITUICOES")
    for code, country in COUNTRIES.items():
        ET.SubElement(
            info,
            "INFORMACAO-ADICIONAL-INSTITUICAO",
            {"CODIGO-INSTITUICAO": code, "NOME-PAIS-INSTITUICAO": country},
        )
    events = ET.SubElement(complementary, "PARTICIPACAO-EM-EVENTOS-CONGRESSOS")
    for seq, ev in enumerate(cv.events, start=1):
        item = ET.SubElement(events, ev.tag, {"SEQUENCIA-PRODUCAO": str(100 + seq)})
        ET.SubElement(
            item,
            f"DADOS-BASICOS-DA-{ev.tag}",
            {"TITULO": f"Trabalho apresentado {seq}", "ANO": ev.year, "PAIS": ev.country},
        )
        ET.SubElement(
            item,
            f"DETALHAMENTO-DA-{ev.tag}",
            {"NOME-DO-EVENTO": ev.name, "CIDADE-DO-EVENTO": ev.city},
        )
    for elem in root.iter():
        if elem.tag.startswith("DADOS-BASICOS-DO-ARTIGO"):
            title = elem.get("TITULO-DO-ARTIGO")
            if title in cv.pub_countries:
                elem.set("PAIS-DE-PUBLICACAO", cv.pub_countries[title])
        if elem.tag == "FINANCIADOR-DO-PROJETO" and elem.get("NOME-INSTITUICAO") in cv.funder_codes:
            elem.set("CODIGO-INSTITUICAO", cv.funder_codes[elem.get("NOME-INSTITUICAO", "")])
    return ET.tostring(root, encoding="UTF-8", xml_declaration=True)


def curricula() -> list[Cv4]:
    return [
        Cv4(
            Cv3(
                T1,
                T1_NAME,
                pubs=[
                    Pub(
                        "ARTIGO-PUBLICADO",
                        FOREIGN_ARTICLE,
                        "2029",
                        [(T1_NAME, T1)],
                        "Journal Sintético",
                    )
                ],
                projects=[
                    Proj(
                        FUNDED_PROJECT,
                        [(T1_NAME, T1, "SIM")],
                        funders=[(FOREIGN_FUNDER, "AUXILIO_FINANCEIRO")],
                    )
                ],
            ),
            educations=[
                Edu4("ENSINO-MEDIO-SEGUNDO-GRAU", "Ensino médio", "1995", "1997", bolsa="SIM"),
                Edu4(
                    "APERFEICOAMENTO",
                    "Aperfeiçoamento Exterior",
                    "2011",
                    "2011",
                    code="EX01",
                    institution=FOREIGN_UNIVERSITY,
                    bolsa="SIM",
                    agency=AGENCY,
                ),
                Edu4("GRADUACAO", "Graduação Sintética", "2000", "2004", code="UA01"),
                Edu4(
                    "DOUTORADO",
                    "Doutorado Sintético",
                    "2006",
                    "2010",
                    code="EX01",
                    institution=FOREIGN_UNIVERSITY,
                    bolsa="SIM",
                    agency=AGENCY,
                ),
            ],
            jobs=[
                Job4(
                    INSTITUTION,
                    "SERVIDOR_PUBLICO",
                    "2015",
                    code="UA01",
                    flag="ATUAL",
                    tasks=[
                        (
                            "ATIVIDADES-DE-ENSINO",
                            "ENSINO",
                            {
                                "TIPO-ENSINO": "GRADUACAO",
                                "ANO-INICIO": "2015",
                                "FLAG-PERIODO": "ATUAL",
                            },
                        ),
                        (
                            "ATIVIDADES-DE-DIRECAO-E-ADMINISTRACAO",
                            "DIRECAO-E-ADMINISTRACAO",
                            {
                                "CARGO-OU-FUNCAO": "Coordenação Sintética",
                                "ANO-INICIO": "2020",
                                "ANO-FIM": "2022",
                            },
                        ),
                    ],
                ),
                Job4(FOREIGN_UNIVERSITY, "PROFESSOR_VISITANTE", "2012", "2013", code="EX01"),
            ],
            events=[
                Evt4("PARTICIPACAO-EM-CONGRESSO", CONGRESS, "2029", "Portugal", "Lisboa"),
                Evt4("ORGANIZACAO-DE-EVENTO", ORGANIZED, "2030", "Brasil", "Cidade Sintética"),
            ],
            pub_countries={FOREIGN_ARTICLE: "Estados Unidos"},
            funder_codes={FOREIGN_FUNDER: "FX01"},
        ),
        Cv4(
            Cv3(T2, T2_NAME),
            educations=[
                Edu4("MESTRADO", "Mestrado Sintético", "2008", "2010", bolsa="NAO"),
                Edu4("DOUTORADO", "Doutorado Sintético Dois", "2011", "2015"),
            ],
            jobs=[Job4(INSTITUTION, "CELETISTA", "2018")],  # sem término e sem indicador
            events=[
                Evt4("PARTICIPACAO-EM-CONGRESSO", CONGRESS, "2029", "Portugal", "Lisboa"),
                Evt4("PARTICIPACAO-EM-SEMINARIO", "", ""),  # insuficiente: evento próprio
            ],
        ),
        Cv4(
            Cv3(S1, S1_NAME),
            educations=[
                Edu4("GRADUACAO", "Graduação Discente", "2020", "2024", bolsa="SIM", agency=AGENCY),
                Edu4("MESTRADO-PROFISSIONALIZANTE", "Mestrado Beta", "2027"),
            ],
            jobs=[Job4(COMPANY, "BOLSISTA", "2025", "2026")],
            events=[
                Evt4(
                    "PARTICIPACAO-EM-SEMINARIO",
                    "Seminário Sintético",
                    "2028",
                    "Brasil",
                    "Cidade Sintética",
                )
            ],
        ),
    ]


def write_inc04_dataset(data_dir: Path, cvs: list[Cv4] | None = None) -> None:
    input_dir = data_dir / "input"
    xml_dir = input_dir / "curriculos"
    xml_dir.mkdir(parents=True, exist_ok=True)
    for sub in ("storage", "exports", "logs"):
        (data_dir / sub).mkdir(parents=True, exist_ok=True)
    (input_dir / "lista-de-orientadores.csv").write_bytes(
        csv_bytes(FACULTY_HEADER, inc03.faculty())
    )
    (input_dir / "estudantes.csv").write_bytes(csv_bytes(STUDENT_HEADER, inc03.students()))
    for cv in curricula() if cvs is None else cvs:
        (xml_dir / f"{cv.base.lattes_id}.xml").write_bytes(curriculum_xml(cv))
    (input_dir / "instituicao.json").write_text(json.dumps(INSTITUTION_CONFIG), "utf-8")


if __name__ == "__main__":  # gera o cenário para validação manual/containers
    import sys

    target = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("synthetic-inc04")
    write_inc04_dataset(target)
    print(f"Conjunto sintético INC-04 gerado em {target}")
