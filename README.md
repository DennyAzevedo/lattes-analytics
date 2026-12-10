# Lattes Analytics

**Sistema de análise acadêmica e científica — PPG-PIT / UNIFESP**

**Versão 0.5.1** · Python 3.13 · Docker Compose · SQLite

O Lattes Analytics é uma aplicação acadêmica desenvolvida para apoiar a Comissão do Programa de Pós-Graduação em Inovação Tecnológica (PPG-PIT) da Universidade Federal de São Paulo (UNIFESP) na análise de informações acadêmicas, científicas, tecnológicas e profissionais de docentes e discentes.

O sistema utiliza currículos XML da Plataforma Lattes e arquivos CSV institucionais obtidos por meio do processo autorizado de extração. As informações são processadas e armazenadas localmente, com consulta pelo navegador, gráficos interativos, filtros, tabelas paginadas e exportação de relatórios.

A aplicação não é um produto comercial e foi projetada para execução local, sem necessidade de serviços externos durante sua utilização.

## Sumário

- [Funcionalidades](#funcionalidades)
- [Pré-requisitos](#pré-requisitos)
- [Preparação dos dados](#preparação-dos-dados)
- [Instalação e inicialização](#instalação-e-inicialização)
- [Como utilizar o sistema](#como-utilizar-o-sistema)
- [Telas do sistema](#telas-do-sistema)
- [Filtros e interpretação dos resultados](#filtros-e-interpretação-dos-resultados)
- [Exportação e impressão](#exportação-e-impressão)
- [Atualização dos dados e operação](#atualização-dos-dados-e-operação)
- [Solução de problemas](#solução-de-problemas)
- [Arquitetura e documentação](#arquitetura-e-documentação)

## Funcionalidades

| Módulo | Informações disponíveis |
| --- | --- |
| Painel institucional | População acadêmica, cobertura curricular, ingressantes, vínculos, orientações e atualização dos currículos. |
| Docentes e estudantes | Listagens filtráveis e perfis acadêmicos individuais. |
| Formação acadêmica | Titulações, situações, evolução temporal e áreas de conhecimento declaradas. |
| Orientações | Orientações institucionais e curriculares, categorias e situações. |
| Produção científica e técnica | Artigos, livros, capítulos, trabalhos em eventos, softwares, patentes e demais produções disponíveis nas fontes. |
| Colaboração acadêmica | Coautorias confirmadas, matriz de colaboração e rankings de parceiros internos. |
| Projetos e financiamento | Projetos, participantes, situação, período e financiamento declarado. |
| Atuação profissional | Natureza das atividades, tipos de vínculo, continuidade e trajetória profissional. |
| Eventos | Participação e organização de eventos, sem confundir essas atividades com publicações ou bancas examinadoras. |
| Internacionalização | Atividades associadas a países estrangeiros explicitamente identificados nas fontes. |
| Bolsas | Bolsas declaradas, agências financiadoras e cobertura das informações. |
| Importação e qualidade | Reimportação, cobertura dos currículos e diagnóstico de inconsistências nas fontes. |

Os principais módulos disponibilizam filtros, gráficos, tabelas paginadas e exportações CSV e Excel, além de impressão pelo navegador.

## Pré-requisitos

Para executar o sistema, é necessário:

- Docker Engine ou Docker Desktop instalado e em execução.
- Docker Compose v2, disponível pelo comando `docker compose`.
- Navegador web atualizado, preferencialmente Chrome, Edge ou Firefox.
- Acesso aos arquivos institucionais autorizados e aos currículos XML.
- Espaço em disco para a imagem Docker, os arquivos de entrada e a base SQLite.

Não é necessário instalar Python, Node.js, SQLite ou uma IDE na máquina do usuário. Essas dependências de execução são fornecidas pela imagem Docker.

Verifique a instalação no terminal:

```bash
docker --version
docker compose version
```

Os comandos apresentados neste documento utilizam Bash (Linux, macOS ou WSL). Em outros ambientes, crie os diretórios equivalentes utilizando o gerenciador de arquivos ou o terminal correspondente.

## Preparação dos dados

> **Importante:** a pasta `data/` não é distribuída pelo repositório Git. Os arquivos institucionais e os currículos contêm informações de pessoas reais e devem ser obtidos exclusivamente pelos canais autorizados da instituição.

A ausência dessa pasta após o clone do repositório é esperada. Antes de iniciar a aplicação, crie a estrutura abaixo na raiz do projeto.

```text
lattes-analytics-claude/
├── compose.yaml
├── Dockerfile
├── README.md
├── docs/
│   └── images/
├── src/
└── data/                          # Dados locais, fora do Git
    ├── input/                     # Arquivos de origem
    │   ├── lista-de-orientadores.csv
    │   ├── estudantes.csv
    │   └── curriculos/
    │       ├── <id-lattes-1>.xml
    │       ├── <id-lattes-2>.xml
    │       └── ...
    ├── storage/                   # Banco SQLite e arquivos auxiliares
    ├── exports/                   # Diretório local de exportações, quando utilizado
    └── logs/                      # Registros operacionais, quando utilizados
```

Os nomes dos XMLs acima são ilustrativos. Preserve os nomes e o conteúdo dos arquivos recebidos do extrator.

### 1. Criar os diretórios

Na raiz do repositório, execute:

```bash
mkdir -p data/input/curriculos data/storage data/exports data/logs
```

### 2. Copiar os arquivos institucionais

| Arquivo | Destino | Finalidade |
| --- | --- | --- |
| `lista-de-orientadores.csv` | `data/input/lista-de-orientadores.csv` | Cadastro institucional de docentes/orientadores. |
| `estudantes.csv` | `data/input/estudantes.csv` | Cadastro de estudantes e seus vínculos acadêmicos. |
| Currículos Lattes em XML | `data/input/curriculos/` | Informações curriculares dos docentes e discentes. |

Os CSVs esperados utilizam codificação UTF-8 e separador ponto e vírgula (`;`). Preserve o formato e os cabeçalhos fornecidos pelo extrator autorizado.

Todos os currículos XML devem ficar na mesma pasta `curriculos/`. **Não é necessário separar os arquivos de docentes e estudantes.** A associação é realizada pelo sistema com base nos identificadores e nas informações institucionais disponíveis.

Caso os currículos sejam recebidos em um arquivo compactado, extraia os XMLs antes de copiá-los para a pasta de entrada.

Não coloque os XMLs diretamente na raiz de `data/` nem nas pastas `storage/` ou `exports/`.

### 3. Entender os diretórios locais

| Diretório | Responsabilidade |
| --- | --- |
| `data/input/` | Arquivos originais de entrada. Montado somente para leitura no container. |
| `data/input/curriculos/` | Conjunto dos currículos XML recebidos. |
| `data/storage/` | Persistência local do banco SQLite e arquivos auxiliares. |
| `data/exports/` | Área local destinada a exportações gravadas em disco, quando aplicável. As exportações pela interface são baixadas pelo navegador. |
| `data/logs/` | Área local destinada a registros operacionais, quando aplicável. |

O banco SQLite é criado e atualizado pelo sistema. Não é necessário criar tabelas ou editar manualmente o banco de dados.

Mantenha toda a pasta `data/` fora do controle de versão e não envie seus arquivos ao repositório. As imagens demonstrativas em `docs/images/` possuem nomes de pessoas censurados e não substituem os arquivos de entrada.

### Configuração institucional

A versão 0.5.1 possui configuração institucional padrão para a UNIFESP e o PPG-PIT. Não é necessário criar um arquivo `instituicao.json` para a utilização normal pela Comissão.

Caso seja necessária uma configuração institucional alternativa, consulte `docs/OPERATIONS.md`. O mecanismo existente permite fornecer uma configuração personalizada sem modificar os currículos.

## Instalação e inicialização

### 1. Obter o projeto

Clone o repositório utilizando seu endereço Git ou faça o download do código-fonte e extraia-o em uma pasta local.

```bash
# Depois de obter o projeto, entre na sua pasta:
cd lattes-analytics-claude
```

Se o diretório tiver outro nome, ajuste o comando. Os próximos comandos devem ser executados na pasta que contém `compose.yaml`.

Prepare a pasta `data/` conforme a seção anterior.

### 2. Construir e iniciar a aplicação

Na primeira instalação, execute:

```bash
docker compose up -d --build
```

O Docker construirá a imagem da aplicação e iniciará o serviço. A primeira construção pode precisar de acesso à Internet para baixar as imagens base e as dependências. Após a construção, a utilização normal do sistema é local e não exige acesso à Internet.

Confira o estado do serviço:

```bash
docker compose ps
```

### Alternativa: imagem Docker já disponível

Caso a imagem de runtime `lattes-claude-app:0.5.1` tenha sido previamente construída ou fornecida pela equipe responsável, não é necessário reconstruí-la.

Se a imagem tiver sido entregue em arquivo compactado, carregue-a primeiro (ajuste o caminho e o nome do arquivo recebido):

```bash
docker load -i lattes-claude-app-0.5.1.tar.gz
```

Em seguida, execute:

```bash
docker compose up -d --no-build --pull never
```

### 3. Acessar a aplicação

Abra no navegador:

**[http://localhost:8081](http://localhost:8081)**

A interface foi concebida para acesso na própria máquina em que o Docker está executando.

Opcionalmente, confira a disponibilidade do serviço pelo terminal:

```bash
curl -s http://127.0.0.1:8081/health
```

### 4. Realizar a primeira importação

1. Abra a aplicação no navegador.
2. Acesse o menu **Dados → Importação e cobertura**.
3. Acione o botão de importação ou **Reimportar dados**.
4. Aguarde a mensagem de conclusão da operação.
5. Confira a quantidade de docentes, estudantes, vínculos e currículos associados.
6. Acesse o painel institucional e os demais módulos.

Não é necessário executar comandos SQL ou preparar manualmente o banco SQLite.

A importação também pode ser realizada pelo terminal, quando desejado:

```bash
docker compose exec app lattes-analytics import
docker compose exec app lattes-analytics summary
```

## Como utilizar o sistema

A navegação está organizada em grupos de funcionalidades:

| Menu | Utilização |
| --- | --- |
| **Painel** | Visão geral da população acadêmica, cobertura curricular e situação dos vínculos. |
| **Pessoas** | Consulta a docentes, estudantes, orientações e formação acadêmica. |
| **Produção** | Análises da produção científica e técnica e das relações de colaboração. |
| **Projetos** | Consulta a projetos e financiamento declarado. |
| **Trajetória** | Atuação profissional, eventos, internacionalização e bolsas. |
| **Dados** | Atualização curricular, importação, cobertura e qualidade dos dados. |

### Fluxo recomendado de consulta

1. Comece pelo **Painel institucional** para conhecer o universo da base importada.
2. Escolha o módulo de interesse no menu superior.
3. Selecione os filtros, como perfil acadêmico, período, nível ou pesquisador, conforme disponíveis.
4. Clique em **Aplicar filtros**.
5. Consulte os indicadores e gráficos. Passe o cursor sobre os gráficos para visualizar valores detalhados.
6. Utilize a opção **Tabela de dados**, quando disponível, para consultar os valores que fundamentam o gráfico.
7. Navegue pelas tabelas paginadas ou clique no nome de um pesquisador para abrir seu perfil.
8. Exporte ou imprima os resultados quando necessário.

Os perfis individuais são organizados em abas para facilitar a consulta às diferentes dimensões da trajetória acadêmica e profissional.

## Telas do sistema

As imagens a seguir demonstram a interface da versão 0.5.1. Os nomes das pessoas foram censurados para fins de documentação.

### Painel institucional

Visão geral dos docentes, estudantes, vínculos acadêmicos, cobertura dos currículos, situação curricular e distribuição dos orientandos.

![Painel institucional do Lattes Analytics](docs/images/Tela-do-Painel.webp)

### Formação acadêmica

Distribuição das formações por nível, situação, período e área de conhecimento, incluindo indicadores de formação nacional e internacional.

![Formação acadêmica](docs/images/Tela-Formacao_Academica.webp)

### Produção científica e técnica

Indicadores de produção curricular, obras únicas, registros brutos, evolução temporal e produção por pesquisador.

![Produção científica e técnica](docs/images/Tela-Producao-Cientifica.webp)

### Atuação profissional

Distribuição das atividades e vínculos profissionais, continuidade, evolução temporal, perfil acadêmico e áreas de atuação declaradas.

![Atuação profissional](docs/images/Tela-Atuacao-Profissional.webp)

## Filtros e interpretação dos resultados

### Período de análise

Os módulos de produção, colaboração, orientações curriculares, projetos, atuação profissional, eventos, internacionalização e bolsas utilizam, por padrão, os últimos cinco anos-calendário, incluindo o ano da data de referência.

Por exemplo, para uma referência em 2026, o período padrão é de 2022 a 2026.

Nos módulos com dimensão temporal, estão disponíveis, conforme aplicável:

- Últimos cinco anos.
- Últimos quatro anos.
- Quadriênio anterior (2021–2024).
- Quadriênio atual (2025–2028).
- Toda a trajetória curricular.
- Período personalizado.

O painel institucional considera a população completa por padrão. A formação acadêmica preserva o histórico das titulações, permitindo recortes temporais quando necessário.

Os quadriênios são facilidades de seleção de período e não significam que o sistema reproduza todos os critérios oficiais de avaliação da CAPES.

### Formação acadêmica

As análises consideram a formação de graduação em diante, incluindo especialização, residência médica, mestrado, mestrado profissional, doutorado, pós-doutorado e livre-docência.

MBA integra a categoria de especialização. Doutorado profissional integra o total de doutorados, com modalidade complementar quando explicitamente identificada. Ensino básico, cursos técnicos, certificações e formações complementares não integram esses indicadores, embora os registros originais sejam preservados.

### Indicadores e limitações das fontes

- **Pessoas e vínculos:** uma pessoa pode possuir mais de um vínculo acadêmico. Por isso, o total de vínculos pode ser maior que o total de pessoas.
- **Registros brutos e obras únicas:** uma mesma produção pode estar presente em múltiplos currículos. O sistema diferencia ocorrências e produções consolidadas por regras conservadoras de deduplicação.
- **Produção após o ingresso:** uma obra posterior ao ingresso no programa não constitui, por si só, evidência de produção realizada no âmbito do PPG-PIT.
- **Situação curricular:** os estados de conclusão, andamento ou indeterminação são baseados nas informações disponíveis no Lattes. Não substituem a situação administrativa oficial do estudante.
- **Colaboração:** relações confirmadas são diferenciadas de possíveis correspondências apenas nominais.
- **Internacionalização:** o país deve estar explicitamente informado na fonte ou em uma associação institucional disponível no XML. O país de uma publicação não comprova coautoria internacional.
- **Bolsas e financiamento:** informação ausente não significa ausência de bolsa ou financiamento.
- **Qualis:** exibido somente quando explicitamente disponível na fonte autorizada. O sistema não infere classificações nem consulta bases externas.
- **Áreas de conhecimento:** utilizam informações explicitamente declaradas, sem inferências a partir do nome de cursos ou instituições.
- **Qualidade:** inconsistências nos arquivos originais são sinalizadas. O sistema não reconstrói informações ausentes ou caracteres corrompidos.

A confiabilidade dos resultados depende da qualidade e da atualização dos currículos e cadastros fornecidos.

## Exportação e impressão

Os principais módulos apresentam botões para exportação e impressão.

| Recurso | Utilização |
| --- | --- |
| Exportar CSV | Arquivo tabular UTF-8 com BOM e separador `;`, adequado para análise complementar. |
| Exportar Excel | Relatório XLSX com dados e informações metodológicas. |
| Imprimir | Impressão pelo navegador ou geração de PDF utilizando a opção **Salvar como PDF**. |

O relatório institucional consolidado em Excel pode ser obtido pela ação de exportação correspondente no painel institucional.

As exportações consideram os filtros ativos e todo o conjunto de registros do recorte, não apenas os registros da página atual. Os arquivos são baixados pelo navegador para o diretório de downloads configurado pelo usuário.

A impressão preserva os indicadores, gráficos, filtros aplicados e tabelas visíveis. Uma tabela paginada impressa pode representar somente a página atual. Para obter todos os registros, prefira CSV ou Excel.

## Atualização dos dados e operação

### Reimportar uma nova base

Quando forem recebidos novos arquivos do extrator autorizado:

1. Preserve uma cópia dos arquivos institucionais anteriores, caso seja necessário manter o histórico das extrações.
2. Substitua os CSVs em `data/input/` pelos novos arquivos correspondentes.
3. Atualize o conjunto de XMLs em `data/input/curriculos/`. Caso a entrega seja um conjunto completo, evite misturá-lo com XMLs antigos que não façam parte da nova extração.
4. Acesse **Dados → Importação e cobertura**.
5. Clique em **Reimportar dados**.
6. Confira o resultado da importação e os indicadores de cobertura.

Não é necessário reconstruir a imagem Docker quando apenas os arquivos de entrada forem atualizados.

### Parar e iniciar novamente

Para encerrar a aplicação:

```bash
docker compose down
```

Para iniciar novamente, utilizando a imagem já disponível:

```bash
docker compose up -d --no-build --pull never
```

Os dados persistidos em `data/storage/` permanecem no disco após o encerramento do container. Não exclua esse diretório se desejar preservar a base importada.

### Consultar os registros de execução

```bash
docker compose logs --tail=100 app
```

Para acompanhar os registros continuamente:

```bash
docker compose logs -f app
```

Pressione `Ctrl+C` para sair do acompanhamento dos registros. Isso não encerra a aplicação iniciada em segundo plano.

## Solução de problemas

| Situação | Ação recomendada |
| --- | --- |
| A página não abre | Confira se o Docker está em execução e utilize `docker compose ps` e `docker compose logs --tail=100 app`. |
| A porta 8081 está ocupada | Configure outra porta local, por exemplo `LATTES_HTTP_PORT=8085 docker compose up -d`, e acesse a porta escolhida. Mantenha essa configuração nas inicializações seguintes. |
| Arquivos de entrada não encontrados | Confira os nomes exatos dos CSVs e a pasta `data/input/curriculos/`. |
| Base ainda não disponível | Realize a importação pela interface. Após uma atualização incompatível de schema, realize uma nova importação. |
| Currículos não associados ou caracteres inválidos | Consulte **Dados → Qualidade** e verifique os arquivos de origem. Nem toda advertência representa um defeito da aplicação. |
| Gráficos não aparecem | Verifique se o JavaScript está habilitado no navegador. As tabelas de dados continuam disponíveis. |
| Falha no build ao acessar PyPI por DNS | Utilize a alternativa de construção descrita abaixo, somente se necessário. |

### Alternativa para falhas de DNS durante o build (Linux)

Caso o build convencional falhe por resolução DNS na rede do Docker, pode-se utilizar a rede do host exclusivamente durante a construção da imagem:

```bash
docker build --network=host --target runtime -t lattes-claude-app:0.5.1 .
docker compose up -d --no-build --pull never
```

Essa alternativa não altera a configuração global do Docker nem a rede utilizada pela aplicação em runtime.

## Arquitetura e documentação

O Lattes Analytics utiliza uma arquitetura monolítica modular, com processamento e persistência local.

| Tecnologia | Finalidade |
| --- | --- |
| Python 3.13 | Processamento e análise dos dados. |
| FastAPI | Aplicação web e rotas. |
| Jinja2 | Renderização das páginas HTML. |
| Bootstrap | Componentes e layout da interface. |
| Chart.js | Gráficos interativos distribuídos localmente. |
| SQLite | Persistência dos dados importados. |
| openpyxl | Geração de relatórios Excel. |
| Docker e Docker Compose | Execução e distribuição da aplicação. |

```mermaid
flowchart TD
    A[CSV institucionais e currículos XML] --> B[Importação e normalização]
    B --> C[(SQLite local)]
    C --> D[Camada analítica]
    D --> E[Interface web e gráficos]
    D --> F[Exportação CSV e Excel]
    E --> G[Navegador]
    G --> H[Impressão e PDF]
```

Documentação complementar:

- [Arquitetura](docs/ARCHITECTURE.md)
- [Requisitos](docs/REQUIREMENTS.md)
- [Regras de negócio](docs/BUSINESS-RULES.md)
- [Metodologia dos indicadores](docs/METHODOLOGY.md)
- [Operação e configuração](docs/OPERATIONS.md)

## Identificação do projeto

**Lattes Analytics — versão 0.5.1**

Aplicação acadêmica destinada ao Programa de Pós-Graduação em Inovação Tecnológica (PPG-PIT) da Universidade Federal de São Paulo (UNIFESP).

Desenvolvimento: Denny Azevedo.

Os dados utilizados na aplicação são provenientes das fontes institucionais autorizadas e dos currículos disponibilizados para essa finalidade. O repositório não distribui a base institucional real.
