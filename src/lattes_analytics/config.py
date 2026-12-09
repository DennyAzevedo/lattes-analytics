"""Configuração por variáveis de ambiente (sem segredos)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

DEFAULT_DATA_DIR = "/data"
ORIENTADORES_FILE = "lista-de-orientadores.csv"
ESTUDANTES_FILE = "estudantes.csv"
CURRICULA_DIR = "curriculos"
DATABASE_FILE = "lattes.db"
INSTITUTION_CONFIG_FILE = "instituicao.json"


@dataclass(frozen=True)
class Settings:
    """Caminhos usados pela aplicação. `input_dir` é tratado como somente leitura."""

    data_dir: Path
    input_dir: Path
    storage_dir: Path
    exports_dir: Path
    logs_dir: Path
    csv_column_map_file: Path | None = None
    web_import_enabled: bool = True
    # INC-02: configuração institucional explícita (padrão: input/instituicao.json) e data de
    # referência ISO YYYY-MM-DD (padrão: data corrente local). Nenhuma exige reimportação.
    institution_config_file: Path | None = None
    reference_date: str | None = None

    @property
    def database_path(self) -> Path:
        return self.storage_dir / DATABASE_FILE

    @property
    def backup_database_path(self) -> Path:
        return self.storage_dir / f"{DATABASE_FILE}.previous"

    @property
    def lock_path(self) -> Path:
        return self.storage_dir / ".import.lock"

    @property
    def import_log_path(self) -> Path:
        return self.logs_dir / "import-runs.jsonl"

    @property
    def orientadores_csv(self) -> Path:
        return self.input_dir / ORIENTADORES_FILE

    @property
    def estudantes_csv(self) -> Path:
        return self.input_dir / ESTUDANTES_FILE

    @property
    def curricula_dir(self) -> Path:
        return self.input_dir / CURRICULA_DIR

    @property
    def institution_config_path(self) -> Path:
        return self.institution_config_file or self.input_dir / INSTITUTION_CONFIG_FILE

    @classmethod
    def from_data_dir(cls, data_dir: Path | str, **overrides: object) -> Settings:
        base = Path(data_dir)
        values: dict[str, object] = {
            "data_dir": base,
            "input_dir": base / "input",
            "storage_dir": base / "storage",
            "exports_dir": base / "exports",
            "logs_dir": base / "logs",
        }
        values.update(overrides)
        return cls(**values)  # type: ignore[arg-type]

    @classmethod
    def from_env(cls) -> Settings:
        env = os.environ
        base = Path(env.get("LATTES_DATA_DIR", DEFAULT_DATA_DIR))
        overrides: dict[str, object] = {}
        for key, name in (
            ("input_dir", "LATTES_INPUT_DIR"),
            ("storage_dir", "LATTES_STORAGE_DIR"),
            ("exports_dir", "LATTES_EXPORTS_DIR"),
            ("logs_dir", "LATTES_LOGS_DIR"),
        ):
            if env.get(name):
                overrides[key] = Path(env[name])
        if env.get("LATTES_CSV_COLUMN_MAP_FILE"):
            overrides["csv_column_map_file"] = Path(env["LATTES_CSV_COLUMN_MAP_FILE"])
        if env.get("LATTES_INSTITUTION_CONFIG_FILE"):
            overrides["institution_config_file"] = Path(env["LATTES_INSTITUTION_CONFIG_FILE"])
        if env.get("LATTES_REFERENCE_DATE"):
            overrides["reference_date"] = env["LATTES_REFERENCE_DATE"].strip()
        flag = env.get("LATTES_WEB_IMPORT_ENABLED", "true").strip().casefold()
        overrides["web_import_enabled"] = flag not in {"0", "false", "no", "nao", "não"}
        return cls.from_data_dir(base, **overrides)
