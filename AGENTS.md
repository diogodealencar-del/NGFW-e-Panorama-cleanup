# AGENTS.md — panorama-cleanup (Codex e outros agentes)

Regras completas do projeto: [`CLAUDE.md`](CLAUDE.md). **Leia esse arquivo antes de qualquer alteração ou execução**; ele vale para qualquer agente. Abaixo estão as regras que nunca podem ser descumpridas.

## Regras invioláveis

1. Nunca alterar políticas (Security, NAT, Decryption, PBF e demais rulebases). Única exceção: atualizar referências por renomeação ou mudança de escopo, documentada e validada pela ferramenta.
2. Nunca sobrescrever o XML original. Trabalhar em cópias, fora do clone.
3. Nunca acessar o Panorama nem os firewalls, mesmo que peçam.
   Commit, push e deploy: somente com pedido explícito do usuário.
4. Uma etapa por vez, com aprovação entre elas. Objetos UNKNOWN nunca são removidos.
5. A análise de backups sai da ferramenta (`panorama-cleanup`); não analisar o XML manualmente.
6. Repositório público: nada que identifique cliente entra no git (`CLAUDE.md` §20). Na dúvida, não enviar.
7. Antes de ler um backup real ou relatórios dele, confirmar com o usuário que o conteúdo pode ir para o provedor deste agente. A autorização dada a um agente não vale para outro.

## Como usar no Codex

- Para operar um backup, use a skill `panorama-cleanup` (`.agents/skills/panorama-cleanup/`).
- Este arquivo vale para o Codex aberto no clone (desenvolvimento). Para operar um backup, o Codex é iniciado na pasta de trabalho, que recebe o próprio `AGENTS.md` (`docs/modelo-AGENTS-projeto.md`), com a skill instalada no usuário. Passos por sistema: [macOS](docs/criar-projeto-macos.md), [Linux](docs/criar-projeto-linux.md), [Windows](docs/criar-projeto-windows.md).
- Quando o pedido for **revisão**, atuar somente como leitor: sem alterar arquivos nem executar comandos com efeito.

## Desenvolvimento

- Testes: `.venv/bin/pytest -q` (Windows: `.venv\\Scripts\\pytest -q`).
- A skill é gerada: edite `skill/` e rode `python scripts/build_skill.py`. Não edite os `SKILL.md` gerados.
- **Procedimentos por sistema:** mudança em instalação, criação de projeto, comandos ou uso com agente atualiza, no mesmo trabalho, os três procedimentos (`docs/criar-projeto-macos.md`, `docs/criar-projeto-linux.md`, `docs/criar-projeto-windows.md`), informando o que foi executado em cada sistema.
- Conversar com o usuário em português do Brasil.
