# Plano de desenvolvimento
Um incremento por vez, autorização explícita para avançar. Dois repositórios isolados; nenhum acesso ao concorrente, código compartilhado ou cópia de solução. Mesmas especificações, fixtures de homologação e dados reais verificados por hash; condições equivalentes de CPU/memória. Agentes podem criar testes próprios, mas homologação externa usa mesmos casos e expectativas.

| Incremento | Entrega | Aceite |
|---|---|---|
| INC-01 | Fundação, Docker, SQLite, ingestão CSV/XML, contagens brutas, interface inicial e qualidade | AC-01–13,18–19 conforme escopo |
| INC-02 | Visão geral e perfil, formação/orientações e filtros | AC-03–08,16 |
| INC-03 | Produção, dedup, colaboração, projetos e gráficos | AC-10–15,16 |
| INC-04 | Trajetória, eventos, internacionalização, bolsas | RN-08–12, AC-16 |
| INC-05 | Exportações, acabamento, testes completos e portabilidade | AC-01–20 |

INC-01 importa os campos necessários aos módulos futuros e preserva ocorrências brutas, sem implementar dashboards finais ou dedup sofisticada. Registrar separadamente ingestão bruta e consolidação futura.

Comparativo prático (não benchmark científico): requisitos 25%, correção 20%, arquitetura 15%, testes 10%, manutenibilidade 10%, adesão às regras 10%, tempo 5%, custo 5%. Nota 0–5 por critério com evidência; ponderar nota/5 pelo peso. Falha crítica de privacidade ou correção impede homologação independente da nota. Registrar agente/modelo/versão, IDE, tempo efetivo, intervenções, retrabalho, consumo/custo disponível (N/D quando indisponível), build, tamanho imagem, startup, importação, memória pico/idle, latência de consultas e testes. Mesma máquina; medir desempenho isoladamente. Não estimar tokens/custo não observados. Não alterar critérios após ver resultados sem registrar mudança comum.

Operador controla Git, autoriza commits/push, revisa diff e evidências. Não usar Codex. ChatGPT atua na engenharia e homologação; Claude/Cursor implementam.
