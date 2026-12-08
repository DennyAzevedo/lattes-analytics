# Lattes Analytics — baseline de engenharia 0.1.0
Este pacote contém especificações, regras e instruções; não é uma aplicação executável. Leia docs/ e prompts/INC-01.md. O perfil do ambiente está em ENVIRONMENT.md.

Inicialização: extrair em diretório exclusivo, `git init -b main`, revisar `git status --short --untracked-files=all`, versionar somente baseline e abrir exclusivamente esse diretório na IDE correspondente. Não abrir o diretório pai com os dois projetos. Não copiar dados reais antes de verificar exclusões e permissões; para isolamento efetivo usar usuários/VMs separados ou sandbox com acesso restrito. Rules e arquivos ignore não constituem barreira de segurança. Não permitir acesso do agente aos dados reais sem autorização específica; preferir operador local com agente encerrado.

Após INC-01, a aplicação deverá iniciar via `docker compose up -d --build`; instruções efetivas de importação e testes deverão ser documentadas pelo agente. Dados: data/input/lista-de-orientadores.csv, estudantes.csv e curriculos/*.xml (pasta única), data/storage, data/exports e data/logs. Não incluir dados reais no Git ou no build.

Antes de executar o incremento, usar prompts/PREFLIGHT.md para validar carregamento das instruções e ambiente. Não executar implementação no preflight.
