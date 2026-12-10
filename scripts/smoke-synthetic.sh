#!/usr/bin/env bash
# Validação reprodutível (INC-01 a INC-05) em Docker usando SOMENTE dados sintéticos.
# Não lê data/ real: usa um diretório temporário via LATTES_DATA_ROOT e outra porta/projeto.
# Uso: scripts/smoke-synthetic.sh [diretório-de-saída-da-evidência]
set -uo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUT="${1:-$ROOT/evidence/INC-02}"
WORK="$(mktemp -d)"
PROJECT="lattes-claude-smoke"
PORT="${SMOKE_PORT:-18081}"
BASE="http://127.0.0.1:${PORT}"
export LATTES_DATA_ROOT="$WORK/data" LATTES_HTTP_PORT="$PORT"
export LATTES_UID="$(id -u)" LATTES_GID="$(id -g)"
mkdir -p "$OUT"
LOG="$OUT/smoke-synthetic.log"
: > "$LOG"
FAILS=0

compose() { docker compose -p "$PROJECT" -f "$ROOT/compose.yaml" "$@"; }
record() {  # record <id> <descrição> <exit-code>
  local verdict=PASS; [ "$3" -eq 0 ] || { verdict=FAIL; FAILS=$((FAILS + 1)); }
  printf '%-10s %-60s exit=%s %s\n' "$1" "$2" "$3" "$verdict" | tee -a "$LOG"
}
cleanup() { compose down --remove-orphans >/dev/null 2>&1; rm -rf "$WORK"; }
trap cleanup EXIT

echo "# smoke-synthetic $(date -u +%FT%TZ) workdir=tmp port=$PORT" | tee -a "$LOG"

# 1. Testes (Ruff + pytest) no estágio de testes Python 3.13.
start=$(date +%s)
docker build --network host --target test -t lattes-claude-test:inc02 "$ROOT" >"$WORK/build-test.log" 2>&1
record BUILD-TEST "docker build --target test" $?
docker run --rm lattes-claude-test:inc02 >"$OUT/tests-docker.log" 2>&1
record TESTS "ruff check + ruff format --check + pytest (container)" $?

# 2. Dados sintéticos.
mkdir -p "$WORK/data"
# Fixture mínima integrada do INC-02 (inclui instituicao.json fictício).
docker run --rm --user "$LATTES_UID:$LATTES_GID" -e PYTHONPATH=tests -v "$WORK/data:/out" \
  lattes-claude-test:inc02 python tests/fixtures/inc02.py /out >/dev/null 2>&1
record DATASET "gerar conjunto sintético (fixture normativa INC-02)" $?

# 3. Build e start do runtime via Compose (AC-01, AC-02).
b0=$(date +%s)
if compose build >"$WORK/build-runtime.log" 2>&1; then
  record AC-01 "docker compose build (runtime)" 0
else
  # Fallback documentado: BuildKit sem DNS funcional no host (ver docs/OPERATIONS.md).
  echo "AC-01-compose  docker compose build falhou: $(grep -m1 -oE 'dns error|failed to lookup[^,]*' "$WORK/build-runtime.log" || echo 'ver log')" | tee -a "$LOG"
  docker build --network host --target runtime --build-arg APP_UID="$LATTES_UID" \
    --build-arg APP_GID="$LATTES_GID" -t lattes-claude-app:0.5.1 "$ROOT" >"$WORK/build-runtime2.log" 2>&1
  record AC-01-alt "docker build --network host --target runtime (fallback)" $?
fi
echo "build_runtime_seconds=$(( $(date +%s) - b0 ))" >> "$LOG"
s0=$(date +%s)
compose up -d --no-build >/dev/null 2>&1
ok=1
for _ in $(seq 1 60); do
  if curl -fsS "$BASE/health" >/dev/null 2>&1; then ok=0; break; fi
  sleep 0.5
done
record AC-02a "health disponível após start" $ok
echo "startup_seconds=$(( $(date +%s) - s0 ))" >> "$LOG"
curl -fsS "$BASE/health" | tee -a "$LOG"; echo >> "$LOG"
curl -fsS "$BASE/" | grep -q "Nenhuma base importada"
record AC-02b "estado inicial vazio compreensível" $?
user=$(compose exec -T app id -u); [ "$user" != "0" ]
record SEC-UID "container executa como não root (uid=$user)" $?

# 4. Importação via interface (POST) e via CLI.
code=$(curl -s -o /dev/null -w '%{http_code}' -X POST -H "Origin: $BASE" "$BASE/importacao")
[ "$code" = "303" ]; record WEB-IMPORT "POST /importacao (HTTP $code)" $?
for _ in $(seq 1 60); do
  st=$(curl -fsS "$BASE/api/importacao/status" 2>/dev/null)
  case "$st" in *'"running":false'*'"last_attempt":{'*) break ;; esac
  sleep 0.5
done
curl -fsS "$BASE/api/importacao/status" | grep -q '"last_attempt":{[^}]*"status":"success"'
record WEB-IMPORT2 "importação web concluída com sucesso" $?
curl -fsS "$BASE/" | grep -q "Contagens brutas por categoria"
record UI-COUNTS "página exibe cobertura e contagens brutas" $?
for page in /painel /docentes /estudantes /orientacoes /formacao /qualidade; do
  code=$(curl -s -o /dev/null -w '%{http_code}' "$BASE$page")
  [ "$code" = "200" ]; record INC02-PAGE "GET $page (HTTP $code)" $?
done
for page in /producao /colaboracao /projetos; do
  code=$(curl -s -o /dev/null -w '%{http_code}' "$BASE$page")
  [ "$code" = "200" ]; record INC03-PAGE "GET $page (HTTP $code)" $?
done
for page in /atuacao /eventos /internacionalizacao /bolsas; do
  code=$(curl -s -o /dev/null -w '%{http_code}' "$BASE$page")
  [ "$code" = "200" ]; record INC04-PAGE "GET $page (HTTP $code)" $?
done
curl -fsS "$BASE/painel" | grep -q 'class="dropdown-menu"'
record INC04-NAV "navegação agrupada em menus" $?
# INC-05: exportações (CSV UTF-8 com BOM e ';', XLSX válido), relatório e configuração padrão.
curl -fsS -o "$WORK/formacao.csv" "$BASE/exportar/formacao.csv" \
  && head -c 3 "$WORK/formacao.csv" | od -An -tx1 | grep -q "ef bb bf" \
  && head -1 "$WORK/formacao.csv" | grep -q '"Nome";"ID Lattes"'
record INC05-CSV "exportação CSV (BOM, ponto e vírgula, cabeçalho pt-BR)" $?
for target in /exportar/producao.xlsx /relatorio.xlsx; do
  curl -fsS -o "$WORK/export.xlsx" "$BASE$target" && head -c 2 "$WORK/export.xlsx" | grep -q "PK"
  record INC05-XLSX "GET $target (arquivo XLSX)" $?
done
curl -fsS "$BASE/producao" | grep -q "Período: Últimos 5 anos"
record INC05-PERIOD "período padrão da produção: últimos 5 anos" $?
curl -fsS "$BASE/painel" | grep -q "Configuração institucional"
record INC05-CONFIG "configuração institucional exibida" $?
curl -fsS "$BASE/producao" | grep -q "Não disponível na fonte"
record INC03-QUALIS "produção: Qualis ausente na fonte sinalizado" $?
curl -fsS "$BASE/painel" | grep -q "80,00%"
record INC02-COV "painel: cobertura curricular geral 80,00% (fixture normativa)" $?
curl -fsS "$BASE/painel" | grep -q "66,67%"
record INC02-ORI "painel: cobertura de orientação institucional 66,67% (2/3)" $?
curl -fsS "$BASE/painel?referencia=2030-01-01" | grep -q "Data de referência: <strong>2030-01-01</strong>"
record INC02-REF "data de referência por parâmetro, sem reimportação" $?
code=$(curl -s -o /dev/null -w '%{http_code}' "$BASE/painel?ano=2027%27%20OR%201=1&orientador=abc")
[ "$code" = "200" ]; record INC02-BADF "filtro malformado tratado (HTTP $code)" $?
code=$(curl -s -o /dev/null -w '%{http_code}' "$BASE/estudantes/abc")
[ "$code" = "404" ]; record INC02-404 "perfil inexistente (HTTP $code)" $?
code=$(curl -s -o /dev/null -w '%{http_code}' -X POST -H "Origin: http://evil.example" "$BASE/importacao")
[ "$code" = "403" ]; record SEC-CSRF "POST com origem externa rejeitado (HTTP $code)" $?

EXP="$WORK/data/exports"
compose exec -T app lattes-analytics summary > "$EXP/summary1.json"
record CLI-SUMMARY "lattes-analytics summary" $?
i0=$(date +%s%N)
compose exec -T app lattes-analytics import --json > "$WORK/import2.json"
record AC-09a "reimportação via CLI" $?
echo "reimport_cli_ms=$(( ($(date +%s%N) - i0) / 1000000 ))" >> "$LOG"
compose exec -T app lattes-analytics summary > "$EXP/summary2.json"
compose exec -T app python - /data/exports/summary1.json /data/exports/summary2.json <<'PY'
import json, sys
a, b = (json.load(open(p))["summary"] for p in sys.argv[1:3])
keys = ("registry", "curricula", "raw_counts")
sys.exit(0 if all(a[k] == b[k] for k in keys) else 1)
PY
record AC-09b "reimportação não duplica (contagens idênticas)" $?
cp "$EXP/summary2.json" "$OUT/synthetic-summary.json"

# 5. Falha fatal preserva banco anterior.
h1=$(sha256sum "$WORK/data/storage/lattes.db" 2>/dev/null | cut -d' ' -f1)
mv "$WORK/data/input/estudantes.csv" "$WORK/estudantes.csv.bak"
compose exec -T app lattes-analytics import >/dev/null 2>&1; rc=$?
[ -n "$h1" ] && [ "$rc" -eq 1 ]; record AC-09c "importação sem estudantes.csv falha (exit=$rc)" $?
h2=$(sha256sum "$WORK/data/storage/lattes.db" 2>/dev/null | cut -d' ' -f1)
[ -n "$h1" ] && [ "$h1" = "$h2" ]; record AC-09d "banco anterior preservado após falha fatal" $?
curl -fsS "$BASE/" | grep -q "Última tentativa falhou"
record UI-FAIL "interface sinaliza falha e mantém base anterior" $?
mv "$WORK/estudantes.csv.bak" "$WORK/data/input/estudantes.csv"

# 6. Reinicialização preserva dados (AC-18).
compose restart >/dev/null 2>&1
for _ in $(seq 1 60); do curl -fsS "$BASE/health" >/dev/null 2>&1 && break; sleep 0.5; done
curl -fsS "$BASE/health" | grep -q '"database":"ready"'
record AC-18a "dados preservados após restart" $?
compose down >/dev/null 2>&1 && compose up -d --no-build >/dev/null 2>&1
for _ in $(seq 1 60); do curl -fsS "$BASE/health" >/dev/null 2>&1 && break; sleep 0.5; done
curl -fsS "$BASE/health" | grep -q '"database":"ready"'
record AC-18b "dados preservados após down/up (novo container)" $?

# 7. Métricas de recursos.
cid=$(compose ps -q app)
docker stats --no-stream --format 'mem_usage={{.MemUsage}} cpu={{.CPUPerc}}' "$cid" | tee -a "$LOG"
docker image inspect lattes-claude-app:0.5.1 --format 'image_size_bytes={{.Size}}' | tee -a "$LOG"
docker inspect "$cid" --format 'nano_cpus={{.HostConfig.NanoCpus}} memory_bytes={{.HostConfig.Memory}} readonly_rootfs={{.HostConfig.ReadonlyRootfs}} ports={{json .HostConfig.PortBindings}}' | tee -a "$LOG"

# 8. Importação sem rede (AC-19 parcial): container isolado com --network none.
docker run --rm --network none --user "$LATTES_UID:$LATTES_GID" --read-only --tmpfs /tmp \
  -v "$WORK/data/input:/data/input:ro" -v "$WORK/data/storage:/data/storage" \
  -v "$WORK/data/logs:/data/logs" lattes-claude-app:0.5.1 lattes-analytics import >/dev/null 2>&1
record AC-19a "importação funciona sem rede (--network none)" $?

# 8b. Páginas do INC-02 sem rede (AC02-26): app isolado com --network none.
cid_off=$(docker run -d --network none --user "$LATTES_UID:$LATTES_GID" --read-only --tmpfs /tmp \
  -v "$WORK/data/input:/data/input:ro" -v "$WORK/data/storage:/data/storage" \
  -v "$WORK/data/logs:/data/logs" lattes-claude-app:0.5.1)
ok=1
for _ in $(seq 1 60); do
  if docker exec "$cid_off" python -c "import urllib.request as u; [u.urlopen('http://127.0.0.1:8000'+p, timeout=5) for p in ('/painel','/orientacoes','/formacao','/qualidade','/static/css/app.css')]" >/dev/null 2>&1; then ok=0; break; fi
  sleep 0.5
done
docker rm -f "$cid_off" >/dev/null 2>&1
record AC02-26 "páginas e assets servidos sem rede (--network none)" $ok

# 9. Dados/SQLite fora da imagem e do Git.
docker run --rm lattes-claude-app:0.5.1 sh -c 'test -z "$(find / -xdev \( -name "*.db" -o -name "*.xml" -path "*curriculos*" -o -name "estudantes.csv" \) 2>/dev/null)"'
record AC-19b "imagem sem banco, CSVs ou XMLs" $?
(cd "$ROOT" && test -z "$(git ls-files | grep -E '\.(db|sqlite3?)$|^data/input/.+\.(csv|xml)$|^data/(storage|exports|logs)/[^.]')")
record AC-19c "Git sem dados, SQLite, logs ou exports" $?

echo "total_seconds=$(( $(date +%s) - start ))" >> "$LOG"
echo "falhas=$FAILS" | tee -a "$LOG"
exit $(( FAILS > 0 ))
