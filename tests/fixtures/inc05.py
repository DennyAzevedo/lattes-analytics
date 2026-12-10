"""Fixtures SINTÉTICAS do INC-05 (nenhum dado real; nomes, instituições e IDs fictícios).

Parte do cenário do INC-04 e acrescenta: MBA (tag própria) e doutorado profissional (tag própria
e pelo nome do curso), áreas do conhecimento declaradas na formação e no registro do curso,
áreas de atuação gerais do currículo, instituição parceira estrangeira em doutorado, banca
examinadora registrada como "outra participação" e texto com aparência de fórmula.
"""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from pathlib import Path

from defusedxml.ElementTree import fromstring

from fixtures import inc03, inc04
from fixtures.inc02 import FACULTY_HEADER, INSTITUTION_CONFIG, STUDENT_HEADER
from fixtures.inc03 import S1, T1, T2
from fixtures.inc04 import Cv4, Edu4, Evt4
from fixtures.synthetic import csv_bytes

REFERENCE = inc04.REFERENCE  # 2031-01-01
MBA_COURSE = "MBA em Gestão Sintética"
PRO_DOCTORATE_TAG_COURSE = "Doutorado Sintético Aplicado"
PRO_DOCTORATE_NAME_COURSE = "Doutorado Profissional em Inovação Sintética"
PARTNER = "Universität Parceira Sintética"
BOARD = "Banca examinadora de mestrado sintética"
FORMULA_EVENT = "=SOMA(1;2) Encontro Sintético"
COURSE_CODE = "C77"


def curricula() -> list[Cv4]:
    cvs = {cv.base.lattes_id: cv for cv in inc04.curricula()}
    cvs[T1].educations.append(Edu4("MBA", MBA_COURSE, "2016", "2017"))
    cvs[T2].educations.append(Edu4("DOUTORADO", PRO_DOCTORATE_NAME_COURSE, "2029"))
    cvs[T2].events.append(Evt4("OUTRAS-PARTICIPACOES-EM-EVENTOS-CONGRESSOS", BOARD, "2029"))
    cvs[S1].educations.append(Edu4("DOUTORADO-PROFISSIONAL", PRO_DOCTORATE_TAG_COURSE, "2029"))
    cvs[S1].events.append(
        Evt4("PARTICIPACAO-EM-ENCONTRO", FORMULA_EVENT, "2030", "Brasil", "Cidade Sintética")
    )
    return list(cvs.values())


def _formation(root: ET.Element, course: str) -> ET.Element:
    return next(e for e in root.iter() if e.get("NOME-CURSO") == course)


def curriculum_xml(cv: Cv4) -> bytes:
    root = fromstring(inc04.curriculum_xml(cv))
    general = root.find("DADOS-GERAIS")
    complementary = root.find("DADOS-COMPLEMENTARES")
    assert general is not None and complementary is not None
    if cv.base.lattes_id == T1:
        # Área declarada na própria formação (graduação).
        areas = ET.SubElement(_formation(root, "Graduação Sintética"), "AREAS-DO-CONHECIMENTO")
        ET.SubElement(
            areas,
            "AREA-DO-CONHECIMENTO-1",
            {
                "NOME-GRANDE-AREA-DO-CONHECIMENTO": "ENGENHARIAS",
                "NOME-DA-AREA-DO-CONHECIMENTO": "Engenharia de Produção",
            },
        )
        # Área geral de atuação: caracteriza a pessoa, não é copiada para as formações.
        acting = ET.SubElement(general, "AREAS-DE-ATUACAO")
        ET.SubElement(
            acting,
            "AREA-DE-ATUACAO",
            {
                "SEQUENCIA-AREA-DE-ATUACAO": "1",
                "NOME-GRANDE-AREA-DO-CONHECIMENTO": "CIENCIAS_EXATAS_E_DA_TERRA",
                "NOME-DA-AREA-DO-CONHECIMENTO": "Ciência da Computação",
            },
        )
    if cv.base.lattes_id == T2:
        # Área pelo registro do curso (código local), parceira estrangeira no doutorado.
        _formation(root, "Mestrado Sintético").set("CODIGO-CURSO", COURSE_CODE)
        courses = ET.SubElement(complementary, "INFORMACOES-ADICIONAIS-CURSOS")
        ET.SubElement(
            courses,
            "INFORMACAO-ADICIONAL-CURSO",
            {
                "CODIGO-CURSO": COURSE_CODE,
                "NOME-GRANDE-AREA-DO-CONHECIMENTO": "CIENCIAS_SOCIAIS_APLICADAS",
                "NOME-DA-AREA-DO-CONHECIMENTO": "Administração",
            },
        )
        doctorate = _formation(root, "Doutorado Sintético Dois")
        doctorate.set("CODIGO-INSTITUICAO-DOUT", "FX01")
        doctorate.set("NOME-INSTITUICAO-DOUT", PARTNER)
    return ET.tostring(root, encoding="UTF-8", xml_declaration=True)


def write_inc05_dataset(data_dir: Path, *, institution_config: bool = True) -> None:
    input_dir = data_dir / "input"
    xml_dir = input_dir / "curriculos"
    xml_dir.mkdir(parents=True, exist_ok=True)
    for sub in ("storage", "exports", "logs"):
        (data_dir / sub).mkdir(parents=True, exist_ok=True)
    (input_dir / "lista-de-orientadores.csv").write_bytes(
        csv_bytes(FACULTY_HEADER, inc03.faculty())
    )
    (input_dir / "estudantes.csv").write_bytes(csv_bytes(STUDENT_HEADER, inc03.students()))
    for cv in curricula():
        (xml_dir / f"{cv.base.lattes_id}.xml").write_bytes(curriculum_xml(cv))
    if institution_config:
        (input_dir / "instituicao.json").write_text(json.dumps(INSTITUTION_CONFIG), "utf-8")


if __name__ == "__main__":  # gera o cenário para validação manual/containers
    import sys

    target = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("synthetic-inc05")
    write_inc05_dataset(target)
    print(f"Conjunto sintético INC-05 gerado em {target}")
