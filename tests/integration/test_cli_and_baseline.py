import importlib.util
import json
from pathlib import Path

import pytest

from fixtures.synthetic import default_curricula, expected_counts
from lattes_analytics import cli

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "compare_baseline.py"


def _load_compare():
    spec = importlib.util.spec_from_file_location("compare_baseline", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def env(dataset, monkeypatch):
    settings, curricula = dataset
    monkeypatch.setenv("LATTES_DATA_DIR", str(settings.data_dir))
    return settings, curricula


def test_cli_import_and_summary_exit_codes(env, capsys):
    assert cli.main(["summary"]) == cli.EXIT_NO_DATA
    capsys.readouterr()
    assert cli.main(["import", "--json"]) == cli.EXIT_OK
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "success"
    assert cli.main(["summary"]) == cli.EXIT_OK
    summary = json.loads(capsys.readouterr().out)
    assert summary["summary"]["registry"]["faculty"] == 3
    assert "Ana" not in json.dumps(summary, ensure_ascii=False)  # saída agregada, sem nomes


def test_cli_import_failure_exit_code(env, capsys):
    settings, _ = env
    (settings.input_dir / "estudantes.csv").unlink()
    assert cli.main(["import"]) == cli.EXIT_FAILED
    assert "[failed]" in capsys.readouterr().out


def _baseline(**overrides):
    exp = expected_counts(default_curricula())
    base = {
        "reconciliation": {
            "csv_rows": {"orientadores": 3, "estudantes": 5},
            "csv_distinct_ids": {"estudantes": 4},
            "csv_invalid_id_count": {"estudantes": 1},
            "xml_valid_distinct_ids": 6,
            "csv_ids_missing_xml": {"estudantes": 1},
            "xml_ids_not_in_csv": 0,
        },
        "selected_elements": {
            "ARTIGO-PUBLICADO": {"occurrences": exp["ARTIGO-PUBLICADO"]},
            "TRABALHO-EM-EVENTOS": {"occurrences": exp["TRABALHO-EM-EVENTOS"]},
            "PROJETO-DE-PESQUISA": {"occurrences": exp["projects"]},
            "VINCULOS": {"occurrences": exp["professional_links"]},
        },
    }
    base["selected_elements"].update(overrides)
    return base


def test_compare_baseline_pass_and_fail(env, tmp_path, capsys):
    cli.main(["import"])
    capsys.readouterr()
    compare = _load_compare()
    good = tmp_path / "good.json"
    good.write_text(json.dumps(_baseline()))
    assert compare.main(["x", str(good)]) == 0
    out = capsys.readouterr().out
    assert "AC-13" in out and "FAIL" not in out
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps(_baseline(VINCULOS={"occurrences": 999})))
    assert compare.main(["x", str(bad)]) == 1
    assert "FAIL" in capsys.readouterr().out
