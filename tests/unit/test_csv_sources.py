import pytest

from fixtures.synthetic import STUDENT_HEADER, STUDENT_ROWS, csv_bytes
from lattes_analytics.ingestion.csv_sources import (
    ESTUDANTES_SPEC,
    ORIENTADORES_SPEC,
    CsvSourceError,
    read_csv,
    resolve_columns,
)


def _write(tmp_path, content: bytes):
    path = tmp_path / "estudantes.csv"
    path.write_bytes(content)
    return path


def test_reads_bom_semicolon_and_preserves_leading_zeros(tmp_path):
    table = read_csv(_write(tmp_path, csv_bytes(STUDENT_HEADER, STUDENT_ROWS)), ESTUDANTES_SPEC)
    assert len(table.rows) == len(STUDENT_ROWS)
    first = table.rows[0].values
    assert first["lattes_id"] == "0000000000000201"
    assert first["enrollment"] == "0012301"
    assert first["name"] == "Diego Teste Delta"
    assert table.rows[0].line == 2


def test_unmapped_columns_such_as_cpf_are_never_read(tmp_path):
    table = read_csv(_write(tmp_path, csv_bytes(STUDENT_HEADER, STUDENT_ROWS)), ESTUDANTES_SPEC)
    assert "CPF" not in table.columns.values()
    assert all("000.000.000-00" not in (v or "") for r in table.rows for v in r.values.values())


def test_without_bom_is_accepted(tmp_path):
    table = read_csv(
        _write(tmp_path, csv_bytes(STUDENT_HEADER, STUDENT_ROWS, bom=False)), ESTUDANTES_SPEC
    )
    assert table.columns["lattes_id"] == "ID Lattes"


def test_replacement_character_is_reported_not_fixed(tmp_path):
    rows = [list(STUDENT_ROWS[0])]
    rows[0][1] = "Nome com �"
    table = read_csv(_write(tmp_path, csv_bytes(STUDENT_HEADER, rows)), ESTUDANTES_SPEC)
    assert table.rows[0].values["name"] == "Nome com �"
    replacement = [i for i in table.issues if i.category == "replacement_character"]
    assert len(replacement) == 1
    assert "\ufffd" not in replacement[0].description  # valor não é copiado para o problema


def test_blank_rows_are_skipped_and_counted(tmp_path):
    content = csv_bytes(
        STUDENT_HEADER, [STUDENT_ROWS[0], [""] * len(STUDENT_HEADER), STUDENT_ROWS[1]]
    )
    table = read_csv(_write(tmp_path, content), ESTUDANTES_SPEC)
    assert len(table.rows) == 2
    assert table.blank_rows == 1


def test_comma_delimiter_is_fatal(tmp_path):
    with pytest.raises(CsvSourceError, match="delimitador"):
        read_csv(
            _write(tmp_path, csv_bytes(STUDENT_HEADER, STUDENT_ROWS, delimiter=",")),
            ESTUDANTES_SPEC,
        )


def test_non_utf8_is_fatal(tmp_path):
    with pytest.raises(CsvSourceError, match="UTF-8"):
        read_csv(
            _write(tmp_path, "Nome;ID Lattes\nJoão;0000000000000001\n".encode("latin-1")),
            ESTUDANTES_SPEC,
        )


def test_missing_file_and_header_only_are_fatal(tmp_path):
    with pytest.raises(CsvSourceError, match="ausente"):
        read_csv(tmp_path / "nao-existe.csv", ESTUDANTES_SPEC)
    with pytest.raises(CsvSourceError, match="nenhum registro"):
        read_csv(_write(tmp_path, csv_bytes(STUDENT_HEADER, [])), ESTUDANTES_SPEC)


def test_missing_required_column_is_fatal_and_lists_headers():
    with pytest.raises(CsvSourceError, match="obrigatórias") as exc:
        resolve_columns(["Nome", "Telefone"], ESTUDANTES_SPEC)
    assert "Telefone" in str(exc.value)


def test_ambiguous_columns_are_fatal():
    with pytest.raises(CsvSourceError, match="ambíguo"):
        resolve_columns(["Nome", "Lattes", "ID Lattes"], ESTUDANTES_SPEC)


def test_keyword_fallback_and_override():
    cols = resolve_columns(
        ["Nome do Discente", "Link Lattes do Discente", "Nome do Orientador"], ESTUDANTES_SPEC
    )
    assert cols == {"name": 0, "lattes_id": 1, "advisor_name": 2}
    cols = resolve_columns(
        ["Pessoa", "Identificador"],
        ORIENTADORES_SPEC,
        {"name": "Pessoa", "lattes_id": "Identificador"},
    )
    assert cols == {"name": 0, "lattes_id": 1}


def test_override_pointing_to_missing_header_is_fatal():
    with pytest.raises(CsvSourceError, match="não encontrada"):
        resolve_columns(["Nome", "ID Lattes"], ORIENTADORES_SPEC, {"name": "Inexistente"})
