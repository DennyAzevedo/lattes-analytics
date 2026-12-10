"""Resumo agregado da importação (contagens brutas e cobertura). Sem nomes nem IDs."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from lattes_analytics.ingestion.xml_parser import (
    EVENT_PARTICIPATION_TAGS,
    KNOWN_PRODUCTION_TAGS,
    PRODUCTION_CATEGORIES,
)


def _scalar(conn: sqlite3.Connection, sql: str, params: tuple[Any, ...] = ()) -> int:
    row = conn.execute(sql, params).fetchone()
    return int(row[0] or 0)


def _grouped(conn: sqlite3.Connection, sql: str) -> dict[str, int]:
    return {str(key) if key is not None else "desconhecido": int(n) for key, n in conn.execute(sql)}


def collect_summary(conn: sqlite3.Connection) -> dict[str, Any]:
    """Contagens agregadas do banco. Mesma função usada no registro da importação e na UI."""
    curricula_status = _grouped(conn, "SELECT status, COUNT(*) FROM curricula GROUP BY status")
    publications = _grouped(conn, "SELECT category, COUNT(*) FROM publications GROUP BY category")
    participations = _grouped(
        conn, "SELECT category, COUNT(*) FROM event_participations GROUP BY category"
    )
    with_cv = (
        "EXISTS (SELECT 1 FROM curricula c WHERE c.researcher_id = r.id AND c.status = 'imported')"
    )
    return {
        "registry": {
            "faculty": _scalar(conn, "SELECT COUNT(*) FROM researchers WHERE is_faculty = 1"),
            "students_distinct": _scalar(
                conn, "SELECT COUNT(*) FROM researchers WHERE is_student = 1"
            ),
            "both_roles": _scalar(
                conn, "SELECT COUNT(*) FROM researchers WHERE is_faculty = 1 AND is_student = 1"
            ),
            "student_enrollments": _scalar(conn, "SELECT COUNT(*) FROM academic_enrollments"),
            "researchers_total": _scalar(conn, "SELECT COUNT(*) FROM researchers"),
            "researchers_invalid_or_missing_id": _scalar(
                conn, "SELECT COUNT(*) FROM researchers WHERE lattes_id IS NULL"
            ),
            "students_invalid_or_missing_id": _scalar(
                conn, "SELECT COUNT(*) FROM researchers WHERE is_student = 1 AND lattes_id IS NULL"
            ),
            "faculty_invalid_or_missing_id": _scalar(
                conn, "SELECT COUNT(*) FROM researchers WHERE is_faculty = 1 AND lattes_id IS NULL"
            ),
            "enrollments_by_level": _grouped(
                conn,
                "SELECT level, COUNT(*) FROM academic_enrollments GROUP BY level ORDER BY level",
            ),
            "enrollments_by_advisor_status": _grouped(
                conn,
                "SELECT advisor_match_status, COUNT(*) FROM academic_enrollments "
                "GROUP BY advisor_match_status",
            ),
        },
        "curricula": {
            "xml_files": sum(curricula_status.values()),
            "by_status": curricula_status,
            "imported": curricula_status.get("imported", 0),
            "orphan": curricula_status.get("orphan", 0),
            "faculty_with_curriculum": _scalar(
                conn,
                f"SELECT COUNT(*) FROM researchers r WHERE r.is_faculty = 1 AND {with_cv}",  # noqa: S608
            ),
            "students_with_curriculum": _scalar(
                conn,
                f"SELECT COUNT(*) FROM researchers r WHERE r.is_student = 1 AND {with_cv}",  # noqa: S608
            ),
            "faculty_without_curriculum": _scalar(
                conn,
                f"SELECT COUNT(*) FROM researchers r WHERE r.is_faculty = 1 AND NOT {with_cv}",  # noqa: S608
            ),
            "students_without_curriculum": _scalar(
                conn,
                f"SELECT COUNT(*) FROM researchers r WHERE r.is_student = 1 AND NOT {with_cv}",  # noqa: S608
            ),
            "students_without_curriculum_invalid_id": _scalar(
                conn,
                "SELECT COUNT(*) FROM researchers r WHERE r.is_student = 1 "  # noqa: S608
                f"AND r.lattes_id IS NULL AND NOT {with_cv}",
            ),
            "replacement_chars": _scalar(conn, "SELECT SUM(replacement_char_count) FROM curricula"),
        },
        "raw_counts": {
            "publications_by_category": {
                **{c.tag: publications.get(c.tag, 0) for c in PRODUCTION_CATEGORIES},
                **{k: v for k, v in sorted(publications.items()) if k not in KNOWN_PRODUCTION_TAGS},
            },
            "publication_authors": _scalar(conn, "SELECT COUNT(*) FROM publication_authors"),
            "projects": _scalar(conn, "SELECT COUNT(*) FROM projects"),
            "project_members": _scalar(conn, "SELECT COUNT(*) FROM project_members"),
            "projects_with_funders_section": _scalar(
                conn, "SELECT COUNT(*) FROM projects WHERE has_funders_section = 1"
            ),
            "project_funders": _scalar(conn, "SELECT COUNT(*) FROM project_funders"),
            "professional_links": _scalar(conn, "SELECT COUNT(*) FROM professional_activities"),
            "professional_activities_with_links": _scalar(
                conn,
                "SELECT COUNT(*) FROM (SELECT DISTINCT curriculum_id, activity_ref "
                "FROM professional_activities)",
            ),
            "education_by_level": _grouped(
                conn, "SELECT level, COUNT(*) FROM academic_education GROUP BY level ORDER BY level"
            ),
            "supervisions_by_category": _grouped(
                conn,
                "SELECT category, COUNT(*) FROM supervisions GROUP BY category ORDER BY category",
            ),
            "event_participations_by_category": {
                t: participations.get(t, 0) for t in EVENT_PARTICIPATION_TAGS
            },
            "institutions": _scalar(conn, "SELECT COUNT(*) FROM institutions"),
        },
        "issues": {
            "by_severity": _grouped(
                conn, "SELECT severity, COUNT(*) FROM import_issues GROUP BY severity"
            ),
            "by_category": _grouped(
                conn,
                "SELECT severity || ':' || category, COUNT(*) FROM import_issues "
                "GROUP BY severity, category ORDER BY severity, category",
            ),
        },
    }


def latest_run(conn: sqlite3.Connection) -> dict[str, Any] | None:
    row = conn.execute("SELECT * FROM import_runs ORDER BY id DESC LIMIT 1").fetchone()
    if row is None:
        return None
    run = dict(row)
    run["source_manifest"] = json.loads(run["source_manifest"])
    run["counts"] = json.loads(run["counts"])
    return run
