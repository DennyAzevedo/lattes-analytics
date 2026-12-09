"""Gerador determinístico de dados SINTÉTICOS (nenhum dado pessoal real).

Nomes e IDs são fictícios; IDs usam o prefixo 0000000000000 para preservar zeros à esquerda.
As contagens esperadas são derivadas da especificação deste módulo, não do importador.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

FACULTY_HEADER = ["Código", "Nome", "ID Lattes", "Data de atualização"]
STUDENT_HEADER = [
    "Matrícula",
    "Nome",
    "Nível",
    "Curso",
    "Ingresso",
    "Orientador",
    "ID Lattes",
    "CPF",
]

FACULTY_ROWS = [
    ["D01", "Ana Sintética Alfa", "0000000000000101", "01/02/2024"],
    ["D02", "Bruno Fictício Beta", "0000000000000102", "15/03/2024"],
    ["D03", "Carla Exemplo Gama", "0000000000000103", ""],
]
STUDENT_ROWS = [
    [
        "0012301",
        "Diego Teste Delta",
        "Mestrado",
        "PPG Sintético",
        "2021/1",
        "Prof. Dr. Ana Sintética Alfa",
        "0000000000000201",
        "000.000.000-00",
    ],
    [
        "0012302",
        "Diego Teste Delta",
        "Doutorado",
        "PPG Sintético",
        "2023/2",
        "Bruno Fictício Beta",
        "0000000000000201",
        "000.000.000-00",
    ],
    [
        "0012303",
        "Elisa Modelo Épsilon",
        "Mestrado Profissional",
        "PPG Sintético",
        "2022",
        "carla exemplo gama",
        "0000000000000202",
        "000.000.000-00",
    ],
    [
        "0012304",
        "Fábio Inválido Zeta",
        "Doutorado",
        "PPG Sintético",
        "2020",
        "Orientador Inexistente",
        "12345",
        "000.000.000-00",
    ],
    [
        "0012305",
        "Gabi Zeros Eta",
        "Mestrado",
        "PPG Sintético",
        "03/2024",
        "Ana Sintética Alfa",
        "0000000000000203",
        "000.000.000-00",
    ],
]


@dataclass
class Work:
    title: str
    year: int
    vehicle: str = ""
    authors: list[tuple[str, str]] = field(default_factory=list)  # (nome, id ou "")


@dataclass
class Project:
    title: str
    nature: str = "PESQUISA"
    start: int = 2020
    situation: str = "EM_ANDAMENTO"
    members: list[tuple[str, str, str]] = field(default_factory=list)  # (nome, id, SIM/NAO)
    funders: list[tuple[str, str]] = field(default_factory=list)  # (instituição, natureza)


@dataclass
class CV:
    lattes_id: str
    name: str
    encoding: str = "UTF-8"
    articles: list[Work] = field(default_factory=list)
    accepted: list[Work] = field(default_factory=list)
    event_papers: list[Work] = field(default_factory=list)
    books: list[Work] = field(default_factory=list)
    chapters: list[Work] = field(default_factory=list)
    technical: list[Work] = field(default_factory=list)
    software: list[Work] = field(default_factory=list)
    projects: list[Project] = field(default_factory=list)
    # (instituição, [(tipo de vínculo, ano início, ano fim)])
    jobs: list[tuple[str, list[tuple[str, int, str]]]] = field(default_factory=list)
    # (nível, instituição, curso, status, início, fim, FLAG-BOLSA)
    education: list[tuple[str, str, str, str, str, str, str]] = field(default_factory=list)
    # (tag, nome orientado, id orientado, ano, FLAG-BOLSA)
    supervisions: list[tuple[str, str, str, str, str]] = field(default_factory=list)
    # (tag, nome do evento, ano, país)
    participations: list[tuple[str, str, str, str]] = field(default_factory=list)


SHARED_ARTICLE = Work(
    "Inovação aberta em ecossistemas sintéticos",
    2022,
    "Revista Fictícia",
    [("Ana Sintética Alfa", "0000000000000101"), ("Diego Teste Delta", "0000000000000201")],
)
SHARED_PROJECT = Project(
    "Projeto Sintético Integrado",
    members=[
        ("Ana Sintética Alfa", "0000000000000101", "SIM"),
        ("Diego Teste Delta", "0000000000000201", "NAO"),
    ],
    funders=[
        ("Agência Fictícia de Fomento", "AUXILIO_FINANCEIRO"),
        ("Fundação Imaginária", "BOLSA"),
    ],
)


def default_curricula() -> list[CV]:
    return [
        CV(
            "0000000000000101",
            "Ana Sintética Alfa",
            articles=[
                SHARED_ARTICLE,
                Work(
                    "Métricas sintéticas",
                    2021,
                    "Periódico Exemplo",
                    [("Ana Sintética Alfa", "0000000000000101"), ("Pessoa Externa", "")],
                ),
            ],
            accepted=[Work("Artigo aceito sintético", 2025, "Revista Fictícia")],
            event_papers=[Work("Trabalho em evento A", 2020, "Anais do Congresso Fictício")],
            books=[Work("Livro sintético", 2019, "Editora Exemplo")],
            chapters=[Work("Capítulo sintético", 2018, "Coletânea Fictícia")],
            technical=[Work("Parecer técnico sintético", 2021)],
            software=[Work("Software sintético", 2022)],
            projects=[SHARED_PROJECT],
            jobs=[
                ("Universidade Fictícia", [("SERVIDOR_PUBLICO", 2010, ""), ("OUTRO", 2005, "2009")])
            ],
            education=[
                (
                    "GRADUACAO",
                    "Universidade Fictícia",
                    "Engenharia",
                    "CONCLUIDO",
                    "1995",
                    "1999",
                    "",
                ),
                (
                    "MESTRADO",
                    "Universidade Fictícia",
                    "Computação",
                    "CONCLUIDO",
                    "2000",
                    "2002",
                    "SIM",
                ),
                (
                    "DOUTORADO",
                    "Instituto Exemplo",
                    "Computação",
                    "CONCLUIDO",
                    "2003",
                    "2007",
                    "SIM",
                ),
            ],
            supervisions=[
                (
                    "ORIENTACOES-CONCLUIDAS-PARA-MESTRADO",
                    "Diego Teste Delta",
                    "0000000000000201",
                    "2023",
                    "SIM",
                ),
                ("ORIENTACAO-EM-ANDAMENTO-DE-DOUTORADO", "Gabi Zeros Eta", "", "2024", ""),
            ],
            participations=[
                ("PARTICIPACAO-EM-CONGRESSO", "Congresso Fictício", "2020", "Brasil"),
                ("PARTICIPACAO-EM-SEMINARIO", "Seminário Exemplo", "2021", ""),
                ("ORGANIZACAO-DE-EVENTO", "Workshop Sintético", "2022", "Portugal"),
            ],
        ),
        CV(
            "0000000000000102",
            "Bruno Fictício Beta",
            articles=[Work("Estudo sintético B", 2020, "Periódico Exemplo")],
            event_papers=[
                Work("Trabalho em evento B1", 2019, "Anais X"),
                Work("Trabalho em evento B2", 2021, "Anais Y"),
            ],
            jobs=[("Instituto Exemplo", [("CLT", 2012, "")])],
            education=[
                ("DOUTORADO", "Instituto Exemplo", "Gestão", "CONCLUIDO", "2004", "2008", "NAO")
            ],
            participations=[("PARTICIPACAO-EM-CONGRESSO", "Congresso Fictício", "2020", "Brasil")],
        ),
        CV(
            "0000000000000103",
            "Carla Exemplo Gama",
            jobs=[("Universidade Fictícia", [("SERVIDOR_PUBLICO", 2015, "")])],
            education=[
                (
                    "MESTRADO-PROFISSIONALIZANTE",
                    "Universidade Fictícia",
                    "Inovação",
                    "CONCLUIDO",
                    "2010",
                    "2012",
                    "",
                )
            ],
        ),
        CV(
            "0000000000000201",
            "Diego Teste Delta",
            articles=[SHARED_ARTICLE],
            event_papers=[Work("Trabalho discente", 2022, "Anais do Congresso Fictício")],
            projects=[SHARED_PROJECT],
            jobs=[
                ("Empresa Fictícia", [("CLT", 2018, "2021")]),
                ("Startup Exemplo", [("OUTRO", 2021, "")]),
            ],
            education=[
                (
                    "GRADUACAO",
                    "Universidade Fictícia",
                    "Administração",
                    "CONCLUIDO",
                    "2012",
                    "2016",
                    "",
                ),
                (
                    "MESTRADO",
                    "Universidade Fictícia",
                    "PPG Sintético",
                    "CONCLUIDO",
                    "2021",
                    "2023",
                    "",
                ),
            ],
        ),
        CV(
            "0000000000000202",
            "Elisa Modelo Épsilon",
            articles=[Work("Título com caractere � inválido", 2023, "Revista Fictícia")],
            jobs=[("Órgão Público Fictício", [("SERVIDOR_PUBLICO", 2016, "")])],
            education=[
                (
                    "MESTRADO-PROFISSIONALIZANTE",
                    "Universidade Fictícia",
                    "PPG Sintético",
                    "EM_ANDAMENTO",
                    "2022",
                    "",
                    "NAO",
                )
            ],
        ),
        CV(
            "0000000000000203",
            "Gabi Zeros Eta",
            encoding="ISO-8859-1",
            articles=[Work("Avaliação de inovação tecnológica", 2024, "Revista Ação")],
            jobs=[("Associação Educação", [("BOLSISTA", 2024, "")])],
        ),
    ]


# --- Serialização --------------------------------------------------------------------------


def _el(parent: ET.Element, tag: str, **attrs: str) -> ET.Element:
    return ET.SubElement(parent, tag, {k.replace("_", "-"): str(v) for k, v in attrs.items()})


def _authors(parent: ET.Element, work: Work) -> None:
    for order, (name, lid) in enumerate(work.authors, start=1):
        _el(
            parent,
            "AUTORES",
            NOME_COMPLETO_DO_AUTOR=name,
            NOME_PARA_CITACAO=name.upper(),
            ORDEM_DE_AUTORIA=str(order),
            NRO_ID_CNPQ=lid,
        )


def _production(
    parent: ET.Element,
    tag: str,
    basic: str,
    detail: str,
    seq: int,
    basic_attrs: dict[str, str],
    detail_attrs: dict[str, str],
    work: Work,
) -> None:
    item = _el(parent, tag, SEQUENCIA_PRODUCAO=str(seq))
    b = _el(item, basic)
    b.attrib.update(basic_attrs)
    d = _el(item, detail)
    d.attrib.update(detail_attrs)
    _authors(item, work)


def curriculum_xml(cv: CV) -> bytes:
    root = ET.Element(
        "CURRICULO-VITAE",
        {
            "SISTEMA-ORIGEM-XML": "LATTES_OFFLINE",
            "NUMERO-IDENTIFICADOR": cv.lattes_id,
            "DATA-ATUALIZACAO": "10112024",
            "HORA-ATUALIZACAO": "123000",
        },
    )
    general = _el(
        root, "DADOS-GERAIS", NOME_COMPLETO=cv.name, NOME_EM_CITACOES_BIBLIOGRAFICAS=cv.name.upper()
    )
    formation = _el(general, "FORMACAO-ACADEMICA-TITULACAO")
    for seq, (level, inst, course, status, start, end, bolsa) in enumerate(cv.education, start=1):
        _el(
            formation,
            level,
            SEQUENCIA_FORMACAO=str(seq),
            NOME_INSTITUICAO=inst,
            NOME_CURSO=course,
            STATUS_DO_CURSO=status,
            ANO_DE_INICIO=start,
            ANO_DE_CONCLUSAO=end,
            FLAG_BOLSA=bolsa,
            NOME_AGENCIA="Agência Fictícia" if bolsa == "SIM" else "",
        )
    jobs = _el(general, "ATUACOES-PROFISSIONAIS")
    project_seq = 0
    for a_seq, (inst, links) in enumerate(cv.jobs, start=1):
        atuacao = _el(
            jobs, "ATUACAO-PROFISSIONAL", SEQUENCIA_ATIVIDADE=str(a_seq), NOME_INSTITUICAO=inst
        )
        for h_seq, (kind, start, end) in enumerate(links, start=1):
            _el(
                atuacao,
                "VINCULOS",
                SEQUENCIA_HISTORICO=str(h_seq),
                TIPO_DE_VINCULO=kind,
                ENQUADRAMENTO_FUNCIONAL="OUTRO",
                ANO_INICIO=str(start),
                ANO_FIM=end,
                FLAG_VINCULO_EMPREGATICIO="SIM",
            )
        if a_seq == 1 and cv.projects:
            container = _el(atuacao, "ATIVIDADES-DE-PARTICIPACAO-EM-PROJETO")
            for project in cv.projects:
                project_seq += 1
                part = _el(container, "PARTICIPACAO-EM-PROJETO", ANO_INICIO=str(project.start))
                p = _el(
                    part,
                    "PROJETO-DE-PESQUISA",
                    SEQUENCIA_PROJETO=str(project_seq),
                    NOME_DO_PROJETO=project.title,
                    NATUREZA=project.nature,
                    ANO_INICIO=str(project.start),
                    ANO_FIM="",
                    SITUACAO=project.situation,
                )
                team = _el(p, "EQUIPE-DO-PROJETO")
                for order, (name, lid, resp) in enumerate(project.members, start=1):
                    _el(
                        team,
                        "INTEGRANTES-DO-PROJETO",
                        NOME_COMPLETO=name,
                        NOME_PARA_CITACAO=name,
                        ORDEM_DE_INTEGRACAO=str(order),
                        FLAG_RESPONSAVEL=resp,
                        NRO_ID_CNPQ=lid,
                    )
                if project.funders:
                    funders = _el(p, "FINANCIADORES-DO-PROJETO")
                    for f_seq, (inst_name, nature) in enumerate(project.funders, start=1):
                        _el(
                            funders,
                            "FINANCIADOR-DO-PROJETO",
                            SEQUENCIA_FINANCIADOR=str(f_seq),
                            NOME_INSTITUICAO=inst_name,
                            NATUREZA=nature,
                        )

    biblio = _el(root, "PRODUCAO-BIBLIOGRAFICA")
    seq = 0
    arts = _el(biblio, "ARTIGOS-PUBLICADOS")
    for w in cv.articles:
        seq += 1
        _production(
            arts,
            "ARTIGO-PUBLICADO",
            "DADOS-BASICOS-DO-ARTIGO",
            "DETALHAMENTO-DO-ARTIGO",
            seq,
            {
                "NATUREZA": "COMPLETO",
                "TITULO-DO-ARTIGO": w.title,
                "ANO-DO-ARTIGO": str(w.year),
                "PAIS-DE-PUBLICACAO": "Brasil",
                "IDIOMA": "Português",
                "DOI": "10.0000/ignorado",
            },
            {"TITULO-DO-PERIODICO-OU-REVISTA": w.vehicle, "ISSN": "00000000"},
            w,
        )
    accepted = _el(biblio, "ARTIGOS-ACEITOS-PARA-PUBLICACAO")
    for w in cv.accepted:
        seq += 1
        _production(
            accepted,
            "ARTIGO-ACEITO-PARA-PUBLICACAO",
            "DADOS-BASICOS-DO-ARTIGO",
            "DETALHAMENTO-DO-ARTIGO",
            seq,
            {"NATUREZA": "COMPLETO", "TITULO-DO-ARTIGO": w.title, "ANO-DO-ARTIGO": str(w.year)},
            {"TITULO-DO-PERIODICO-OU-REVISTA": w.vehicle},
            w,
        )
    events = _el(biblio, "TRABALHOS-EM-EVENTOS")
    for w in cv.event_papers:
        seq += 1
        _production(
            events,
            "TRABALHO-EM-EVENTOS",
            "DADOS-BASICOS-DO-TRABALHO",
            "DETALHAMENTO-DO-TRABALHO",
            seq,
            {
                "NATUREZA": "RESUMO",
                "TITULO-DO-TRABALHO": w.title,
                "ANO-DO-TRABALHO": str(w.year),
                "PAIS-DO-EVENTO": "Brasil",
            },
            {
                "NOME-DO-EVENTO": "Congresso Fictício",
                "CLASSIFICACAO-DO-EVENTO": "NACIONAL",
                "CIDADE-DO-EVENTO": "Cidade Exemplo",
                "ANO-DE-REALIZACAO": str(w.year),
                "TITULO-DOS-ANAIS-OU-PROCEEDINGS": w.vehicle,
            },
            w,
        )
    books_root = _el(biblio, "LIVROS-E-CAPITULOS")
    books = _el(books_root, "LIVROS-PUBLICADOS-OU-ORGANIZADOS")
    for w in cv.books:
        seq += 1
        _production(
            books,
            "LIVRO-PUBLICADO-OU-ORGANIZADO",
            "DADOS-BASICOS-DO-LIVRO",
            "DETALHAMENTO-DO-LIVRO",
            seq,
            {"TIPO": "LIVRO_PUBLICADO", "TITULO-DO-LIVRO": w.title, "ANO": str(w.year)},
            {"NOME-DA-EDITORA": w.vehicle, "ISBN": "0000000000"},
            w,
        )
    chapters = _el(books_root, "CAPITULOS-DE-LIVROS-PUBLICADOS")
    for w in cv.chapters:
        seq += 1
        _production(
            chapters,
            "CAPITULO-DE-LIVRO-PUBLICADO",
            "DADOS-BASICOS-DO-CAPITULO",
            "DETALHAMENTO-DO-CAPITULO",
            seq,
            {"TIPO": "CAPITULO", "TITULO-DO-CAPITULO-DO-LIVRO": w.title, "ANO": str(w.year)},
            {"TITULO-DO-LIVRO": w.vehicle, "NOME-DA-EDITORA": "Editora Exemplo"},
            w,
        )

    tech = _el(root, "PRODUCAO-TECNICA")
    for w in cv.software:
        seq += 1
        _production(
            tech,
            "SOFTWARE",
            "DADOS-BASICOS-DO-SOFTWARE",
            "DETALHAMENTO-DO-SOFTWARE",
            seq,
            {"NATUREZA": "COMPUTACIONAL", "TITULO-DO-SOFTWARE": w.title, "ANO": str(w.year)},
            {},
            w,
        )
    for w in cv.technical:
        seq += 1
        _production(
            tech,
            "TRABALHO-TECNICO",
            "DADOS-BASICOS-DO-TRABALHO-TECNICO",
            "DETALHAMENTO-DO-TRABALHO-TECNICO",
            seq,
            {"NATUREZA": "PARECER", "TITULO-DO-TRABALHO-TECNICO": w.title, "ANO": str(w.year)},
            {},
            w,
        )
    others = _el(tech, "DEMAIS-TIPOS-DE-PRODUCAO-TECNICA")
    complementary = _el(root, "DADOS-COMPLEMENTARES")
    participations = None
    for tag, name, year, country in cv.participations:
        seq += 1
        if tag == "ORGANIZACAO-DE-EVENTO":
            item = _el(others, tag, SEQUENCIA_PRODUCAO=str(seq))
            _el(
                item,
                "DADOS-BASICOS-DA-ORGANIZACAO-DE-EVENTO",
                TIPO="CONGRESSO",
                NATUREZA="OUTRO",
                TITULO=name,
                ANO=year,
                PAIS=country,
            )
            _el(item, "DETALHAMENTO-DA-ORGANIZACAO-DE-EVENTO", CIDADE="Lisboa Fictícia")
            continue
        if participations is None:
            participations = _el(complementary, "PARTICIPACAO-EM-EVENTOS-CONGRESSOS")
        item = _el(participations, tag, SEQUENCIA_PRODUCAO=str(seq))
        _el(
            item,
            f"DADOS-BASICOS-DA-{tag}",
            NATUREZA="OUTRA",
            TITULO=f"Participação em {name}",
            ANO=year,
            PAIS=country,
            FORMA_PARTICIPACAO="PARTICIPANTE",
            TIPO_PARTICIPACAO="OUVINTE",
        )
        _el(item, f"DETALHAMENTO-DA-{tag}", NOME_DO_EVENTO=name, CIDADE_DO_EVENTO="Cidade Exemplo")

    outra = _el(root, "OUTRA-PRODUCAO")
    concluded = _el(outra, "ORIENTACOES-CONCLUIDAS")
    in_progress = _el(complementary, "ORIENTACOES-EM-ANDAMENTO")
    for tag, name, lid, year, bolsa in cv.supervisions:
        seq += 1
        parent = concluded if "CONCLUIDAS" in tag else in_progress
        item = _el(parent, tag, SEQUENCIA_PRODUCAO=str(seq))
        _el(
            item,
            f"DADOS-BASICOS-DE-{tag}",
            NATUREZA="DISSERTACAO_DE_MESTRADO",
            TIPO="ACADEMICO",
            TITULO="Dissertação sintética",
            ANO=year,
            PAIS="Brasil",
        )
        _el(
            item,
            f"DETALHAMENTO-DE-{tag}",
            NOME_DO_ORIENTADO=name,
            NUMERO_ID_ORIENTADO=lid,
            NOME_DA_INSTITUICAO="Universidade Fictícia",
            NOME_DO_CURSO="PPG Sintético",
            FLAG_BOLSA=bolsa,
            TIPO_DE_ORIENTACAO="ORIENTADOR_PRINCIPAL",
        )
    return ET.tostring(root, encoding=cv.encoding, xml_declaration=True)


def csv_bytes(
    header: list[str], rows: list[list[str]], *, bom: bool = True, delimiter: str = ";"
) -> bytes:
    lines = [delimiter.join(header), *(delimiter.join(r) for r in rows)]
    text = "\r\n".join(lines) + "\r\n"
    return (b"\xef\xbb\xbf" if bom else b"") + text.encode("utf-8")


def write_dataset(data_dir: Path, curricula: list[CV] | None = None) -> list[CV]:
    """Cria data/input/{csvs,curriculos/*.xml} sintéticos e diretórios graváveis."""
    curricula = default_curricula() if curricula is None else curricula
    input_dir = data_dir / "input"
    xml_dir = input_dir / "curriculos"
    xml_dir.mkdir(parents=True, exist_ok=True)
    for sub in ("storage", "exports", "logs"):
        (data_dir / sub).mkdir(parents=True, exist_ok=True)
    (input_dir / "lista-de-orientadores.csv").write_bytes(csv_bytes(FACULTY_HEADER, FACULTY_ROWS))
    (input_dir / "estudantes.csv").write_bytes(csv_bytes(STUDENT_HEADER, STUDENT_ROWS))
    for cv in curricula:
        (xml_dir / f"{cv.lattes_id}.xml").write_bytes(curriculum_xml(cv))
    return curricula


def expected_counts(curricula: list[CV]) -> dict[str, int]:
    """Contagens brutas esperadas calculadas a partir da especificação das fixtures."""
    return {
        "ARTIGO-PUBLICADO": sum(len(c.articles) for c in curricula),
        "ARTIGO-ACEITO-PARA-PUBLICACAO": sum(len(c.accepted) for c in curricula),
        "TRABALHO-EM-EVENTOS": sum(len(c.event_papers) for c in curricula),
        "LIVRO-PUBLICADO-OU-ORGANIZADO": sum(len(c.books) for c in curricula),
        "CAPITULO-DE-LIVRO-PUBLICADO": sum(len(c.chapters) for c in curricula),
        "TRABALHO-TECNICO": sum(len(c.technical) for c in curricula),
        "SOFTWARE": sum(len(c.software) for c in curricula),
        "projects": sum(len(c.projects) for c in curricula),
        "project_members": sum(len(p.members) for c in curricula for p in c.projects),
        "project_funders": sum(len(p.funders) for c in curricula for p in c.projects),
        "professional_links": sum(len(links) for c in curricula for _, links in c.jobs),
        "education": sum(len(c.education) for c in curricula),
        "supervisions": sum(len(c.supervisions) for c in curricula),
        "participations": sum(len(c.participations) for c in curricula),
    }


if __name__ == "__main__":  # gera um conjunto para smoke test manual/containers
    import sys

    target = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("synthetic-data")
    write_dataset(target)
    print(f"Conjunto sintético gerado em {target}")
