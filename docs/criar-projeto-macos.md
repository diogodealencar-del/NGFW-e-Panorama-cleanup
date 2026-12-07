# Criar um projeto — macOS

Um **projeto** é a pasta de trabalho de um cliente/Panorama, fora do clone da ferramenta. Crie um por Panorama. Os nomes abaixo (`cliente-exemplo`) são fictícios.

> **Estado da validação:** os blocos de comando das seções 2 e 3 foram executados no macOS (zsh) em 04/12/2026 com um XML fictício: pastas `drwx------`, cópia `-rw-------`. O bloco equivalente da skill `panorama-cleanup` (versão 0.3.3) foi executado no macOS pelos testes automatizados, com XML fictício, inclusive a recusa na segunda execução. A remoção de uma ACL herdada de verdade não foi testada. O app (seção 5) e o uso no Codex e no Claude Code (seção 6) não foram executados com este roteiro.

> **Plugin no Claude Chat (0.3.7):** carregamento, check do ambiente e inventário com entrega do XLSX confirmados em sessão real na nuvem. Etapa 7 indisponível no plugin público.

## 1. Pré-requisitos

Ferramenta instalada (`panorama-cleanup --version`). Instalação: [`README.md`](../README.md#instalação) ou app `.dmg` ([`macos-executable.md`](macos-executable.md)).

## 2. Criar a pasta e copiar o backup

O backup traz hashes de senha e a configuração completa: a pasta é só do seu usuário.

```sh
W=~/panorama-trabalho/cliente-exemplo
ORIGEM=~/Downloads/running-config.xml
CLONE=~/panorama-cleanup
B="$W/input/cliente-exemplo-$(date +%Y%m%d).xml"
if [ -e "$W" ]; then
  echo "PARADO: a pasta $W já existe. Escolha outro nome."
else
  (
    umask 077
    mkdir -p ~/panorama-trabalho &&
    mkdir "$W" "$W/input" &&
    chmod -N "$W" "$W/input" &&
    chmod 700 "$W" "$W/input" &&
    cp "$ORIGEM" "$B" &&
    chmod -N "$B" &&
    chmod 600 "$B" &&
    cp "$CLONE/docs/modelo-AGENTS-projeto.md" "$W/AGENTS.md" &&
    echo "$CLONE" >> "$W/AGENTS.md" &&
    ls -lde "$W" "$W/input" "$B" &&
    shasum -a 256 "$ORIGEM" "$B"
  )
fi
```

Ajuste `CLONE` se o clone estiver em outro caminho. Se aparecer `PARADO`, não siga: não reaproveite a pasta de outro projeto. A listagem tem de mostrar `drwx------` e `-rw-------`, sem linhas de ACL abaixo. Os dois sha256 têm de ser iguais; registre o valor. Nunca edite o arquivo em `input/`. O `AGENTS.md` criado na pasta é o que o Codex lê ali.

## 3. Primeira etapa

```sh
panorama-cleanup --workdir "$W" inventory --input "$B"
```

Confira no relatório (`$W/output/reports/<run>/`) a versão do PAN-OS, a hierarquia de Device Groups e a reconciliação. **Pare e aprove antes da análise.**

## 4. Guia CLI e etapas seguintes

- A Etapa 7 exige o guia oficial da versão do backup em `<clone>/docs/referencias/pan-os-X.Y/ngfw-cli.md` ([`referencias/README.md`](referencias/README.md)).
- Etapas 2 a 8, uma por vez: [`procedimento-uso-da-ferramenta.md`](procedimento-uso-da-ferramenta.md).
- Homologação e implantação: [`modelo-etapa-09.md`](modelo-etapa-09.md). Criar o projeto não autoriza implantação.

## 5. Pelo app

O app não cria o `AGENTS.md` da pasta: para usar o Codex num projeto criado por ele, copie `docs/modelo-AGENTS-projeto.md` para a pasta e acrescente o caminho do clone.

Abra o **Panorama Cleanup**, escolha **Novo projeto / selecionar XML**, selecione o backup, a pasta `~/panorama-trabalho` e o nome do projeto. O app cria a pasta, copia o backup, confere o sha256 e restringe as permissões. Execute **uma etapa por vez**. Os `.dmg` gerados até a versão 0.3.1 são anteriores à regra de nomes `NOME_DG`: use um app compilado do código atual.

## 6. Com agente

Antes: confirme que o contrato do cliente permite que trechos dos relatórios (nomes de objetos, IPs, Device Groups) vão para o provedor do modelo. A resposta vale por provedor.

A skill, quando cria o projeto, repete a seção 2: remove ACLs, restringe permissões, instala o `AGENTS.md` e para se a pasta já existir ou o clone não for encontrado no caminho informado (padrão `~/panorama-cleanup`).

**Chat do Claude.ai.** Para executar a ferramenta na nuvem, use o plugin Panorama Cleanup 0.3.7 ou posterior, ou envie o ZIP da skill `panorama-cleanup-cloud` em **Customize → Skills** e siga o [passo a passo do pacote para chat](../README.md#skill-para-o-claudeai-chat). O backup completo é enviado ao Claude.ai. A instalação pelo roteiro deste sistema se aplica à execução local.

**Claude Code** (plugin instalado conforme o `README.md`):

```sh
cd "$W"
claude
```

**Codex** — antes, confira se não há cópias antigas da skill: `codex plugin list` e a pasta `.agents/skills` do seu usuário (inclusive `synced`). Versões anteriores à deste clone podem afirmar que nada sai da máquina, o que é falso: remova-as (`codex plugin remove panorama-cleanup@panorama-tools`, `codex plugin marketplace remove panorama-tools` e o link `~/.agents/skills/panorama-cleanup`, se existir) antes de usar. Depois, instalar o plugin (uma vez), direto do GitHub. Na sessão local, a skill usa a ferramenta instalada pelo clone, que precisa estar na mesma versão.

```sh
codex plugin marketplace add diogodealencar-del/NGFW-e-Panorama-cleanup
codex plugin add panorama-cleanup@panorama-tools
codex plugin list    # panorama-cleanup@panorama-tools: installed, enabled
```

Atualizar junto com o clone: `git -C ~/panorama-cleanup pull` e `codex plugin marketplace upgrade panorama-tools`.

> Executado em 06/12/2026 no macOS, com Codex 0.174 e um `CODEX_HOME` temporário: os três comandos acima, pelo GitHub, instalaram o plugin 0.3.3 (`installed, enabled`) com o `SKILL.md` idêntico ao do repositório. O uso da skill numa sessão do Codex **não foi executado**.

Iniciar na pasta do projeto. O sandbox limita onde o Codex grava; **não limita o que ele lê nem o que vai para o provedor**:

```sh
codex --cd "$W" --sandbox workspace-write --ask-for-approval on-request
```

No Codex, mencione `$panorama-cleanup` e peça só a próxima etapa. Na primeira sessão, peça "liste as instruções que você carregou": o `AGENTS.md` da pasta tem de aparecer.
