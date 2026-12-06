# Como contribuir

A prioridade absoluta do projeto é **preservar a integridade das configurações e das políticas dos firewalls**. Leia o [`CLAUDE.md`](CLAUDE.md): ele define o que a ferramenta pode e não pode fazer.

## Antes de começar

- Abra uma issue descrevendo o problema ou a proposta. Recursos que alterem regras além da atualização estrita de referências não serão aceitos.
- **Nunca inclua dados de cliente** em código, testes, fixtures, documentação, issues, PRs ou mensagens de commit (§20 do `CLAUDE.md`): nomes de cliente, domínios, IPs reais, hostnames, seriais, nomes de Device Groups, objetos, tags, regras, nem estatísticas de um ambiente. Use nomes fictícios, `exemplo.com` e IPs de `192.0.2.0/24`, `198.51.100.0/24` ou `203.0.113.0/24`.

## Ambiente

```sh
python3 -m venv .venv
.venv/bin/pip install -e '.[dev]'
.venv/bin/python -m pytest -q
```

## O que um PR precisa ter

1. **Testes** para a mudança, inclusive um caso negativo quando o risco for apagar, quebrar referência ou aprovar algo errado. Use fixtures XML fictícias em `tests/fixtures/xml/`.
2. `python -m pytest -q`, `python scripts/build_skill.py --check` e `python scripts/check_public_repo.py` passando. A CI roda os três.
3. Se mudou `skill/`, rode `python scripts/build_skill.py` e inclua os `SKILL.md` gerados (nunca edite esses arquivos à mão).
4. Se mudou instalação, comandos ou uso com agente, atualize os três procedimentos por sistema (`docs/criar-projeto-macos.md`, `-linux.md`, `-windows.md`) e a skill do Codex. Cada procedimento declara o que foi executado; o que não foi executado fica marcado como tal.
5. Documentação nova sem estatísticas nem datas de um ambiente real.
6. Mensagens de commit em português, descrevendo o motivo; sem dados de ambiente.

## Revisão

Mudanças que afetem o plano, a validação, a exclusão de objetos ou a segurança passam por revisão independente (outra pessoa ou outro revisor) antes do merge. Não afrouxe verificação para fazer um teste passar: se a prova de equivalência falha, a operação deve ser interrompida.

## Segurança

Vulnerabilidades: não abra issue pública. Veja [`SECURITY.md`](SECURITY.md).
