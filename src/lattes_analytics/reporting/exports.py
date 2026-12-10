"""Exportações CSV e XLSX (INC-05 §10 e §11), sem Pandas.

Cada módulo vira um `Dataset` (indicadores + tabelas completas do recorte, nunca só a página
exibida) a partir da MESMA estrutura usada pela página. Somente campos pertinentes à análise são
exportados. Textos vindos da fonte que poderiam ser interpretados como fórmula são neutralizados:
no CSV recebem apóstrofo inicial; no XLSX são gravados explicitamente como texto.
"""

from __future__ import annotations

import csv
import io
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from fastapi.responses import Response
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from lattes_analytics import __version__
from lattes_analytics.analytics.filters import Filters
from lattes_analytics.analytics.model import Model, Person
from lattes_analytics.web.labels import label

FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")
MAX_COLUMN_WIDTH = 60
_SHEET_FORBIDDEN = re.compile(r"[\[\]:*?/\\]")
CSV_MEDIA_TYPE = "text/csv; charset=utf-8"
XLSX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@dataclass(frozen=True)
class Column:
    header: str
    kind: str = "text"  # text | int | date | id


@dataclass
class Table:
    key: str
    title: str
    columns: list[Column]
    rows: list[list[Any]]
    note: str = ""


@dataclass
class Dataset:
    key: str
    title: str
    meta: list[tuple[str, str]]
    summary: list[tuple[str, Any, str]]  # (indicador, valor, universo: Global/Recorte)
    tables: list[Table] = field(default_factory=list)

    def table(self, key: str | None) -> Table:
        """Tabela pedida (?tabela=) ou a principal (primeira)."""
        return next((t for t in self.tables if t.key == key), self.tables[0])


# --- Utilitários de valores -------------------------------------------------------------------


def safe_text(value: str) -> str:
    """Neutraliza fórmulas em planilhas (CSV): apóstrofo antes de =, +, -, @, TAB e CR."""
    return f"'{value}" if value.startswith(FORMULA_PREFIXES) else value


def profile_label(p: Person) -> str:
    roles = [name for name, flag in (("Docente", p.is_faculty), ("Discente", p.is_student)) if flag]
    return " e ".join(roles) or "Sem perfil"


def _names(persons: Iterable[Person]) -> str:
    return "; ".join(p.name or "(sem nome)" for p in persons)


def _period_text(f: Filters, fields: tuple[str, ...]) -> str:
    if "periodo" not in fields:
        return "Sem recorte temporal (população completa)"
    return f.period_label


_FILTER_TEXT: dict[str, Callable[[Filters, Model], str | None]] = {
    "q": lambda f, m: f"Nome contém “{f.q}”" if f.q else None,
    "perfil": lambda f, m: f"Perfil: {label(f.perfil)}" if f.perfil != "todos" else None,
    "pesquisador": lambda f, m: (
        f"Pesquisador(a): {m.persons[f.pesquisador].name}" if f.pesquisador else None
    ),
    "atualizacao": lambda f, m: f"Atualização: {label(f.atualizacao)}" if f.atualizacao else None,
    "ano": lambda f, m: f"Ingresso: {label(f.ano)}" if f.ano else None,
    "nivel": lambda f, m: f"Nível: {label(f.nivel, 'level')}" if f.nivel else None,
    "situacao": lambda f, m: f"Situação do vínculo: {label(f.situacao)}" if f.situacao else None,
    "orientador": lambda f, m: (
        f"Orientador(a): {m.persons[f.orientador].name}" if f.orientador else None
    ),
    "form_categoria": lambda f, m: (
        f"Formação: {label(f.form_categoria)}" if f.form_categoria else None
    ),
    "form_status": lambda f, m: (
        f"Situação da formação: {label(f.form_status)}" if f.form_status else None
    ),
    "base_ano": lambda f, m: f"Base temporal da formação: {label('base:' + f.base_ano)}",
    "ori_categoria": lambda f, m: (
        f"Orientação: {label(f.ori_categoria)}" if f.ori_categoria else None
    ),
    "ori_situacao": lambda f, m: f"Situação: {label(f.ori_situacao)}" if f.ori_situacao else None,
    "prod_grupo": lambda f, m: f"Tipo: {label(f.prod_grupo)}" if f.prod_grupo else None,
    "prod_categoria": lambda f, m: (
        f"Categoria: {label(f.prod_categoria)}" if f.prod_categoria else None
    ),
    "colab_tipo": lambda f, m: f"Colaboração: {label(f.colab_tipo)}" if f.colab_tipo else None,
    "min_obras": lambda f, m: f"Mín. obras por par: {f.min_obras}" if f.min_obras > 1 else None,
    "matriz": lambda f, m: f"Matriz: {f.matriz} pesquisadores",
    "proj_natureza": lambda f, m: (
        f"Natureza: {label(f.proj_natureza)}" if f.proj_natureza else None
    ),
    "proj_situacao": lambda f, m: (
        f"Situação do projeto: {label(f.proj_situacao)}" if f.proj_situacao else None
    ),
    "financiamento": lambda f, m: (
        f"Financiamento: {label(f.financiamento)}" if f.financiamento else None
    ),
    "instituicao": lambda f, m: f"Instituição: {f.instituicao}" if f.instituicao else None,
    "vinc_tipo": lambda f, m: f"Tipo de vínculo: {label(f.vinc_tipo)}" if f.vinc_tipo else None,
    "vinc_situacao": lambda f, m: (
        f"Situação: {label(f.vinc_situacao)}" if f.vinc_situacao else None
    ),
    "evt_categoria": lambda f, m: (
        f"Categoria: {label(f.evt_categoria)}" if f.evt_categoria else None
    ),
    "evt_forma": lambda f, m: f"Forma: {label(f.evt_forma)}" if f.evt_forma else None,
    "pais": lambda f, m: f"País: {label(f.pais)}" if f.pais else None,
    "intl_natureza": lambda f, m: (
        f"Natureza: {label(f.intl_natureza)}" if f.intl_natureza else None
    ),
    "bolsa": lambda f, m: f"Bolsa: {label(f.bolsa)}" if f.bolsa else None,
}


def describe_filters(f: Filters, fields: tuple[str, ...], model: Model) -> str:
    items = [text for key in fields if key in _FILTER_TEXT if (text := _FILTER_TEXT[key](f, model))]
    return "; ".join(items) or "nenhum (universo completo do módulo)"


# --- Universo e limitações por módulo ---------------------------------------------------------

UNIVERSE = {
    "docentes": "Docentes/orientadores do cadastro institucional (CSV).",
    "estudantes": "Estudantes do cadastro institucional (CSV); vínculos são linhas do CSV.",
    "orientacoes": "Ocorrências de orientação declaradas nos currículos (XML) e relações "
    "institucionais (CSV). Orientandos só são identificados por ID Lattes ou nome único.",
    "formacao": "Formações de graduação em diante (graduação, especialização com MBA, residência "
    "médica, mestrado, mestrado profissional, doutorado com doutorado profissional, "
    "pós-doutorado e livre-docência). Demais categorias excluídas.",
    "producao": "Obras únicas consolidadas (deduplicação conservadora) de pesquisadores "
    "cadastrados. Registros brutos = ocorrências nos currículos.",
    "colaboracao": "Coautoria confirmada em obras únicas entre pesquisadores cadastrados.",
    "projetos": "Projetos consolidados declarados nos currículos; financiamento só se informado.",
    "atuacao": "Vínculos profissionais (ATUACAO-PROFISSIONAL/VINCULOS) e atividades associadas; "
    "vínculos, atividades e pessoas são unidades distintas.",
    "eventos": "Participação e organização de eventos; bancas examinadoras excluídas; trabalhos "
    "publicados em eventos pertencem à produção.",
    "internacionalizacao": "Ocorrências com país explicitamente declarado na fonte, por natureza "
    "da atividade. Ausência de país não indica ausência de atividade internacional.",
    "bolsas": "Bolsas declaradas nas formações elegíveis (registro curricular; não são datas "
    "efetivas de recebimento nem financiamento de projetos).",
}
UNITS = {
    "producao": "Obras únicas (indicadores) e registros brutos (ocorrências) são distintos; "
    "artigo aceito com publicação correspondente é contado pela publicação.",
    "colaboracao": "Pares de pessoas distintas; obras compartilhadas são obras únicas.",
    "projetos": "Projetos únicos (consolidados) e registros brutos são distintos.",
    "atuacao": "Ocorrências de vínculo, ocorrências de atividade e pessoas distintas.",
    "eventos": "Registros de participação/organização e eventos distintos (nome+ano+local).",
}
LIMITATIONS = (
    "Dados curriculares declarados pelos próprios pesquisadores (Lattes); não substituem "
    "registros administrativos oficiais.",
    "Situação curricular não é situação administrativa oficial.",
    "Nenhuma informação é inferida (país, área, setor, Qualis) nem obtida de serviços externos.",
    "Registros sem informação temporal suficiente só entram em 'Toda a trajetória'.",
    "Períodos CAPES são conveniência de seleção; não reproduzem critérios oficiais de avaliação.",
)


def _meta(key: str, title: str, fields: tuple[str, ...], model: Model, f: Filters):
    config = model.config
    institution = config.official_name or "não configurada"
    if config.program_name:
        institution += f" — {config.program_name}"
    return [
        ("Relatório", title),
        ("Instituição/programa", institution),
        ("Data de referência", model.reference.isoformat()),
        ("Período considerado", _period_text(f, fields)),
        ("Filtros aplicados", describe_filters(f, fields, model)),
        ("Universo analítico", UNIVERSE.get(key, "")),
        ("Unidades de contagem", UNITS.get(key, "Ver cabeçalhos de cada tabela.")),
        ("Gerado por", f"Lattes Analytics {__version__} (execução local)"),
    ]


# --- Tabelas por módulo -----------------------------------------------------------------------

ID = Column("ID Lattes", "id")
PERSON = Column("Nome")
PROFILE = Column("Perfil")


def _person_cells(p: Person) -> list[Any]:
    return [p.name, p.lattes_id, profile_label(p)]


def _count_table(
    key: str, title: str, rows: list[dict], first: str, value: str = "count", ns: str = "", **cols
):
    columns = [Column(first), Column("Quantidade", "int")]
    columns += [Column(h, "int") for h in cols.values()]
    data = [
        [label(r["key"], ns), r[value], *(r.get(c, 0) for c in cols)]
        for r in rows
        if not isinstance(r["key"], tuple)
    ]
    return Table(key, title, columns, data)


def _years(rows: list[dict]) -> list[list[Any]]:
    return [[r["key"] if r["key"] != "sem-ano" else "Sem ano", r["count"]] for r in rows]


def _faculty(model: Model, f: Filters, data: dict) -> tuple[list, list[Table]]:
    rows = data["rows"]
    table = Table(
        "docentes",
        "Docentes",
        [
            PERSON,
            ID,
            Column("Maior titulação concluída (Lattes)"),
            Column("Ano de conclusão", "int"),
            Column("Atualização do currículo", "date"),
            Column("Faixa de atualização"),
            Column("Orientandos institucionais (pessoas)", "int"),
            Column("Vínculos orientados", "int"),
            Column("Ocorrências de orientação (carreira)", "int"),
        ],
        [
            [
                r["person"].name,
                r["person"].lattes_id,
                label(r["highest"].category) if r["highest"] else "Não informada",
                r["highest"].end_year if r["highest"] else None,
                r["person"].curriculum.update_date if r["person"].curriculum else None,
                label(r["band"]),
                r["advisee_persons"],
                r["advisee_enrollments"],
                r["occurrences"],
            ]
            for r in rows
        ],
    )
    return [("Docentes no recorte", len(rows), "Recorte")], [table]


def _students(model: Model, f: Filters, data: dict) -> tuple[list, list[Table]]:
    rows = data["rows"]
    people = Table(
        "estudantes",
        "Estudantes",
        [
            PERSON,
            ID,
            Column("Maior titulação concluída (Lattes)"),
            Column("Vínculos no recorte", "int"),
            Column("Nível do vínculo mais recente"),
            Column("Ano de ingresso", "int"),
            Column("Situação curricular"),
            Column("Atualização do currículo", "date"),
            Column("Faixa de atualização"),
        ],
        [
            [
                r["person"].name,
                r["person"].lattes_id,
                label(r["highest"].category) if r["highest"] else "Não informada",
                len(r["enrollments"]),
                label(r["latest"].level, "level") if r["latest"] else None,
                r["latest"].entry_year if r["latest"] else None,
                label(r["latest"].situation) if r["latest"] else None,
                r["person"].curriculum.update_date if r["person"].curriculum else None,
                label(r["band"]),
            ]
            for r in rows
        ],
    )
    links = Table(
        "vinculos",
        "Vínculos",
        [
            PERSON,
            ID,
            Column("Nível"),
            Column("Nível (original)"),
            Column("Curso"),
            Column("Ano de ingresso", "int"),
            Column("Orientador(a) institucional"),
            Column("Situação curricular"),
            Column("Motivo"),
        ],
        [
            [
                r["person"].name,
                r["person"].lattes_id,
                label(e.level, "level"),
                e.level_raw,
                e.course_name,
                e.entry_year,
                model.persons[e.advisor_id].name if e.advisor_id in model.persons else None,
                label(e.situation),
                e.situation_reason,
            ]
            for r in rows
            for e in r["enrollments"]
        ],
    )
    summary = [
        ("Estudantes no recorte", len(rows), "Recorte"),
        ("Vínculos no recorte", len(links.rows), "Recorte"),
    ]
    return summary, [people, links]


def _supervisions(model: Model, f: Filters, data: dict) -> tuple[list, list[Table]]:
    v = data["view"]
    occurrences = Table(
        "ocorrencias",
        "Ocorrências de orientação",
        [
            Column("Titular do currículo"),
            Column("Perfil do titular"),
            Column("Categoria"),
            Column("Situação"),
            Column("Ano", "int"),
            Column("Instituição"),
            Column("Curso"),
            Column("Papel"),
            Column("Orientando(a) cadastrado(a)"),
            Column("Identidade do orientando"),
            Column("Associação ao vínculo"),
        ],
        [
            [
                r["owner"].name,
                profile_label(r["owner"]),
                label(r["s"].category_group),
                label(r["s"].situation),
                r["s"].year,
                r["s"].institution_name,
                r["s"].course_name,
                label(r["s"].role),
                r["person"].name if r["person"] else None,
                label(r["s"].identity),
                label(r["s"].link),
            ]
            for r in v["occurrence_rows"]
        ],
    )
    faculty = Table(
        "docentes",
        "Por docente",
        [
            PERSON,
            Column("Orientandos institucionais (pessoas)", "int"),
            Column("Vínculos orientados", "int"),
            Column("Relações docente-vínculo", "int"),
            Column("Ocorrências no Lattes (recorte)", "int"),
        ],
        [
            [
                r["person"].name,
                r["advisee_persons"],
                r["advisee_enrollments"],
                r["relations"],
                r["occurrences"],
            ]
            for r in v["per_faculty"]
        ],
    )
    relations = Table(
        "relacoes",
        "Relações institucionais",
        [
            Column("Docente"),
            Column("Estudante"),
            Column("Nível"),
            Column("Curso"),
            Column("Ingresso", "int"),
            Column("Origem"),
        ],
        [
            [
                r["advisor"].name,
                r["student"].name,
                label(r["enrollment"].level, "level"),
                r["enrollment"].course_name,
                r["enrollment"].entry_year,
                label(r["relation"].origin),
            ]
            for r in v["relations"]["rows"]
        ],
    )
    summary = [
        ("Ocorrências de orientação no recorte", v["occurrences"]["total"], "Recorte"),
        ("Ocorrências sem ano (fora do período)", v["period"]["undated"], "Recorte"),
        ("Relações docente-vínculo", v["relations"]["total"], "Recorte"),
    ]
    return summary, [occurrences, faculty, relations]


def _education(model: Model, f: Filters, data: dict) -> tuple[list, list[Table]]:
    v = data["view"]
    rows = []
    for r in v["rows"]:
        e, p = r["education"], r["person"]
        partners = "; ".join(
            f"{x.get('name') or 'instituição'} ({label(x.get('country') or 'PAIS_NAO_INFORMADO')})"
            for x in e.partners
        )
        rows.append(
            [
                *_person_cells(p),
                label(e.category),
                e.tag,
                label(e.modality) if e.modality else None,
                e.course_name,
                e.institution_name,
                label(e.institution_country or "PAIS_NAO_INFORMADO"),
                partners or None,
                "; ".join(label(a[0], "area") for a in e.areas if a[0]) or "Não informada",
                "; ".join(a[1] for a in e.areas if a[1]) or "Não informada",
                label(e.area_source, "area_source") if e.area_source else None,
                e.start_year,
                e.end_year,
                label(e.status),
                label(e.scholarship_status),
                e.agency,
            ]
        )
    detail = Table(
        "formacoes",
        "Formações",
        [
            PERSON,
            ID,
            PROFILE,
            Column("Categoria analítica"),
            Column("Categoria original (Lattes)"),
            Column("Modalidade declarada"),
            Column("Curso"),
            Column("Instituição"),
            Column("País declarado"),
            Column("Instituições adicionais"),
            Column("Grande área"),
            Column("Área"),
            Column("Origem da área"),
            Column("Ano de início", "int"),
            Column("Ano de conclusão", "int"),
            Column("Situação"),
            Column("Bolsa"),
            Column("Agência"),
        ],
        rows,
    )
    levels = Table(
        "niveis",
        "Por nível e situação",
        [
            Column("Categoria"),
            Column("Ocorrências", "int"),
            Column("Pessoas", "int"),
            Column("Modalidade profissional", "int"),
            Column("MBA", "int"),
        ],
        [
            [label(r["category"]), r["occurrences"], r["persons"], r["professional"], r["mba"]]
            for r in v["matrix"]
        ],
    )
    areas = _count_table(
        "areas", "Por grande área", v["by_area"], "Grande área", ns="area", persons="Pessoas"
    )
    summary = [
        ("Registros de formação no recorte", v["total"], "Recorte"),
        ("Pessoas distintas", v["persons"], "Recorte"),
        ("Registros com área informada", v["area_informed"], "Recorte"),
        ("Registros sem ano na base temporal", v["period"]["undated"], "Recorte"),
    ]
    return summary, [detail, levels, areas]


def _production(model: Model, f: Filters, data: dict) -> tuple[list, list[Table]]:
    v = data["view"]
    seg, glob = v["segment"], v["global"]
    works = Table(
        "obras",
        "Obras únicas",
        [
            Column("Categoria"),
            Column("Tipo"),
            Column("Ano", "int"),
            Column("Título"),
            Column("Veículo"),
            Column("DOI"),
            Column("Qualis (explícito na fonte)"),
            Column("Pesquisadores cadastrados"),
            Column("Consolidação"),
            Column("Registros brutos", "int"),
        ],
        [
            [
                label(r["work"].category),
                label(r["work"].group),
                r["work"].year,
                r["work"].title,
                r["work"].vehicle,
                r["work"].doi,
                "; ".join(q for q, _ in r["work"].qualis) or None,
                _names(r["researchers"]),
                label(r["work"].method),
                len(r["work"].occurrences),
            ]
            for r in v["works"]
        ],
    )
    people = Table(
        "pessoas",
        "Por pesquisador",
        [
            PERSON,
            ID,
            PROFILE,
            Column("Obras únicas", "int"),
            Column("Registros brutos próprios", "int"),
            Column("Obras compartilhadas", "int"),
        ],
        [
            [*_person_cells(r["person"]), r["count"], r["raw"], r["shared"]]
            for r in v["faculty"] + [r for r in v["students"] if not r["person"].is_faculty]
        ],
    )
    summary = [
        ("Obras únicas (base completa)", glob["unique"], "Global"),
        ("Registros brutos (base completa)", glob["raw"], "Global"),
        ("Obras únicas no recorte", seg["unique"], "Recorte"),
        ("Registros brutos no recorte", seg["raw"], "Recorte"),
        ("Aceitos representados pela publicação", seg["accepted_linked"], "Recorte"),
        ("Obras sem ano (fora do período)", seg["period"]["undated"], "Recorte"),
    ]
    tables = [
        works,
        _count_table("categorias", "Por categoria", seg["by_category"], "Categoria", raw="Brutos"),
        Table(
            "anos",
            "Por ano",
            [Column("Ano"), Column("Obras únicas", "int")],
            _years(seg["by_year"]),
        ),
        people,
    ]
    return summary, tables


def _collaboration(model: Model, f: Filters, data: dict) -> tuple[list, list[Table]]:
    v = data["view"]
    pairs = Table(
        "pares",
        "Pares de colaboração",
        [
            Column("Pesquisador(a) A"),
            Column("Pesquisador(a) B"),
            Column("Tipo"),
            Column("Obras", "int"),
        ],
        [
            [r["a"].name, r["b"].name, "; ".join(label(t) for t in r["types"]), r["works"]]
            for r in v["pairs"]
        ],
    )
    ranking = Table(
        "ranking",
        "Ranking",
        [
            PERSON,
            PROFILE,
            Column("Parceiros internos", "int"),
            Column("Obras compartilhadas", "int"),
        ],
        [
            [r["person"].name, profile_label(r["person"]), r["partners"], r["works"]]
            for r in v["ranking"]
        ],
    )
    people = v["matrix_people"]
    matrix = Table(
        "matriz",
        "Matriz",
        [Column("Pesquisador(a)")] + [Column(p.name or "(sem nome)", "int") for p in people],
        [
            [row["person"].name] + [c["value"] if c else None for c in row["cells"]]
            for row in v["matrix"]
        ],
        "Diagonal vazia: autorrelação não se aplica.",
    )
    summary = [
        ("Obras únicas no recorte", v["works_in_scope"], "Recorte"),
        ("Obras com coautoria interna", v["shared_works"], "Recorte"),
        ("Pares de colaboração", v["pairs_total"], "Recorte"),
        ("Pares candidatos nominais (não confirmados)", v["candidate_pairs"], "Recorte"),
    ]
    return summary, [pairs, ranking, matrix]


def _projects(model: Model, f: Filters, data: dict) -> tuple[list, list[Table]]:
    v = data["view"]
    seg = v["segment"]
    projects = Table(
        "projetos",
        "Projetos",
        [
            Column("Título"),
            Column("Natureza"),
            Column("Situação"),
            Column("Início", "int"),
            Column("Fim", "int"),
            Column("Financiamento informado"),
            Column("Financiadores"),
            Column("Pesquisadores cadastrados"),
            Column("Registros brutos", "int"),
        ],
        [
            [
                r["project"].title,
                label(r["project"].nature) if r["project"].nature else "Não informada",
                label(r["project"].situation),
                r["project"].start_year,
                r["project"].end_year,
                "Sim" if r["project"].funding_informed else "Não informado",
                "; ".join(
                    fu.institution or "instituição não informada"
                    for fu in r["project"].funders.values()
                )
                or None,
                _names(r["researchers"]),
                len(r["project"].records),
            ]
            for r in v["projects"]
        ],
    )
    funders = Table(
        "financiadores",
        "Financiadores",
        [Column("Financiador"), Column("Projetos", "int"), Column("Natureza declarada")],
        [[r["key"], r["count"], "; ".join(label(n) for n in r["natures"])] for r in v["funders"]],
    )
    summary = [
        ("Projetos únicos (base completa)", v["global"]["unique"], "Global"),
        ("Projetos no recorte", seg["unique"], "Recorte"),
        ("Com financiamento informado", seg["funded"], "Recorte"),
        ("Sem ano de início (fora do período)", seg["period"]["undated"], "Recorte"),
    ]
    return summary, [projects, funders]


def _career(model: Model, f: Filters, data: dict) -> tuple[list, list[Table]]:
    v = data["view"]
    jobs = Table(
        "vinculos",
        "Vínculos profissionais",
        [
            PERSON,
            ID,
            PROFILE,
            Column("Instituição"),
            Column("País declarado"),
            Column("Tipo de vínculo"),
            Column("Enquadramento"),
            Column("Início", "int"),
            Column("Término", "int"),
            Column("Situação"),
            Column("Atividades associadas"),
        ],
        [
            [
                *_person_cells(r["person"]),
                r["job"].institution,
                label(r["job"].country),
                label(r["job"].kind),
                r["job"].position,
                r["job"].start_year,
                r["job"].end_year,
                label(r["situation"]),
                "; ".join(
                    label(t.category) + (f": {t.description}" if t.description else "")
                    for t in r["tasks"]
                )
                or None,
            ]
            for r in v["jobs"]
        ],
    )
    c = v["cards"]
    summary = [
        ("Vínculos profissionais (ocorrências)", c["occurrences"], "Recorte"),
        ("Pessoas com vínculo", c["persons"], "Recorte"),
        ("Atividades profissionais (ocorrências)", c["tasks"], "Recorte"),
        ("Vínculos atuais (indicador explícito)", c["current"], "Recorte"),
        ("Vínculos sem ano de início (fora do período)", v["period"]["undated"], "Recorte"),
    ]
    tables = [
        jobs,
        _count_table("tipos", "Por tipo de vínculo", v["by_type"], "Tipo", persons="Pessoas"),
        _count_table(
            "atividades", "Por natureza da atividade", v["tasks"], "Atividade", persons="Pessoas"
        ),
        _count_table(
            "continuidade",
            "Por continuidade",
            v["by_continuity"],
            "Continuidade",
            persons="Pessoas",
        ),
    ]
    return summary, tables


def _events(model: Model, f: Filters, data: dict) -> tuple[list, list[Table]]:
    v = data["view"]
    records = Table(
        "registros",
        "Registros de eventos",
        [
            PERSON,
            ID,
            PROFILE,
            Column("Ano", "int"),
            Column("Forma"),
            Column("Categoria"),
            Column("Evento"),
            Column("Cidade"),
            Column("País declarado"),
            Column("Título/participação"),
        ],
        [
            [
                *_person_cells(r["person"]),
                r["event"].year,
                label(r["event"].form),
                label(r["event"].category),
                r["event"].name,
                r["event"].city,
                label(r["event"].country),
                r["event"].title,
            ]
            for r in v["records"]
        ],
    )
    c = v["cards"]
    summary = [
        ("Registros de participação", c["participations"], "Recorte"),
        ("Registros de organização", c["organizations"], "Recorte"),
        ("Eventos distintos (identificação conservadora)", c["events"], "Recorte"),
        ("Bancas examinadoras excluídas", c["boards_excluded"], "Recorte"),
        ("Registros sem ano (fora do período)", v["period"]["undated"], "Recorte"),
    ]
    tables = [
        records,
        _count_table(
            "categorias", "Por categoria", v["by_category"], "Categoria", events="Eventos distintos"
        ),
        _count_table("paises", "Países estrangeiros", v["by_country"], "País", persons="Pessoas"),
    ]
    return summary, tables


def _international(model: Model, f: Filters, data: dict) -> tuple[list, list[Table]]:
    v = data["view"]
    activities = Table(
        "atividades",
        "Atividades com país estrangeiro",
        [
            Column("Natureza"),
            Column("Ano", "int"),
            Column("Descrição"),
            Column("Países estrangeiros declarados"),
            Column("Pessoas cadastradas"),
            Column("Instituições (país declarado)"),
        ],
        [
            [
                label(a.nature),
                a.year,
                label(a.description) if a.nature == "ATUACAO" else a.description,
                "; ".join(sorted(a.foreign)),
                _names(sorted((model.persons[p] for p in a.persons), key=lambda p: p.sort_key)),
                "; ".join(f"{n} ({label(c)})" for n, c in a.institutions.items()) or None,
            ]
            for a in v["activities"]
        ],
    )
    natures = Table(
        "naturezas",
        "Por natureza",
        [
            Column("Natureza"),
            Column("Ocorrências", "int"),
            Column("Com país estrangeiro", "int"),
            Column("Brasil", "int"),
            Column("País não informado", "int"),
            Column("Divergente", "int"),
        ],
        [
            [
                label(r["key"]),
                r["count"],
                r["foreign"],
                r["brazil"],
                r["not_informed"],
                r["divergent"],
            ]
            for r in v["natures"]
        ],
    )
    c = v["cards"]
    summary = [
        ("Ocorrências no recorte", c["records"], "Recorte"),
        ("Com país estrangeiro declarado", c["foreign"], "Recorte"),
        ("Somente Brasil", c["brazil"], "Recorte"),
        ("País não informado", c["not_informed"], "Recorte"),
        ("Países estrangeiros distintos", c["countries"], "Recorte"),
    ]
    tables = [
        activities,
        natures,
        _count_table("paises", "Países estrangeiros", v["by_country"], "País", persons="Pessoas"),
    ]
    return summary, tables


def _scholarships(model: Model, f: Filters, data: dict) -> tuple[list, list[Table]]:
    v = data["view"]
    rows = Table(
        "formacoes",
        "Formações e bolsas",
        [
            PERSON,
            ID,
            PROFILE,
            Column("Nível"),
            Column("Curso"),
            Column("Instituição"),
            Column("Início", "int"),
            Column("Conclusão", "int"),
            Column("Bolsa"),
            Column("Agência declarada"),
        ],
        [
            [
                *_person_cells(r["person"]),
                label(r["education"].category),
                r["education"].course_name,
                r["education"].institution_name,
                r["education"].start_year,
                r["education"].end_year,
                label(r["education"].scholarship_status),
                r["education"].agency,
            ]
            for r in v["rows"]
        ],
    )
    c = v["cards"]
    summary = [
        ("Formações no recorte", c["records"], "Recorte"),
        ("Com bolsa", c["COM_BOLSA"], "Recorte"),
        ("Explicitamente sem bolsa", c["SEM_BOLSA"], "Recorte"),
        ("Bolsa não informada", c["BOLSA_NAO_INFORMADA"], "Recorte"),
    ]
    agencies = _count_table("agencias", "Por agência", v["by_agency"], "Agência", persons="Pessoas")
    return summary, [rows, agencies]


BUILDERS: dict[str, Callable[[Model, Filters, dict], tuple[list, list[Table]]]] = {
    "docentes": _faculty,
    "estudantes": _students,
    "orientacoes": _supervisions,
    "formacao": _education,
    "producao": _production,
    "colaboracao": _collaboration,
    "projetos": _projects,
    "atuacao": _career,
    "eventos": _events,
    "internacionalizacao": _international,
    "bolsas": _scholarships,
}


def _panel(model: Model, f: Filters, data: dict) -> tuple[list, list[Table]]:
    d = data["dash"]
    g, seg = d["global"], d["segment"]
    summary = [
        ("Pessoas cadastradas", g["persons"], "Global"),
        ("Docentes", g["faculty"], "Global"),
        ("Estudantes", g["students"], "Global"),
        ("Vínculos acadêmicos", g["enrollments"], "Global"),
        ("Currículos importados", g["curricula"], "Global"),
        ("Vínculos no recorte", seg["enrollments"], "Recorte"),
        ("Titulações concluídas identificadas", seg["degree_enrollments"], "Recorte"),
    ]
    levels = _count_table(
        "niveis",
        "Vínculos por nível",
        seg["by_level"],
        "Nível",
        value="enrollments",
        persons="Pessoas",
    )
    return summary, [levels]


BUILDERS["painel"] = _panel


def dataset(
    key: str, title: str, fields: tuple[str, ...], model: Model, f: Filters, data: dict
) -> Dataset:
    summary, tables = BUILDERS[key](model, f, data)
    return Dataset(key, title, _meta(key, title, fields, model, f), summary, tables)


# --- CSV --------------------------------------------------------------------------------------


def _csv_value(value: Any, column: Column) -> Any:
    if value is None:
        return ""
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, bool):
        return "Sim" if value else "Não"
    if isinstance(value, int | float) and column.kind != "id":
        return value
    return safe_text(str(value))


def to_csv(table: Table) -> bytes:
    """UTF-8 com BOM, separador ponto e vírgula; textos entre aspas (IDs como texto)."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=";", quoting=csv.QUOTE_NONNUMERIC, lineterminator="\r\n")
    writer.writerow([c.header for c in table.columns])
    for row in table.rows:
        writer.writerow([_csv_value(v, c) for v, c in zip(row, table.columns, strict=True)])
    return buffer.getvalue().encode("utf-8-sig")


def _attachment(filename: str) -> dict[str, str]:
    return {"Content-Disposition": f'attachment; filename="{filename}"'}


def csv_response(table: Table, name: str) -> Response:
    return Response(to_csv(table), media_type=CSV_MEDIA_TYPE, headers=_attachment(f"{name}.csv"))


# --- XLSX -------------------------------------------------------------------------------------

HEADER_FONT = Font(bold=True, color="FFFFFF")
HEADER_FILL = PatternFill("solid", fgColor="1F4E79")
TITLE_FONT = Font(bold=True, size=13)
LABEL_FONT = Font(bold=True)


def _sheet_title(wb: Workbook, title: str) -> str:
    base = _SHEET_FORBIDDEN.sub(" ", title)[:31].strip() or "Planilha"
    name, n = base, 2
    existing = {ws.title for ws in wb.worksheets}
    while name in existing:
        suffix = f" ({n})"
        name = base[: 31 - len(suffix)] + suffix
        n += 1
    return name


def _put(ws, row: int, col: int, value: Any, column: Column | None = None):
    cell = ws.cell(row=row, column=col)
    if isinstance(value, str):
        cell.value = value
        cell.data_type = "s"  # nunca fórmula, mesmo começando com "="
    elif column is not None and column.kind == "id" and value is not None:
        cell.value = str(value)
        cell.data_type = "s"
    else:
        cell.value = value
        if isinstance(value, date):
            cell.number_format = "DD/MM/YYYY"
    return cell


def _fit_columns(ws, widths: dict[int, int]) -> None:
    for col, width in widths.items():
        ws.column_dimensions[get_column_letter(col)].width = min(
            max(width + 2, 8), MAX_COLUMN_WIDTH
        )


def _write_table(wb: Workbook, title: str, table: Table) -> None:
    ws = wb.create_sheet(_sheet_title(wb, title))
    widths: dict[int, int] = {}
    for j, column in enumerate(table.columns, start=1):
        cell = _put(ws, 1, j, column.header)
        cell.font, cell.fill = HEADER_FONT, HEADER_FILL
        cell.alignment = Alignment(wrap_text=True, vertical="top")
        widths[j] = min(len(column.header), 30)
    for i, row in enumerate(table.rows, start=2):
        for j, (value, column) in enumerate(zip(row, table.columns, strict=True), start=1):
            _put(ws, i, j, value, column)
            if i < 300 and value is not None:
                widths[j] = max(widths[j], len(str(value)))
    ws.freeze_panes = "A2"
    if table.rows:
        ws.auto_filter.ref = f"A1:{get_column_letter(len(table.columns))}{len(table.rows) + 1}"
    _fit_columns(ws, widths)
    if table.note:
        ws.cell(row=len(table.rows) + 3, column=1, value=table.note)


def _write_summary(ws, start: int, data: Dataset, *, heading: bool) -> int:
    row = start
    if heading:
        ws.cell(row=row, column=1, value=data.title).font = TITLE_FONT
        row += 1
    for name, value in data.meta:
        _put(ws, row, 1, name).font = LABEL_FONT
        _put(ws, row, 2, value)
        row += 1
    row += 1
    for j, header in enumerate(("Indicador", "Valor", "Universo"), start=1):
        cell = _put(ws, row, j, header)
        cell.font, cell.fill = HEADER_FONT, HEADER_FILL
    row += 1
    for name, value, universe in data.summary:
        _put(ws, row, 1, name)
        _put(ws, row, 2, value)
        _put(ws, row, 3, "Global (base completa)" if universe == "Global" else "Recorte filtrado")
        row += 1
    return row + 1


def to_xlsx(datasets: list[Dataset], model: Model, *, consolidated: bool = False) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Resumo" if consolidated else "Metodologia"
    row = 1
    if consolidated:
        ws.cell(row=1, column=1, value="Relatório institucional consolidado").font = TITLE_FONT
        _put(ws, 2, 1, "Data de referência").font = LABEL_FONT
        _put(ws, 2, 2, model.reference.isoformat())
        row = 4
    for data in datasets:
        row = _write_summary(ws, row, data, heading=consolidated)
    ws.cell(row=row, column=1, value="Limitações das fontes").font = LABEL_FONT
    for i, text in enumerate(LIMITATIONS, start=row + 1):
        _put(ws, i, 1, text)
    _fit_columns(ws, {1: 45, 2: 70, 3: 22})
    for data in datasets:
        for table in data.tables:
            title = f"{data.title.split(' (')[0]} - {table.title}" if consolidated else table.title
            _write_table(wb, title, table)
    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def xlsx_response(
    datasets: list[Dataset], name: str, model: Model, *, consolidated: bool = False
) -> Response:
    return Response(
        to_xlsx(datasets, model, consolidated=consolidated),
        media_type=XLSX_MEDIA_TYPE,
        headers=_attachment(f"{name}.xlsx"),
    )
