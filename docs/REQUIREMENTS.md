# Requisitos — baseline 0.1.0
Objetivo: aplicação web local para analisar os dados autorizados do PPG em Inovação Tecnológica, reutilizável com novas extrações. Sem dependência de serviços externos em runtime.

| ID | Área | Entrega |
|---|---|---|
| MOD-01 | Ingestão | Importar CSVs e todos os XMLs de uma pasta única; reconstruir SQLite; registrar cobertura, erros e última importação |
| MOD-02 | Visão geral | Cards de docentes, estudantes distintos, vínculos, produções e projetos únicos; distribuição por nível e ano |
| MOD-03 | Perfil | Ingresso, nível, orientador, atualização, formação, egressos confirmados; tabelas filtráveis |
| MOD-04 | Produção | Artigos publicados, trabalhos em eventos (natureza), livros, capítulos, trabalhos técnicos, softwares, produtos tecnológicos, processos/técnicas e patentes; separar aceitos de publicados; série anual, veículo/editora, autoria |
| MOD-05 | Colaboração | Coautoria docente-docente, discente-discente, docente-discente e orientador-orientando; grafo e matriz; projetos únicos, participantes, natureza, situação, financiamento |
| MOD-06 | Trajetória | Formação e vínculos profissionais, cargos, instituições, mudanças e progressões demonstráveis, antes/durante/após curso quando determinável |
| MOD-07 | Complementares | Congressos, outros eventos, apresentações, organização, país, formação/atuação no exterior, bolsas e agências |
| MOD-08 | Relatórios | CSV, XLSX e HTML autocontido com filtros locais e gráficos, agregado por padrão |

Filtros contextuais: grupo, pesquisador, orientador, nível, ano de ingresso, período da atividade, categoria, veículo, tipo de colaboração, natureza/situação de projeto, país, agência, atualização e cobertura. Ano de ingresso não equivale a ano da atividade. Todos os cards, tabelas e gráficos da página devem usar o mesmo recorte. Distinguir histórico integral dos membros e atividade dentro do período acadêmico; não chamar o primeiro de produção atribuível ao programa.

INC-03/INC-04 (decisão definitiva do Tech Lead, BUSINESS-RULES RN-05): DOI é permitido quando presente na fonte autorizada (evidência de deduplicação); Qualis somente quando explícito na fonte; ISSN/ISBN fora do escopo atual; sem enriquecimento externo nem classificação bibliométrica inferida. INC-04: formação analisada somente de graduação em diante (RN-08).

Fora do escopo: Qualis inferido ou externo (exibido somente se explícito no XML; não encontrado estruturado nos 257 XMLs), ISSN/ISBN, fontes externas, scraping, IA em runtime, contas multiusuário, publicação na internet, dados pessoais desnecessários. Não inferir salários, causalidade ou classificação de qualidade. Ausência de dado não equivale a ausência de atividade.

INC-05: classificação definitiva da formação (RN-08), seletor de período padronizado (RN-15), exportações CSV/XLSX por módulo e relatório consolidado (MOD-08; HTML autocontido substituído pela impressão nativa do navegador), configuração institucional padrão UNIFESP/PPG-PIT substituível por arquivo, distribuição local via Docker Compose. Rankings de instituições removidos da formação e da atuação (nomes preservados nos detalhes e exportações).
