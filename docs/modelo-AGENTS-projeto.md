# AGENTS.md — pasta de trabalho do panorama-cleanup

Esta pasta contém dados de cliente. Não é um repositório e nada daqui vai para git.

1. Nunca alterar políticas. Nunca editar arquivos em `input/`.
2. Nunca acessar o Panorama nem os firewalls. Nunca fazer commit, push ou deploy.
3. Antes de ler o backup ou relatórios, confirmar com o usuário que o conteúdo pode ir para o provedor deste agente. A autorização dada a um agente não vale para outro.
4. Usar a skill `panorama-cleanup`. Uma etapa por vez, com aprovação entre elas. Objetos UNKNOWN nunca são removidos. Não analisar o XML manualmente.
5. Antes de executar uma etapa, ler o `CLAUDE.md` do clone da ferramenta, no caminho abaixo.
6. Conversar em português do Brasil.

Clone da ferramenta:
