import hashlib
import shutil
import sqlite3

import pytest

from fixtures.synthetic import (
    CV,
    FACULTY_HEADER,
    FACULTY_ROWS,
    STUDENT_HEADER,
    STUDENT_ROWS,
    Work,
    csv_bytes,
    curriculum_xml,
    expected_counts,
)
from lattes_analytics.config import Settings
from lattes_analytics.database.connection import SCHEMA_VERSION
from lattes_analytics.ingestion.importer import import_lock, read_last_attempt, run_import


def _db(settings: Settings) -> sqlite3.Connection:
    conn = sqlite3.connect(settings.database_path)
    conn.row_factory = sqlite3.Row
    return conn


def _count(settings: Settings, sql: str, params=()) -> int:
    conn = _db(settings)
    try:
        return conn.execute(sql, params).fetchone()[0]
    finally:
        conn.close()


def _sha(path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_full_import_registry_and_raw_counts(dataset):
    settings, curricula = dataset
    result = run_import(settings)
    assert result.status == "success", result.message
    reg, cur, raw = (result.counts[k] for k in ("registry", "curricula", "raw_counts"))
    assert reg["faculty"] == len(FACULTY_ROWS)
    assert reg["student_enrollments"] == len(STUDENT_ROWS)
    assert reg["students_distinct"] == 4  # um estudante com dois vínculos
    assert reg["students_invalid_or_missing_id"] == 1
    assert cur["xml_files"] == len(curricula)
    assert cur["imported"] == len(curricula)
    assert cur["students_without_curriculum"] == 1
    assert cur["students_without_curriculum_invalid_id"] == 1
    assert cur["orphan"] == 0
    exp = expected_counts(curricula)
    for category in (
        "ARTIGO-PUBLICADO",
        "ARTIGO-ACEITO-PARA-PUBLICACAO",
        "TRABALHO-EM-EVENTOS",
        "LIVRO-PUBLICADO-OU-ORGANIZADO",
        "CAPITULO-DE-LIVRO-PUBLICADO",
        "TRABALHO-TECNICO",
        "SOFTWARE",
    ):
        assert raw["publications_by_category"][category] == exp[category], category
    assert raw["projects"] == exp["projects"]
    assert raw["project_members"] == exp["project_members"]
    assert raw["project_funders"] == exp["project_funders"]
    assert raw["professional_links"] == exp["professional_links"]
    assert sum(raw["education_by_level"].values()) == exp["education"]
    assert raw["education_by_level"]["MESTRADO-PROFISSIONALIZANTE"] == 2
    assert sum(raw["supervisions_by_category"].values()) == exp["supervisions"]
    assert sum(raw["event_participations_by_category"].values()) == exp["participations"]


def test_shared_work_counts_as_raw_occurrences_with_sources(dataset):
    settings, _ = dataset
    run_import(settings)
    n = _count(
        settings,
        "SELECT COUNT(*) FROM publications WHERE title = ?",
        ("Inovação aberta em ecossistemas sintéticos",),
    )
    sources = _count(
        settings,
        "SELECT COUNT(DISTINCT ps.curriculum_id) FROM publication_sources ps "
        "JOIN publications p ON p.id = ps.publication_id WHERE p.title = ?",
        ("Inovação aberta em ecossistemas sintéticos",),
    )
    assert (n, sources) == (2, 2)  # sem deduplicação no INC-01


def test_ids_are_text_and_leading_zeros_preserved(dataset):
    settings, _ = dataset
    run_import(settings)
    conn = _db(settings)
    try:
        rows = conn.execute(
            "SELECT lattes_id, typeof(lattes_id) t FROM researchers WHERE lattes_id IS NOT NULL"
        ).fetchall()
        assert rows and all(r["t"] == "text" and r["lattes_id"].startswith("0000") for r in rows)
        enr = conn.execute(
            "SELECT enrollment_number, typeof(enrollment_number) t "
            "FROM academic_enrollments ORDER BY source_line"
        ).fetchone()
        assert (enr["enrollment_number"], enr["t"]) == ("0012301", "text")
    finally:
        conn.close()


def test_enrollments_advisor_resolution_and_levels(dataset):
    settings, _ = dataset
    run_import(settings)
    conn = _db(settings)
    try:
        rows = conn.execute(
            "SELECT e.level, e.entry_year, e.advisor_match_status, e.advisor_match_method, "
            "a.lattes_id advisor FROM academic_enrollments e "
            "LEFT JOIN researchers a ON a.id = e.advisor_id ORDER BY e.source_line"
        ).fetchall()
    finally:
        conn.close()
    assert [tuple(r) for r in rows] == [
        ("MESTRADO", 2021, "matched", "name_exact", "0000000000000101"),
        ("DOUTORADO", 2023, "matched", "name_exact", "0000000000000102"),
        ("MESTRADO_PROFISSIONAL", 2022, "matched", "name_exact", "0000000000000103"),
        ("DOUTORADO", 2020, "not_found", "name_exact", None),
        ("MESTRADO", 2024, "matched", "name_exact", "0000000000000101"),
    ]


def test_ambiguous_advisor_name_is_not_associated(dataset):
    settings, _ = dataset
    rows = [*FACULTY_ROWS, ["D04", "Ana Sintética Alfa", "0000000000000104", ""]]
    (settings.input_dir / "lista-de-orientadores.csv").write_bytes(csv_bytes(FACULTY_HEADER, rows))
    run_import(settings)
    assert (
        _count(
            settings,
            "SELECT COUNT(*) FROM academic_enrollments "
            "WHERE advisor_match_status = 'ambiguous' AND advisor_id IS NULL",
        )
        == 2
    )


def test_author_and_member_association_only_by_known_valid_id(dataset):
    settings, _ = dataset
    run_import(settings)
    assert (
        _count(
            settings,
            "SELECT COUNT(*) FROM publication_authors WHERE declared_name = ? "
            "AND researcher_id IS NULL AND association_status = 'not_associated'",
            ("Pessoa Externa",),
        )
        == 1
    )
    assert (
        _count(
            settings,
            "SELECT COUNT(*) FROM project_members WHERE researcher_id IS NOT NULL "
            "AND association_method = 'lattes_id'",
        )
        == 4
    )
    assert (
        _count(settings, "SELECT COUNT(*) FROM supervisions WHERE supervisee_id IS NOT NULL") == 1
    )


def test_scholarship_tristate_and_quality_issues(dataset):
    settings, _ = dataset
    run_import(settings)
    assert _count(settings, "SELECT COUNT(*) FROM academic_education WHERE scholarship IS NULL") > 0
    assert _count(settings, "SELECT COUNT(*) FROM academic_education WHERE scholarship = 0") == 2
    assert (
        _count(
            settings, "SELECT COUNT(*) FROM import_issues WHERE category = 'replacement_character'"
        )
        == 1
    )
    assert (
        _count(settings, "SELECT COUNT(*) FROM import_issues WHERE category = 'invalid_lattes_id'")
        == 1
    )
    assert (
        _count(settings, "SELECT COUNT(*) FROM import_issues WHERE category = 'advisor_not_found'")
        == 1
    )


def test_reimport_rebuilds_without_duplication_and_keeps_history(dataset):
    settings, _ = dataset
    first = run_import(settings)
    second = run_import(settings)
    assert second.status == "success"
    for key in ("registry", "curricula", "raw_counts"):
        assert first.counts[key] == second.counts[key]
    assert _count(settings, "SELECT COUNT(*) FROM import_runs WHERE status = 'success'") == 2
    assert settings.backup_database_path.is_file()
    assert not list(settings.storage_dir.glob(".lattes-build-*"))


def test_edge_case_files_orphan_mismatch_duplicates_malformed(dataset):
    settings, curricula = dataset
    xml_dir = settings.curricula_dir
    (xml_dir / "0000000000000999.xml").write_bytes(curriculum_xml(CV("0000000000000999", "Órfão")))
    (xml_dir / "0000000000000301.xml").write_bytes(
        curriculum_xml(CV("0000000000000202", "Diverge"))
    )
    shutil.copy(xml_dir / "0000000000000101.xml", xml_dir / "copia.xml")
    (xml_dir / "outro.xml").write_bytes(
        curriculum_xml(CV("0000000000000102", "Bruno", articles=[Work("Variação", 2020, "V")]))
    )
    (xml_dir / "0000000000000204.xml").write_bytes(b"<CURRICULO-VITAE><quebrado></CURRICULO-VITAE>")
    (xml_dir / "0000000000000205.xml").write_bytes(b"<?xml version='1.0'?><OUTRA-RAIZ/>")
    (xml_dir / "leia-me.txt").write_text("ignorado")
    result = run_import(settings)
    assert result.status == "success"
    status = result.counts["curricula"]["by_status"]
    assert status == {
        "imported": len(curricula),
        "orphan": 1,
        "id_mismatch": 1,
        "duplicate_file": 1,
        "duplicate_id": 1,
        "parse_error": 1,
        "invalid_root": 1,
    }
    # Conteúdo de arquivos não associados não entra nas contagens brutas.
    raw = result.counts["raw_counts"]["publications_by_category"]
    assert raw["ARTIGO-PUBLICADO"] == expected_counts(curricula)["ARTIGO-PUBLICADO"]
    assert (
        _count(settings, "SELECT COUNT(*) FROM import_issues WHERE category = 'ignored_file'") == 1
    )


def test_duplicate_internal_id_without_named_file_associates_none(dataset):
    settings, _ = dataset
    xml_dir = settings.curricula_dir
    data = (xml_dir / "0000000000000103.xml").read_bytes()
    (xml_dir / "0000000000000103.xml").unlink()
    (xml_dir / "a.xml").write_bytes(data)
    (xml_dir / "b.xml").write_bytes(curriculum_xml(CV("0000000000000103", "Carla")))
    result = run_import(settings)
    assert result.counts["curricula"]["by_status"]["duplicate_id"] == 2
    assert result.counts["curricula"]["faculty_without_curriculum"] == 1


@pytest.mark.parametrize("missing", ["estudantes.csv", "lista-de-orientadores.csv"])
def test_missing_inputs_without_previous_base_publish_nothing(dataset, missing):
    settings, _ = dataset
    (settings.input_dir / missing).unlink()
    result = run_import(settings)
    assert result.status == "failed"
    assert "ausente" in result.message
    assert not settings.database_path.exists()
    assert read_last_attempt(settings)["status"] == "failed"


def test_empty_curricula_folder_does_not_publish_empty_base(dataset):
    settings, _ = dataset
    for f in settings.curricula_dir.iterdir():
        f.unlink()
    result = run_import(settings)
    assert result.status == "failed" and "Nenhum XML" in result.message
    assert not settings.database_path.exists()


def test_fatal_failure_preserves_previous_database(dataset):
    settings, _ = dataset
    assert run_import(settings).status == "success"
    before = _sha(settings.database_path)
    (settings.input_dir / "estudantes.csv").write_bytes(
        csv_bytes(STUDENT_HEADER, STUDENT_ROWS, delimiter=",")
    )
    result = run_import(settings)
    assert result.status == "failed"
    assert _sha(settings.database_path) == before
    assert not list(settings.storage_dir.glob(".lattes-build-*"))


@pytest.mark.parametrize("stage", ["scanned", "registry_loaded", "curricula_loaded", "verified"])
def test_interrupted_rebuild_preserves_previous_database(dataset, stage):
    settings, _ = dataset
    assert run_import(settings).status == "success"
    before = _sha(settings.database_path)

    def boom(current: str) -> None:
        if current == stage:
            raise RuntimeError("interrupção simulada")

    result = run_import(settings, hook=boom)
    assert result.status == "failed"
    assert "RuntimeError" in result.message
    assert _sha(settings.database_path) == before
    assert not list(settings.storage_dir.glob(".lattes-build-*"))


def test_concurrent_import_is_refused(dataset):
    settings, _ = dataset
    with import_lock(settings):
        result = run_import(settings)
    assert result.status == "busy"
    assert not settings.database_path.exists()


def test_input_files_are_not_modified(dataset):
    settings, _ = dataset
    files = sorted(p for p in settings.input_dir.rglob("*") if p.is_file())
    before = {p: _sha(p) for p in files}
    run_import(settings)
    assert {p: _sha(p) for p in files} == before


def test_database_integrity_and_foreign_keys(dataset):
    settings, _ = dataset
    run_import(settings)
    conn = _db(settings)
    try:
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        conn.execute("PRAGMA foreign_keys = ON")
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
        assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "delete"
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    finally:
        conn.close()
    assert {
        "researchers",
        "academic_enrollments",
        "curricula",
        "institutions",
        "academic_education",
        "professional_activities",
        "publications",
        "publication_authors",
        "publication_sources",
        "projects",
        "project_members",
        "project_funders",
        "events",
        "event_participations",
        "supervisions",
        "import_runs",
        "import_issues",
    } <= tables


def test_logs_contain_no_personal_data(dataset):
    settings, _ = dataset
    run_import(settings)
    log = settings.import_log_path.read_text("utf-8")
    for row in [*FACULTY_ROWS, *STUDENT_ROWS]:
        assert row[1] not in log
        assert row[2] not in log
    assert "0000000000000" not in log
