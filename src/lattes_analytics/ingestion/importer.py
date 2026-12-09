"""Orquestração da importação por reconstrução integral (RN-04).

Fluxo: lock exclusivo -> validação de entradas -> banco temporário no mesmo volume ->
cadastro (CSVs) -> varredura e associação dos XMLs -> carga um XML por vez -> verificação de
integridade -> publicação atômica (os.replace). Em qualquer falha fatal o banco publicado
anterior permanece intacto e o temporário é removido.
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import logging
import os
import time
import uuid
from collections import defaultdict
from collections.abc import Callable, Iterator
from contextlib import contextmanager, suppress
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from lattes_analytics import __version__
from lattes_analytics.config import Settings
from lattes_analytics.database.connection import SCHEMA_VERSION, connect_for_build, create_schema
from lattes_analytics.ingestion.csv_sources import (
    ESTUDANTES_SPEC,
    ORIENTADORES_SPEC,
    CsvSourceError,
    load_column_overrides,
    read_csv,
)
from lattes_analytics.ingestion.ids import is_valid_lattes_id
from lattes_analytics.ingestion.issues import Issue
from lattes_analytics.ingestion.loader import Loader
from lattes_analytics.ingestion.xml_parser import (
    ROOT_TAG,
    XmlParseError,
    extract_curriculum,
    parse_root,
    read_identity,
)
from lattes_analytics.reporting.summary import collect_summary

logger = logging.getLogger(__name__)

TEMP_PREFIX = ".lattes-build-"
Status = Literal["success", "failed", "busy"]


class FatalImportError(Exception):
    """Falha que impede a publicação de uma nova base."""


class ImportBusyError(Exception):
    """Outra importação está em andamento."""


@dataclass
class ImportResult:
    status: Status
    message: str
    run_id: int | None = None
    started_at: str | None = None
    finished_at: str | None = None
    duration_seconds: float | None = None
    counts: dict[str, Any] = field(default_factory=dict)


@dataclass
class ScannedXml:
    path: Path
    sha256: str
    size: int
    file_id: str | None
    internal_id: str | None = None
    updated_at: str | None = None
    updated_raw: str | None = None
    status: str = "imported"
    issue: Issue | None = None
    researcher_id: int | None = None


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


@contextmanager
def import_lock(settings: Settings) -> Iterator[None]:
    """Exclusão entre processos (CLI e web) via flock não bloqueante."""
    settings.storage_dir.mkdir(parents=True, exist_ok=True)
    handle = settings.lock_path.open("a+")
    try:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise ImportBusyError("Importação já em andamento.") from exc
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)
    finally:
        handle.close()


def is_import_running(settings: Settings) -> bool:
    try:
        with import_lock(settings):
            return False
    except ImportBusyError:
        return True


def list_xml_files(curricula_dir: Path) -> tuple[list[Path], list[Issue]]:
    issues: list[Issue] = []
    files: list[Path] = []
    for entry in sorted(curricula_dir.iterdir(), key=lambda p: p.name):
        if entry.name == ".gitkeep":
            continue
        if entry.is_symlink():
            issues.append(
                Issue(
                    "xml",
                    entry.name,
                    "ignored_symlink",
                    "warning",
                    "Link simbólico ignorado (somente arquivos regulares).",
                )
            )
        elif entry.is_file() and entry.suffix.lower() == ".xml":
            files.append(entry)
        else:
            issues.append(
                Issue(
                    "xml",
                    entry.name,
                    "ignored_file",
                    "info",
                    "Entrada ignorada: não é arquivo .xml.",
                )
            )
    return files, issues


def _scan(path: Path) -> ScannedXml:
    data = path.read_bytes()
    stem = path.stem
    scanned = ScannedXml(
        path,
        hashlib.sha256(data).hexdigest(),
        len(data),
        stem if is_valid_lattes_id(stem) else None,
    )
    try:
        root = parse_root(data)
    except XmlParseError as exc:
        scanned.status = "parse_error"
        scanned.issue = Issue("xml", path.name, exc.category, "error", str(exc))
        return scanned
    if root.tag != ROOT_TAG:
        scanned.status = "invalid_root"
        scanned.issue = Issue(
            "xml",
            path.name,
            "xml_invalid_root",
            "error",
            f"Elemento raiz inesperado (esperado {ROOT_TAG}).",
        )
        return scanned
    scanned.internal_id, scanned.updated_at, scanned.updated_raw = read_identity(root)
    if not is_valid_lattes_id(scanned.internal_id):
        scanned.status = "invalid_internal_id"
        scanned.issue = Issue(
            "xml",
            path.name,
            "xml_invalid_internal_id",
            "error",
            "NUMERO-IDENTIFICADOR ausente ou inválido; currículo não associado.",
        )
    elif scanned.file_id is not None and scanned.file_id != scanned.internal_id:
        scanned.status = "id_mismatch"
        scanned.issue = Issue(
            "xml",
            path.name,
            "xml_id_mismatch",
            "error",
            "ID do nome do arquivo diverge do NUMERO-IDENTIFICADOR; não associado.",
        )
    return scanned


def _resolve_duplicates(scans: list[ScannedXml], issues: list[Issue]) -> None:
    seen_hash: dict[str, ScannedXml] = {}
    for s in scans:
        if s.status != "imported":
            continue
        if s.sha256 in seen_hash:
            s.status = "duplicate_file"
            s.issue = Issue(
                "xml",
                s.path.name,
                "xml_duplicate_file",
                "warning",
                f"Conteúdo idêntico a {seen_hash[s.sha256].path.name}; ocorrência ignorada.",
            )
        else:
            seen_hash[s.sha256] = s
    by_id: dict[str, list[ScannedXml]] = defaultdict(list)
    for s in scans:
        if s.status == "imported" and s.internal_id:
            by_id[s.internal_id].append(s)
    for group in by_id.values():
        if len(group) < 2:
            continue
        named = [s for s in group if s.file_id == s.internal_id]
        keep = named[0] if len(named) == 1 else None
        for s in group:
            if s is keep:
                continue
            s.status = "duplicate_id"
            s.issue = Issue(
                "xml",
                s.path.name,
                "xml_duplicate_id",
                "warning" if keep else "error",
                "Mesmo NUMERO-IDENTIFICADOR em mais de um arquivo; "
                + ("mantido o arquivo nomeado pelo ID." if keep else "nenhum associado (ambíguo)."),
            )
    for s in scans:
        if s.status == "imported" and s.file_id is None:
            issues.append(
                Issue(
                    "xml",
                    s.path.name,
                    "xml_invalid_filename",
                    "warning",
                    "Nome do arquivo não é um ID Lattes; associação pelo ID interno.",
                )
            )


def _manifest(tables: list[Any], scans: list[ScannedXml]) -> dict[str, Any]:
    digest = hashlib.sha256()
    for s in sorted(scans, key=lambda x: x.path.name):
        digest.update(f"{s.path.name}\0{s.sha256}\n".encode())
    return {
        "csv": {
            t.key: {
                "sha256": t.sha256,
                "bytes": t.size,
                "rows": len(t.rows),
                "blank_rows": t.blank_rows,
                "columns": sorted(t.columns),
            }
            for t in tables
        },
        "xml": {
            "files": len(scans),
            "bytes": sum(s.size for s in scans),
            "combined_sha256": digest.hexdigest(),
        },
    }


def _copy_history(conn: Any, previous_db: Path) -> None:
    if not previous_db.is_file():
        return
    try:
        conn.execute(
            "ATTACH DATABASE ? AS previous", (f"{previous_db.resolve().as_uri()}?mode=ro",)
        )
    except Exception:  # banco anterior ilegível não impede reconstrução
        logger.warning("Histórico anterior não pôde ser anexado.")
        return
    try:
        conn.execute(
            "INSERT INTO import_runs (id, started_at, finished_at, status, trigger, app_version, "
            "schema_version, source_manifest, counts, duration_seconds) "
            "SELECT id, started_at, finished_at, status, trigger, app_version, schema_version, "
            "source_manifest, counts, duration_seconds FROM previous.import_runs ORDER BY id"
        )
    except Exception:
        logger.warning("Histórico anterior incompatível; não copiado.")
    finally:
        conn.execute("DETACH DATABASE previous")


def _publish(tmp: Path, settings: Settings) -> None:
    target = settings.database_path
    with tmp.open("rb") as fh:
        os.fsync(fh.fileno())
    if target.exists():
        backup_tmp = settings.storage_dir / f"{TEMP_PREFIX}backup-{uuid.uuid4().hex}"
        os.link(target, backup_tmp)
        os.replace(backup_tmp, settings.backup_database_path)
    os.replace(tmp, target)  # atômico no mesmo sistema de arquivos
    dir_fd = os.open(settings.storage_dir, os.O_RDONLY)
    try:
        os.fsync(dir_fd)
    finally:
        os.close(dir_fd)


def _log_attempt(settings: Settings, result: ImportResult, trigger: str) -> None:
    """Registro agregado de cada tentativa (inclusive falhas), sem PII."""
    entry = {
        "started_at": result.started_at,
        "finished_at": result.finished_at,
        "status": result.status,
        "trigger": trigger,
        "run_id": result.run_id,
        "duration_seconds": result.duration_seconds,
        "message": result.message,
        "app_version": __version__,
    }
    try:
        settings.logs_dir.mkdir(parents=True, exist_ok=True)
        with settings.import_log_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError:
        logger.warning("Não foi possível gravar o log de importação.")


def read_last_attempt(settings: Settings) -> dict[str, Any] | None:
    try:
        lines = settings.import_log_path.read_text("utf-8").splitlines()
    except OSError:
        return None
    for line in reversed(lines):
        with suppress(ValueError):
            return json.loads(line)
    return None


def _build(
    settings: Settings,
    tmp: Path,
    trigger: str,
    started_at: str,
    hook: Callable[[str], None],
    started: float,
) -> tuple[int, dict[str, Any]]:
    for required in (settings.input_dir, settings.curricula_dir):
        if not required.is_dir():
            raise FatalImportError(f"Diretório de entrada ausente: {required.name}")
    try:
        overrides = load_column_overrides(settings.csv_column_map_file)
        faculty = read_csv(
            settings.orientadores_csv, ORIENTADORES_SPEC, overrides.get("orientadores")
        )
        students = read_csv(settings.estudantes_csv, ESTUDANTES_SPEC, overrides.get("estudantes"))
    except CsvSourceError as exc:
        raise FatalImportError(str(exc)) from exc
    xml_files, listing_issues = list_xml_files(settings.curricula_dir)
    if not xml_files:
        raise FatalImportError("Nenhum XML encontrado em curriculos/; base anterior preservada.")

    scans = [_scan(p) for p in xml_files]
    scan_issues: list[Issue] = []
    _resolve_duplicates(scans, scan_issues)
    hook("scanned")

    conn = connect_for_build(tmp)
    try:
        create_schema(conn)
        _copy_history(conn, settings.database_path)  # fora da transação (ATTACH/DETACH)
        conn.execute("BEGIN")
        manifest = _manifest([faculty, students], scans)
        run_id = int(
            conn.execute(
                "INSERT INTO import_runs (started_at, status, trigger, app_version, "
                "schema_version, source_manifest, counts) "
                "VALUES (?, 'building', ?, ?, ?, ?, '{}')",
                (started_at, trigger, __version__, SCHEMA_VERSION, json.dumps(manifest)),
            ).lastrowid
        )  # type: ignore[arg-type]
        loader = Loader(conn, run_id)
        for issue in [*faculty.issues, *students.issues, *listing_issues, *scan_issues]:
            loader.add_issue(issue)
        loader.load_faculty(faculty)
        loader.load_students(students)
        loader.load_csv_quality(faculty)
        loader.load_csv_quality(students)
        hook("registry_loaded")

        for s in scans:
            if s.status == "imported":
                s.researcher_id = loader.registry.by_lattes_id.get(s.internal_id or "")
                if s.researcher_id is None:
                    s.status = "orphan"
                    s.issue = Issue(
                        "xml",
                        s.path.name,
                        "xml_orphan",
                        "warning",
                        "Currículo sem correspondência no cadastro; conteúdo não importado.",
                    )
            curriculum_id = int(
                conn.execute(
                    "INSERT INTO curricula (researcher_id, file_name, file_sha256, file_size, "
                    "lattes_id_from_file, lattes_id_internal, updated_at, updated_raw, status) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        s.researcher_id,
                        s.path.name,
                        s.sha256,
                        s.size,
                        s.file_id,
                        s.internal_id if is_valid_lattes_id(s.internal_id) else None,
                        s.updated_at,
                        s.updated_raw,
                        s.status,
                    ),
                ).lastrowid
            )  # type: ignore[arg-type]
            if s.issue:
                loader.add_issue(s.issue)
            if s.status != "imported" or s.researcher_id is None:
                continue
            # Segundo parsing, um XML por vez: memória limitada ao currículo corrente.
            cv = extract_curriculum(parse_root(s.path.read_bytes()))
            loader.load_curriculum(curriculum_id, s.researcher_id, cv)
            if cv.replacement_char_count:
                conn.execute(
                    "UPDATE curricula SET replacement_char_count = ? WHERE id = ?",
                    (cv.replacement_char_count, curriculum_id),
                )
                loader.add_issue(
                    Issue(
                        "xml",
                        s.path.name,
                        "replacement_character",
                        "warning",
                        f"{cv.replacement_char_count} ocorrência(s) de U+FFFD; "
                        "mantidas sem correção.",
                    )
                )
            for sup in cv.supervisions:
                if sup["field_conflicts"]:
                    loader.add_issue(
                        Issue(
                            "xml",
                            f"{s.path.name}:{sup['xml_ref']}",
                            "supervision_field_conflict",
                            "warning",
                            "Orientação com aliases conflitantes em: "
                            f"{', '.join(sup['field_conflicts'])}; nenhum valor selecionado.",
                        )
                    )
            if cv.ignored_supervision_children:
                loader.add_issue(
                    Issue(
                        "xml",
                        s.path.name,
                        "xml_unprocessed_elements",
                        "info",
                        f"{cv.ignored_supervision_children} elemento(s) nos agrupadores de "
                        "orientação não são orientações; não contados.",
                    )
                )
            parsed = {
                "VINCULOS": len(cv.professional),
                "PROJETO-DE-PESQUISA": len(cv.projects),
                "INTEGRANTES-DO-PROJETO": sum(len(p["members"]) for p in cv.projects),
            }
            for tag, n in parsed.items():
                if cv.section_counts.get(tag, 0) != n:
                    loader.add_issue(
                        Issue(
                            "xml",
                            s.path.name,
                            "xml_unprocessed_elements",
                            "warning",
                            f"{tag}: {cv.section_counts.get(tag, 0)} no XML, "
                            f"{n} extraídos (fora da estrutura esperada).",
                        )
                    )
        hook("curricula_loaded")

        for (researcher_id,) in conn.execute(
            "SELECT r.id FROM researchers r WHERE r.lattes_id IS NOT NULL AND NOT EXISTS ("
            "SELECT 1 FROM curricula c WHERE c.researcher_id = r.id AND c.status = 'imported')"
        ).fetchall():
            loader.add_issue(
                Issue(
                    "registry",
                    f"researcher:{researcher_id}",
                    "missing_curriculum",
                    "warning",
                    "Pesquisador do cadastro sem XML associado.",
                )
            )

        if conn.execute("PRAGMA foreign_key_check").fetchall():
            raise FatalImportError("Verificação de chaves estrangeiras falhou; base não publicada.")
        counts = collect_summary(conn)
        conn.execute(
            "UPDATE import_runs SET status = 'success', finished_at = ?, counts = ?, "
            "duration_seconds = ? WHERE id = ?",
            (_now(), json.dumps(counts), round(time.monotonic() - started, 3), run_id),
        )
        conn.execute("COMMIT")
        integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
        if integrity != "ok":
            raise FatalImportError(
                "Verificação de integridade do SQLite falhou; base não publicada."
            )
        hook("verified")
        return run_id, counts
    finally:
        conn.close()


def run_import(
    settings: Settings, trigger: str = "cli", hook: Callable[[str], None] | None = None
) -> ImportResult:
    """Executa a reconstrução. `hook` permite testes de interrupção entre etapas."""
    started = time.monotonic()
    result = ImportResult(status="failed", message="", started_at=_now())
    tmp = settings.storage_dir / f"{TEMP_PREFIX}{uuid.uuid4().hex}.db"
    try:
        with import_lock(settings):
            for stale in settings.storage_dir.glob(f"{TEMP_PREFIX}*"):
                stale.unlink(missing_ok=True)
            try:
                run_id, counts = _build(
                    settings,
                    tmp,
                    trigger,
                    result.started_at or _now(),
                    hook or (lambda _stage: None),
                    started,
                )
                _publish(tmp, settings)
                result.status, result.run_id, result.counts = "success", run_id, counts
                result.message = "Importação concluída e publicada."
            except FatalImportError as exc:
                result.message = str(exc)
            except Exception as exc:
                logger.exception("Falha inesperada na importação")
                result.message = (
                    f"Falha inesperada ({type(exc).__name__}); base anterior preservada."
                )
            finally:
                tmp.unlink(missing_ok=True)
    except ImportBusyError as exc:
        result.status, result.message = "busy", str(exc)
        result.finished_at = _now()
        return result
    result.finished_at = _now()
    result.duration_seconds = round(time.monotonic() - started, 3)
    _log_attempt(settings, result, trigger)
    logger.info("Importação %s em %.2fs", result.status, result.duration_seconds or 0)
    return result
