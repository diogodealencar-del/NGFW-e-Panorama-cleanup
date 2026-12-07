# Criar um projeto — Linux

Um **projeto** é a pasta de trabalho de um cliente/Panorama, fora do clone da ferramenta. Crie um por Panorama. Os nomes abaixo (`cliente-exemplo`) são fictícios.

> **Estado da validação:** os blocos das seções 2 e 3 são executados, sem alteração, pela CI do GitHub em Linux (`ubuntu-latest`, `scripts/run_doc_procedures.py`) com o XML fictício `panorama_deps.xml`, desde 07/12/2026: pastas `drwx------`, cópia `-rw-------`, sha256 e `AGENTS.md` conferidos, segunda execução recusada com `PARADO`. A conferência de ACL com `getfacl` não é feita. **Não executado numa estação Linux de usuário** nem com backup real: antes do primeiro backup real, faça a [validação no primeiro uso](procedimento-windows-linux.md#8-validação-no-primeiro-uso-em-cada-sistema). O bloco equivalente da skill (versão 0.3.3) foi testado somente no macOS, com `uname` simulando Linux: **não executado em Linux**.

> **Plugin no Claude Chat (0.3.7):** carregamento, check do ambiente e inventário com entrega do XLSX confirmados em sessão real na nuvem. Etapa 7 indisponível no plugin público.

## 1. Pré-requisitos

Ferramenta instalada (`panorama-cleanup --version`): [`procedimento-windows-linux.md`](procedimento-windows-linux.md), seções 1 e 2.

## 2. Criar a pasta e copiar o backup

O backup traz hashes de senha e a configuração completa: a pasta é só do seu usuário.

```bash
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
    chmod 700 "$W" "$W/input" &&
    cp "$ORIGEM" "$B" &&
    chmod 600 "$B" &&
    cp "$CLONE/docs/modelo-AGENTS-projeto.md" "$W/AGENTS.md" &&
    echo "$CLONE" >> "$W/AGENTS.md" &&
    ls -ld "$W" "$W/input" "$B" &&
    sha256sum "$ORIGEM" "$B"
  )
fi
```

Ajuste `CLONE` se o clone estiver em outro caminho. Se aparecer `PARADO`, não siga: não reaproveite a pasta de outro projeto. A listagem tem de mostrar `drwx------` e `-rw-------`. Um `+` no fim indica ACL: o `chmod` zera a máscara dela, mas confira com `getfacl` que nenhuma outra conta tem permissão efetiva. Os dois sha256 têm de ser iguais; registre o valor. Nunca edite o arquivo em `input/`. O `AGENTS.md` criado na pasta é o que o Codex lê ali.

## 3. Primeira etapa

```bash
panorama-cleanup --workdir "$W" inventory --input "$B"
```

Confira no relatório (`$W/output/reports/<run>/`) a versão do PAN-OS, a hierarquia de Device Groups e a reconciliação. **Pare e aprove antes da análise.**

## 4. Guia CLI e etapas seguintes

- A Etapa 7 exige o guia oficial da versão do backup em `<clone>/docs/referencias/pan-os-X.Y/ngfw-cli.md` ([`referencias/README.md`](referencias/README.md)).
- Etapas 2 a 8, uma por vez: [`procedimento-windows-linux.md`](procedimento-windows-linux.md), seções 6 e 7.
- Homologação e implantação: [`modelo-etapa-09.md`](modelo-etapa-09.md). Criar o projeto não autoriza implantação.

## 5. Com agente

Antes: confirme que o contrato do cliente permite que trechos dos relatórios (nomes de objetos, IPs, Device Groups) vão para o provedor do modelo. A resposta vale por provedor.

A skill, quando cria o projeto, repete a seção 2: restringe permissões, lista o resultado, instala o `AGENTS.md` e para se a pasta já existir ou o clone não for encontrado no caminho informado (padrão `~/panorama-cleanup`).

**Chat do Claude.ai.** Para executar a ferramenta na nuvem, use o plugin Panorama Cleanup 0.3.7 ou posterior, ou envie o ZIP da skill `panorama-cleanup-cloud` em **Customize → Skills** e siga o [passo a passo do pacote para chat](../README.md#skill-para-o-claudeai-chat). O backup completo é enviado ao Claude.ai. A instalação pelo roteiro deste sistema se aplica à execução local.

**Claude Code** (plugin instalado conforme o `README.md`):

```bash
cd "$W"
claude
```

**Codex** — antes, confira se não há cópias antigas da skill: `codex plugin list` e a pasta `.agents/skills` do seu usuário (inclusive `synced`). Versões anteriores à deste clone podem afirmar que nada sai da máquina, o que é falso: remova-as (`codex plugin remove panorama-cleanup@panorama-tools`, `codex plugin marketplace remove panorama-tools` e o link `~/.agents/skills/panorama-cleanup`, se existir) antes de usar. Depois, instalar o plugin (uma vez), direto do GitHub. Na sessão local, a skill usa a ferramenta instalada pelo clone, que precisa estar na mesma versão.

```bash
codex plugin marketplace add diogodealencar-del/NGFW-e-Panorama-cleanup
codex plugin add panorama-cleanup@panorama-tools
codex plugin list    # panorama-cleanup@panorama-tools: installed, enabled
```

Atualizar junto com o clone: `git -C ~/panorama-cleanup pull` e `codex plugin marketplace upgrade panorama-tools`.

> Não executado no Linux.

Iniciar na pasta do projeto. O sandbox limita onde o Codex grava; **não limita o que ele lê nem o que vai para o provedor**:

```bash
codex --cd "$W" --sandbox workspace-write --ask-for-approval on-request
```

No Codex, mencione `$panorama-cleanup` e peça só a próxima etapa. Na primeira sessão, peça "liste as instruções que você carregou": o `AGENTS.md` da pasta tem de aparecer.
