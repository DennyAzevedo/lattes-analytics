# Arquitetura — baseline 0.1.0
Monólito modular Python 3.13, FastAPI/Uvicorn, Jinja2, Bootstrap 5 e JS modular, Chart.js local (LAT-06.2, em substituição ao Plotly.js previsto; versão e licença em `static/vendor/chartjs/`), NetworkX para grafos, SQLite via sqlite3, defusedxml, Pydantic, Pandas somente se útil, OpenPyXL, pytest, Ruff, uv e Docker Compose. Fixar versões resolvidas em uv.lock e assets locais com licenças; sem CDN em runtime. Não usar SPA, Redis, microserviços ou PostgreSQL.

Fluxo: data/input (somente leitura) -> importador CSV/XML -> SQLite -> serviços analíticos SQL -> rotas FastAPI/templates -> navegador. Separar HTTP, lógica de negócio e SQL. Um container, um worker inicialmente, usuário não root, porta interna 8000, bind externo localhost, CPU 2 e memória 1 GiB inicialmente. Banco, logs e exportações persistem no host. Sem dados reais no build context, imagem ou Git. Sem acesso remoto por padrão; execução offline após build.

Importação por reconstrução integral: ler um XML por vez, validar entradas, construir banco temporário no mesmo volume, verificar integridade e publicar atomicamente sob exclusão de importações concorrentes. Coordenar conexões para que leitores não vejam banco parcial (usar conexões curtas e evitar WAL residual na troca). Em falha fatal preservar último banco válido. Falhas individuais devem ser contabilizadas e claramente sinalizadas, sem descartar silenciosamente dados; não publicar uma base vazia por ausência de entradas. Registrar hash de fontes, versão de esquema e totais. Sem necessidade de atualização incremental. SQL parametrizado, foreign_keys ON, índices em FKs e campos de filtro, escape de HTML, exportação CSV protegida contra fórmulas. Sem acesso externo durante importação.

Estrutura de referência: src/lattes_analytics/{main.py,config.py,database/,ingestion/,researchers/,publications/,collaboration/,projects/,careers/,indicators/,reporting/,web/{routes,templates,static}/}; tests/{unit,integration,acceptance,fixtures}/. Criar somente módulos necessários ao incremento.

## Modelo lógico (17 tabelas)
PK interna inteira; IDs Lattes e matrícula TEXT, nunca números; campos desconhecidos NULL. FKs para entidades internas, preservar origem. A implementação pode adicionar colunas/tabelas auxiliares justificadas, sem alterar semântica.

| Tabela | Campos mínimos além da PK |
|---|---|
| researchers | lattes_id único quando válido, nome, flags docente/discente, código orientador opcional, data atualização cadastral, aliases bibliográficos |
| academic_enrollments | researcher_id, matrícula, nível, curso/código, ingresso, advisor_id nullable, nome orientador original, referência linha CSV |
| curricula | researcher_id, nome de arquivo, hash, data/hora atualização |
| institutions | nome original, nome normalizado, país quando evidenciado |
| academic_education | researcher_id, curriculum_id, institution_id, nível, curso, início, conclusão, titulação, status, bolsa tri-state, agência, referência XML |
| professional_activities | researcher_id, curriculum_id, institution_id, cargo, tipo de vínculo, início/fim ano/mês, referência XML |
| publications | categoria, natureza, título, ano, veículo, país, idioma, status publicado/aceito quando aplicável |
| publication_authors | publication_id, researcher_id nullable, nome declarado, ordem, método de associação |
| publication_sources | publication_id, curriculum_id, referência XML/seq, restrição de unicidade da ocorrência |
| projects | título, natureza, início, fim, situação, referências de origem |
| project_members | project_id, researcher_id nullable, nome declarado, responsável, origem |
| project_funders | project_id, institution_id, natureza do financiamento, origem |
| events | nome, tipo, ano, país, cidade |
| event_participations | event_id, researcher_id, curriculum_id, forma/tipo, referência XML |
| supervisions | orientador_id, orientando_id nullable, nome declarado, instituição/curso, nível, ano, situação, bolsa/agência, origem |
| import_runs | início/fim, status, versão, manifesto de fontes, contagens |
| import_issues | import_run_id, fonte, referência, categoria, gravidade, descrição sem PII desnecessária |

Não usar código de instituição Lattes como identificador global sem validação: códigos podem ser locais ao currículo. Preservar dados brutos somente nos arquivos originais. Manter contagens brutas por categoria e rastreabilidade mesmo após deduplicação. Para projetos, referências de origem podem ser JSON estruturado ou tabela auxiliar justificada. CPF, contatos, endereço e PCD não são necessários. Cadastro sem ID válido deve ter PK própria e lattes_id NULL, mantendo vínculo e issue; não inventar identificador Lattes.
