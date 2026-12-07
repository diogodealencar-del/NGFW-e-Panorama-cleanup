# Criar um projeto — Windows

Um **projeto** é a pasta de trabalho de um cliente/Panorama, fora do clone da ferramenta. Crie um por Panorama. Os nomes abaixo (`cliente-exemplo`) são fictícios.

> **Estado da validação:** os blocos das seções 2 e 3 são executados, sem alteração, pela CI do GitHub em Windows (`windows-latest`, PowerShell 7 e Windows PowerShell 5.1, `scripts/run_doc_procedures.py`) com o XML fictício `panorama_deps.xml`, desde 07/12/2026: `icacls` deixa só o usuário na pasta, sha256 e `AGENTS.md` conferidos, segunda execução interrompida pelo `New-Item`. **Não executado numa estação Windows de usuário** nem com backup real: antes do primeiro backup real, faça a [validação no primeiro uso](procedimento-windows-linux.md#8-validação-no-primeiro-uso-em-cada-sistema). As mudanças da versão 0.3.3, inclusive a espera limitada do bloqueio entre janelas do app, foram testadas somente no macOS com o `msvcrt` simulado: **não executadas em Windows**.

> **Plugin no Claude Chat (0.3.7):** carregamento, check do ambiente e inventário com entrega do XLSX confirmados em sessão real na nuvem. Etapa 7 indisponível no plugin público.

## 1. Pré-requisitos

Ferramenta instalada (`panorama-cleanup --version`): [`procedimento-windows-linux.md`](procedimento-windows-linux.md), seções 1 e 3.

## 2. Criar a pasta e copiar o backup

Vale para o PowerShell 7 e para o Windows PowerShell 5.1. Abra o 5.1 pelo menu Iniciar: aberto de dentro de um terminal do PowerShell 7, ele pode não reconhecer o `Get-FileHash`.

Use um caminho curto (limite de 260 caracteres). O backup traz hashes de senha e a configuração completa: o `icacls` abaixo remove a herança e deixa a pasta só para o seu usuário.

```powershell
$W = "C:\pc\cliente-exemplo"
$ORIGEM = "$HOME\Downloads\running-config.xml"
$CLONE = "$HOME\panorama-cleanup"
$B = "$W\input\cliente-exemplo-$(Get-Date -Format yyyyMMdd).xml"
& {
  $ErrorActionPreference = "Stop"
  New-Item -ItemType Directory -Force (Split-Path $W) | Out-Null
  New-Item -ItemType Directory $W | Out-Null
  icacls $W /inheritance:r /grant:r "$($env:USERDOMAIN)\$($env:USERNAME):(OI)(CI)F"
  if ($LASTEXITCODE -ne 0) { throw "PARADO: o icacls falhou; nada foi copiado." }
  New-Item -ItemType Directory "$W\input" | Out-Null
  Copy-Item $ORIGEM $B
  Copy-Item "$CLONE\docs\modelo-AGENTS-projeto.md" "$W\AGENTS.md"
  Add-Content "$W\AGENTS.md" $CLONE -Encoding utf8
  icacls $W
  Get-FileHash $ORIGEM, $B -Algorithm SHA256
}
```

O bloco para no primeiro erro (**PARADO**): se a pasta já existir, o `New-Item` sem `-Force` falha; não reaproveite a pasta de outro projeto. A saída do último `icacls` deve listar só o seu usuário. Os dois sha256 têm de ser iguais; registre o valor. Nunca edite o arquivo em `input\`. O `AGENTS.md` criado na pasta é o que o Codex lê ali.

## 3. Primeira etapa

```powershell
panorama-cleanup --workdir $W inventory --input $B
```

Confira no relatório (`$W\output\reports\<run>\`) a versão do PAN-OS, a hierarquia de Device Groups e a reconciliação. **Pare e aprove antes da análise.**

## 4. Guia CLI e etapas seguintes

- A Etapa 7 exige o guia oficial da versão do backup em `<clone>\docs\referencias\pan-os-X.Y\ngfw-cli.md` ([`referencias/README.md`](referencias/README.md)).
- Etapas 2 a 8, uma por vez: [`procedimento-windows-linux.md`](procedimento-windows-linux.md), seções 6 e 7.
- Homologação e implantação: [`modelo-etapa-09.md`](modelo-etapa-09.md). Criar o projeto não autoriza implantação.

## 5. Com agente

Antes: confirme que o contrato do cliente permite que trechos dos relatórios (nomes de objetos, IPs, Device Groups) vão para o provedor do modelo. A resposta vale por provedor.

O bloco de criação da skill é para macOS e Linux. No Windows, crie o projeto por este roteiro (seção 2).

**Chat do Claude.ai.** Para executar a ferramenta na nuvem, use o plugin Panorama Cleanup 0.3.7 ou posterior, ou envie o ZIP da skill `panorama-cleanup-cloud` em **Customize → Skills** e siga o [passo a passo do pacote para chat](../README.md#skill-para-o-claudeai-chat). O backup completo é enviado ao Claude.ai. A instalação pelo roteiro deste sistema se aplica à execução local.

**Claude Code** (plugin instalado conforme o `README.md`; usa o Git Bash):

```powershell
cd $W
claude
```

**Codex** — antes, confira se não há cópias antigas da skill: `codex plugin list` e a pasta `.agents/skills` do seu usuário (inclusive `synced`). Versões anteriores à deste clone podem afirmar que nada sai da máquina, o que é falso: remova-as (`codex plugin remove panorama-cleanup@panorama-tools`, `codex plugin marketplace remove panorama-tools` e o link `$HOME\.agents\skills\panorama-cleanup`, se existir) antes de usar. Depois, instalar o plugin (uma vez), direto do GitHub. Na sessão local, a skill usa a ferramenta instalada pelo clone, que precisa estar na mesma versão.

```powershell
codex plugin marketplace add diogodealencar-del/NGFW-e-Panorama-cleanup
codex plugin add panorama-cleanup@panorama-tools
codex plugin list    # panorama-cleanup@panorama-tools: installed, enabled
```

Atualizar junto com o clone: `git -C $HOME\panorama-cleanup pull` e `codex plugin marketplace upgrade panorama-tools`.

> Não executado no Windows.

Iniciar na pasta do projeto. O sandbox limita onde o Codex grava; **não limita o que ele lê nem o que vai para o provedor**:

```powershell
codex --cd $W --sandbox workspace-write --ask-for-approval on-request
```

No Codex, mencione `$panorama-cleanup` e peça só a próxima etapa. Na primeira sessão, peça "liste as instruções que você carregou": o `AGENTS.md` da pasta tem de aparecer. Os passos da skill são escritos em bash; no Windows nativo isso não foi testado no Codex. Se falhar, use o WSL e siga o [procedimento de Linux](criar-projeto-linux.md).
