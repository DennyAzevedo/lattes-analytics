# Aceite e testes
Executar unitários, integração e aceite em fixtures sintéticas; testar base real apenas localmente, por operador autorizado. Nenhum número da base real pode ser constante de lógica de aplicação.

| ID | Resultado esperado |
|---|---|
| AC-01 | Docker build concluído |
| AC-02 | Interface e health disponíveis; estado inicial sem dados compreensível |
| AC-03 | 34 orientadores |
| AC-04 | 234 registros acadêmicos discentes |
| AC-05 | 224 estudantes distintos |
| AC-06 | 257 XMLs válidos |
| AC-07 | 257 correspondências currículo-cadastro |
| AC-08 | 1 estudante sem XML, com ID inválido; nenhum XML órfão nesta base |
| AC-09 | Reimportação não duplica; falha fatal mantém banco anterior |
| AC-10 | 1550 artigos publicados brutos |
| AC-11 | 2370 trabalhos em eventos brutos |
| AC-12 | 946 projetos brutos |
| AC-13 | 2195 vínculos profissionais brutos |
| AC-14 | Dedup em fixture: mesma obra em 3 CVs = 3 ocorrências, 1 obra; títulos iguais com autoria/veículo conflitantes não unem |
| AC-15 | Coautoria e projeto conjunto corretos; homônimo e ID conflitante não são associados |
| AC-16 | Filtros combinados consistentes em cards, tabelas e gráficos; vazio e desconhecido explícitos |
| AC-17 | CSV/XLSX equivalentes ao recorte; HTML offline agregado e filtrável, sem PII embutida |
| AC-18 | Reinicialização preserva dados |
| AC-19 | Dados reais, logs, SQLite e exports fora de Git/build; sem rede externa no runtime |
| AC-20 | Portabilidade validada em outra máquina Docker (não declarar PASS sem execução) |

Casos adicionais obrigatórios: CSV BOM/semicolon/zeros iniciais/U+FFFD, XML ISO-8859-1, XML malformado, ID interno divergente, XML órfão, múltiplos vínculos, arquivo repetido, inputs ausentes, reconstrução interrompida, formação profissionalizante, bolsa desconhecida, conclusão não confirmada, ano limítrofe e evento sem país. Testar saída escapada e CSV formula injection. Usar contagens do evidence/LAT-01D-baseline.json como referência independente; resultados deduplicados reais ainda desconhecidos.

Evidência por incremento: comando, exit code, testes pass/fail/skip, Ruff, build/start/smoke quando aplicável, arquivos alterados, pendências, duração e intervenção. Não declarar PASS por inspeção. Evidência real apenas agregada; não registrar nomes, CPFs ou IDs individuais. Operador executa testes com dados reais fora do contexto do agente.
