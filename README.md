# Panorama Configuration Analyzer & Object Cleanup

Ferramenta de análise, auditoria e saneamento de backups XML do Palo Alto Networks Panorama: inventário de objetos, análise de dependências, identificação de objetos não utilizados, resolução de conflitos de nome, centralização em Shared e geração dos comandos para aplicar as alterações.

As regras do projeto estão no [`CLAUDE.md`](CLAUDE.md). A prioridade absoluta é preservar a integridade das configurações e das políticas.

## Aviso de segurança

Esta ferramenta ajuda a preparar mudanças em configuração de firewall. Ela **não acessa o Panorama**, não faz commit nem push e nunca altera o XML original: trabalha sobre cópias e prova, por simulação, que políticas e valores efetivos não mudam. Quem implanta é você. Antes de usar em produção:

- confira o que foi (e o que **não** foi) homologado na seção Status e em [`SECURITY.md`](SECURITY.md);
- confira as exclusões contra o uso fora do backup (configuração local dos firewalls, scripts e integrações), que a ferramenta não enxerga;
- ensaie e tenha reversão definida e janela aprovada.

Contribuir: [`CONTRIBUTING.md`](CONTRIBUTING.md). Histórico de versões: [`CHANGELOG.md`](CHANGELOG.md).

## Escopo do repositório

Repositório para este projeto e para futuros trabalhos em NGFW e Panorama. Nenhum dado que identifique cliente entra no git: ver a [§20 do `CLAUDE.md`](CLAUDE.md#20-confidencialidade-do-repositório). Backups, relatórios e registros de execução ficam fora do repositório.

## Status

Etapas 1 a 8 implementadas e validadas em Panorama PAN-OS 11.1 (commit no Panorama de laboratório; **nenhum push para firewalls foi executado com esta ferramenta até hoje**; a importação do XML final, além da XML API, foi ensaiada no laboratório). A versão 0.3.0 introduziu nomes por valor (`NOME-IP`, `NOME-FQDN`, `NOME-PROTOCOLO-PORTA`), herança de descrição na consolidação, fase 0 para mover objetos presos a grupos de Shared e verificador independente de IP, porta e application como bloqueio (docs/arquitetura.md D18, D20, D28 e D29). Desde a 0.3.2 (ainda sem homologação), o nome em conflito passou a ser `NOME_DG`, um objeto por DG; os nomes por valor deixaram de valer. A 0.3.3 (ainda sem homologação) corrige o relatório `compare` (valores efetivos e vínculo de tráfego), o app com duas janelas, o build macOS e a criação de projeto pela skill, inclusive no Codex. A fase 0 e a 0.3.0 foram homologadas em um Panorama 11.1 de laboratório (fases 0 a 4 pela XML API, Validate Changes e `validate --exported` aprovados, commit no Panorama), sem push para firewalls nem ensaio de rollback; comportamentos e armadilhas observados em [`docs/homologacao-panorama-11.1.md`](docs/homologacao-panorama-11.1.md). Homologar antes de produção. Todos os modos implementados: `inventory`, `analyze`, `plan`, `apply`, `validate` e `compare` (relatório de diferenças entre dois XMLs, somente leitura, fora da sequência). Implantação em produção pela importação do XML final (`load config partial` só dos contêineres alterados, com pré-verificação estrita `compare --import-precheck`, conferência do `.sha256` e `validate --exported` antes do commit; **caminho ainda não homologado: nenhuma implantação em produção antes do ensaio aprovado no laboratório**); a XML API é o único caminho já homologado, usada no laboratório. Procedimento: [`docs/procedimento-uso-da-ferramenta.md`](docs/procedimento-uso-da-ferramenta.md); modelo de homologação, implantação e rollback: [`docs/modelo-etapa-09.md`](docs/modelo-etapa-09.md). Como a ferramenta foi construída (prompts por etapa e decisões): [`Procedimento_Panorama_Configuration_Analyzer.md`](Procedimento_Panorama_Configuration_Analyzer.md).

## Criar um projeto

Um procedimento por sistema, incluindo o uso no Claude Code e no Codex:

- macOS: [docs/criar-projeto-macos.md](docs/criar-projeto-macos.md)
- Linux: [docs/criar-projeto-linux.md](docs/criar-projeto-linux.md) (não executado)
- Windows: [docs/criar-projeto-windows.md](docs/criar-projeto-windows.md) (não executado)

## Codex

O repositório traz [`AGENTS.md`](AGENTS.md) e a skill, gerada por `scripts/build_skill.py`, em dois formatos: `.agents/skills/panorama-cleanup/` (descoberta ao rodar o Codex dentro do clone) e o plugin `panorama-cleanup` do marketplace `panorama-tools` (`.agents/plugins/marketplace.json`), instalável direto do GitHub com `codex plugin marketplace add diogodealencar-del/NGFW-e-Panorama-cleanup` e `codex plugin add panorama-cleanup@panorama-tools`. Em sessões locais, a skill usa a ferramenta instalada pelo clone. Como no Claude Code, o que o agente lê vai para o provedor do modelo (no Codex, a OpenAI). A descoberta da skill e das instruções pelo Codex segue a documentação oficial consultada em 04/12/2026 e **ainda não foi verificada em uma sessão real**.

## Instalação

Windows e Linux: ver [`docs/procedimento-windows-linux.md`](docs/procedimento-windows-linux.md) (instalação, PowerShell, Git Bash e validação no primeiro uso). Os comandos abaixo valem para macOS e Linux.

macOS (Apple Silicon e Intel, macOS 10.13 ou mais novo): app com interface gráfica e CLI em `.dmg`, gerado por `scripts/build_macos.py`. Instalação, liberação no Gatekeeper (app sem notarização) e compilação em [`docs/macos-executable.md`](docs/macos-executable.md).

Pré-requisitos: macOS ou Linux com `git`, Python 3.9+ e [`pipx`](https://pipx.pypa.io) (`brew install pipx` no macOS). Para a skill, o [Claude Code](https://claude.com/claude-code).

```sh
git clone https://github.com/diogodealencar-del/NGFW-e-Panorama-cleanup.git ~/panorama-cleanup
pipx install -e ~/panorama-cleanup          # comando `panorama-cleanup` em qualquer pasta
panorama-cleanup --version
```

Instale em modo editável (`-e`): `docs/referencias/` (guia oficial de CLI) é lido do clone. Uma instalação não editável também funciona, mas só com `--workdir` (ou `PANORAMA_CLEANUP_HOME`), sem o guia de CLI. O guia oficial da versão (`docs/referencias/pan-os-X.Y/ngfw-cli.md`) não vai no git: copie-o para o clone (ver `docs/referencias/README.md`). Sem ele, a Etapa 7 para.

Skill do Claude Code (plugin `panorama-cleanup` do marketplace `panorama-tools`, neste repositório):

```sh
claude plugin marketplace add ~/panorama-cleanup
claude plugin install panorama-cleanup@panorama-tools
```

Atualizar (ferramenta e skill):

```sh
git -C ~/panorama-cleanup pull
claude plugin marketplace update panorama-tools
claude plugin update panorama-cleanup@panorama-tools   # reinicie o Claude Code em seguida
```

A skill só muda quando o `version` de `claude-plugin/.claude-plugin/plugin.json` aumenta. Ao publicar uma alteração da skill, aumente-o e rode `claude plugin validate .` antes do commit.

Depois disso, em qualquer pasta, basta pedir ao Claude Code algo como "analise o backup do Panorama em ~/Downloads/running-config.xml". A skill conduz as etapas com aprovação entre elas.

Desenvolvimento: `python3 -m venv .venv && .venv/bin/pip install -e '.[dev]' && .venv/bin/pytest`.

## Skill para o claude.ai (chat)

O plugin Panorama Cleanup a partir da versão 0.3.7 inclui a ferramenta para execução remota. O pacote extraído passou no inventário com XML fictício no macOS. Em uma sessão real do Claude Chat, foram confirmados o carregamento, o check do ambiente e o inventário com entrega do XLSX. Habilite a execução de código para testar o plugin. A skill avulsa `panorama-cleanup-cloud` também funciona nesse ambiente. O ZIP inclui a ferramenta Python e roda no ambiente remoto do Claude.ai, sem instalar a CLI na sua máquina. Baixe `panorama-cleanup-skill-<versão>-sem-guia.zip` em [Releases](https://github.com/diogodealencar-del/NGFW-e-Panorama-cleanup/releases/latest).

1. Em **Settings → Capabilities**, habilite **Code execution and file creation**.
2. Em **Customize → Skills**, selecione **+ → Create skill → Upload a skill** e envie o ZIP. Confira se `panorama-cleanup-cloud` aparece e está ativa na lista. Se instalou um ZIP anterior com o nome `panorama-cleanup`, desative essa versão no chat. [Instruções da Anthropic](https://support.claude.com/en/articles/12512180-use-skills-in-claude)
3. Abra uma conversa nova com um XML fictício e peça: “Use a skill `panorama-cleanup-cloud` do ZIP. Rode `scripts/run.py --check` no ambiente do Claude.ai. Se aparecer `AMBIENTE OK`, faça o inventário e aguarde minha aprovação antes da análise de dependências.”

Se o Claude responder que a ferramenta precisa rodar na sua máquina, confira se o plugin está na versão 0.3.7 ou posterior. No chat, a skill atualizada segue `claude-chat.md` e executa `scripts/run.py --check` no ambiente remoto. O ZIP público permite fazer o inventário e a análise. A Etapa 7 (geração de comandos) exige um pacote com o guia do PAN-OS aplicável.

Para quem mantém o repositório, estes comandos geram os pacotes a partir do clone:

```sh
.venv/bin/python scripts/build_skill.py --sem-guias  # pacote público
.venv/bin/python scripts/build_skill.py             # inclui os guias presentes em docs/referencias/
```

- O backup é enviado ao claude.ai: use somente quando o contrato do cliente permitir. No plugin do Claude Code, a ferramenta roda localmente e o backup não é enviado inteiro, **mas o que o agente lê (trechos de relatórios, logs e saídas, com nomes de objetos, IPs e Device Groups) vai para o provedor do modelo**. Confira se o contrato e a LGPD permitem isso; se não permitirem, rode a ferramenta direto no terminal, sem agente (ver Uso).
- O zip leva o código, a configuração, o modelo da Etapa 9, o registro da homologação em Panorama 11.1, os guias de CLI presentes em `docs/referencias/` e a biblioteca Python pura `defusedxml`. O `lxml` e o `openpyxl` precisam existir no ambiente (o claude.ai aceita no máximo 200 arquivos no zip, e o `openpyxl` sozinho tem ~190); a skill confere com `run.py --check`.
- A mesma pasta (zip extraído) serve para outros agentes que leem `SKILL.md`, desde que executem Python.
- As instruções vêm de `skill/` (fonte única). O build também regenera `claude-plugin/skills/panorama-cleanup/SKILL.md`; não edite esse arquivo diretamente. `python scripts/build_skill.py --check` (e o teste `tests/test_build_skill.py`) acusam divergência.

## Uso

Uma pasta de trabalho por cliente/Panorama, fora do clone. A ferramenta cria `input/`, `output/`, `cli/`, `rollback/` e `logs/` dentro dela:

```sh
W=~/panorama-trabalho/<cliente>; mkdir -p "$W/input"; cp running-config.xml "$W/input/"
export PANORAMA_CLEANUP_HOME="$W"     # ou --workdir "$W" em cada comando
panorama-cleanup inventory --input "$W/input/running-config.xml"
```

Sem `--workdir` nem `PANORAMA_CLEANUP_HOME`, as saídas vão para a pasta do clone (comportamento anterior).

Sequência completa (também vale `python -m panorama_cleanup`):

```sh
panorama-cleanup inventory --input input/<backup>.xml
panorama-cleanup analyze --input input/<backup>.xml --inventory output/reports/<run_id-do-inventory>
panorama-cleanup plan --input input/<backup>.xml --analysis output/reports/<run_id-do-analyze>
panorama-cleanup apply --input input/<backup>.xml --plan output/reports/<run_id-do-plan-aprovado>
panorama-cleanup apply --stage cleanup --keep-type tag --input input/<backup>.xml --plan output/reports/<run_id-do-plan> --from-run output/reports/<run_id-do-apply>
panorama-cleanup plan --stage commands --input input/<backup>.xml --plan <run plan> --convert-run <run apply> --cleanup-run <run cleanup>
```

| Modo | Escreve? | Função |
|---|---|---|
| `inventory` | só relatórios | Inventário dos objetos |
| `analyze` | só relatórios | Utilização, dependências, duplicidades e conflitos |
| `plan` | só relatórios | Plano de alterações e comandos propostos |
| `apply` | cópia do XML | Aplica o plano em uma cópia; nunca altera o original |
| `validate` | só relatórios | Compara original e modificado; APROVADO ou NÃO APROVADO |
| `compare` | só relatórios | Diferenças detalhadas entre dois XMLs, sem plano; `--import-precheck` faz a pré-verificação estrita da importação |

Cada etapa deve ser iniciada manualmente; nenhum modo inicia a próxima etapa automaticamente. A ferramenta não acessa o Panorama nem faz commit ou push.

## Estrutura

```
panorama_cleanup/   código-fonte (um módulo por responsabilidade)
desktop.py          aplicativo de mesa (desktop_support.py: etapas, sessões e processos isolados)
config/             settings.json
input/              backups XML originais (somente leitura; fora do git)
output/reports/     relatórios por execução: <run_id>/
output/xml/         XML transformado por execução (modo apply)
cli/                comandos PAN-OS CLI / XML API gerados, por execução
rollback/           material de rollback, por execução
logs/               um log por execução
scripts/            utilitários (check_env.py, build_skill.py, build_macos.py, portable_cli.py, review_report.py)
skill/              fonte das instruções da skill (claude.ai e plugin)
claude-plugin/      plugin do Claude Code (SKILL.md gerado por build_skill.py)
.claude-plugin/     marketplace do plugin
dist/               zips gerados pelo build (fora do git)
tests/              testes automatizados e fixtures XML
docs/               arquitetura e andamento das etapas
```

## Testes

```sh
.venv/bin/pytest
```

```sh
python -m panorama_cleanup validate --input input/<backup>.xml --modified output/xml/<run cleanup>/<backup>.final.xml \
  --plan <run plan> --convert-run <run apply> --cleanup-run <run cleanup>
```

## Licença

[MIT](LICENSE). O software é fornecido sem garantia: toda alteração gerada deve passar pela validação, pela homologação em laboratório e pela aprovação descritas neste projeto antes de chegar à produção. Os guias oficiais da Palo Alto Networks (`docs/referencias/`) não fazem parte do repositório nem desta licença.
