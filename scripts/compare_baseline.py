"""Comparação EXTERNA entre a base publicada e um baseline agregado (ex.: LAT-01D).

Uso (operador, dentro do container, sem enviar conteúdo ao agente):
    docker compose run --rm --no-deps \
        -v ./evidence/LAT-01D-baseline.json:/baseline.json:ro \
        app python /app/scripts/compare_baseline.py /baseline.json

Imprime apenas contagens agregadas e PASS/FAIL por critério. Nenhum valor do baseline é
usado pela lógica de negócio da aplicação. Código de saída: 0 se todos PASS, 1 caso contrário,
3 se não houver base publicada.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

from lattes_analytics.config import Settings
from lattes_analytics.database.connection import read_connection
from lattes_analytics.reporting.summary import collect_summary


def _get(data: dict[str, Any], *path: str) -> Any:
    for key in path:
        data = data[key]
    return data


Check = tuple[str, str, Callable[[dict[str, Any]], Any], tuple[str, ...]]

CHECKS: list[Check] = [
    (
        "AC-03",
        "orientadores",
        lambda s: s["registry"]["faculty"],
        ("reconciliation", "csv_rows", "orientadores"),
    ),
    (
        "AC-04",
        "registros acadêmicos discentes",
        lambda s: s["registry"]["student_enrollments"],
        ("reconciliation", "csv_rows", "estudantes"),
    ),
    (
        "AC-05",
        "estudantes distintos",
        lambda s: s["registry"]["students_distinct"],
        ("reconciliation", "csv_distinct_ids", "estudantes"),
    ),
    (
        "AC-06",
        "XMLs válidos (importados)",
        lambda s: s["curricula"]["imported"],
        ("reconciliation", "xml_valid_distinct_ids"),
    ),
    (
        "AC-07",
        "correspondências currículo-cadastro",
        lambda s: (
            s["curricula"]["faculty_with_curriculum"] + s["curricula"]["students_with_curriculum"]
        ),
        ("reconciliation", "xml_valid_distinct_ids"),
    ),
    (
        "AC-08a",
        "estudantes sem XML",
        lambda s: s["curricula"]["students_without_curriculum"],
        ("reconciliation", "csv_ids_missing_xml", "estudantes"),
    ),
    (
        "AC-08b",
        "estudantes com ID inválido",
        lambda s: s["registry"]["students_invalid_or_missing_id"],
        ("reconciliation", "csv_invalid_id_count", "estudantes"),
    ),
    (
        "AC-08c",
        "XMLs órfãos",
        lambda s: s["curricula"]["orphan"],
        ("reconciliation", "xml_ids_not_in_csv"),
    ),
    (
        "AC-10",
        "artigos publicados brutos",
        lambda s: s["raw_counts"]["publications_by_category"]["ARTIGO-PUBLICADO"],
        ("selected_elements", "ARTIGO-PUBLICADO", "occurrences"),
    ),
    (
        "AC-11",
        "trabalhos em eventos brutos",
        lambda s: s["raw_counts"]["publications_by_category"]["TRABALHO-EM-EVENTOS"],
        ("selected_elements", "TRABALHO-EM-EVENTOS", "occurrences"),
    ),
    (
        "AC-12",
        "projetos brutos",
        lambda s: s["raw_counts"]["projects"],
        ("selected_elements", "PROJETO-DE-PESQUISA", "occurrences"),
    ),
    (
        "AC-13",
        "vínculos profissionais brutos",
        lambda s: s["raw_counts"]["professional_links"],
        ("selected_elements", "VINCULOS", "occurrences"),
    ),
    (
        "INFO",
        "livros brutos",
        lambda s: s["raw_counts"]["publications_by_category"]["LIVRO-PUBLICADO-OU-ORGANIZADO"],
        ("selected_elements", "LIVRO-PUBLICADO-OU-ORGANIZADO", "occurrences"),
    ),
    (
        "INFO",
        "capítulos brutos",
        lambda s: s["raw_counts"]["publications_by_category"]["CAPITULO-DE-LIVRO-PUBLICADO"],
        ("selected_elements", "CAPITULO-DE-LIVRO-PUBLICADO", "occurrences"),
    ),
    (
        "INFO",
        "trabalhos técnicos brutos",
        lambda s: s["raw_counts"]["publications_by_category"]["TRABALHO-TECNICO"],
        ("selected_elements", "TRABALHO-TECNICO", "occurrences"),
    ),
    (
        "INFO",
        "integrantes de projetos",
        lambda s: s["raw_counts"]["project_members"],
        ("selected_elements", "INTEGRANTES-DO-PROJETO", "occurrences"),
    ),
    (
        "INFO",
        "projetos com seção de financiadores",
        lambda s: s["raw_counts"]["projects_with_funders_section"],
        ("selected_elements", "FINANCIADORES-DO-PROJETO", "occurrences"),
    ),
    (
        "INFO",
        "formações MESTRADO",
        lambda s: s["raw_counts"]["education_by_level"].get("MESTRADO", 0),
        ("selected_elements", "MESTRADO", "occurrences"),
    ),
    (
        "INFO",
        "participações em congresso",
        lambda s: s["raw_counts"]["event_participations_by_category"]["PARTICIPACAO-EM-CONGRESSO"],
        ("selected_elements", "PARTICIPACAO-EM-CONGRESSO", "occurrences"),
    ),
]


def compare(summary: dict[str, Any], baseline: dict[str, Any]) -> list[dict[str, Any]]:
    results = []
    for ac, label, actual_fn, path in CHECKS:
        try:
            expected = _get(baseline, *path)
        except (KeyError, TypeError):
            expected = None
        actual = actual_fn(summary)
        if expected is None:
            verdict = "NOT_RUN"
        else:
            verdict = "PASS" if actual == expected else ("FAIL" if ac != "INFO" else "DIFF")
        if ac == "INFO" and verdict == "PASS":
            verdict = "MATCH"
        results.append(
            {
                "criterion": ac,
                "metric": label,
                "actual": actual,
                "baseline": expected,
                "result": verdict,
            }
        )
    return results


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__)
        return 2
    baseline = json.loads(Path(argv[1]).read_text("utf-8"))
    settings = Settings.from_env()
    with read_connection(settings.database_path) as conn:
        if conn is None:
            print("Nenhuma base publicada; execute a importação antes.")
            return 3
        summary = collect_summary(conn)
    results = compare(summary, baseline)
    width = max(len(r["metric"]) for r in results)
    for r in results:
        print(
            f"{r['criterion']:<7} {r['metric']:<{width}}  atual={r['actual']!s:>6}  "
            f"baseline={r['baseline']!s:>6}  {r['result']}"
        )
    print(json.dumps({"results": results}, ensure_ascii=False))
    return 0 if all(r["result"] != "FAIL" for r in results) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
