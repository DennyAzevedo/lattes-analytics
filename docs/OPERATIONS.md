# Operação — INC-01 a INC-05 (ingestão, análises, trajetória, exportações e distribuição local)

Manual simplificado de instalação e utilização: `README.md`.

Requisito na máquina de destino: Docker com Compose. Python, uv e Node **não** são necessários no host.

## 1. Build e start

```bash
docker compose up -d --build        # http://127.0.0.1:8081 (bind somente localhost)
curl -s http://127.0.0.1:8081/health
```

- Projeto Compose `lattes-claude`, 1 container, 1 worker, CPU 2, memória 1 GiB, rootfs somente leitura,
  `cap_drop: ALL`, `no-new-privileges`, usuário não root.
- Volumes: `data/input` (somente leitura), `data/storage` (SQLite), `data/exports`, `data/logs`.
- O usuário do container recebe o UID/GID de `LATTES_UID`/`LATTES_GID` (padrão 1000) para gravar nos
  volumes do host. Se o seu UID não for 1000: `LATTES_UID=$(id -u) LATTES_GID=$(id -g) docker compose up -d --build`.
- Variáveis opcionais: `LATTES_DATA_ROOT` (padrão `./data`), `LATTES_HTTP_PORT` (padrão 8081),
  `LATTES_WEB_IMPORT_ENABLED=false` (desabilita o botão de importação),
  `LATTES_CSV_COLUMN_MAP_FILE` (ver §4).

### Problema conhecido: DNS no BuildKit

Se o build falhar em `uv sync` com `dns error` / `failed to lookup address information`, o BuildKit
do host não resolve nomes. Isso foi observado neste host: o BuildKit herdou do systemd-resolved
servidores DNS IPv6 inalcançáveis. Contorno sem alterar a configuração do Docker:

```bash
docker build --network host --target runtime \
  --build-arg APP_UID=$(id -u) --build-arg APP_GID=$(id -g) -t lattes-claude-app:0.5.1 .
docker compose up -d --no-build
```

A correção definitiva (por exemplo, `"dns"` no `daemon.json` do Docker) é decisão do operador.

## 2. Importação

Entradas: `data/input/lista-de-orientadores.csv`, `data/input/estudantes.csv` (UTF-8 com ou sem BOM,
delimitador `;`) e todos os XMLs em `data/input/curriculos/` (pasta única).

```bash
docker compose exec app lattes-analytics import          # resumo agregado; exit 0=ok, 1=falha, 2=em andamento
docker compose exec app lattes-analytics summary         # contagens agregadas da base publicada (JSON)
```

A interface também tem o botão **Importar/Reimportar dados** (POST; recusado apenas quando o
navegador indica outro site — `Sec-Fetch-Site: cross-site` ou `Origin` de outro host; `Origin: null`,
enviado por causa de `Referrer-Policy: no-referrer`, é aceito). A
exclusão mútua entre CLI e web é garantida por `flock` em `data/storage/.import.lock`.

Cada importação reconstrói a base inteira num arquivo temporário em `data/storage/`, verifica
integridade e chaves estrangeiras e publica com `os.replace` (operação atômica). A versão anterior
fica em `data/storage/lattes.db.previous`. Falhas fatais (entrada ausente, CSV ilegível ou ambíguo,
nenhum XML, erro inesperado) mantêm a base publicada intacta. Cada tentativa, inclusive as falhas,
é registrada de forma agregada em `data/logs/import-runs.jsonl`. Problemas em XMLs individuais
(malformado, órfão, ID divergente, repetido) não abortam a importação: ficam em `import_issues`
e na página **Problemas de qualidade**.

## 3. Testes (Python 3.13 no container)

```bash
docker build --target test -t lattes-claude-test:inc02 .   # use --network host se houver o problema de DNS
docker run --rm lattes-claude-test:inc02                   # ruff check + ruff format --check + pytest
scripts/smoke-synthetic.sh                                 # validação ponta a ponta em Docker com dados sintéticos
```

O `smoke-synthetic.sh` usa um diretório temporário, a porta 18081 e o projeto `lattes-claude-smoke`.
Ele nunca toca em `data/`. Desde o INC-02 usa a fixture mínima integrada (`tests/fixtures/inc02.py`)
e grava as evidências agregadas em `evidence/INC-02/` (o diretório pode ser passado como argumento).

## 4. Colunas dos CSVs

Os cabeçalhos reais não constam da especificação. O importador reconhece as colunas por aliases
normalizados (sem acento e sem diferença de maiúsculas), por exemplo `ID Lattes`, `Nome`,
`Matrícula`, `Nível`, `Curso`, `Ingresso`, `Orientador`, `Código` e `Data de atualização`.
Colunas não mapeadas (como CPF e contatos) nunca são lidas. Se uma coluna obrigatória (`ID Lattes`,
`Nome`) não for reconhecida, ou se houver ambiguidade, a importação falha e a mensagem lista apenas
os cabeçalhos encontrados. Nesse caso, crie um JSON de mapeamento fora de `data/input` (por exemplo
`data/storage/csv-columns.json`):

```json
{"estudantes": {"lattes_id": "Cabeçalho exato", "name": "Outro cabeçalho"},
 "orientadores": {"lattes_id": "..."}}
```

e defina `LATTES_CSV_COLUMN_MAP_FILE=/data/storage/csv-columns.json` em `environment` (por exemplo,
num `compose.override.yaml` local).

Campos aceitos:
- orientadores: `lattes_id`, `name`, `advisor_code`, `registry_updated_at`;
- estudantes: `lattes_id`, `name`, `enrollment`, `level`, `course`, `course_code`, `entry`,
  `advisor_name`, `advisor_code`, `advisor_lattes_id`.

## 5. Validação local com a base real (somente o operador)

Execute com o agente encerrado e sem enviar nenhum conteúdo ao agente:

```bash
docker compose up -d --build
docker compose exec app lattes-analytics import --json > /dev/null; echo "exit=$?"
docker compose exec app lattes-analytics import > /dev/null; echo "exit=$?"     # AC-09: reimportação
docker compose run --rm --no-deps \
  -v ./evidence/LAT-01D-baseline.json:/baseline.json:ro \
  app python /app/scripts/compare_baseline.py /baseline.json
```

O `compare_baseline.py` imprime apenas números agregados e PASS/FAIL para AC-03 a AC-08 e AC-10 a
AC-13, mais linhas INFO para conferência. Os valores do baseline nunca são usados pela lógica da
aplicação.

Para AC-09 (falha fatal), renomeie temporariamente `data/input/estudantes.csv`, execute o import
(esperado: `exit=1`), confira que `sha256sum data/storage/lattes.db` não mudou e restaure o arquivo.
Para AC-18, use `docker compose down && docker compose up -d` e confira que `/health` retorna
`"database":"ready"`.

Registre somente resultados agregados (contagens, exit codes, PASS/FAIL e tempos) em
`evidence/INC-01/real-data-operator.md`. Não registre nomes, IDs, títulos nem trechos de
`import_issues`.

## 6. INC-02 — configuração institucional, data de referência e páginas

### Configuração institucional (situação de vínculo e associação XML)

INC-05: a aplicação traz a configuração institucional padrão da entrega — Universidade Federal de
São Paulo (UNIFESP), Programa de Pós-Graduação em Inovação Tecnológica (PPG-PIT) — usada quando
não existe `data/input/instituicao.json`. Nenhum arquivo precisa ser criado para o funcionamento
básico. Para outra configuração, forneça o JSON nesse local (somente leitura no container) ou em
outro caminho via `LATTES_INSTITUTION_CONFIG_FILE`:

```json
{"institution": {"official_name": "Nome oficial da instituição", "acronym": "SIGLA", "aliases": ["Outro nome autorizado"]},
 "program": {"name": "Programa de Pós-Graduação em ...", "acronym": "PPG-..."},
 "courses": {"Nome do curso como no CSV": ["Nome do curso como aparece no Lattes"]}}
```

- Nome oficial, sigla e aliases identificam a instituição nos currículos; `program` é exibido.
- Arquivo fornecido e inválido, ou caminho de `LATTES_INSTITUTION_CONFIG_FILE` inexistente: a
  interface exibe o aviso e as classificações dependentes ficam indeterminadas (não há recuo
  silencioso para o padrão).

- Comparação exata após normalização (sem acento, caixa, pontuação); sem fuzzy matching.
- `courses` é opcional: sem alias, o curso do Lattes precisa ser igual ao `CURSO` do CSV.
- Com configuração inválida/ausente explícita, todos os vínculos ficam `INDETERMINADO` e nenhuma
  orientação curricular é confirmada a um vínculo. A orientação institucional do CSV não é afetada.
- Alterar o arquivo não exige reimportação (efeito na próxima requisição).

### Data de referência

ISO `AAAA-MM-DD`. Prioridade: parâmetro `referencia` da página > `LATTES_REFERENCE_DATE` >
data corrente local do container. É exibida em todas as páginas e não exige reimportação. Para
resultados reprodutíveis, fixe `LATTES_REFERENCE_DATE` (por exemplo num `compose.override.yaml`
local, em `environment`).

### Páginas

| Rota | Conteúdo |
|---|---|
| `/painel` | Visão institucional (BF-01): métricas globais fixas, vínculos por nível/ano, situação curricular, atualização, orientandos, resumo de qualidade |
| `/docentes`, `/docentes/{id}` | Lista pesquisável e perfil docente (BF-02) |
| `/estudantes`, `/estudantes/{id}` | Lista pesquisável e perfil discente (BF-03) |
| `/orientacoes` | Ocorrências, identidade, relações, pares e evidências (BF-04) |
| `/formacao` | Formação acadêmica por categoria/situação/instituição/curso/ano (BF-05) |
| `/qualidade` | Atualização, CSV × XML, U+FFFD e arquivos (BF-06) |
| `/producao` | INC-03: registros brutos × obras únicas, categorias, evolução anual, por docente/discente/nível/turma, relação com o ingresso, Qualis |
| `/colaboracao` | INC-03/04: pares de coautoria interna, distribuição por perfil, matriz (heatmap, 10/15/20 pesquisadores), ranking e candidatos nominais |
| `/projetos` | INC-03: projetos únicos, natureza, situação, início, financiadores (`#financiamento`), participantes e papéis |
| `/atuacao` | INC-04: vínculos profissionais, tipos, situação, instituições, atividades associadas |
| `/eventos` | INC-04: participação × organização de eventos por categoria, ano, perfil, país e pessoa |
| `/internacionalizacao` | INC-04: atividades com país declarado por natureza, países, instituições estrangeiras |
| `/bolsas` | INC-04: bolsas declaradas nas formações (com, sem, não informada), agências, nível, perfil, ano |
| `/exportar/{módulo}.csv` | INC-05: tabela principal do módulo (ou `?tabela=<chave>`), todo o recorte, UTF-8 com BOM e `;` |
| `/exportar/{módulo}.xlsx` | INC-05: módulo inteiro em XLSX com planilha "Metodologia" |
| `/relatorio.xlsx` | INC-05: relatório institucional consolidado (todos os módulos exportáveis) |

Módulos exportáveis: `docentes`, `estudantes`, `orientacoes`, `formacao`, `producao`,
`colaboracao`, `projetos`, `atuacao`, `eventos`, `internacionalizacao`, `bolsas`. As exportações
recebem os mesmos parâmetros da página (o botão da página já os repassa).

`{id}` é o identificador interno da pessoa (não é ID Lattes nem CPF). Filtros são parâmetros GET;
valores inválidos são ignorados e sinalizados. Período: `periodo` = `ultimos5`, `ultimos4`,
`quadrienio_anterior`, `quadrienio_atual`, `todo` ou `personalizado` (com `ano_ini`/`ano_fim`);
sem `periodo`, vale o padrão do módulo (anos sem `periodo` = personalizado). Outros: `pesquisador`
(ID interno), `top` (10/15/20), `base_ano` (formação: `inicio`, `conclusao`, `vigencia`). Listagens extensas são paginadas no servidor
(`p_<tabela>` = página, `n_<tabela>` = 10/25/50/100 registros; padrão 25, ou 10 nos perfis); os
links preservam filtros e as demais tabelas. A metodologia está em `docs/METHODOLOGY.md`.

### Mudança de esquema

O INC-05 usa o esquema SQLite versão 5 (áreas declaradas, instituições adicionais e tipo original
da formação; tabela auxiliar `research_areas`), sobre o esquema 4 do INC-04 (país declarado da
instituição; indicador de período dos vínculos; `professional_tasks`). Uma base publicada por
versão anterior continua servindo `/` e `/importacao/problemas`; as páginas analíticas pedem
reimportação até que ela seja feita (`docker compose exec app lattes-analytics import`).

### Validação local com a base real (somente o operador)

Além do roteiro do §5, confira se a configuração padrão (UNIFESP) reconhece as grafias da
instituição nos currículos; se precisar de aliases ou cursos, crie `data/input/instituicao.json`.
Reimporte e confira as páginas e exportações. Registre somente agregados.

## 7. Escopo do INC-01

Inclui:
- ingestão bruta;
- página inicial com status, cobertura e contagens brutas;
- página de problemas de qualidade.

Não inclui:
- dashboards finais;
- deduplicação de obras e projetos (entregue no INC-03);
- métricas consolidadas;
- exportações CSV/XLSX/HTML;
- classificação de carreira;
- associação de autores por nome.

Esses itens foram entregues nos incrementos seguintes (exportações CSV/XLSX no INC-05; HTML
autocontido foi substituído pela impressão do navegador). OpenPyXL é dependência desde o INC-05,
somente para XLSX; Plotly.js e NetworkX não foram necessários. Desde a 0.5.1 (LAT-06.2) os
gráficos usam Chart.js 4.6.3 servido localmente (`src/lattes_analytics/web/static/vendor/chartjs/`,
com `LICENSE.md` e `VERSION.txt` de origem e integridade), inicializado por `static/js/charts.js`
a partir de especificações geradas no servidor; não há CDN nem dependência Python adicional. A
versão 0.5.1 não altera o esquema (versão 5): a base importada pela 0.5.0 continua válida.
