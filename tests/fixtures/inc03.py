"""Fixtures SINTÉTICAS do INC-03 (nenhum dado real; nomes e IDs claramente fictícios).

O cenário cobre deduplicação (DOI, chave composta, colisões, conflitos, dados insuficientes),
coautoria (confirmada, candidata nominal, homônimo, ID conflitante), recorte temporal discente
com múltiplos vínculos, categorias não mapeadas, Qualis explícito e projetos. Os valores
esperados nos testes derivam destas definições, não da implementação.
"""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

from fixtures.inc02 import (
    FACULTY_HEADER,
    INSTITUTION,
    INSTITUTION_CONFIG,
    STUDENT_HEADER,
    faculty_row,
    student_row,
)
from fixtures.synthetic import csv_bytes

REFERENCE = "2031-01-01"
T1, T2, T3 = "1000000000000001", "1000000000000002", "1000000000000003"
S1, S2, S3 = "2000000000000001", "2000000000000002", "2000000000000003"
EXTERNAL_ID = "9999999999999999"
T1_NAME, T2_NAME = "Docente Sintético Um", "Docente Sintética Dois"
S1_NAME, S2_NAME = "Estudante Sintética Um", "Estudante Sintético Dois"
HOMONYM = "Nome Repetido Sintético"  # docente T3 e discente S3: homônimos no cadastro
VEHICLE = "Revista Sintética"


@dataclass
class Pub:
    tag: str
    title: str | None
    year: str | None
    authors: list[tuple[str, str]]  # (nome completo, ID ou "")
    vehicle: str | None = VEHICLE
    doi: str | None = None
    qualis: str | None = None


@dataclass
class Proj:
    title: str
    members: list[tuple[str, str, str]]  # (nome, ID, FLAG-RESPONSAVEL)
    nature: str = "PESQUISA"
    start: str = "2027"
    end: str = ""
    situation: str = "EM_ANDAMENTO"
    funders: list[tuple[str, str]] = field(default_factory=list)


@dataclass
class Cv3:
    lattes_id: str
    name: str
    pubs: list[Pub] = field(default_factory=list)
    projects: list[Proj] = field(default_factory=list)
    organizes_event: bool = False  # ORGANIZACAO-DE-EVENTO não é produção (permanece evento)


# tag -> (caminho do agrupador, DADOS-BASICOS, atributo título, atributo ano, atributo veículo)
_LAYOUT: dict[str, tuple[tuple[str, ...], str, str, str, tuple[str, ...]]] = {
    "ARTIGO-PUBLICADO": (
        ("PRODUCAO-BIBLIOGRAFICA", "ARTIGOS-PUBLICADOS"),
        "DADOS-BASICOS-DO-ARTIGO",
        "TITULO-DO-ARTIGO",
        "ANO-DO-ARTIGO",
        ("TITULO-DO-PERIODICO-OU-REVISTA",),
    ),
    "ARTIGO-ACEITO-PARA-PUBLICACAO": (
        ("PRODUCAO-BIBLIOGRAFICA", "ARTIGOS-ACEITOS-PARA-PUBLICACAO"),
        "DADOS-BASICOS-DO-ARTIGO",
        "TITULO-DO-ARTIGO",
        "ANO-DO-ARTIGO",
        ("TITULO-DO-PERIODICO-OU-REVISTA",),
    ),
    "TRABALHO-EM-EVENTOS": (
        ("PRODUCAO-BIBLIOGRAFICA", "TRABALHOS-EM-EVENTOS"),
        "DADOS-BASICOS-DO-TRABALHO",
        "TITULO-DO-TRABALHO",
        "ANO-DO-TRABALHO",
        ("TITULO-DOS-ANAIS-OU-PROCEEDINGS", "NOME-DO-EVENTO"),
    ),
    "SOFTWARE": (
        ("PRODUCAO-TECNICA",),
        "DADOS-BASICOS-DO-SOFTWARE",
        "TITULO-DO-SOFTWARE",
        "ANO",
        (),
    ),
    "PATENTE": (
        ("PRODUCAO-TECNICA",),
        "DADOS-BASICOS-DA-PATENTE",
        "TITULO",
        "ANO-DESENVOLVIMENTO",
        (),
    ),
    # Categorias não mapeadas explicitamente: preservadas pela tag original.
    "CURSO-DE-CURTA-DURACAO-MINISTRADO": (
        ("PRODUCAO-TECNICA", "DEMAIS-TIPOS-DE-PRODUCAO-TECNICA"),
        "DADOS-BASICOS-DE-CURSOS-CURTA-DURACAO-MINISTRADO",
        "TITULO",
        "ANO",
        (),
    ),
    "MUSICA": (
        ("OUTRA-PRODUCAO", "PRODUCAO-ARTISTICA-CULTURAL"),
        "DADOS-BASICOS-DA-MUSICA",
        "TITULO",
        "ANO",
        (),
    ),
}


def _child(parent: ET.Element, path: tuple[str, ...]) -> ET.Element:
    node = parent
    for tag in path:
        found = node.find(tag)
        node = found if found is not None else ET.SubElement(node, tag)
    return node


def curriculum_xml(cv: Cv3) -> bytes:
    root = ET.Element(
        "CURRICULO-VITAE",
        {"NUMERO-IDENTIFICADOR": cv.lattes_id, "DATA-ATUALIZACAO": "10112030"},
    )
    general = ET.SubElement(root, "DADOS-GERAIS", {"NOME-COMPLETO": cv.name})
    atuacao = ET.SubElement(
        ET.SubElement(general, "ATUACOES-PROFISSIONAIS"),
        "ATUACAO-PROFISSIONAL",
        {"SEQUENCIA-ATIVIDADE": "1", "NOME-INSTITUICAO": INSTITUTION},
    )
    container = ET.SubElement(atuacao, "ATIVIDADES-DE-PARTICIPACAO-EM-PROJETO")
    for seq, p in enumerate(cv.projects, start=1):
        part = ET.SubElement(container, "PARTICIPACAO-EM-PROJETO", {"ANO-INICIO": p.start})
        proj = ET.SubElement(
            part,
            "PROJETO-DE-PESQUISA",
            {
                "SEQUENCIA-PROJETO": str(seq),
                "NOME-DO-PROJETO": p.title,
                "NATUREZA": p.nature,
                "ANO-INICIO": p.start,
                "ANO-FIM": p.end,
                "SITUACAO": p.situation,
            },
        )
        team = ET.SubElement(proj, "EQUIPE-DO-PROJETO")
        for order, (name, lid, resp) in enumerate(p.members, start=1):
            ET.SubElement(
                team,
                "INTEGRANTES-DO-PROJETO",
                {
                    "NOME-COMPLETO": name,
                    "ORDEM-DE-INTEGRACAO": str(order),
                    "FLAG-RESPONSAVEL": resp,
                    "NRO-ID-CNPQ": lid,
                },
            )
        if p.funders:
            funders = ET.SubElement(proj, "FINANCIADORES-DO-PROJETO")
            for f_seq, (inst, nature) in enumerate(p.funders, start=1):
                ET.SubElement(
                    funders,
                    "FINANCIADOR-DO-PROJETO",
                    {
                        "SEQUENCIA-FINANCIADOR": str(f_seq),
                        "NOME-INSTITUICAO": inst,
                        "NATUREZA": nature,
                    },
                )
    for seq, pub in enumerate(cv.pubs, start=1):
        path, basic_tag, title_attr, year_attr, vehicle_attrs = _LAYOUT[pub.tag]
        item = ET.SubElement(_child(root, path), pub.tag, {"SEQUENCIA-PRODUCAO": str(seq)})
        basic = {"NATUREZA": "COMPLETO", title_attr: pub.title or "", year_attr: pub.year or ""}
        if pub.doi is not None:
            basic["DOI"] = pub.doi
        ET.SubElement(item, basic_tag, basic)
        detail = {attr: pub.vehicle or "" for attr in vehicle_attrs}
        if pub.qualis:
            detail["CLASSIFICACAO-QUALIS"] = pub.qualis
        ET.SubElement(item, basic_tag.replace("DADOS-BASICOS", "DETALHAMENTO"), detail)
        for order, (name, lid) in enumerate(pub.authors, start=1):
            ET.SubElement(
                item,
                "AUTORES",
                {
                    "NOME-COMPLETO-DO-AUTOR": name,
                    "ORDEM-DE-AUTORIA": str(order),
                    "NRO-ID-CNPQ": lid,
                },
            )
    if cv.organizes_event:
        others = _child(root, ("PRODUCAO-TECNICA", "DEMAIS-TIPOS-DE-PRODUCAO-TECNICA"))
        item = ET.SubElement(others, "ORGANIZACAO-DE-EVENTO", {"SEQUENCIA-PRODUCAO": "99"})
        ET.SubElement(
            item,
            "DADOS-BASICOS-DA-ORGANIZACAO-DE-EVENTO",
            {"TITULO": "Evento Organizado Sintético", "ANO": "2029", "TIPO": "CONGRESSO"},
        )
    return ET.tostring(root, encoding="UTF-8", xml_declaration=True)


# --- Cenário ----------------------------------------------------------------------------------

A_T1, A_T2, A_S1, A_S2 = (T1_NAME, T1), (T2_NAME, T2), (S1_NAME, S1), (S2_NAME, S2)
SHARED3 = "Obra Compartilhada Tripla"  # mesma obra em 3 currículos (DOI)
EVENT_NO_DOI = "Trabalho Sem DOI Compartilhado"  # 2 currículos, chave composta
COLLISION = "Título Colidente"  # mesmo título/ano/veículo, autoria disjunta
VEHICLE_CONFLICT = "Título Com Veículo Divergente"  # mesmo título/ano/autoria, veículos ≠
NO_YEAR = "Obra Sem Ano Informado"  # insuficiente em 2 currículos
ACCEPTED = "Artigo Em Avaliação Sintético"  # aceito (2029) e publicado (2030)


def faculty() -> list[list[str]]:
    return [
        faculty_row("T1", T1_NAME, T1),
        faculty_row("T2", T2_NAME, T2),
        faculty_row("T3", HOMONYM, T3),
    ]


def students() -> list[list[str]]:
    return [
        student_row("Mestrado Profissional", "Mestrado Beta", "M-1", S1_NAME, T1_NAME, "2027", S1),
        student_row("Doutorado", "Doutorado Gama", "D-1", S1_NAME, T1_NAME, "2029", S1),
        student_row("Mestrado Profissional", "Mestrado Beta", "M-2", S2_NAME, T2_NAME, "2027", S2),
        student_row("Mestrado Profissional", "Mestrado Beta", "M-3", HOMONYM, T2_NAME, "2028", S3),
    ]


def curricula() -> list[Cv3]:
    shared3 = [A_T1, A_T2, A_S1]
    return [
        Cv3(
            T1,
            T1_NAME,
            organizes_event=True,
            pubs=[
                Pub("ARTIGO-PUBLICADO", SHARED3, "2028", shared3, doi="10.1234/tripla"),
                Pub(
                    "TRABALHO-EM-EVENTOS",
                    EVENT_NO_DOI,
                    "2029",
                    [A_T1, (S2_NAME, "")],
                    vehicle="Anais Sintéticos",
                ),
                Pub("ARTIGO-PUBLICADO", COLLISION, "2028", [A_T1, ("Pessoa Externa A", "")]),
                Pub(
                    "ARTIGO-PUBLICADO", VEHICLE_CONFLICT, "2028", [A_T1, A_T2], vehicle="Revista A"
                ),
                Pub(
                    "ARTIGO-PUBLICADO",
                    "Obra DOI Um",
                    "2027",
                    [A_T1],
                    doi="10.9999/conflito",
                    qualis="A1",
                ),
                Pub("ARTIGO-PUBLICADO", NO_YEAR, None, [A_T1, A_T2]),
                Pub("ARTIGO-PUBLICADO", "Obra Com Homônimo", "2029", [A_T1, (HOMONYM, "")]),
                Pub(
                    "ARTIGO-PUBLICADO",
                    "Obra Com ID Conflitante",
                    "2029",
                    [A_T1, (S1_NAME, EXTERNAL_ID)],
                ),
                Pub("PATENTE", "Patente Sintética", "2029", [A_T1], vehicle=None),
                Pub("CURSO-DE-CURTA-DURACAO-MINISTRADO", "Curso Sintético", "2029", [A_T1]),
                Pub("MUSICA", "Música Sintética", "2028", [A_T1]),
            ],
            projects=[
                Proj(
                    "Projeto Compartilhado",
                    [(T1_NAME, T1, "SIM"), (S1_NAME, S1, "NAO")],
                    funders=[("Agência Sintética de Fomento", "AUXILIO_FINANCEIRO")],
                ),
                Proj("Projeto Homônimo", [(T1_NAME, T1, "SIM")]),
                Proj(
                    "Projeto Com Fim Divergente",
                    [(T1_NAME, T1, "SIM"), (T2_NAME, T2, "NAO")],
                    start="2026",
                    end="2027",
                ),
            ],
        ),
        Cv3(
            T2,
            T2_NAME,
            pubs=[
                Pub("ARTIGO-PUBLICADO", SHARED3, "2028", shared3, doi="DOI:10.1234/TRIPLA"),
                Pub("ARTIGO-PUBLICADO", COLLISION, "2028", [A_T2, ("Pessoa Externa B", "")]),
                Pub(
                    "ARTIGO-PUBLICADO", VEHICLE_CONFLICT, "2028", [A_T1, A_T2], vehicle="Revista B"
                ),
                Pub("ARTIGO-PUBLICADO", "Obra DOI Dois", "2027", [A_T2], doi="10.9999/conflito"),
                Pub("ARTIGO-PUBLICADO", NO_YEAR, None, [A_T1, A_T2]),
                Pub("ARTIGO-ACEITO-PARA-PUBLICACAO", ACCEPTED, "2029", [A_T2]),
                Pub("ARTIGO-PUBLICADO", ACCEPTED, "2030", [A_T2]),
                Pub("ARTIGO-PUBLICADO", "Obra Com Candidato", "2029", [A_T2, (S2_NAME, "")]),
            ],
            projects=[
                Proj("Projeto Compartilhado", [(T2_NAME, T2, "SIM")], nature="EXTENSAO"),
                Proj("Projeto Homônimo", [(T2_NAME, T2, "SIM")]),
                Proj(
                    "Projeto Com Fim Divergente",
                    [(T1_NAME, T1, "SIM"), (T2_NAME, T2, "NAO")],
                    start="2026",
                    end="2028",
                ),
                Proj(
                    "Projeto Sem Financiador",
                    [(T2_NAME, T2, "")],
                    start="2028",
                    situation="CONCLUIDO",
                ),
            ],
        ),
        Cv3(
            S1,
            S1_NAME,
            pubs=[
                Pub(
                    "ARTIGO-PUBLICADO",
                    SHARED3,
                    "2028",
                    shared3,
                    doi="https://doi.org/10.1234/TRIPLA",
                ),
                Pub("ARTIGO-PUBLICADO", "Antes do Ingresso", "2025", [A_S1]),
                Pub("ARTIGO-PUBLICADO", "No Mesmo Ano do Ingresso", "2027", [A_S1]),
                Pub("ARTIGO-PUBLICADO", "Depois do Doutorado", "2030", [A_S1]),
                Pub("SOFTWARE", "Software Sem Ano", None, [A_S1], vehicle=None),
            ],
            projects=[
                Proj("Projeto Compartilhado", [(T1_NAME, T1, "SIM"), (S1_NAME, S1, "NAO")]),
            ],
        ),
        Cv3(
            S2,
            S2_NAME,
            pubs=[
                Pub(
                    "TRABALHO-EM-EVENTOS",
                    EVENT_NO_DOI,
                    "2029",
                    [A_S2, (T1_NAME, "")],
                    vehicle="Anais Sintéticos",
                ),
            ],
        ),
    ]


def write_inc03_dataset(data_dir: Path, cvs: list[Cv3] | None = None) -> None:
    input_dir = data_dir / "input"
    xml_dir = input_dir / "curriculos"
    xml_dir.mkdir(parents=True, exist_ok=True)
    for sub in ("storage", "exports", "logs"):
        (data_dir / sub).mkdir(parents=True, exist_ok=True)
    (input_dir / "lista-de-orientadores.csv").write_bytes(csv_bytes(FACULTY_HEADER, faculty()))
    (input_dir / "estudantes.csv").write_bytes(csv_bytes(STUDENT_HEADER, students()))
    for cv in curricula() if cvs is None else cvs:
        (xml_dir / f"{cv.lattes_id}.xml").write_bytes(curriculum_xml(cv))
    (input_dir / "instituicao.json").write_text(json.dumps(INSTITUTION_CONFIG), "utf-8")


if __name__ == "__main__":  # gera o cenário para validação manual/containers
    import sys

    target = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("synthetic-inc03")
    write_inc03_dataset(target)
    print(f"Conjunto sintético INC-03 gerado em {target}")
