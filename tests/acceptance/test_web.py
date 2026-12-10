"""Aceite HTTP com TestClient sobre dados sintéticos (AC-02, AC-09, AC-18 em escopo sintético)."""

import time

import pytest
from fastapi.testclient import TestClient

from fixtures.synthetic import FACULTY_ROWS, STUDENT_HEADER, STUDENT_ROWS, csv_bytes
from lattes_analytics.config import Settings
from lattes_analytics.ingestion.importer import is_import_running, run_import
from lattes_analytics.main import create_app


def _client(settings: Settings) -> TestClient:
    return TestClient(create_app(settings), base_url="http://127.0.0.1:8081")


def _wait_idle(settings: Settings, timeout: float = 30.0) -> None:
    deadline = time.monotonic() + timeout
    while is_import_running(settings) or not settings.import_log_path.exists():
        if time.monotonic() > deadline:
            pytest.fail("importação não terminou no prazo")
        time.sleep(0.05)


def test_health_and_empty_state(data_dir):
    settings = Settings.from_data_dir(data_dir)
    client = _client(settings)
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["database"] == "empty"
    page = client.get("/")
    assert page.status_code == 200
    assert "Nenhuma base importada" in page.text
    assert "Importar dados" in page.text
    issues = client.get("/importacao/problemas")
    assert issues.status_code == 200 and "Nenhuma base importada" in issues.text


def test_security_headers_and_local_assets(data_dir):
    client = _client(Settings.from_data_dir(data_dir))
    page = client.get("/")
    assert "default-src 'self'" in page.headers["content-security-policy"]
    assert page.headers["x-content-type-options"] == "nosniff"
    assert "cdn" not in page.text.lower() and "https://" not in page.text
    for asset in (
        "/static/vendor/bootstrap/bootstrap.min.css",
        "/static/vendor/bootstrap/bootstrap.bundle.min.js",
        "/static/js/app.js",
    ):
        assert client.get(asset).status_code == 200, asset


def test_web_trigger_imports_and_page_shows_counts(dataset):
    settings, _ = dataset
    client = _client(settings)
    response = client.post(
        "/importacao", follow_redirects=False, headers={"Origin": "http://127.0.0.1:8081"}
    )
    assert response.status_code == 303
    _wait_idle(settings)
    assert client.get("/health").json()["database"] == "ready"
    page = client.get("/")
    assert "Reimportar dados" in page.text
    assert "ARTIGO-PUBLICADO" in page.text
    assert "Contagens brutas por categoria" in page.text
    status = client.get("/api/importacao/status").json()
    assert status["running"] is False and status["last_attempt"]["status"] == "success"


@pytest.mark.parametrize(
    "headers",
    [
        # Navegador real: Referrer-Policy no-referrer => Origin "null" e sem Referer.
        {"Origin": "null", "Sec-Fetch-Site": "same-origin"},
        {"Sec-Fetch-Site": "same-origin"},
        {"Origin": "http://127.0.0.1:8081", "Sec-Fetch-Site": "same-origin"},
        {},  # cliente local sem cabeçalhos de navegador
    ],
)
def test_legitimate_browser_trigger_is_accepted_def_claude_01(dataset, headers):
    settings, _ = dataset
    client = _client(settings)
    response = client.post("/importacao", follow_redirects=False, headers=headers)
    assert response.status_code == 303
    assert response.headers["location"] == "/?importacao=iniciada"
    _wait_idle(settings)
    page = client.get("/")
    assert "Última tentativa" in page.text and "Reimportar dados" in page.text
    assert client.get("/api/importacao/status").json()["last_attempt"]["trigger"] == "web"


def test_cross_origin_trigger_is_rejected(dataset):
    settings, _ = dataset
    client = _client(settings)
    response = client.post("/importacao", headers={"Origin": "http://evil.example"})
    assert response.status_code == 403
    response = client.post("/importacao", headers={"Sec-Fetch-Site": "cross-site"})
    assert response.status_code == 403
    response = client.post(
        "/importacao", headers={"Origin": "null", "Sec-Fetch-Site": "cross-site"}
    )
    assert response.status_code == 403
    assert not settings.database_path.exists()


def test_web_trigger_can_be_disabled(dataset):
    settings, _ = dataset
    disabled = Settings.from_data_dir(settings.data_dir, web_import_enabled=False)
    client = _client(disabled)
    assert client.post("/importacao").status_code == 403
    assert "Importar dados" not in client.get("/").text


def test_failed_import_is_reported_and_previous_base_kept(dataset):
    settings, _ = dataset
    run_import(settings)
    (settings.input_dir / "estudantes.csv").write_bytes(csv_bytes(["Telefone"], [["1"]]))
    run_import(settings, trigger="web")
    page = _client(settings).get("/")
    assert "Última tentativa falhou" in page.text
    assert "base publicada anteriormente foi preservada" in page.text
    assert "Orientadores" in page.text  # contagens anteriores continuam visíveis


def test_restart_preserves_data(dataset):
    settings, _ = dataset
    run_import(settings)
    first = _client(settings).get("/").text
    restarted = _client(Settings.from_data_dir(settings.data_dir))  # nova instância da app
    assert restarted.get("/health").json()["database"] == "ready"
    assert "Reimportar dados" in restarted.get("/").text
    assert str(len(FACULTY_ROWS)) in first


def test_issue_page_filters_and_escapes_content(dataset):
    settings, _ = dataset
    rows = [list(r) for r in STUDENT_ROWS]
    rows[3][5] = "<script>alert('x')</script>"
    (settings.input_dir / "estudantes.csv").write_bytes(csv_bytes(STUDENT_HEADER, rows))
    xss_file = settings.curricula_dir / "<img src=x onerror=alert(1)>.xml"
    xss_file.write_bytes(b"<quebrado>")
    run_import(settings)
    client = _client(settings)
    page = client.get("/importacao/problemas", params={"severidade": "error"})
    assert page.status_code == 200
    assert "<img src=x" not in page.text
    assert "&lt;img src=x onerror=alert(1)&gt;.xml" in page.text
    assert "badge text-bg-danger" in page.text and "text-bg-warning" not in page.text
    invalid = client.get("/importacao/problemas", params={"severidade": "' OR 1=1 --"})
    assert invalid.status_code == 200  # valor fora da lista é ignorado; SQL parametrizado
    by_cat = client.get("/importacao/problemas", params={"categoria": "invalid_lattes_id"})
    assert "invalid_lattes_id" in by_cat.text and "xml_malformed</td>" not in by_cat.text
