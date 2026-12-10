"""Leitura dos CSVs cadastrais (UTF-8 com BOM, delimitador ';').

Os nomes de coluna das extrações reais não fazem parte da especificação. As colunas são
reconhecidas por aliases normalizados e, de forma opcional, por um arquivo JSON de
mapeamento explícito (LATTES_CSV_COLUMN_MAP_FILE). Ambiguidades são falhas fatais:
nada é adivinhado. Colunas não mapeadas (ex.: CPF, contatos) nunca são lidas.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
from dataclasses import dataclass, field
from pathlib import Path

from lattes_analytics.ingestion.issues import Issue
from lattes_analytics.ingestion.text import (
    REPLACEMENT_CHAR,
    clean,
    has_replacement_char,
    normalize_text,
)

DELIMITER = ";"


class CsvSourceError(Exception):
    """Falha fatal na leitura de um CSV (a importação é abortada)."""


@dataclass(frozen=True)
class FieldSpec:
    name: str
    required: bool
    aliases: frozenset[str]
    # Fallback por tokens: todos de `must` presentes e nenhum de `forbid`.
    must: frozenset[str] = frozenset()
    forbid: frozenset[str] = frozenset()


@dataclass(frozen=True)
class CsvSpec:
    key: str  # "orientadores" | "estudantes"
    fields: tuple[FieldSpec, ...]


@dataclass
class CsvRow:
    line: int
    values: dict[str, str | None]


@dataclass
class CsvTable:
    key: str
    file_name: str
    sha256: str
    size: int
    header: list[str]
    columns: dict[str, str]  # campo -> cabeçalho original
    rows: list[CsvRow] = field(default_factory=list)
    issues: list[Issue] = field(default_factory=list)
    blank_rows: int = 0
    # U+FFFD contado separadamente (INC-02): cabeçalho x campos de dados mapeados.
    header_replacement_chars: int = 0
    rows_with_replacement: int = 0
    data_replacement_chars: int = 0


def _f(name: str, required: bool, aliases: set[str], must=(), forbid=()) -> FieldSpec:
    return FieldSpec(name, required, frozenset(aliases), frozenset(must), frozenset(forbid))


_LATTES_ALIASES = {
    "id lattes",
    "lattes id",
    "id do lattes",
    "lattes",
    "curriculo lattes",
    "link lattes",
    "link do lattes",
    "link do curriculo lattes",
    "url lattes",
    "url do lattes",
    "endereco lattes",
    "endereco do curriculo lattes",
    "numero lattes",
    "codigo lattes",
    "id cnpq",
    "identificador lattes",
}
_NAME_FORBID = {"orientador", "orientadora", "curso", "programa", "social", "mae", "pai", "citacao"}
_UPDATE_ALIASES = {
    "data atualizacao",
    "data de atualizacao",
    "atualizacao",
    "ultima atualizacao",
    "data da ultima atualizacao",
    "atualizacao cadastral",
    "data atualizacao cadastral",
    "data de atualizacao cadastral",
    "atualizado em",
    "data atualizacao lattes",
    "atualizacao lattes",
    "atualizacao do lattes",
    "atualizacao do curriculo",
    "data de atualizacao do lattes",
    "data de atualizacao do curriculo",
}

ORIENTADORES_SPEC = CsvSpec(
    "orientadores",
    (
        _f(
            "lattes_id",
            True,
            _LATTES_ALIASES | {"lattes docente", "lattes orientador"},
            must={"lattes"},
            forbid={"atualizacao"},
        ),
        _f(
            "name",
            True,
            {
                "nome",
                "nome completo",
                "nome do orientador",
                "nome orientador",
                "orientador",
                "orientadora",
                "orientador a",
                "docente",
                "nome do docente",
                "nome docente",
                "professor",
                "nome do professor",
            },
            must={"nome"},
            forbid=_NAME_FORBID - {"orientador", "orientadora"},
        ),
        _f(
            "advisor_code",
            False,
            {
                "codigo",
                "cod",
                "codigo do orientador",
                "codigo orientador",
                "cod orientador",
                "cod do orientador",
                "id orientador",
                "codigo docente",
                "cod docente",
                "codigo do docente",
            },
        ),
        _f("registry_updated_at", False, _UPDATE_ALIASES, must={"atualizacao"}),
    ),
)

ESTUDANTES_SPEC = CsvSpec(
    "estudantes",
    (
        _f(
            "lattes_id",
            True,
            _LATTES_ALIASES
            | {
                "lattes discente",
                "lattes estudante",
                "lattes aluno",
                "id lattes discente",
                "id lattes estudante",
                "id lattes aluno",
            },
            must={"lattes"},
            forbid={"orientador", "orientadora", "atualizacao"},
        ),
        _f(
            "name",
            True,
            {
                "nome",
                "nome completo",
                "nome do discente",
                "nome discente",
                "nome do estudante",
                "nome estudante",
                "nome do aluno",
                "nome aluno",
                "discente",
                "estudante",
                "aluno",
                "aluna",
                "aluno a",
            },
            must={"nome"},
            forbid=_NAME_FORBID,
        ),
        _f(
            "enrollment",
            False,
            {
                "matricula",
                "n matricula",
                "no matricula",
                "n da matricula",
                "numero matricula",
                "numero da matricula",
                "numero de matricula",
                "num matricula",
                "ra",
                "registro academico",
            },
            must={"matricula"},
            forbid={"data", "ano"},
        ),
        _f(
            "level",
            False,
            {
                "nivel",
                "nivel do curso",
                "nivel curso",
                "grau",
                "modalidade",
                "tipo de curso",
                "tipo curso",
                "curso nivel",
            },
            must={"nivel"},
        ),
        _f(
            "course",
            False,
            {"curso", "nome do curso", "nome curso", "programa", "nome do programa"},
        ),
        _f(
            "course_code",
            False,
            {
                "codigo do curso",
                "codigo curso",
                "cod curso",
                "cod do curso",
                "codigo programa",
                "codigo do programa",
            },
        ),
        _f(
            "entry",
            False,
            {
                "ingresso",
                "data de ingresso",
                "data ingresso",
                "dt ingresso",
                "ano de ingresso",
                "ano ingresso",
                "periodo de ingresso",
                "periodo ingresso",
                "semestre de ingresso",
                "semestre ingresso",
                "data de matricula",
                "data matricula",
            },
            must={"ingresso"},
        ),
        _f(
            "advisor_name",
            False,
            {
                "orientador",
                "orientadora",
                "orientador a",
                "nome do orientador",
                "nome orientador",
                "nome da orientadora",
                "orientador principal",
            },
            must={"orientador"},
            forbid={"codigo", "cod", "id", "lattes", "co"},
        ),
        _f(
            "advisor_code",
            False,
            {
                "codigo do orientador",
                "codigo orientador",
                "cod orientador",
                "cod do orientador",
                "id orientador",
            },
        ),
        _f(
            "advisor_lattes_id",
            False,
            {
                "lattes orientador",
                "lattes do orientador",
                "id lattes orientador",
                "id lattes do orientador",
            },
        ),
    ),
)


def load_column_overrides(path: Path | None) -> dict[str, dict[str, str]]:
    """Lê o mapeamento opcional {"estudantes": {"campo": "Cabeçalho"}, ...}."""
    if path is None:
        return {}
    try:
        data = json.loads(path.read_text("utf-8"))
    except (OSError, ValueError) as exc:
        raise CsvSourceError(f"Mapeamento de colunas inválido ({path.name}): {exc}") from exc
    if not isinstance(data, dict) or not all(
        isinstance(v, dict) and all(isinstance(h, str) for h in v.values()) for v in data.values()
    ):
        raise CsvSourceError("Mapeamento de colunas deve ser objeto {arquivo: {campo: cabeçalho}}.")
    return data


def resolve_columns(
    header: list[str], spec: CsvSpec, override: dict[str, str] | None = None
) -> dict[str, int]:
    """Associa campos lógicos a índices de coluna; falha em ausência obrigatória ou ambiguidade."""
    normalized = [normalize_text(h) for h in header]
    assigned: dict[str, int] = {}
    override = override or {}
    known = {f.name for f in spec.fields}
    unknown = set(override) - known
    if unknown:
        raise CsvSourceError(
            f"CSV {spec.key}: campos desconhecidos no mapeamento: {sorted(unknown)}"
        )

    def claim(field_name: str, candidates: list[int], how: str) -> None:
        free = [i for i in candidates if i not in assigned.values()]
        if len(free) > 1:
            names = [header[i] for i in free]
            raise CsvSourceError(
                f"CSV {spec.key}: campo '{field_name}' ambíguo ({how}) entre colunas {names}. "
                "Defina LATTES_CSV_COLUMN_MAP_FILE."
            )
        if free:
            assigned[field_name] = free[0]

    for f in spec.fields:
        if f.name in override:
            target = normalize_text(override[f.name])
            claim(f.name, [i for i, h in enumerate(normalized) if h == target], "mapeamento")
            if f.name not in assigned:
                raise CsvSourceError(
                    f"CSV {spec.key}: coluna mapeada para '{f.name}' não encontrada: "
                    f"{override[f.name]!r}. Cabeçalhos: {header}"
                )
    for f in spec.fields:
        if f.name not in assigned:
            claim(f.name, [i for i, h in enumerate(normalized) if h in f.aliases], "alias")
    for f in spec.fields:
        if f.name not in assigned and f.must:
            matches = [
                i
                for i, h in enumerate(normalized)
                if f.must <= set(h.split()) and not (f.forbid & set(h.split()))
            ]
            claim(f.name, matches, "palavra-chave")

    missing = [f.name for f in spec.fields if f.required and f.name not in assigned]
    if missing:
        raise CsvSourceError(
            f"CSV {spec.key}: colunas obrigatórias não reconhecidas: {missing}. "
            f"Cabeçalhos encontrados: {header}. Defina LATTES_CSV_COLUMN_MAP_FILE."
        )
    return assigned


def read_csv(path: Path, spec: CsvSpec, override: dict[str, str] | None = None) -> CsvTable:
    if not path.is_file():
        raise CsvSourceError(f"Arquivo de entrada ausente: {path.name}")
    raw = path.read_bytes()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise CsvSourceError(
            f"CSV {spec.key}: codificação não é UTF-8 (byte {exc.start}). "
            "Nenhuma conversão aplicada."
        ) from exc

    reader = csv.reader(io.StringIO(text, newline=""), delimiter=DELIMITER, strict=False)
    try:
        header = next(reader)
    except StopIteration:
        raise CsvSourceError(f"CSV {spec.key}: arquivo vazio.") from None
    except csv.Error as exc:
        raise CsvSourceError(f"CSV {spec.key}: cabeçalho ilegível: {exc}") from exc
    header = [h.strip() for h in header]
    if len(header) == 1 and ("," in header[0] or "\t" in header[0]):
        raise CsvSourceError(
            f"CSV {spec.key}: delimitador diferente de ';' detectado no cabeçalho."
        )

    columns = resolve_columns(header, spec, override)
    table = CsvTable(
        key=spec.key,
        file_name=path.name,
        sha256=hashlib.sha256(raw).hexdigest(),
        size=len(raw),
        header=header,
        columns={name: header[idx] for name, idx in columns.items()},
        header_replacement_chars=sum(h.count(REPLACEMENT_CHAR) for h in header),
    )
    if table.header_replacement_chars:
        table.issues.append(
            Issue(
                f"csv:{spec.key}",
                path.name,
                "replacement_character_header",
                "warning",
                f"Cabeçalho contém {table.header_replacement_chars} U+FFFD; mantido sem correção.",
            )
        )
    for f in spec.fields:
        if f.name not in columns:
            table.issues.append(
                Issue(
                    f"csv:{spec.key}",
                    path.name,
                    "csv_column_missing",
                    "info",
                    f"Coluna opcional '{f.name}' não encontrada; valores ficam desconhecidos.",
                )
            )

    try:
        for record in reader:
            line = reader.line_num
            if not any(cell.strip() for cell in record):
                table.blank_rows += 1
                continue
            if len(record) > len(header):
                table.issues.append(
                    Issue(
                        f"csv:{spec.key}",
                        f"{path.name}:{line}",
                        "csv_extra_fields",
                        "warning",
                        f"Linha com {len(record)} campos; cabeçalho tem {len(header)}.",
                    )
                )
            # U+FFFD em TODAS as colunas da linha (inclusive não usadas pela persistência).
            row_chars = 0
            for idx, cell in enumerate(record):
                if has_replacement_char(cell):
                    row_chars += cell.count(REPLACEMENT_CHAR)
                    column = header[idx] if idx < len(header) else f"coluna {idx + 1}"
                    table.issues.append(
                        Issue(
                            f"csv:{spec.key}",
                            f"{path.name}:{line}:{column}",
                            "replacement_character",
                            "warning",
                            "Valor contém U+FFFD (caractere de substituição); "
                            "mantido sem correção.",
                        )
                    )
            values: dict[str, str | None] = {}
            for name, idx in columns.items():
                values[name] = clean(record[idx] if idx < len(record) else None)
            if row_chars:
                table.rows_with_replacement += 1
                table.data_replacement_chars += row_chars
            table.rows.append(CsvRow(line, values))
    except csv.Error as exc:
        raise CsvSourceError(
            f"CSV {spec.key}: erro de formato na linha {reader.line_num}: {exc}"
        ) from exc

    if not table.rows:
        raise CsvSourceError(f"CSV {spec.key}: nenhum registro de dados.")
    return table
