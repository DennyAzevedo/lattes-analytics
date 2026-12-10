# Metodologia — INC-02 (visão geral, perfis, formação e orientações)

Implementação: `src/lattes_analytics/analytics/` (`model.py` regras, `indicators.py` contagens,
`filters.py` filtros). Cards, tabelas e gráficos usam as mesmas estruturas; não há lógica de
cálculo duplicada nos templates. Regras que dependem da data de referência ou da configuração
institucional são calculadas na consulta, sem reimportação.

## Unidades

| Unidade | Definição |
|---|---|
| Pessoa | Identidade interna do cadastro (CSV). ID Lattes válido = 16 dígitos; ID inválido não é inventado. Pessoa docente e discente conta uma vez no total distinto e uma vez em cada perfil. |
| Vínculo | Uma linha do CSV discente (`academic_enrollments`). Não é colapsado por pessoa ou matrícula. Linhas indistinguíveis são preservadas e sinalizadas (`indistinguishable_enrollment`). |
| Currículo associado | XML com situação `imported` associado à pessoa. Órfão, duplicado, divergente e inválido não contribuem. |
| Ocorrência curricular | Filho direto de `CURRICULO-VITAE/DADOS-COMPLEMENTARES/ORIENTACOES-EM-ANDAMENTO` ou `CURRICULO-VITAE/OUTRA-PRODUCAO/ORIENTACOES-CONCLUIDAS`; bruta, não deduplicada. |
| Relação lógica | Docente × vínculo; evidências CSV e XML corroboram a mesma relação. |
| Par | Docente × pessoa, independentemente do número de vínculos. |

Percentuais: duas casas, denominador explícito; denominador zero = "indisponível". Zero é ausência
observada. Totais por categorias sobrepostas não somam o total distinto.

## Cobertura

- Curricular = pessoas com currículo associado / pessoas do universo (geral e por perfil).
- Orientação institucional = vínculos com orientador do CSV associado / vínculos do recorte. Relações
  XML não elevam esta cobertura.

## Níveis do vínculo

Valor original preservado (`level_raw`) e normalizado: `MESTRADO_PROFISSIONAL`,
`MESTRADO_ACADEMICO`, `MESTRADO` (modalidade não informada), `DOUTORADO_PROFISSIONAL`,
`DOUTORADO` (modalidade não informada), `POS_DOUTORADO`, `OUTRO`; ausente = "não informado".
Ano de ingresso ausente/ambíguo fica em categoria própria ("Ano ausente/inválido").
Ingressantes por ano mostram vínculos e pessoas distintas com ingresso no ano; a soma anual de
pessoas não é o número de pessoas únicas do período.

## Situação curricular do vínculo (não é status oficial)

Fonte: formação do próprio estudante em XML associado. Exige correspondência **única** com:
nível (`MESTRADO_PROFISSIONAL`→`MESTRADO-PROFISSIONALIZANTE`; `MESTRADO_ACADEMICO`→`MESTRADO`;
`MESTRADO` sem modalidade→`MESTRADO` ou `MESTRADO-PROFISSIONALIZANTE`, ainda exigindo
correspondência única; doutorado profissional ou sem modalidade→`DOUTORADO`; pós-doutorado→
`POS-DOUTORADO`), instituição autorizada na configuração, curso igual ao do CSV (ou alias
configurado) e ano de início igual ao ano de ingresso.

- `CONCLUSAO_IDENTIFICADA`: status `CONCLUIDO` e ano de conclusão entre ingresso e ano de referência.
- `EM_ANDAMENTO_SEGUNDO_LATTES`: status `EM ANDAMENTO`, sem ano de conclusão, início não futuro.
- `INDETERMINADO` (com motivo): sem currículo/ID, sem configuração, sem correspondência, múltiplas
  correspondências, incompleto/interrompido/desconhecido, datas inválidas ou futuras.

Pessoas com titulação identificada = pessoas distintas com vínculo concluído, **excluindo
pós-doutorado** (estágio pós-doutoral concluído é exibido separadamente). Não é total oficial de
egressos. Uma pessoa pode estar concluída em um vínculo e em andamento em outro.

## Orientações (RN-ORI)

Extração: tag original, situação pelo agrupador, categoria pela tag (prefixos
`ORIENTACAO-EM-ANDAMENTO-DE-` e `ORIENTACOES-CONCLUIDAS-PARA-`, `OUTRAS-ORIENTACOES-*`), tags não
mapeadas = `DESCONHECIDA` (preservadas). `NATUREZA`/`TIPO` reconhecidos detalham `OUTRA`/
`DESCONHECIDA` sem perder a tag. Filhos que não são orientação não são contados (issue informativa).
Aliases (§5.1) são lidos somente de filhos diretos `DADOS-BASICOS*`/`DETALHAMENTO*`; aliases
preenchidos divergentes após normalização = conflito (`supervision_field_conflict`), sem escolher
valor. `NATUREZA` e `TIPO` são tratados como atributos distintos (não conflitam entre si).
Papel: somente `TIPO-DE-ORIENTACAO` com valores explícitos (orientador principal/orientador →
`ORIENTADOR`; co-orientador → `COORIENTADOR`); demais = `DESCONHECIDO` com valor original.
`TIPO-DE-ORIENTACAO-CONCLUIDA` é preservado como "outra categoria", nunca como papel.

Identidade do orientando (população discente):
1. ID válido presente: pessoa discente com o ID → `ID` (nome divergente sinalizado; nome ausente
   não é conflito); nome que identifica outra pessoa discente → `CONFLITO`; ID fora da população →
   `EXTERNO_POR_ID` sem fallback nominal. (IDs são únicos no cadastro; "ambíguo por ID" não ocorre.)
2. Sem ID válido: nome normalizado exato (NFKD, sem diacríticos, caixa, pontuação→espaço). Nome
   vazio ou com U+FFFD é rejeitado. Um único discente → `CANDIDATO_NOMINAL`; vários → `AMBIGUO`;
   nenhum → `NAO_ASSOCIADO`. Pessoas com ID inválido participam do índice de nomes.

Associação ao vínculo (somente identidade por ID e titular docente): instituição autorizada, curso
compatível (nome; códigos não são comparados entre namespaces), família de nível igual, modalidade
explícita não conflitante, ano informado ≥ ingresso, ≤ ano de referência e ≤ ano de conclusão
identificada. Exatamente um vínculo compatível → `CONFIRMADO`; vários → `AMBIGUO`; dado ausente →
`INSUFICIENTE`; aliases conflitantes → `CONFLITO_DE_CAMPOS`; caso contrário `INCOMPATIVEL`.
Candidatos nominais nunca são confirmados.

Relações: origem `INSTITUCIONAL` (CSV), `INSTITUCIONAL_CORROBORADA` (CSV + XML) ou
`CURRICULAR_ADICIONAL` (XML). Ocorrências repetidas são evidências, não relações novas.
Coorientação declarada = relação com papel explícito `COORIENTADOR` único; papéis divergentes são
sinalizados e não atribuídos. Múltiplos docentes em um vínculo não implicam coorientação.
Ocorrências em currículos de discentes são contadas no perfil discente e não geram relação.

## Formação acadêmica

Cada filho de `FORMACAO-ACADEMICA-TITULACAO` do currículo associado é uma ocorrência; 12
categorias mapeadas e demais em "Outros/desconhecido" com a tag original. Situação:
`CONCLUIDO`, `EM_ANDAMENTO`, `INCOMPLETO`, `INTERROMPIDO`, `OUTRO`, `AUSENTE` (sem inferência por
ano). Distribuições por instituição/curso (nome original; 25 maiores) e por ano de início e ano
de conclusão, explicitamente rotulados.

## Atualização e qualidade

Data primária: `DATA-ATUALIZACAO` do XML (DDMMAAAA). Dias inteiros até a data de referência,
faixas inclusivas 0–90, 91–180, 181–365, 366+; futura, inválida, ausente e sem currículo em
categorias próprias. Percentual sobre currículos associados. A data do CSV de orientadores
(`DATA_ATUALIZACAO_LATTES`) é evidência secundária: comparada com o XML (igual, divergente,
conflito entre linhas CSV, inválida, ausente, XML indisponível), nunca a substitui. O CSV discente
não tem coluna de atualização na especificação e não é lido para isso.

U+FFFD nos CSVs: arquivos afetados, linhas de dados afetadas, ocorrências em campos de dados e no
cabeçalho, contados separadamente (total = dados + cabeçalho, rotulado). Todas as colunas dos
registros de dados são inspecionadas, inclusive as não persistidas (ex.: CPF), somente para
contagem: o valor dessas colunas não é armazenado nem copiado para o problema. Uma linha com várias
ocorrências conta uma vez em "linhas afetadas". O cabeçalho é inspecionado inteiro. Arquivos não
são alterados e o texto não é reconstruído.

## Produção (INC-03)

Registro bruto = um item de produção em um currículo (`publications` + `publication_sources`).
Categoria = tag original do XML; além das categorias mapeadas, todo item com `DADOS-BASICOS*` sob
`PRODUCAO-BIBLIOGRAFICA`, `PRODUCAO-TECNICA` ou `OUTRA-PRODUCAO/PRODUCAO-ARTISTICA-CULTURAL` é
extraído com a própria tag (tipo bibliográfico, técnico ou artístico). `ORGANIZACAO-DE-EVENTO` e
participações em eventos permanecem fora da produção. Tipos e categorias são exibidos separadamente.

Deduplicação (camada analítica, determinística, sem similaridade textual nem serviço externo):
1. DOI: valor original preservado; normalizado apenas sintaticamente (`10.<4-9 dígitos>/<sufixo>`,
   minúsculas, sem prefixo de resolvedor). Registros com o mesmo DOI viram uma obra se tiverem a
   mesma categoria, título normalizado igual e anos iguais ou ausentes; caso contrário o DOI é
   marcado como conflitante e não é usado.
2. Chave composta: categoria + situação (publicado/aceito) + título normalizado + ano, com veículo
   igual (categorias com veículo), ao menos um autor inequívoco em comum (ID Lattes válido, titular
   ou nome completo normalizado sem homônimo no cadastro), sem DOIs válidos diferentes e sem o mesmo
   nome com IDs diferentes. Agrupamento guloso sem transitividade: cada registro precisa ser
   compatível com todos os demais da obra.
3. Sem título, ano ou veículo exigido: registro separado (`Dados insuficientes`).
4. Aceitos e publicados nunca são unidos; a correspondência (DOI igual ou título + autoria
   compatível, única) é apenas sinalizada.
5. Cada obra mantém todos os registros de origem (arquivo e referência XML).

Pesquisadores de uma obra (confirmados) = titulares dos registros + coautores com ID Lattes válido
do cadastro. Coautor só por nome único = candidato nominal (exibido à parte, nunca confirmado);
nome de homônimos = ambíguo; ID válido fora do cadastro ou ID e nome de pessoas diferentes = não
associado. Produção por pessoa = obras únicas com a pessoa confirmada (não aditiva).

Relação temporal discente: ano da obra × **primeiro** ano de ingresso conhecido (dos vínculos do
recorte quando há filtro de vínculo): anterior, mesmo ano (ordem indeterminada), posterior, obra
sem ano, ingresso sem ano. "Posterior" não significa produção no âmbito do programa. Conclusão
ausente não é presumida. Atribuição a um vínculo específico só quando um único vínculo tem
ingresso anterior ao ano da obra e conclusão identificada posterior ou ausente, sem vínculo com
ingresso/conclusão no mesmo ano; caso contrário, "não atribuída". Obras de estudante com vários
vínculos contam uma vez; tabelas por nível e turma não são aditivas.

Qualis: somente atributo explícito no XML cujo nome contém `QUALIS` (valor original e atributo
de origem). Sem esse atributo: "Não disponível na fonte". Nada é inferido ou consultado.

## Colaboração (INC-03)

Par = duas pessoas cadastradas distintas, ambas confirmadas na mesma obra única; peso = obras
únicas compartilhadas. Obra com n pesquisadores gera n(n-1)/2 pares e continua contando uma vez
no agregado. Tipos docente-docente, docente-discente e discente-discente podem se sobrepor para
quem tem os dois papéis. Orientações, instituição comum ou projetos não geram coautoria.
Candidatos nominais formam uma lista separada. O perfil filtra os dois membros do par.

## Projetos (INC-03)

Registro bruto = `PROJETO-DE-PESQUISA` em um currículo. Projeto único somente com título
normalizado, natureza e ano de início iguais, ano de fim e instituição (da atuação) sem conflito e
ao menos um integrante inequívoco em comum; título semelhante ou igual não basta. Situação
divergente entre registros é exibida como tal. Sem financiador declarado = "financiamento não
informado" (nunca "sem financiamento"); financiamento de projeto não é bolsa individual. Papéis
vêm de `FLAG-RESPONSAVEL` (responsável, integrante, não informado ou divergente).

## Filtros

| Filtro | Afeta |
|---|---|
| Nome (`q`) | Listagens (substring do nome normalizado; não associa identidades) |
| Perfil | População, cobertura, atualização, formação e ocorrências curriculares |
| Ano de ingresso, nível, situação do vínculo | Vínculos, estudantes desses vínculos, relações e pares institucionais (todos no **mesmo** vínculo) |
| Orientador | Vínculos com esse orientador no CSV; na visão de orientações, também o titular das ocorrências |
| Atualização | Pessoas no recorte de perfil/cobertura e listagens |
| Categoria/situação de formação | Registros de formação |
| Categoria/situação de orientação | Ocorrências curriculares |
| Tipo/categoria de produção, período (ano da obra) | Obras únicas e registros (obras sem ano saem do período e são contadas à parte) |
| Tipo de colaboração, mínimo de obras por par | Pares de coautoria |
| Natureza, situação, financiamento, período (início) | Projetos únicos |
| Ingresso, nível, orientador (produção/projetos) | Restringem a população a discentes com vínculo compatível |

Métricas globais do painel são fixas e rotuladas. Filtros de vínculo não alteram o total de
docentes nem a carreira inteira dos docentes. Relações candidatas sem vínculo não entram em
segmentação por vínculo.

## Privacidade

CPF não é lido nem exibido. Perfis usam ID interno na URL. Nomes de orientandos externos ou não
associados não são exibidos (apenas pessoas da população discente). Logs e resumos agregados não
contêm nomes nem IDs.

## Limitações conhecidas

- Situação administrativa oficial não existe nas fontes; somente evidência curricular.
- Associações XML dependem da configuração institucional e da grafia exata do curso (ou aliases).
- Códigos de curso/instituição do Lattes não são usados para associação (namespace não comprovado).
- Gráficos são barras SVG servidas localmente; Plotly.js não foi necessário neste incremento.
- INC-03: deduplicação calculada na consulta (com cache por versão do banco); esquema 3 adiciona
  `doi_raw`, `doi`, `qualis_raw`, `qualis_context` em `publications` e o tipo `artistic`.
- Autores sem ID que coincidem só pelo nome não confirmam coautoria; obras realmente compartilhadas
  sem ID nem nome completo coincidente permanecem separadas (conservador).
- A rede de coautoria é um SVG simples (layout circular, até 40 nós); NetworkX/Plotly não foram
  necessários.
- Duas tabelas auxiliares foram adicionadas (`registry_update_dates`, `csv_quality`) e
  `supervisions` ganhou colunas (esquema 2); a semântica das 17 tabelas não mudou.
