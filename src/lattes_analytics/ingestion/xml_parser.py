"""Extração de um currículo Lattes (um XML por vez) com defusedxml.

Somente campos necessários aos módulos previstos são extraídos. ISSN e ISBN não são lidos.
DOI (INC-03) é preservado como valor original e normalizado apenas sintaticamente; Qualis só é
registrado se existir atributo explícito na fonte. Valores ausentes ficam None; nada é inferido.
INC-04: país de instituição somente quando o próprio currículo o declara (INFORMACAO-ADICIONAL-
INSTITUICAO, por código local); atividades da atuação profissional preservadas por categoria.
INC-05: áreas do conhecimento somente quando declaradas na própria formação (AREAS-DO-CONHECIMENTO)
ou no registro do curso pelo código local (INFORMACAO-ADICIONAL-CURSO); instituições parceiras da
formação (ex.: sanduíche, cotutela) por atributos CODIGO/NOME-INSTITUICAO-*; áreas de atuação
gerais do currículo (DADOS-GERAIS/AREAS-DE-ATUACAO) em registro próprio, nunca copiadas para a
formação.
"""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from defusedxml import DefusedXmlException
from defusedxml.ElementTree import fromstring

from lattes_analytics.ingestion.ids import normalize_doi
from lattes_analytics.ingestion.text import REPLACEMENT_CHAR, clean, normalize_text

ROOT_TAG = "CURRICULO-VITAE"

Record = dict[str, Any]


class XmlParseError(Exception):
    """XML ilegível, malformado ou bloqueado por política de segurança."""

    def __init__(self, category: str, message: str) -> None:
        super().__init__(message)
        self.category = category


# --- Categorias de produção (ocorrências brutas) -------------------------------------------


@dataclass(frozen=True)
class ProductionCategory:
    tag: str
    group: str  # bibliographic | technical | artistic
    status: str | None = None  # published | accepted
    vehicle: tuple[str, ...] = ()
    vehicle_type: str | None = None
    has_event: bool = False


PRODUCTION_CATEGORIES: tuple[ProductionCategory, ...] = (
    ProductionCategory(
        "ARTIGO-PUBLICADO",
        "bibliographic",
        "published",
        ("TITULO-DO-PERIODICO-OU-REVISTA",),
        "periodico",
    ),
    ProductionCategory(
        "ARTIGO-ACEITO-PARA-PUBLICACAO",
        "bibliographic",
        "accepted",
        ("TITULO-DO-PERIODICO-OU-REVISTA",),
        "periodico",
    ),
    ProductionCategory(
        "TRABALHO-EM-EVENTOS",
        "bibliographic",
        "published",
        ("TITULO-DOS-ANAIS-OU-PROCEEDINGS", "NOME-DO-EVENTO"),
        "evento",
        has_event=True,
    ),
    ProductionCategory(
        "LIVRO-PUBLICADO-OU-ORGANIZADO",
        "bibliographic",
        "published",
        ("NOME-DA-EDITORA",),
        "editora",
    ),
    ProductionCategory(
        "CAPITULO-DE-LIVRO-PUBLICADO", "bibliographic", "published", ("TITULO-DO-LIVRO",), "livro"
    ),
    ProductionCategory(
        "TEXTO-EM-JORNAL-OU-REVISTA",
        "bibliographic",
        "published",
        ("TITULO-DO-JORNAL-OU-REVISTA",),
        "jornal_revista",
    ),
    ProductionCategory(
        "OUTRA-PRODUCAO-BIBLIOGRAFICA",
        "bibliographic",
        "published",
        ("NOME-DA-EDITORA",),
        "editora",
    ),
    ProductionCategory("SOFTWARE", "technical"),
    ProductionCategory("PATENTE", "technical"),
    ProductionCategory("PRODUTO-TECNOLOGICO", "technical"),
    ProductionCategory("PROCESSOS-OU-TECNICAS", "technical"),
    ProductionCategory("TRABALHO-TECNICO", "technical"),
    ProductionCategory(
        "APRESENTACAO-DE-TRABALHO", "technical", None, ("NOME-DO-EVENTO",), "evento", has_event=True
    ),
    ProductionCategory("RELATORIO-DE-PESQUISA", "technical"),
    ProductionCategory("DESENVOLVIMENTO-DE-MATERIAL-DIDATICO-OU-INSTRUCIONAL", "technical"),
)
KNOWN_PRODUCTION_TAGS = frozenset(c.tag for c in PRODUCTION_CATEGORIES)

# INC-03: demais itens de produção (categoria = tag original) encontrados sob os agrupadores
# de produção. Um item é qualquer elemento com filho DADOS-BASICOS*. Organização de evento
# permanece em participações/eventos (INC-04), não em produção.
PRODUCTION_CONTAINERS: tuple[tuple[tuple[str, ...], str], ...] = (
    (("PRODUCAO-BIBLIOGRAFICA",), "bibliographic"),
    (("PRODUCAO-TECNICA",), "technical"),
    (("OUTRA-PRODUCAO", "PRODUCAO-ARTISTICA-CULTURAL"), "artistic"),
)

# --- Formação (FORMACAO-ACADEMICA-TITULACAO): todos os filhos são preservados por nível -----

EDUCATION_LEVELS = (
    "ENSINO-FUNDAMENTAL-PRIMEIRO-GRAU",
    "ENSINO-MEDIO-SEGUNDO-GRAU",
    "CURSO-TECNICO-PROFISSIONALIZANTE",
    "GRADUACAO",
    "APERFEICOAMENTO",
    "ESPECIALIZACAO",
    "MESTRADO",
    "MESTRADO-PROFISSIONALIZANTE",
    "DOUTORADO",
    "RESIDENCIA-MEDICA",
    "LIVRE-DOCENCIA",
    "POS-DOUTORADO",
)

# --- Orientações (INC-02, BF-04 §5.1) ---------------------------------------------------------

# Agrupadores: caminho exato a partir de CURRICULO-VITAE -> situação determinada pelo agrupador.
SUPERVISION_CONTAINERS: tuple[tuple[str, str, str], ...] = (
    ("DADOS-COMPLEMENTARES", "ORIENTACOES-EM-ANDAMENTO", "EM_ANDAMENTO"),
    ("OUTRA-PRODUCAO", "ORIENTACOES-CONCLUIDAS", "CONCLUIDA"),
)
SUPERVISION_PREFIXES = ("ORIENTACAO-EM-ANDAMENTO-DE-", "ORIENTACOES-CONCLUIDAS-PARA-")
SUPERVISION_OTHER_TAGS = ("OUTRAS-ORIENTACOES-EM-ANDAMENTO", "OUTRAS-ORIENTACOES-CONCLUIDAS")
SUPERVISION_SUFFIXES = {
    "MESTRADO": "MESTRADO",
    "DOUTORADO": "DOUTORADO",
    "POS-DOUTORADO": "POS-DOUTORADO",
    "GRADUACAO": "GRADUACAO",
    "INICIACAO-CIENTIFICA": "INICIACAO-CIENTIFICA",
    "APERFEICOAMENTO-ESPECIALIZACAO": "APERFEICOAMENTO-ESPECIALIZACAO",
}
SUPERVISION_GROUPS = (*dict.fromkeys(SUPERVISION_SUFFIXES.values()), "OUTRA", "DESCONHECIDA")
# NATUREZA/TIPO reconhecidos (texto normalizado) -> categoria de detalhamento.
_NATURE_DETAIL = {
    "trabalho de conclusao de curso graduacao": "GRADUACAO",
    "iniciacao cientifica": "INICIACAO-CIENTIFICA",
    "monografia de conclusao de curso aperfeicoamento e especializacao": (
        "APERFEICOAMENTO-ESPECIALIZACAO"
    ),
    "dissertacao de mestrado": "MESTRADO",
    "tese de doutorado": "DOUTORADO",
    "supervisao de pos doutorado": "POS-DOUTORADO",
    "orientacao de outra natureza": "OUTRA",
}
_MODALITY = {
    "academico": "ACADEMICO",
    "profissionalizante": "PROFISSIONAL",
    "profissional": "PROFISSIONAL",
}
_ROLE = {
    "orientador principal": "ORIENTADOR",
    "orientador": "ORIENTADOR",
    "orientadora": "ORIENTADOR",
    "orientador a": "ORIENTADOR",
    "co orientador": "COORIENTADOR",
    "coorientador": "COORIENTADOR",
    "co orientadora": "COORIENTADOR",
    "coorientadora": "COORIENTADOR",
    "co orientador a": "COORIENTADOR",
}
# Campo lógico -> aliases (atributos de DADOS-BASICOS* e DETALHAMENTO* filhos diretos).
SUPERVISION_ALIASES: dict[str, tuple[str, ...]] = {
    "supervisee_name": ("NOME-DO-ORIENTADO", "NOME-DO-ORIENTANDO"),
    "supervisee_lattes_id_declared": ("NUMERO-ID-ORIENTADO", "NUMERO-ID-ORIENTANDO"),
    "institution_name": ("NOME-INSTITUICAO", "NOME-DA-INSTITUICAO"),
    "institution_code": ("CODIGO-INSTITUICAO",),
    "course_name": ("NOME-CURSO", "NOME-DO-CURSO"),
    "course_code": ("CODIGO-CURSO",),
    "title": ("TITULO", "TITULO-DO-TRABALHO"),
    "year": ("ANO",),
    "nature": ("NATUREZA",),
    "supervision_type": ("TIPO",),
    "advisor_role": ("TIPO-DE-ORIENTACAO",),
    "other_category_raw": ("TIPO-DE-ORIENTACAO-CONCLUIDA",),
    "scholarship_raw": ("FLAG-BOLSA",),
    "agency": ("NOME-DA-AGENCIA", "NOME-AGENCIA"),
}

# --- Participação/organização de eventos (categorias mantidas separadas, RN-11) ---------------

EVENT_PARTICIPATION_TAGS = (
    "PARTICIPACAO-EM-CONGRESSO",
    "PARTICIPACAO-EM-SEMINARIO",
    "PARTICIPACAO-EM-SIMPOSIO",
    "PARTICIPACAO-EM-OFICINA",
    "PARTICIPACAO-EM-ENCONTRO",
    "PARTICIPACAO-EM-FEIRA",
    "PARTICIPACAO-EM-EXPOSICAO",
    "PARTICIPACAO-EM-OLIMPIADA",
    "OUTRAS-PARTICIPACOES-EM-EVENTOS-CONGRESSOS",
    "ORGANIZACAO-DE-EVENTO",
)
_NOT_PRODUCTION = frozenset(EVENT_PARTICIPATION_TAGS)


@dataclass
class ParsedCurriculum:
    lattes_id: str | None
    updated_at: str | None
    updated_raw: str | None
    citation_names: str | None
    education: list[Record] = field(default_factory=list)
    professional: list[Record] = field(default_factory=list)
    publications: list[Record] = field(default_factory=list)
    projects: list[Record] = field(default_factory=list)
    supervisions: list[Record] = field(default_factory=list)
    event_participations: list[Record] = field(default_factory=list)
    professional_tasks: list[Record] = field(default_factory=list)
    research_areas: list[Record] = field(default_factory=list)
    replacement_char_count: int = 0
    ignored_supervision_children: int = 0
    section_counts: dict[str, int] = field(default_factory=dict)


# --- Utilitários -----------------------------------------------------------------------------


def to_int(value: str | None) -> int | None:
    value = clean(value)
    return int(value) if value is not None and value.isascii() and value.isdigit() else None


def to_flag(value: str | None) -> int | None:
    """SIM/NAO -> 1/0; qualquer outro valor (incluindo vazio) -> desconhecido (None)."""
    normalized = normalize_text(value)
    if normalized == "sim":
        return 1
    if normalized in {"nao", "n"}:
        return 0
    return None


def _first(attrs: dict[str, str], *names: str) -> str | None:
    for name in names:
        value = clean(attrs.get(name))
        if value is not None:
            return value
    return None


def _first_prefixed(attrs: dict[str, str], prefix: str) -> str | None:
    for name, value in attrs.items():
        if name.startswith(prefix) and not name.endswith("-INGLES"):
            cleaned = clean(value)
            if cleaned is not None:
                return cleaned
    return None


def _children_attrs(elem: ET.Element, prefix: str) -> dict[str, str]:
    merged: dict[str, str] = {}
    for child in elem:
        if child.tag.startswith(prefix):
            merged.update(child.attrib)
    return merged


def _ref(tag: str, ordinal: int, seq: str | None) -> str:
    return f"{tag}#{ordinal}" + (f"[seq={seq}]" if seq else "")


def _parse_update(date_raw: str | None, time_raw: str | None) -> tuple[str | None, str | None]:
    date_raw, time_raw = clean(date_raw), clean(time_raw)
    if date_raw is None:
        return None, None
    raw = f"{date_raw} {time_raw}" if time_raw else date_raw
    try:
        if time_raw:
            parsed = datetime.strptime(f"{date_raw}{time_raw}", "%d%m%Y%H%M%S")
            return parsed.isoformat(), raw
        return datetime.strptime(date_raw, "%d%m%Y").date().isoformat(), raw
    except ValueError:
        return None, raw


def _count_replacement_chars(root: ET.Element) -> int:
    total = 0
    for elem in root.iter():
        for value in elem.attrib.values():
            total += value.count(REPLACEMENT_CHAR)
        if elem.text:
            total += elem.text.count(REPLACEMENT_CHAR)
    return total


# --- Extração por seção ----------------------------------------------------------------------


def _institution_countries(root: ET.Element) -> dict[str, str]:
    """Código local da instituição -> país declarado no próprio currículo (nome ou sigla).

    Nunca deduzido de nome, cidade ou domínio: sem declaração explícita, o país fica ausente.
    """
    countries: dict[str, str] = {}
    for elem in root.iter("INFORMACAO-ADICIONAL-INSTITUICAO"):
        code = _first(elem.attrib, "CODIGO-INSTITUICAO")
        country = _first(elem.attrib, "NOME-PAIS-INSTITUICAO", "SIGLA-PAIS-INSTITUICAO")
        if code and country:
            countries.setdefault(code, country)
    return countries


_AREA_FIELDS = (
    ("major_area", "NOME-GRANDE-AREA-DO-CONHECIMENTO"),
    ("area", "NOME-DA-AREA-DO-CONHECIMENTO"),
    ("subarea", "NOME-DA-SUB-AREA-DO-CONHECIMENTO"),
    ("specialty", "NOME-DA-ESPECIALIDADE"),
)


def _area(attrs: dict[str, str]) -> dict[str, str | None] | None:
    """Área declarada (grande área/área/subárea/especialidade); None se nada informado."""
    values = {key: clean(attrs.get(name)) for key, name in _AREA_FIELDS}
    return values if values["major_area"] or values["area"] else None


def _declared_areas(elem: ET.Element) -> list[dict[str, str | None]]:
    areas = []
    for container in elem.findall("AREAS-DO-CONHECIMENTO"):
        for child in container:
            area = _area(child.attrib)
            if area is not None and area not in areas:
                areas.append(area)
    return areas


def _course_areas(root: ET.Element) -> dict[str, list[dict[str, str | None]]]:
    """Código local do curso -> área declarada no registro do curso (INFORMACAO-ADICIONAL-CURSO)."""
    areas: dict[str, list[dict[str, str | None]]] = {}
    for elem in root.iter("INFORMACAO-ADICIONAL-CURSO"):
        code = _first(elem.attrib, "CODIGO-CURSO")
        area = _area(elem.attrib)
        if code and area is not None:
            areas.setdefault(code, [area])
    return areas


def _partner_institutions(attrs: dict[str, str], countries: dict[str, str]) -> list[Record]:
    """Instituições adicionais declaradas na formação (CODIGO/NOME-INSTITUICAO-<sufixo>)."""
    partners: list[Record] = []
    suffixes = {
        name.split("INSTITUICAO-", 1)[1]
        for name in attrs
        if name.startswith(("CODIGO-INSTITUICAO-", "NOME-INSTITUICAO-"))
        and not name.endswith("-INGLES")
    }
    for suffix in sorted(suffixes):
        code = clean(attrs.get(f"CODIGO-INSTITUICAO-{suffix}"))
        name = clean(attrs.get(f"NOME-INSTITUICAO-{suffix}"))
        if code or name:
            partners.append(
                {"role": suffix, "name": name, "code": code, "country": countries.get(code or "")}
            )
    return partners


def _research_areas(root: ET.Element) -> list[Record]:
    records: list[Record] = []
    for container in root.iter("AREAS-DE-ATUACAO"):
        for ordinal, elem in enumerate(container, start=1):
            area = _area(elem.attrib)
            if area is None:
                continue
            seq = clean(elem.attrib.get("SEQUENCIA-AREA-DE-ATUACAO"))
            records.append({**area, "xml_ref": _ref(elem.tag, ordinal, seq)})
    return records


def _education(
    root: ET.Element,
    countries: dict[str, str],
    course_areas: dict[str, list[dict[str, str | None]]] | None = None,
) -> list[Record]:
    records: list[Record] = []
    course_areas = course_areas or {}
    for container in root.iter("FORMACAO-ACADEMICA-TITULACAO"):
        for ordinal, elem in enumerate(container, start=1):
            a = elem.attrib
            seq = clean(a.get("SEQUENCIA-FORMACAO"))
            areas, area_source = _declared_areas(elem), "FORMACAO"
            if not areas and course_areas.get(_first(a, "CODIGO-CURSO") or ""):
                areas, area_source = course_areas[_first(a, "CODIGO-CURSO") or ""], "CURSO"
            partners = _partner_institutions(a, countries)
            type_raw = next(
                (clean(v) for k, v in a.items() if k.startswith("TIPO-") and clean(v)), None
            )
            records.append(
                {
                    "areas": json.dumps(areas, ensure_ascii=False) if areas else None,
                    "area_source": area_source if areas else None,
                    "partner_institutions": json.dumps(partners, ensure_ascii=False)
                    if partners
                    else None,
                    "type_raw": type_raw,
                    "level": elem.tag,
                    "institution_name": _first(a, "NOME-INSTITUICAO"),
                    "institution_code_local": _first(a, "CODIGO-INSTITUICAO"),
                    "institution_country": countries.get(_first(a, "CODIGO-INSTITUICAO") or ""),
                    "course_name": _first(a, "NOME-CURSO"),
                    "course_code": _first(a, "CODIGO-CURSO"),
                    "start_year": to_int(a.get("ANO-DE-INICIO")),
                    "end_year": to_int(a.get("ANO-DE-CONCLUSAO")),
                    "degree_year": to_int(a.get("ANO-DE-OBTENCAO-DO-TITULO")),
                    "title": _first(
                        a,
                        "TITULO-DA-DISSERTACAO-TESE",
                        "TITULO-DO-TRABALHO-DE-CONCLUSAO-DE-CURSO",
                        "TITULO-DO-TRABALHO",
                    ),
                    "status": _first(a, "STATUS-DO-CURSO", "STATUS-DO-ESTAGIO"),
                    "scholarship": to_flag(a.get("FLAG-BOLSA")),
                    "agency": _first(a, "NOME-AGENCIA"),
                    "advisor_name": _first(a, "NOME-COMPLETO-DO-ORIENTADOR", "NOME-DO-ORIENTADOR"),
                    "advisor_lattes_id": _first(a, "NUMERO-ID-ORIENTADOR"),
                    "xml_ref": _ref(elem.tag, ordinal, seq),
                }
            )
    return records


def _is_task_container(tag: str) -> bool:
    # Participação em projeto é tratada como projeto (INC-03), não como atividade.
    return tag.startswith(("ATIVIDADES-", "OUTRAS-ATIVIDADES-")) and tag != (
        "ATIVIDADES-DE-PARTICIPACAO-EM-PROJETO"
    )


def _tasks(atuacao: ET.Element, activity_ref: str) -> list[Record]:
    """Atividades associadas à atuação (ensino, pesquisa, direção...): categoria = agrupador."""
    records: list[Record] = []
    for container in atuacao:
        if not _is_task_container(container.tag):
            continue
        for ordinal, elem in enumerate(container, start=1):
            a = elem.attrib
            records.append(
                {
                    "activity_ref": activity_ref,
                    "category": container.tag,
                    "description": _first(
                        a,
                        "CARGO-OU-FUNCAO",
                        "ATIVIDADE-DE-EXTENSAO-REALIZADA",
                        "SERVICO-REALIZADO",
                        "ATIVIDADE-REALIZADA",
                        "ESPECIFICACAO",
                        "TIPO-ENSINO",
                    ),
                    "unit": _first(a, "NOME-ORGAO", "NOME-UNIDADE"),
                    "start_year": to_int(a.get("ANO-INICIO")),
                    "end_year": to_int(a.get("ANO-FIM")),
                    "period_flag": _first(a, "FLAG-PERIODO"),
                    "xml_ref": f"{activity_ref}/{container.tag}/"
                    + _ref(elem.tag, ordinal, clean(a.get("SEQUENCIA-ATIVIDADE"))),
                }
            )
    return records


def _professional_and_projects(
    root: ET.Element, countries: dict[str, str]
) -> tuple[list[Record], list[Record], list[Record]]:
    activities: list[Record] = []
    projects: list[Record] = []
    tasks: list[Record] = []
    project_ordinal = 0
    for a_ord, atuacao in enumerate(root.iter("ATUACAO-PROFISSIONAL"), start=1):
        at = atuacao.attrib
        activity_ref = _ref("ATUACAO-PROFISSIONAL", a_ord, clean(at.get("SEQUENCIA-ATIVIDADE")))
        institution = _first(at, "NOME-INSTITUICAO")
        institution_code = _first(at, "CODIGO-INSTITUICAO")
        country = countries.get(institution_code or "")
        tasks.extend(_tasks(atuacao, activity_ref))
        for v_ord, vinculo in enumerate(atuacao.iter("VINCULOS"), start=1):
            v = vinculo.attrib
            activities.append(
                {
                    "institution_name": institution,
                    "institution_code_local": institution_code,
                    "institution_country": country,
                    "activity_ref": activity_ref,
                    "position": _first(v, "ENQUADRAMENTO-FUNCIONAL"),
                    "position_other": _first(v, "OUTRO-ENQUADRAMENTO-FUNCIONAL-INFORMADO"),
                    "employment_type": _first(v, "TIPO-DE-VINCULO"),
                    "employment_type_other": _first(v, "OUTRO-VINCULO-INFORMADO"),
                    "is_employment": to_flag(v.get("FLAG-VINCULO-EMPREGATICIO")),
                    "exclusive_dedication": to_flag(v.get("FLAG-DEDICACAO-EXCLUSIVA")),
                    "weekly_hours": _first(v, "CARGA-HORARIA-SEMANAL"),
                    "start_year": to_int(v.get("ANO-INICIO")),
                    "start_month": to_int(v.get("MES-INICIO")),
                    "end_year": to_int(v.get("ANO-FIM")),
                    "end_month": to_int(v.get("MES-FIM")),
                    "other_info": _first(v, "OUTRAS-INFORMACOES"),
                    # Indicador explícito de continuidade (ATUAL/ANTERIOR), se houver na fonte.
                    "period_flag": _first(v, "FLAG-PERIODO"),
                    "xml_ref": f"{activity_ref}/"
                    + _ref("VINCULOS", v_ord, clean(v.get("SEQUENCIA-HISTORICO"))),
                }
            )
        for participation in atuacao.iter("PARTICIPACAO-EM-PROJETO"):
            p = participation.attrib
            for project in participation.iter("PROJETO-DE-PESQUISA"):
                project_ordinal += 1
                record = _project(project, p, institution, project_ordinal, activity_ref)
                record["institution_country"] = country
                for funder in record["funders"]:
                    funder["institution_country"] = countries.get(
                        funder["institution_code_local"] or ""
                    )
                projects.append(record)
    return activities, projects, tasks


def _project(
    project: ET.Element,
    participation: dict[str, str],
    institution: str | None,
    ordinal: int,
    activity_ref: str,
) -> Record:
    a = project.attrib
    seq = clean(a.get("SEQUENCIA-PROJETO"))
    members: list[Record] = []
    funders: list[Record] = []
    team_sections = list(project.iter("EQUIPE-DO-PROJETO"))
    funder_sections = list(project.iter("FINANCIADORES-DO-PROJETO"))
    for m_ord, member in enumerate(project.iter("INTEGRANTES-DO-PROJETO"), start=1):
        m = member.attrib
        members.append(
            {
                "declared_name": _first(m, "NOME-COMPLETO"),
                "citation_name": _first(m, "NOME-PARA-CITACAO"),
                "member_order": to_int(m.get("ORDEM-DE-INTEGRACAO")) or m_ord,
                "is_responsible": to_flag(m.get("FLAG-RESPONSAVEL")),
                "declared_lattes_id": _first(m, "NRO-ID-CNPQ"),
            }
        )
    for f_ord, funder in enumerate(project.iter("FINANCIADOR-DO-PROJETO"), start=1):
        f = funder.attrib
        funders.append(
            {
                "institution_name": _first(f, "NOME-INSTITUICAO"),
                "institution_code_local": _first(f, "CODIGO-INSTITUICAO"),
                "funding_nature": _first(f, "NATUREZA"),
                "xml_ref": _ref(
                    "FINANCIADOR-DO-PROJETO", f_ord, clean(f.get("SEQUENCIA-FINANCIADOR"))
                ),
            }
        )
    title = _first(a, "NOME-DO-PROJETO")
    return {
        "title": title,
        "title_normalized": normalize_text(title) or None,
        "nature": _first(a, "NATUREZA"),
        "start_year": to_int(a.get("ANO-INICIO")),
        "end_year": to_int(a.get("ANO-FIM")),
        "situation": _first(a, "SITUACAO"),
        "has_funders_section": int(bool(funder_sections)),
        "has_team_section": int(bool(team_sections)),
        "institution_name": institution,
        "participation_start_year": to_int(participation.get("ANO-INICIO")),
        "participation_start_month": to_int(participation.get("MES-INICIO")),
        "participation_end_year": to_int(participation.get("ANO-FIM")),
        "participation_end_month": to_int(participation.get("MES-FIM")),
        "xml_ref": f"{activity_ref}/" + _ref("PROJETO-DE-PESQUISA", ordinal, seq),
        "sequence": seq,
        "members": members,
        "funders": funders,
    }


def _authors(elem: ET.Element) -> list[Record]:
    authors: list[Record] = []
    for ordinal, author in enumerate(elem.iter("AUTORES"), start=1):
        a = author.attrib
        authors.append(
            {
                "declared_name": _first(a, "NOME-COMPLETO-DO-AUTOR"),
                "citation_name": _first(a, "NOME-PARA-CITACAO"),
                "author_order": to_int(a.get("ORDEM-DE-AUTORIA")) or ordinal,
                "declared_lattes_id": _first(a, "NRO-ID-CNPQ"),
            }
        )
    return authors


def _qualis(attrs: dict[str, str]) -> tuple[str | None, str | None]:
    """Somente atributo explícito com 'QUALIS' no nome: (valor original, nome do atributo)."""
    for name in sorted(attrs):
        if "QUALIS" in name.upper():
            value = clean(attrs[name])
            if value is not None:
                return value, name
    return None, None


def _production_record(elem: ET.Element, cat: ProductionCategory, ordinal: int) -> Record:
    basic = _children_attrs(elem, "DADOS-BASICOS")
    detail = _children_attrs(elem, "DETALHAMENTO")
    seq = clean(elem.attrib.get("SEQUENCIA-PRODUCAO"))
    title = _first_prefixed(basic, "TITULO")
    doi_raw = _first(basic, "DOI") or _first(detail, "DOI")
    qualis_raw, qualis_context = _qualis({**detail, **basic})
    return {
        "category": cat.tag,
        "category_group": cat.group,
        "nature": _first(basic, "NATUREZA"),
        "title": title,
        "title_normalized": normalize_text(title) or None,
        "year": to_int(_first_prefixed(basic, "ANO")),
        "vehicle": _first(detail, *cat.vehicle) if cat.vehicle else None,
        "vehicle_type": cat.vehicle_type,
        "publisher": _first(detail, "NOME-DA-EDITORA"),
        "country": _first_prefixed(basic, "PAIS"),
        "language": _first(basic, "IDIOMA"),
        "publication_status": cat.status,
        "media": _first(basic, "MEIO-DE-DIVULGACAO"),
        "event_name": _first(detail, "NOME-DO-EVENTO") if cat.has_event else None,
        "event_city": _first(detail, "CIDADE-DO-EVENTO", "CIDADE-DA-APRESENTACAO")
        if cat.has_event
        else None,
        "event_year": to_int(_first(detail, "ANO-DE-REALIZACAO")) if cat.has_event else None,
        "event_classification": _first(detail, "CLASSIFICACAO-DO-EVENTO")
        if cat.has_event
        else None,
        "doi_raw": doi_raw,
        "doi": normalize_doi(doi_raw),
        "qualis_raw": qualis_raw,
        "qualis_context": qualis_context,
        "xml_ref": _ref(cat.tag, ordinal, seq),
        "sequence": seq,
        "authors": _authors(elem),
    }


def _is_item(elem: ET.Element) -> bool:
    return any(child.tag.startswith("DADOS-BASICOS") for child in elem)


def _unmapped_items(container: ET.Element, found: list[ET.Element]) -> None:
    """Itens de produção com tag não mapeada; não desce em itens já reconhecidos."""
    for child in container:
        if child.tag in KNOWN_PRODUCTION_TAGS or child.tag in _NOT_PRODUCTION:
            continue
        if _is_item(child):
            found.append(child)
        else:
            _unmapped_items(child, found)


def _publications(root: ET.Element) -> list[Record]:
    records: list[Record] = []
    for cat in PRODUCTION_CATEGORIES:
        for ordinal, elem in enumerate(root.iter(cat.tag), start=1):
            records.append(_production_record(elem, cat, ordinal))
    ordinals: dict[str, int] = defaultdict(int)
    for path, group in PRODUCTION_CONTAINERS:
        containers = [root]
        for tag in path:
            containers = [c for parent in containers for c in parent.findall(tag)]
        found: list[ET.Element] = []
        for container in containers:
            _unmapped_items(container, found)
        for elem in found:
            ordinals[elem.tag] += 1
            generic = ProductionCategory(elem.tag, group)
            records.append(_production_record(elem, generic, ordinals[elem.tag]))
    return records


def supervision_level(tag: str) -> str:
    """Categoria derivada da tag; prefixos e tags OUTRAS-* mapeados explicitamente."""
    if tag in SUPERVISION_OTHER_TAGS:
        return "OUTRA"
    for prefix in SUPERVISION_PREFIXES:
        if tag.startswith(prefix):
            return SUPERVISION_SUFFIXES.get(tag[len(prefix) :], "DESCONHECIDA")
    return "DESCONHECIDA"


def is_supervision_tag(tag: str) -> bool:
    """Filhos de agrupador que representam orientação (inclusive categoria desconhecida)."""
    return tag.startswith(("ORIENTACAO-", "ORIENTACOES-", "OUTRAS-ORIENTACOES-"))


def normalize_role(raw: str | None) -> str:
    """Somente valores explícitos e inequívocos; o restante é DESCONHECIDO."""
    return _ROLE.get(normalize_text(raw), "DESCONHECIDO")


def _aliased(sources: list[dict[str, str]], names: tuple[str, ...]) -> tuple[str | None, bool]:
    """Primeiro valor preenchido; conflito quando aliases preenchidos divergem normalizados."""
    values = [v for attrs in sources for n in names if (v := clean(attrs.get(n))) is not None]
    if not values:
        return None, False
    if len({normalize_text(v) or v for v in values}) > 1:
        return None, True
    return values[0], False


def _supervision_record(elem: ET.Element, situation: str, ordinal: int) -> Record:
    sources = [
        dict(child.attrib)
        for child in elem
        if child.tag.startswith(("DADOS-BASICOS", "DETALHAMENTO"))
    ]
    fields: dict[str, Any] = {}
    conflicts: list[str] = []
    for name, aliases in SUPERVISION_ALIASES.items():
        value, conflict = _aliased(sources, aliases)
        fields[name] = value
        if conflict:
            conflicts.append(name)
    level = supervision_level(elem.tag)
    detail = _NATURE_DETAIL.get(normalize_text(fields["nature"])) or _NATURE_DETAIL.get(
        normalize_text(fields["supervision_type"])
    )
    effective = detail if level in {"OUTRA", "DESCONHECIDA"} and detail else level
    seq = clean(elem.attrib.get("SEQUENCIA-PRODUCAO"))
    year = to_int(fields.pop("year"))
    scholarship = to_flag(fields.pop("scholarship_raw"))
    return {
        **fields,
        "category": elem.tag,
        "level": level,
        "detail_category": detail,
        "category_group": effective,
        "modality": _MODALITY.get(normalize_text(fields["supervision_type"])),
        "situation": situation,
        "year": year,
        "role": normalize_role(fields["advisor_role"]),
        "scholarship": scholarship,
        "field_conflicts": conflicts,
        "xml_ref": _ref(elem.tag, ordinal, seq),
    }


def _supervisions(root: ET.Element) -> tuple[list[Record], int]:
    """Filhos diretos dos agrupadores; retorna (registros, filhos ignorados por não serem
    orientação). Detalhes aninhados nunca são contados como registros."""
    records: list[Record] = []
    ignored = 0
    ordinals: dict[str, int] = defaultdict(int)
    for section, container_tag, situation in SUPERVISION_CONTAINERS:
        for section_elem in root.findall(section):
            for container in section_elem.findall(container_tag):
                for elem in container:
                    if not is_supervision_tag(elem.tag):
                        ignored += 1
                        continue
                    ordinals[elem.tag] += 1
                    record = _supervision_record(elem, situation, ordinals[elem.tag])
                    record["container"] = container_tag
                    record["xml_ref"] = f"{container_tag}/{record['xml_ref']}"
                    records.append(record)
    return records, ignored


def _event_participations(root: ET.Element) -> list[Record]:
    records: list[Record] = []
    for tag in EVENT_PARTICIPATION_TAGS:
        for ordinal, elem in enumerate(root.iter(tag), start=1):
            basic = _children_attrs(elem, "DADOS-BASICOS")
            detail = _children_attrs(elem, "DETALHAMENTO")
            seq = clean(elem.attrib.get("SEQUENCIA-PRODUCAO"))
            title = _first_prefixed(basic, "TITULO")
            records.append(
                {
                    "category": tag,
                    "event_type": tag,
                    "event_name": _first(detail, "NOME-DO-EVENTO") or title,
                    "year": to_int(_first(basic, "ANO")),
                    "country": _first_prefixed(basic, "PAIS"),
                    "city": _first(detail, "CIDADE-DO-EVENTO", "CIDADE"),
                    "participation_form": _first(basic, "FORMA-PARTICIPACAO"),
                    "participation_type": _first(basic, "TIPO-PARTICIPACAO", "TIPO"),
                    "nature": _first(basic, "NATUREZA"),
                    "title": title,
                    "xml_ref": _ref(tag, ordinal, seq),
                }
            )
    return records


SECTION_TAGS = (
    "ATUACAO-PROFISSIONAL",
    "VINCULOS",
    "PROJETO-DE-PESQUISA",
    "INTEGRANTES-DO-PROJETO",
    "FINANCIADORES-DO-PROJETO",
    "PARTICIPACAO-EM-EVENTOS-CONGRESSOS",
)


def _section_counts(root: ET.Element, tags: Iterable[str]) -> dict[str, int]:
    wanted = set(tags)
    counts = dict.fromkeys(wanted, 0)
    for elem in root.iter():
        if elem.tag in wanted:
            counts[elem.tag] += 1
    return counts


def parse_root(data: bytes) -> ET.Element:
    """Faz o parsing seguro; respeita a codificação declarada no XML (ex.: ISO-8859-1)."""
    try:
        return fromstring(data)
    except DefusedXmlException as exc:
        raise XmlParseError(
            "xml_forbidden_construct", f"Construção XML proibida: {type(exc).__name__}"
        ) from exc
    except ET.ParseError as exc:
        raise XmlParseError("xml_malformed", f"XML malformado (linha {exc.position[0]})") from exc
    except (ValueError, LookupError) as exc:
        raise XmlParseError(
            "xml_encoding", f"Codificação XML não suportada: {type(exc).__name__}"
        ) from exc


def read_identity(root: ET.Element) -> tuple[str | None, str | None, str | None]:
    """Retorna (ID interno bruto, data ISO, data bruta) do elemento raiz."""
    updated_at, updated_raw = _parse_update(
        root.get("DATA-ATUALIZACAO"), root.get("HORA-ATUALIZACAO")
    )
    return clean(root.get("NUMERO-IDENTIFICADOR")), updated_at, updated_raw


def extract_curriculum(root: ET.Element) -> ParsedCurriculum:
    lattes_id, updated_at, updated_raw = read_identity(root)
    general = root.find("DADOS-GERAIS")
    citation = (
        clean(general.get("NOME-EM-CITACOES-BIBLIOGRAFICAS")) if general is not None else None
    )
    countries = _institution_countries(root)
    course_areas = _course_areas(root)
    professional, projects, tasks = _professional_and_projects(root, countries)
    supervisions, ignored = _supervisions(root)
    return ParsedCurriculum(
        lattes_id=lattes_id,
        updated_at=updated_at,
        updated_raw=updated_raw,
        citation_names=citation,
        education=_education(root, countries, course_areas),
        research_areas=_research_areas(root),
        professional=professional,
        professional_tasks=tasks,
        publications=_publications(root),
        projects=projects,
        supervisions=supervisions,
        ignored_supervision_children=ignored,
        event_participations=_event_participations(root),
        replacement_char_count=_count_replacement_chars(root),
        section_counts=_section_counts(root, SECTION_TAGS),
    )
