"""Fixtures SINTÉTICAS do INC-02 (nenhum dado real; nomes e IDs claramente fictícios).

Cabeçalhos seguem os nomes de coluna citados na especificação do INC-02. Os resultados
esperados dos testes são derivados destas definições, não da implementação.
"""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

from fixtures.synthetic import csv_bytes

FACULTY_HEADER = [
    "COD. DO ORIENTADOR",
    "NOME DO ORIENTADOR",
    "ID_LATTES",
    "DATA_ATUALIZACAO_LATTES",
]
STUDENT_HEADER = [
    "NIVEL",
    "COD_CURSO",
    "CURSO",
    "MATRICULA",
    "ESTUDANTE",
    "ORIENTADOR",
    "ANO_INGRESSO",
    "ID_LATTES",
    "CPF",
]
FAKE_CPF = "000.000.000-00"
REFERENCE = "2030-01-01"

INSTITUTION = "Universidade Alfa"
INSTITUTION_CONFIG = {"institution": {"official_name": INSTITUTION, "aliases": ["UALFA"]}}
BETA = "Mestrado Beta"
GAMA = "Doutorado Gama"

T1, T2, T3 = "1000000000000001", "1000000000000002", "1000000000000003"
S1, S2 = "2000000000000001", "2000000000000002"
T1_NAME, T2_NAME, T3_NAME = (
    "Docente Sintético Um",
    "Docente Sintética Dois",
    "Docente Sintético Três",
)
S1_NAME, S2_NAME = "Estudante Sintética Um", "Estudante Sintético Dois"


def faculty_row(code: str, name: str, lattes_id: str, updated: str = "") -> list[str]:
    return [code, name, lattes_id, updated]


def student_row(
    level: str,
    course: str,
    enrollment: str,
    name: str,
    advisor: str,
    entry: str,
    lattes_id: str,
    course_code: str = "",
) -> list[str]:
    return [level, course_code, course, enrollment, name, advisor, entry, lattes_id, FAKE_CPF]


@dataclass
class Sup:
    """Orientação: `tag` define o agrupador (CONCLUIDAS/OUTRAS-...-CONCLUIDAS -> concluídas)."""

    tag: str
    basic: dict[str, str] = field(default_factory=dict)
    detail: dict[str, str] = field(default_factory=dict)

    @property
    def concluded(self) -> bool:
        return "CONCLUIDA" in self.tag


def sup(
    tag: str = "ORIENTACAO-EM-ANDAMENTO-DE-MESTRADO",
    *,
    name: str | None = None,
    lattes_id: str | None = None,
    institution: str | None = INSTITUTION,
    course: str | None = BETA,
    year: str | None = "2028",
    role: str | None = "ORIENTADOR_PRINCIPAL",
    nature: str | None = None,
    tipo: str | None = None,
    other_category: str | None = None,
) -> Sup:
    basic = {"TITULO": "Trabalho sintético", "ANO": year, "NATUREZA": nature, "TIPO": tipo}
    detail = {
        "NOME-DO-ORIENTADO": name,
        "NUMERO-ID-ORIENTADO": lattes_id,
        "NOME-INSTITUICAO": institution,
        "NOME-CURSO": course,
        "TIPO-DE-ORIENTACAO": role,
        "TIPO-DE-ORIENTACAO-CONCLUIDA": other_category,
    }
    return Sup(
        tag,
        {k: v for k, v in basic.items() if v is not None},
        {k: v for k, v in detail.items() if v is not None},
    )


@dataclass
class Edu:
    tag: str
    course: str | None = None
    institution: str | None = INSTITUTION
    status: str | None = "CONCLUIDO"
    start: str = ""
    end: str = ""


@dataclass
class Cv:
    lattes_id: str
    name: str
    updated: str | None = "10112029"  # DDMMYYYY; None = atributo ausente
    educations: list[Edu] = field(default_factory=list)
    supervisions: list[Sup] = field(default_factory=list)
    metadata_children: int = 0  # filhos não-orientação nos agrupadores (não contam)


def curriculum_xml(cv: Cv) -> bytes:
    attrs = {"NUMERO-IDENTIFICADOR": cv.lattes_id, "HORA-ATUALIZACAO": "080000"}
    if cv.updated is not None:
        attrs["DATA-ATUALIZACAO"] = cv.updated
    root = ET.Element("CURRICULO-VITAE", attrs)
    general = ET.SubElement(root, "DADOS-GERAIS", {"NOME-COMPLETO": cv.name})
    formation = ET.SubElement(general, "FORMACAO-ACADEMICA-TITULACAO")
    for seq, e in enumerate(cv.educations, start=1):
        a = {
            "SEQUENCIA-FORMACAO": str(seq),
            "NOME-INSTITUICAO": e.institution,
            "NOME-CURSO": e.course,
            "STATUS-DO-CURSO": e.status,
            "ANO-DE-INICIO": e.start,
            "ANO-DE-CONCLUSAO": e.end,
        }
        ET.SubElement(formation, e.tag, {k: v for k, v in a.items() if v is not None})
    concluded = ET.SubElement(ET.SubElement(root, "OUTRA-PRODUCAO"), "ORIENTACOES-CONCLUIDAS")
    ongoing = ET.SubElement(ET.SubElement(root, "DADOS-COMPLEMENTARES"), "ORIENTACOES-EM-ANDAMENTO")
    for seq, s in enumerate(cv.supervisions, start=1):
        item = ET.SubElement(
            concluded if s.concluded else ongoing, s.tag, {"SEQUENCIA-PRODUCAO": str(seq)}
        )
        ET.SubElement(item, f"DADOS-BASICOS-DE-{s.tag}", s.basic)
        detail = ET.SubElement(item, f"DETALHAMENTO-DE-{s.tag}", s.detail)
        # Detalhes aninhados nunca devem ser contados como registros.
        ET.SubElement(detail, "ORIENTACAO-EM-ANDAMENTO-DE-MESTRADO-ANINHADA", {"X": "1"})
        ET.SubElement(item, "PALAVRAS-CHAVE", {"PALAVRA-CHAVE-1": "sintético"})
    for i in range(cv.metadata_children):
        ET.SubElement(ongoing, "INFORMACAO-ADICIONAL", {"N": str(i)})
    return ET.tostring(root, encoding="UTF-8", xml_declaration=True)


def write_inc02_dataset(
    data_dir: Path,
    faculty: list[list[str]],
    students: list[list[str]],
    curricula: list[Cv],
    *,
    institution: dict | None = INSTITUTION_CONFIG,
    faculty_header: list[str] | None = None,
    student_header: list[str] | None = None,
) -> None:
    input_dir = data_dir / "input"
    xml_dir = input_dir / "curriculos"
    xml_dir.mkdir(parents=True, exist_ok=True)
    for sub in ("storage", "exports", "logs"):
        (data_dir / sub).mkdir(parents=True, exist_ok=True)
    (input_dir / "lista-de-orientadores.csv").write_bytes(
        csv_bytes(faculty_header or FACULTY_HEADER, faculty)
    )
    (input_dir / "estudantes.csv").write_bytes(
        csv_bytes(student_header or STUDENT_HEADER, students)
    )
    for cv in curricula:
        (xml_dir / f"{cv.lattes_id}.xml").write_bytes(curriculum_xml(cv))
    if institution is not None:
        (input_dir / "instituicao.json").write_text(json.dumps(institution), "utf-8")


# --- Fixture mínima integrada (exemplo normativo do §9) ---------------------------------------


def normative_faculty() -> list[list[str]]:
    return [
        faculty_row("T1", T1_NAME, T1, "10/11/2029"),
        faculty_row("T2", T2_NAME, T2, "01/01/2029"),  # diverge do XML (10/11/2029)
        faculty_row("T3", T3_NAME, T3, ""),
    ]


def normative_students() -> list[list[str]]:
    return [
        student_row("Mestrado Profissional", BETA, "M-0001", S1_NAME, T1_NAME, "2027", S1),
        student_row("Doutorado", GAMA, "D-0001", S1_NAME, T1_NAME, "2029", S1),
        student_row("Mestrado Profissional", BETA, "M-0002", S2_NAME, "", "2027", S2),
    ]


def normative_curricula(t2_role: str | None = "CO_ORIENTADOR") -> list[Cv]:
    t1_sup = sup(name=S1_NAME, lattes_id=S1)
    return [
        Cv(T1, T1_NAME, supervisions=[t1_sup, sup(name=S1_NAME, lattes_id=S1)]),
        Cv(T2, T2_NAME, supervisions=[sup(name=S1_NAME, lattes_id=S1, role=t2_role)]),
        Cv(T3, T3_NAME, supervisions=[sup(name=S1_NAME, lattes_id=None)]),
        Cv(
            S1,
            S1_NAME,
            educations=[
                Edu("MESTRADO-PROFISSIONALIZANTE", BETA, start="2027", end="2029"),
                Edu("DOUTORADO", GAMA, status="EM_ANDAMENTO", start="2029"),
            ],
        ),
    ]


def write_normative(data_dir: Path, **kwargs) -> None:
    write_inc02_dataset(
        data_dir,
        normative_faculty(),
        normative_students(),
        kwargs.pop("curricula", None) or normative_curricula(),
        **kwargs,
    )


if __name__ == "__main__":  # gera o conjunto normativo para smoke test em containers
    import sys

    target = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("synthetic-inc02")
    write_normative(target)
    print(f"Conjunto sintético INC-02 gerado em {target}")
