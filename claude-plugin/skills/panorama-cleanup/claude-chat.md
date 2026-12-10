# Saneamento de objetos do Panorama (panorama-cleanup 0.3.15)

Conduz a ferramenta `panorama-cleanup`, que vem dentro desta skill, sobre um backup XML do Panorama anexado à conversa. O trabalho é feito etapa por etapa, com aprovação explícita entre etapas. Prioridade absoluta: o comportamento das políticas de cada firewall não pode mudar. O valor efetivo de cada objeto, resolvido pela herança Shared > DG ancestral > DG, deve ser idêntico antes e depois.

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

## Antes de tudo: confidencialidade

O backup completo contém hashes de senha, chaves e certificados. **Antes de abrir o arquivo**, pergunte ao usuário se o contrato do cliente permite processá-lo aqui. Se não permitir, não prossiga e indique as alternativas: o plugin `panorama-cleanup` no Claude Code, em que o backup não é enviado inteiro, mas trechos de relatórios e logs lidos pelo agente (nomes de objetos, IPs, Device Groups) vão para o provedor do modelo; ou a ferramenta rodada direto no terminal, sem agente, em que nada sai da máquina.

Não aceite backups recortados ou editados à mão (por exemplo, sem templates): referências fora dos trechos mantidos deixariam de ser vistas e objetos em uso poderiam ser classificados como não utilizados. Use sempre o export completo do Panorama.

## Ambiente

`SKILL_DIR` é a pasta da skill que contém `scripts/run.py` (por exemplo, `/mnt/skills/user/panorama-cleanup-cloud`). Na primeira mensagem, confira o ambiente:

```sh
python3 "$SKILL_DIR/scripts/run.py" --check
```

Se a linha `guias de CLI` mostrar `nenhum`, este é o pacote público, sem os guias da Palo Alto. Avise o usuário já na Etapa 2: as Etapas 2 a 6 e 8 funcionam, mas a Etapa 7 (comandos) vai parar pedindo o guia. Para ela, é preciso um pacote gerado com o guia da versão (`python scripts/build_skill.py` num clone do repositório que tenha `docs/referencias/pan-os-X.Y/ngfw-cli.md`).

`lxml` e `openpyxl` vêm do ambiente; o resto vem na skill. Se o resultado não for `AMBIENTE OK` e faltar uma dessas bibliotecas, tente uma vez `pip install --quiet lxml openpyxl` e rode `--check` de novo. Se continuar falhando, mostre a saída ao usuário e pare. Não tente fazer a análise sem a ferramenta.

## Novo backup

1. Localize o XML anexado (normalmente em `/mnt/user-data/uploads/`). Nunca o altere nem o mova.
2. Crie a pasta de trabalho dentro da pasta de saída, para o usuário poder baixar os relatórios:

```sh
B="/mnt/user-data/uploads/<arquivo>.xml"
W="/mnt/user-data/outputs/panorama-$(basename "$B" .xml)"
mkdir -p "$W"
sha256sum "$B"          # informe ao usuário para registro
```

3. Grave o `session.sh` (seção abaixo) e siga as etapas.
4. Se, em mensagens seguintes, `$W` não existir mais (ambiente reiniciado), avise o usuário e refaça as etapas já aprovadas a partir da 2. A ferramenta é determinística para o mesmo backup e o mesmo plano; confira que as contagens batem com as aprovadas antes de continuar.

## Como apresentar cada etapa

- Leia os CSVs de resumo da etapa e mostre os números principais numa tabela curta, mais os itens de "Revisar antes de aprovar".
- Indique os arquivos para download (`.xlsx` e `.html` primeiro).
- Termine perguntando se aprova a etapa. Só continue com aprovação explícita.

## Sessão

Cada comando roda num shell novo. Grave as definições uma vez em `$W/session.sh` (com `W`, `B` e `SKILL_DIR` já definidos) e carregue-as no início de **todo** comando: `. "<W>/session.sh" && …`.

```sh
{ printf 'W=%q\nB=%q\nSKILL_DIR=%q\n' "$W" "$B" "${SKILL_DIR:-}"; cat <<'SESSAO'
PC() { python3 "$SKILL_DIR/scripts/run.py" --workdir "$W" "$@"; }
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
| 9 Homologação | Laboratório (passos A0 a A9 do modelo): carga **parcial** do backup, plano recalculado sobre a running do laboratório (lista `operations` idêntica à aprovada), `run-xmlapi.sh` um `.tsv` por vez na ordem 05 (se existir) →10→20→30→40, Validate Changes, `PC validate --exported --input <running do lab> --modified <candidate exportado>.xml --plan … --convert-run … --cleanup-run …` (runs do laboratório); ensaio de rollback | Preencher o modelo `$SKILL_DIR/docs/modelo-etapa-09.md` (copie para `$W/`) com os runs, sha256, DGs e seriais. Comportamentos já observados em Panorama real: `$SKILL_DIR/docs/homologacao-panorama-11.1.md` |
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

## Comandos e homologação (Etapas 7 a 9)

- Os arquivos para o Panorama ficam em `$W/cli/<run plan-commands>/`. Gere um `.zip` dessa pasta para o usuário baixar e diga para começar pelo `00-LEIA-ME.md`.
- O `run-xmlapi.sh` roda **na máquina do usuário**, com acesso ao Panorama. Daqui nada é enviado ao Panorama.
- Para validar o laboratório ou a produção, peça o candidate/running exportado do Panorama e rode `validate --exported` sobre ele.
- O modelo de procedimento de homologação, implantação e rollback está em `$SKILL_DIR/docs/modelo-etapa-09.md`. Copie-o para `$W/` e preencha com os dados da execução.
