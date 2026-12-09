"""CLI: `lattes-analytics import` e `lattes-analytics summary` (saída agregada, sem PII)."""

from __future__ import annotations

import argparse
import json
import logging
import sys

from lattes_analytics import __version__
from lattes_analytics.config import Settings
from lattes_analytics.database.connection import read_connection
from lattes_analytics.ingestion.importer import run_import
from lattes_analytics.reporting.summary import collect_summary, latest_run

EXIT_OK, EXIT_FAILED, EXIT_BUSY, EXIT_NO_DATA = 0, 1, 2, 3


def _cmd_import(settings: Settings, as_json: bool) -> int:
    result = run_import(settings, trigger="cli")
    payload = {
        "status": result.status,
        "message": result.message,
        "run_id": result.run_id,
        "duration_seconds": result.duration_seconds,
        "counts": result.counts,
    }
    if as_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(f"[{result.status}] {result.message} (duração: {result.duration_seconds}s)")
        if result.counts:
            print(json.dumps(result.counts, ensure_ascii=False, indent=2))
    return {"success": EXIT_OK, "busy": EXIT_BUSY}.get(result.status, EXIT_FAILED)


def _cmd_summary(settings: Settings) -> int:
    with read_connection(settings.database_path) as conn:
        if conn is None:
            print(json.dumps({"status": "empty", "message": "Nenhuma base publicada."}))
            return EXIT_NO_DATA
        run = latest_run(conn)
        payload = {
            "app_version": __version__,
            "last_run": None
            if run is None
            else {
                k: run[k]
                for k in (
                    "id",
                    "started_at",
                    "finished_at",
                    "status",
                    "trigger",
                    "schema_version",
                    "duration_seconds",
                    "source_manifest",
                )
            },
            "summary": collect_summary(conn),
        }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return EXIT_OK


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="lattes-analytics", description=__doc__)
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)
    imp = sub.add_parser(
        "import", help="Reconstrói a base a partir de data/input (somente leitura)."
    )
    imp.add_argument("--json", action="store_true", help="Saída JSON agregada.")
    sub.add_parser("summary", help="Contagens agregadas da base publicada (JSON).")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    settings = Settings.from_env()
    if args.command == "import":
        return _cmd_import(settings, args.json)
    return _cmd_summary(settings)


if __name__ == "__main__":
    sys.exit(main())
