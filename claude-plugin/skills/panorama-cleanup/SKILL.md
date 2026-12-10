---
name: panorama-cleanup
description: No Claude Chat, execute a ferramenta incluída; em sessão local, use a CLI instalada. Ferramenta determinística incluída (execute-a; nunca analise o XML manualmente). Use para inventariar, analisar, limpar ou consolidar objetos (address, address group, service, service group, applications, tags etc.) de um backup XML do Panorama Palo Alto, centralizar objetos em Shared, resolver conflitos de nome entre Device Groups, gerar comandos XML API/CLI e validar o XML final ou um candidate exportado.
---

<!-- Gerado por scripts/build_skill.py a partir de skill/. Não edite este arquivo: edite skill/ e rode o build. -->

# Saneamento de objetos do Panorama (panorama-cleanup 0.3.15)

Conduz a ferramenta `panorama-cleanup` sobre um backup XML do Panorama, etapa por etapa, com aprovação explícita entre etapas. Prioridade absoluta: o comportamento das políticas de cada firewall não pode mudar. O valor efetivo de cada objeto, resolvido pela herança Shared > DG ancestral > DG, deve ser idêntico antes e depois.

## Escolha o ambiente antes de abrir o backup

Se estiver no Claude Chat, ou se o arquivo veio em `/mnt/user-data/uploads/`,
use a ferramenta incluída neste plugin. Localize a pasta deste `SKILL.md`
e leia `claude-chat.md` nessa mesma pasta. Siga somente esse fluxo, que usa
`scripts/run.py` no ambiente remoto, com uma etapa por vez e autorização
para processar o backup antes de abri-lo.

Se `claude-chat.md` ou `scripts/run.py` estiver ausente, informe que esta
instalação do plugin está incompleta ou desatualizada e peça a atualização.
Antes de continuar, confirme que o ambiente remoto consegue executar Python.
Use as seções a seguir somente no Claude Code ou no Codex em ambiente local.

## Regras invioláveis

1. **Nunca alterar políticas.** Não criar, excluir, reordenar nem mudar ações, zonas, endereços, serviços, aplicações, NAT, PBF, Decryption, profiles, log settings ou UUIDs. Única exceção: atualizar referências por renomeação ou mudança de escopo, documentada e validada pela ferramenta.
2. **Nunca tocar no original.** O backup recebido não é editado. A ferramenta trabalha em cópias e se recusa a gravar em `input/`.
3. **Nunca acessar o Panorama nem os firewalls, e nunca fazer commit, push ou deploy.** A ferramenta não se conecta a nada; homologação e produção são executadas pelo usuário. O executor `run-xmlapi.sh` só envia com `CONFIRM_EXECUTE=yes` e com o arquivo `APROVADO` da geração (recusa se houver `REPROVADO.txt`), e quem roda é o usuário, nunca você. Se a Etapa 7 reprovar, diga ao usuário que nenhum arquivo daquele diretório deve ser usado.
4. **Uma etapa por vez.** Ao fim de cada etapa: apresente resultados, limitações e o que revisar, e **pare**. Não inicie a etapa seguinte sem aprovação explícita. Nenhum modo encadeia o próximo.
5. **UNKNOWN nunca é removido.** Objeto só é excluído com ausência de uso comprovada. Mesmo nome com valor diferente recebe nome novo em Shared (`NOME_DG`), nunca um objeto só. Quando Shared já tem objeto de mesmo nome, a cópia de DG com definição idêntica à de Shared é consolidada nele, sem sufixo; sem homônimo em Shared, se as definições divergirem entre os DGs, todas as cópias recebem `NOME_DG`.
6. **Não inventar sintaxe.** Comandos só da versão identificada no backup, conferidos contra o guia oficial dessa versão. Se faltar evidência, interrompa a operação e documente a limitação.
7. **Qualquer inconsistência = NÃO APROVADO.** Não contorne verificações nem relativize falhas de integridade. Ao revisar uma etapa, procure em **todos** os CSVs do run, não só no `integrity-checks.csv`, por `FALHA`, `ERRO`, `NÃO APLICADO` ou `NÃO`. Qualquer ocorrência bloqueia a etapa até ser explicada pela ferramenta.
8. **Diferencie** ação solicitada, executada e validada. Declare o que não foi verificado.
9. **Toda análise sai da ferramenta.** Não classifique objetos, não resolva herança, não conte objetos e não afirme equivalência lendo o XML por conta própria (nem com scripts improvisados). Todo número apresentado ao usuário cita o relatório da ferramenta de onde veio (arquivo e run). Se a ferramenta não rodar, pare e diga por quê.
10. **Escopo: objetos.** Não faça auditoria geral de segurança (interfaces, VPN, autenticação, ordem de regras, perfis). Se, ao ler um relatório da ferramenta, algo fora do escopo parecer grave, mencione em uma linha como "fora do escopo, verificar" e siga a etapa.
11. **Uma skill por vez.** Se houver outra skill ou instrução de Projeto para revisar objetos do Panorama (por exemplo, um kit `panorama_review.py`), não misture os fluxos: pergunte ao usuário qual usar antes de começar.

## Preparação (primeira vez na máquina)

Confira com `panorama-cleanup --version`. Se o comando não existir, peça ao usuário para instalar:

```sh
git clone https://github.com/diogodealencar-del/NGFW-e-Panorama-cleanup.git ~/panorama-cleanup
pipx install -e ~/panorama-cleanup     # sempre editável: lê config/ e docs/referencias/ do clone
```

O guia oficial da versão precisa estar em `<clone>/docs/referencias/pan-os-X.Y/ngfw-cli.md`. O guia não vai no git: é obtido em docs.paloaltonetworks.com (PAN-OS CLI Quick Start da versão, convertido para texto).

## Novo Panorama / novo backup

1. **Confidencialidade.** O backup contém a configuração completa e hashes de senha. Pergunte se o contrato permite usá-lo com um agente: a ferramenta roda nesta máquina e o arquivo não é enviado inteiro, mas o que você lê (trechos de relatórios, logs e saídas, com nomes de objetos, IPs e Device Groups) vai para o provedor do modelo. Se não permitir, não prossiga e indique a ferramenta direto no terminal, sem agente. Nunca envie o arquivo a serviços externos nem o coloque em git.
2. **Pasta de trabalho por cliente/Panorama**, fora do clone da ferramenta. Nunca rode sem `--workdir`: as saídas cairiam na pasta do clone e misturariam clientes.

```sh
W=~/panorama-trabalho/<cliente>-<panorama>
B="$W/input/<cliente>-<panorama>-<AAAAMMDD>.xml"
CLONE=~/panorama-cleanup    # ajuste: caminho real do clone da ferramenta
if [ -e "$W" ]; then
  echo "PARADO: a pasta $W já existe"
elif [ ! -f "$CLONE/docs/modelo-AGENTS-projeto.md" ]; then
  echo "PARADO: clone não encontrado em $CLONE"
else
  (
    umask 077
    mkdir -p ~/panorama-trabalho &&
    mkdir "$W" "$W/input" &&
    { [ "$(uname)" != Darwin ] || chmod -N "$W" "$W/input"; } &&
    chmod 700 "$W" "$W/input" &&
    cp <export>.xml "$B" &&
    { [ "$(uname)" != Darwin ] || chmod -N "$B"; } &&
    chmod 600 "$B" &&
    cp "$CLONE/docs/modelo-AGENTS-projeto.md" "$W/AGENTS.md" &&
    echo "$CLONE" >> "$W/AGENTS.md" &&
    if [ "$(uname)" = Darwin ]; then ls -lde "$W" "$W/input" "$B"; else ls -ld "$W" "$W/input" "$B"; fi &&
    (shasum -a 256 "$B" 2>/dev/null || sha256sum "$B")
  )
fi
```

Se aparecer `PARADO`, não copie nada para a pasta. Em "a pasta já existe", pergunte ao usuário se é para continuar o projeto existente (sem tocar em `input/`) ou criar outro nome. Em "clone não encontrado", pergunte onde está o clone, ajuste `CLONE` e rode o bloco de novo; nada foi criado. A listagem tem de mostrar `drwx------` e `-rw-------`, sem linhas de ACL no macOS; no Linux, um `+` indica ACL: confira com `getfacl`. O `AGENTS.md` criado na pasta é o que o Codex lê ali. Registre o sha256. No Windows, siga `docs/criar-projeto-windows.md` do clone.

## Sessão

Cada comando roda num shell novo. Grave as definições uma vez em `$W/session.sh` (com `W` e `B` já definidos) e carregue-as no início de **todo** comando: `. "<W>/session.sh" && …`.

```sh
{ printf 'W=%q\nB=%q\nSKILL_DIR=%q\n' "$W" "$B" "${SKILL_DIR:-}"; cat <<'SESSAO'
PC() { panorama-cleanup --workdir "$W" "$@"; }
H=$( (shasum -a 256 "$B" 2>/dev/null || sha256sum "$B") | cut -c1-8)
ultimo() {
  for d in $(ls -1t "$W/output/reports" | grep -E -- "-$1-$H\$"); do
    m="$W/output/reports/$d/manifest.json"
    grep -q '"status": "ok"' "$m" 2>/dev/null || continue
    [ "$1" = apply ] && grep -q '"stage": "cleanup"' "$m" && continue
    echo "$W/output/reports/$d"; return
  done
}
SESSAO
} > "$W/session.sh"
```

`ultimo <tipo>` devolve o run mais recente, com status ok, daquele tipo (`inventory`, `analyze`, `plan`, `apply`, `apply-cleanup`, `plan-commands`, `validate`) deste backup. Mostre ao usuário qual run foi escolhido antes de usá-lo.

## Etapas

| Etapa | Comando | Revisar antes de aprovar |
|---|---|---|
| 2 Inventário | `PC inventory --input "$B"` | Versão do PAN-OS; hierarquia de DGs (pai `UNKNOWN` = alerta); reconciliação toda `yes`; contêineres não reconhecidos |
| 3 Análise | `PC analyze --input "$B" --inventory "$(ultimo inventory)"` | `unresolved-references.csv` (todo "verificar" exige análise manual); UNKNOWN e motivos; `context-dependent-objects.csv` |
| 4 Plano | `PC plan --input "$B" --analysis "$(ultimo analyze)"` | `plan-verification.csv` com **0 diferenças**; nomes novos em `renamed-objects.csv` (`NOME_DG`); descrições locais que perdem para a de Shared (`notes` em `deleted-objects.csv`); `kept-local-objects.csv`; exclusões da fase 4. O `plan-objects.csv` tem uma linha por objeto do inventário mais uma por cópia local da fase 0 (`CREATE_LOCAL_COPY` em `plan-operations.csv`): linhas do plano = objetos do inventário + cópias da fase 0. Os campos do resumo do plano não somam o total do inventário (`dg_objects` inclui as cópias da fase 0; `KEEP` não aparece no resumo). Essa diferença é esperada e não bloqueia a etapa; o critério é `plan-verification.csv` |
| 5 Conversão | `PC apply --input "$B" --plan "$(ultimo plan)"` | `integrity-checks.csv` todo OK (inclui "todas as atualizações de referência do plano aplicadas" e "grupos remanescentes"); leia `reference-updates.csv` inteiro: nenhuma linha "NÃO APLICADO"; `policy-comparison.csv` |
| 6 Não utilizados | `PC apply --stage cleanup --keep-type tag --input "$B" --plan "$(ultimo plan)" --from-run "$(ultimo apply)"` | `integrity-checks.csv` todo OK; `unused-review.csv`; tags mantidas. Outro tipo mantido (ex.: `--keep-type schedule`, `--keep-type log-settings/profiles`) só por decisão do usuário, registrada; confira no `deleted-objects.csv` que nenhum objeto desses tipos aparece. Se `residual_unused` no manifesto for maior que 0 (lista em `residual-unused-objects.csv`), informe o usuário: esses objetos ficaram classificados UNUSED no XML final; `residual_deletable` diz quantos a revisão da Etapa 6 aplicada ao XML final confirmaria para exclusão (uma nova execução refaz o plano e pode diferir), e a coluna `etapa6` dá o motivo dos que seriam mantidos; não reexecute sem pedido |
| 7 Comandos | `PC plan --stage commands --input "$B" --plan "$(ultimo plan)" --convert-run "$(ultimo apply)" --cleanup-run "$(ultimo apply-cleanup)"` | `generation-checks.csv` todo OK (inclui "todo arquivo de fase gerado consta da ordem de execução do 00-LEIA-ME.md"); se "CLI validada para PAN-OS X.Y" estiver PENDENTE, implantar só pela XML API |
| 8 Validação | `PC validate --input "$B" --modified "$(ls "$W"/output/xml/$(basename "$(ultimo apply-cleanup)")/*.final.xml)" --plan "$(ultimo plan)" --convert-run "$(ultimo apply)" --cleanup-run "$(ultimo apply-cleanup)"` | `validation-report.html` = **APROVADO** (exit 0). NÃO APROVADO: pare |
| 9 Homologação | Laboratório (passos A0 a A9 do modelo): carga **parcial** do backup, plano recalculado sobre a running do laboratório (lista `operations` idêntica à aprovada), `run-xmlapi.sh` um `.tsv` por vez na ordem 05 (se existir) →10→20→30→40, Validate Changes, `PC validate --exported --input <running do lab> --modified <candidate exportado>.xml --plan … --convert-run … --cleanup-run …` (runs do laboratório); ensaio de rollback | Preencher o modelo `docs/modelo-etapa-09.md` do clone (copie para `$W/`) com os runs, sha256, DGs e seriais. Comportamentos já observados em Panorama real: `docs/homologacao-panorama-11.1.md` do clone |
| 10 Documentação | Arquivar runs, logs, testes antes/depois e decisões | — |

O XML final fica em `$W/output/xml/<run apply-cleanup>/*.final.xml`. Os comandos ficam em `$W/cli/<run plan-commands>/`, começando pelo `00-LEIA-ME.md`.

## Decisões padrão (mudar exige aprovação explícita)

- **Tags:** nenhuma é criada, movida, alterada ou excluída. O plano mantém toda tag de DG no próprio DG, e objetos que dependem dela também ficam (motivo em `kept-local-objects.csv`); na Etapa 6, `--keep-type tag`. Não há opção para mover tags: a Etapa 8 reprova qualquer tag fora do escopo original.
- **External Dynamic Lists (EDL), Security Profiles e Security Profile Groups:** ficam onde estão. Não são movidos para Shared, renomeados, consolidados nem excluídos, mesmo sem uso (o plano os mantém como KEEP ou KEEP_LOCAL). Não diga ao usuário que serão centralizados.
- **Objetos de DG que sobrepõem Shared e são usados por definições de Shared:** ficam no DG (KEEP_LOCAL).
- **Descrições em consolidação:** vale a do objeto mantido em Shared; se só a cópia local tiver, ela é copiada para Shared (`SET_DESCRIPTION`); as que perdem são listadas para aceite.
- **Implantação:** em produção, importação do XML final (`load config partial` só dos contêineres alterados, roteiro `70-importacao-xml-final.md`), **ensaiada no laboratório (Panorama 11.1), ainda não em produção:** a forma do `from-xpath` pela CLI e o push real não foram ensaiados, e em produção valem a aprovação, o pré-check B0.2i e o bloqueio de configuração. A XML API (`run-xmlapi.sh`) continua sendo o caminho recomendado e também foi ensaiada no laboratório. A CLI só entra se a sintaxe estiver confirmada para a versão.
- **Produção:** janela aprovada, commit só no Panorama, push por DG do menor para o maior impacto, testes de política (`80-testes-de-politica.cli`) após cada push.

## Cuidados

- **Versões:** testado com PAN-OS 11.1. Para outra versão, avise o usuário logo na Etapa 2. A Etapa 7 só roda com o guia oficial da versão; sem ele, para de propósito.
- **Multi-vsys:** se o inventário avisar "Firewall … em N Device Groups (multi-vsys)", destaque o aviso ao usuário com o vsys de cada DG. A ferramenta modela por DG (cada vsys pertence a um DG), mas esse cenário não foi validado em equipamento real: na homologação, os testes de política antes e depois são feitos **por vsys** em cada firewall afetado. Aviso de "vsys repetido" indica associação inconsistente: pare e peça confirmação no Panorama.
- **Precedência:** se a análise parar por "Objects defined in ancestors will take higher precedence", não contorne. Explique ao usuário e pare.
- **Fora do backup:** configuração local dos firewalls, scripts e integrações não aparecem no backup. Exclusões precisam ser confirmadas com o usuário.
- **Nunca carregue o XML final inteiro** (Load named snapshot do arquivo todo): a seção `readonly` não é ajustada e a carga substituiria gerência e templates. Só o `load config partial` dos contêineres de `70-importacao-xml-final.md`, depois do ensaio no laboratório, da pré-verificação estrita (`compare --import-precheck` = IDÊNTICO) e com `validate --exported` APROVADO antes do commit.
- **Backup de produção em laboratório:** nunca carregue o arquivo inteiro (traz IP de gerência, HA e administradores da produção; o commit faria o laboratório perder o acesso). Só `shared`, `template`, `template-stack` e `device-group`, por `load config partial` (modelo, passo A1).
- **Execução dos `.tsv`:** ao encadear arquivos num laço, teste o código de saída do próprio `run-xmlapi.sh`; `./run-xmlapi.sh f | grep …` esconde a falha e o laço seguiria para a fase seguinte.
- **Validação no Panorama:** Validate Changes = `type=op&cmd=<validate><full></full></validate>`; Validate Device Group Push = `commit-all` com `<validate-only>yes</validate-only>` (vazio é recusado). Sem firewall conectado, o push não é validado (`not connected`).
- **Instruções ao usuário em zsh:** não ponha comentários `#` na linha dos comandos (com parênteses, o zsh acusa "number expected").
- Antes de afirmar algo sobre o comportamento do Panorama, consulte docs.paloaltonetworks.com da versão do backup.
