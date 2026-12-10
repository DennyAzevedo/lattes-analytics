# Lattes Analytics 0.5.1 — manual de instalação e utilização

Aplicação web local para a Comissão do Programa de Pós-Graduação em Inovação Tecnológica
(PPG-PIT) da Universidade Federal de São Paulo (UNIFESP) analisar os currículos Lattes e os
cadastros institucionais autorizados. Roda em um único contêiner Docker, somente no próprio
computador (`http://127.0.0.1:8081`), sem serviços externos, sem IA e sem envio de dados.

## 1. Pré-requisitos

- Docker com Docker Compose (Docker Desktop ou Docker Engine). Python não é necessário.
- Cerca de 1 GiB de memória livre e espaço para os XMLs e o banco SQLite.

## 2. Estrutura dos dados de entrada

Crie as pastas uma única vez, na raiz do projeto (os dados ficam **fora** da imagem Docker e do Git):

```bash
mkdir -p data/input/curriculos data/storage data/exports data/logs
```

| Caminho | Conteúdo |
|---|---|
| `data/input/lista-de-orientadores.csv` | Docentes/orientadores (UTF-8, separador `;`) |
| `data/input/estudantes.csv` | Estudantes e vínculos (UTF-8, separador `;`) |
| `data/input/curriculos/*.xml` | Todos os currículos Lattes, numa única pasta (nome = ID Lattes) |
| `data/input/instituicao.json` | Opcional: substitui a configuração institucional padrão |
| `data/storage/` | Banco SQLite gerado pela aplicação (e a versão anterior) |
| `data/exports/`, `data/logs/` | Reservados para exportações e registros agregados de importação |

A configuração institucional padrão já vem embutida (Universidade Federal de São Paulo, UNIFESP;
Programa de Pós-Graduação em Inovação Tecnológica, PPG-PIT): nenhum arquivo de configuração
precisa ser criado. Formato do arquivo opcional e colunas dos CSVs: `docs/OPERATIONS.md`.

## 3. Instalação e inicialização

```bash
docker compose up -d --build
```

Abra `http://127.0.0.1:8081` no navegador. Se o seu usuário não tiver UID 1000:
`LATTES_UID=$(id -u) LATTES_GID=$(id -g) docker compose up -d --build`. Se o build falhar por
DNS (`dns error`), use o procedimento de `docs/OPERATIONS.md` §1 (build com a rede do host).

## 4. Importação e reimportação

Na página inicial, clique em **Importar/Reimportar dados**. A importação lê todos os arquivos de
`data/input`, reconstrói o banco e só publica a nova base se tudo terminar bem (a anterior é
preservada). Problemas em arquivos individuais aparecem em **Dados › Problemas de qualidade**.

Para **atualizar a base**: substitua os arquivos em `data/input` (por exemplo, novos XMLs) e
clique novamente em **Importar/Reimportar dados**. Após atualizar a aplicação para uma nova
versão com mudança de esquema, a interface pede a reimportação.

## 5. Consulta e filtros

O menu agrupa: **Painel**; **Pessoas** (docentes, estudantes, orientações, formação);
**Produção** (produção, colaboração); **Projetos**; **Trajetória** (atuação profissional,
eventos, internacionalização, bolsas); **Dados** (cobertura, importação, problemas, relatório).

- Cada página tem um formulário de filtros; clique em **Aplicar filtros** ou **Limpar**. A linha
  "Filtros ativos" mostra o recorte em uso.
- **Período**: últimos 5 anos (padrão em produção, colaboração, orientações, projetos, eventos,
  atuação, internacionalização e bolsas), últimos 4 anos, quadriênio anterior, quadriênio atual,
  toda a trajetória (padrão na formação) ou personalizado (informe os anos). Painel, docentes,
  estudantes e qualidade usam a população completa. Registros sem ano não entram no período e
  são informados na página.
- **Pesquisador(a)** e **Orientador(a)** são escolhidos pelo nome.
- Tabelas longas são paginadas (10/25/50/100 por página); os indicadores sempre consideram todo
  o recorte. Gráficos extensos mostram as 10 principais categorias (opção 15 ou 20).

## 6. Exportação e impressão

- **Exportar CSV**: tabela principal da página, com todos os registros do recorte (não só a
  página exibida); UTF-8 com BOM e `;`, para abrir em planilhas em português.
- **Exportar Excel**: o módulo inteiro em XLSX, com a planilha "Metodologia" (data de referência,
  período, filtros, universo e limitações).
- **Dados › Relatório institucional (Excel)**: relatório consolidado de todos os módulos.
- **Imprimir**: usa a impressão do navegador (inclusive "Salvar como PDF"); menus, filtros e
  botões não são impressos; os gráficos são impressos. Tabelas paginadas impressas mostram só a
  página atual.
- Os gráficos (Chart.js 4.6.3, incluído na aplicação e usado sem Internet) mostram os mesmos
  valores das tabelas; passe o mouse para ver os valores e abra "Tabela de dados" sob cada
  gráfico. Perfis de docentes e estudantes são organizados em abas.

Os arquivos são baixados pelo navegador. Exportações contêm nomes e IDs Lattes: trate-as como
dados institucionais e não as publique.

## 7. Encerramento

```bash
docker compose down        # para a aplicação; dados e banco permanecem em data/
```

Para iniciar de novo: `docker compose up -d`.

## 8. Limitações das informações

- Os dados são declarados pelos pesquisadores no Lattes e não substituem registros
  administrativos oficiais; "situação curricular" não é situação administrativa.
- Nada é inferido ou buscado na internet: país, área do conhecimento, Qualis e setor só aparecem
  quando explícitos na fonte. "Não informado" não significa ausência de atividade.
- Produção curricular abrange toda a carreira e não equivale a produção no âmbito do programa.
- Os quadriênios são conveniências de seleção e não reproduzem a avaliação oficial.
- Detalhes: `docs/METHODOLOGY.md` (regras e indicadores) e `docs/OPERATIONS.md` (operação).

---

## Desenvolvimento (baseline de engenharia 0.1.0)

Texto original do baseline, mantido como referência do processo de desenvolvimento assistido (a aplicação já é executável conforme as seções acima).

Este pacote contém especificações, regras e instruções; não é uma aplicação executável. Leia docs/ e prompts/INC-01.md. O perfil do ambiente está em ENVIRONMENT.md.

Inicialização: extrair em diretório exclusivo, `git init -b main`, revisar `git status --short --untracked-files=all`, versionar somente baseline e abrir exclusivamente esse diretório na IDE correspondente. Não abrir o diretório pai com os dois projetos. Não copiar dados reais antes de verificar exclusões e permissões; para isolamento efetivo usar usuários/VMs separados ou sandbox com acesso restrito. Rules e arquivos ignore não constituem barreira de segurança. Não permitir acesso do agente aos dados reais sem autorização específica; preferir operador local com agente encerrado.

Após INC-01, a aplicação deverá iniciar via `docker compose up -d --build`; instruções efetivas de importação e testes deverão ser documentadas pelo agente. Dados: data/input/lista-de-orientadores.csv, estudantes.csv e curriculos/*.xml (pasta única), data/storage, data/exports e data/logs. Não incluir dados reais no Git ou no build.

Antes de executar o incremento, usar prompts/PREFLIGHT.md para validar carregamento das instruções e ambiente. Não executar implementação no preflight.
