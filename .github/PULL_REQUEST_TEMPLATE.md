## O que muda e por quê

## Verificação

- [ ] `python -m pytest -q` passa
- [ ] `python scripts/build_skill.py --check` passa (se mexeu em `skill/`, rode sem `--check` e inclua os `SKILL.md`)
- [ ] `python scripts/check_public_repo.py` passa

## Confidencialidade (CLAUDE.md §20)

- [ ] Nenhum dado de cliente: nomes, domínios, IPs reais, hostnames, seriais, nomes de Device Groups, objetos, tags, regras, nem estatísticas de um ambiente
- [ ] Exemplos usam nomes fictícios, `exemplo.com` e IPs de `192.0.2.0/24`, `198.51.100.0/24` ou `203.0.113.0/24`

## Segurança da configuração

- [ ] A mudança não afrouxa nenhuma verificação nem o bloqueio de operações destrutivas
- [ ] Mudança em comandos, instalação ou uso com agente atualizou os três procedimentos por sistema e a skill do Codex (§21)
