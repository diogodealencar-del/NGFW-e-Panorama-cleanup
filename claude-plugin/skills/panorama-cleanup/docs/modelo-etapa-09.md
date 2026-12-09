# Etapa 9 — Procedimento operacional de homologação, implantação e rollback (MODELO)

> **Modelo.** Copie para a pasta de trabalho do cliente (`$W/docs/etapa-09.md`) e preencha todos os
> campos `<…>` com os runs, sha256, quantidades, DGs e seriais da execução. Remova as linhas que não
> se aplicam. Os comandos citam PAN-OS 11.1, a versão validada; para outra versão, confirme cada
> passo na documentação oficial dela.

Panorama PAN-OS <versão> (detail-version <detail-version>) — limpeza e centralização de objetos em Shared.

> **Nenhuma operação deste documento foi executada.** Toda execução em laboratório ou produção
> depende de aprovação explícita e de janela de mudança. Nenhum passo faz commit ou push
> automaticamente.

## 1. Artefatos aprovados

| Item | Referência | sha256 |
|---|---|---|
| Backup original | `$W/input/<backup>.xml` | `<sha256>` |
| Plano aprovado | `$W/output/reports/<run plan>/` | ver `manifest.json` |
| XML convertido (fases 1-3) | `$W/output/xml/<run apply>/<backup>.shared.xml` | `<sha256>` |
| XML final (fases 1-4, tags preservadas) | `$W/output/xml/<run apply-cleanup>/<backup>.final.xml` | `<sha256>` |
| Validação (Etapa 8) | `$W/output/reports/<run validate>/` | resultado **APROVADO** (<n>/<n>) |
| Comandos | `$W/cli/<run plan-commands>/` | `$W/output/reports/<run plan-commands>/manifest.json` |

Runs substituídos, que não devem ser usados: `<listar>`.

**Volume de operações (XML API):**

| Fase | Arquivo | Operações |
|---|---|---|
| 0 | `05-fase0-copias-locais.tsv` | <N0> cópias locais temporárias de grupos de Shared (só se o arquivo existir; removidas na fase 3) |
| 1 | `10-fase1-criar-shared.tsv` | <N1> criações em Shared |
| 2 | `20-fase2-atualizar-referencias.tsv` | <N2> edições (<n> referências em <n> regras e <n> grupos locais) |
| 3 | `30-fase3-excluir-copias-locais.tsv` | <N3> exclusões de cópias locais |
| 4 | `40-fase4-excluir-nao-utilizados.tsv` | <N4> exclusões de não utilizados (sem tags) |

Device Groups e firewalls (ordenar do menor para o maior impacto; é a ordem do push gradual):

| DG | Firewalls | Objetos locais (antes → depois) | Renomeações |
|---|---|---|---|
| <DG-1> | <seriais> | <n> → <n> | <n> |
| <DG-2> | <seriais> | <n> → <n> | <n> |

## 2. Interface de implantação

**Produção: importação do XML final** (`70-importacao-xml-final.md`), sem acesso à API no Panorama
de produção. **Ensaiada no laboratório (Panorama 11.1), não em produção:** no ensaio, os UUIDs das regras foram mantidos, o `validate --exported` do candidate e da running exportada deu APROVADO e o Validate Device Group Push respondeu válido; a forma do `from-xpath` pela CLI e o push real não foram ensaiados. Em produção continuam exigidos a aprovação, o B0.2i e o bloqueio de configuração. Ao ensaiar, valide o candidate contra a running do laboratório (não contra o backup de produção) e, no validate de push, mantenha o dispositivo no Device Group já commitado, com `vsys1`. O arquivo implantado é o XML final da Etapa 6, conferido pelo `.sha256` gravado ao lado
dele, e só os contêineres alterados são carregados (`load config partial`). Riscos: a carga substitui
os contêineres inteiros (alterações posteriores ao backup são perdidas; por isso o B0.2). Quanto aos
UUIDs, no laboratório a carga manteve o UUID da running para toda regra de mesmo Device Group,
rulebase e nome, e deu UUID novo só às regras ausentes da running (seção 6, UUIDs no R2); o B3.3
(`validate --exported`) confere os UUIDs antes do commit.

**Laboratório (ou alternativa): Panorama XML API** (`run-xmlapi.sh` com os arquivos `.tsv`):

- As ações `set`, `edit` e `delete` (`type=config`) estão documentadas na API.
- Os XPaths e elementos saem literalmente do backup PAN-OS 11.1.
- A sequência foi provada por simulação: reproduz exatamente o XML final validado.
- O `run-xmlapi.sh` só envia um `.tsv` se o diretório dele tiver o `APROVADO` da geração, com o sha256 do
  `.tsv`, e não tiver `REPROVADO.txt`. Copie o diretório `cli/<run>` inteiro, nunca só os `.tsv` e o script.
  Saída 3 com `RECUSADO` significa geração reprovada, `APROVADO` ausente ou `.tsv` alterado: não contorne;
  gere os comandos de novo. Requer curl 7.55 ou mais novo (a chave vai por `-H @arquivo`).

**A CLI do Panorama não está validada para 11.1.** O guia fornecido (PAN-OS CLI Quick Start 11.1 & later) só traz a hierarquia de Panorama (`device-group`) para 12.1 e 12.2. Os arquivos `.cli` só podem ser usados depois do passo A6 (seção 4).

Os testes de política (`80-testes-de-politica.cli`) usam a CLI **do firewall**, modo operacional. Os <n> comandos conferem com a hierarquia operacional PAN-OS 11.1 do guia.

## 3. Papéis e pré-requisitos

| Papel | Responsabilidade |
|---|---|
| Executor | Roda os passos e registra a saída de cada um |
| Revisor | Confere cada resultado esperado antes do próximo passo e autoriza a continuidade |
| Aprovador da mudança | Autoriza a janela e decide sobre rollback |

- **Acesso:** conta de administrador com permissão de configuração e commit no Panorama, e chave de API gerada para essa conta. A chave só é usada no cabeçalho `X-PAN-KEY`.
- **Estação:** a ferramenta `panorama-cleanup` instalada e acesso HTTPS ao Panorama. Para validar o certificado, use `PANORAMA_CA_CERT=<pem>`.
- **Backup:** servidor SCP para os backups.
- **Controle de concorrência:** nenhum outro administrador pode alterar o Panorama durante a janela. Se necessário, faça um bloqueio de configuração combinado com a equipe.

## 4. Fase A — Homologação em laboratório (obrigatória)

Ambiente: Panorama de laboratório com PAN-OS **<detail-version>**, a mesma detail-version do backup. Se possível, deve gerenciar um firewall de laboratório.

| # | Ação | Comando / caminho | Resultado esperado |
|---|---|---|---|
| A0 | Proteger o laboratório | **Save named Panorama configuration snapshot** `lab-antes-teste` e exportar a running do lab (`type=export&category=configuration`) para a estação | Snapshot salvo; arquivo local com sha256 registrado |
| A1 | Carregar o backup original no laboratório **sem a gerência de produção** | **Não** use Load named snapshot do arquivo inteiro: o backup traz IP de gerência, HA e administradores da produção, e o commit faria o laboratório assumir o IP da produção e perder o acesso. Importe o arquivo (**Import named Panorama configuration snapshot** ou `type=import&category=configuration`) e carregue só as seções de objetos e políticas, em modo configure: `load config partial mode replace from-xpath <seção> to-xpath /config/<seção> from <backup>.xml` para `shared`, `devices/entry[@name='localhost.localdomain']/template`, `…/template-stack` e `…/device-group` (XML API: `type=op`, `<load><config><partial><from>…</from><from-xpath>…</from-xpath><to-xpath>…</to-xpath><mode>replace</mode></partial></config></load>`). Conferir que `mgt-config` e `deviceconfig` continuam os do laboratório; depois **Commit to Panorama** (sem push) | Commit concluído; acesso ao laboratório mantido. O Panorama pode gerar UUIDs novos para as regras carregadas |
| A2 | Linha de base de conferência | Exportar a running do laboratório e rodar `inventory`, `analyze` e `plan` sobre ela numa pasta de trabalho própria do laboratório (`01-precheck.md`) | Lista `operations` do `plan.json` **idêntica** à do plano aprovado. Gerar `apply`, `apply --stage cleanup` (mesmos `--keep-type`) e `plan --stage commands` sobre essa base: são os `.tsv` usados no laboratório |
| A3 | Aplicar as fases 0 a 4 | `CONFIRM_EXECUTE=yes PANORAMA_HOST=<lab> PANORAMA_API_KEY=<chave> ./run-xmlapi.sh 05-fase0-copias-locais.tsv` (se existir) e o mesmo para `10-…`, `20-…`, `30-…`, `40-…`, na ordem. Ao encadear arquivos num laço, teste o código de saída do próprio `run-xmlapi.sh` (não o de um `| grep`) e pare no primeiro diferente de zero | `Concluído: N de N operações` em cada arquivo, sem `FALHA`. Log `.log` gerado ao lado de cada `.tsv` |
| A4 | Validar no equipamento | Commit > **Preview Changes**, **Change Summary**, **Validate Changes**. XML API do Validate Changes: `type=op&cmd=<validate><full></full></validate>` e acompanhar o job. Validate Device Group Push: ver `50-validacao.md` (sem firewall conectado ao laboratório, o resultado por firewall é `not connected` e não conclui nada) | "Configuration is valid"; o Preview mostra apenas objetos e as <n> regras com membros trocados |
| A5 | Validar com a ferramenta | Exportar o candidate: Save + Export named Panorama configuration snapshot, ou XML API `type=config&action=get&xpath=/config` (extrair o elemento `<config>` da resposta). Depois, na estação: `panorama-cleanup --workdir "$W_LAB" validate --exported --input <running do lab em A2>.xml --modified <candidate exportado>.xml --plan … --convert-run … --cleanup-run …` (runs de A2) | **APROVADO** (`--exported` ignora `/config/readonly`, cujos IDs o Panorama mantém, e `/config/predefined`, conteúdo embutido que só aparece na leitura por `action=get`, e as marcações `admin`/`dirtyId`/`time` dos elementos alterados no candidate ainda não commitado) |
| A6 | (Só se a CLI for usada) Validar a sintaxe CLI 11.1 | No laboratório, com o XML final carregado: `set cli config-output-format set` (operacional), `configure`, `show shared address`, `show device-group <DG-n> address-group` etc. | Linhas exibidas iguais às dos `.cli` |
| A7 | Commit no laboratório | **Commit to Panorama** | Commit concluído; `readonly` atualizado pelo próprio Panorama |
| A8 | Push de teste (se houver firewall de laboratório) | Push to Devices para o DG de laboratório. No firewall: `show config pushed-shared-policy` e os comandos de `80-testes-de-politica.cli`, comparando com a linha de base tirada antes do push | Saídas idênticas |
| A9 | **Ensaio de rollback** | Executar R2 (seção 6) e, se possível, R3 | Configuração volta ao original: `plan` sobre o export idêntico ao aprovado e nenhuma regra com `UUID DIFERENTE` no `compare --exported` contra o export de A0 |

A homologação só é aprovada com A3, A4, A5, A7 e A9 concluídos sem divergência (ver critérios na seção 8).

## 5. Fase B — Implantação em produção (janela aprovada)

### B0. Pré-verificação (sem alteração)

| # | Ação | Comando / caminho | Resultado esperado |
|---|---|---|---|
| B0.1 | Sem alterações pendentes | Commit > **Preview Changes** | Nada pendente |
| B0.2 | Estado igual ao do plano | `01-precheck.md` (exportar, rodar `inventory`/`analyze`/`plan` e comparar `operations` com o plano aprovado) | Idêntico. Se diferente: **parar** e regenerar o plano |
| B0.2i | Contêineres a substituir sem alteração desde o backup (importação) | `01-precheck.md` passo 5: `compare --input <backup> --modified <exportado> --exported --import-precheck <run plan-commands>` | `PRÉ-VERIFICAÇÃO DA IMPORTAÇÃO: IDÊNTICO`. `DIFERENTE`: **parar** (a carga apagaria a alteração) e regenerar a partir do exportado |
| B0.3 | Linha de base dos testes | Em cada firewall: `set cli scripting-mode on` e os comandos do bloco do seu DG em `80-testes-de-politica.cli`. Salvar a saída como `baseline-<serial>.txt` | Uma saída por comando, guardada |
| B0.4 | Sincronismo | Panorama > Managed Devices: todos os firewalls conectados e "In Sync" | Sem pendências de push anteriores |

### B1. Backup

| # | Ação | Comando / caminho | Resultado esperado |
|---|---|---|---|
| B1.1 | Snapshot nomeado | Interface web: Panorama > Setup > Operations > **Save named Panorama configuration snapshot** `pre-limpeza-shared`. Equivalente CLI em `02-backup.cli` (`save config to pre-limpeza-shared`) | Snapshot salvo |
| B1.2 | Exportar | **Export named Panorama configuration snapshot** (running), ou `scp export configuration from pre-limpeza-shared.xml to <usuario>@<host>:<caminho>` | Arquivo no servidor; registrar o sha256 |
| B1.3 | Bundle Panorama + firewalls | Panorama > Setup > Operations > **Export Panorama and devices config bundle** | Bundle salvo (rollback de firewall por configuração) |

### B2. Alterações no candidate config (sem commit): importação do XML final

| # | Ação | Comando / caminho | Resultado esperado |
|---|---|---|---|
| B2.i1 | Integridade do arquivo | Na pasta do XML final: `shasum -a 256 -c <final>.xml.sha256` (macOS), `sha256sum -c …` (Linux) ou `Get-FileHash` (Windows); ver `70-importacao-xml-final.md` | `OK`; o sha256 é o do run da Etapa 6 aprovado na Etapa 8 |
| B2.i2 | Importar | Panorama > Setup > Operations > **Import named Panorama configuration snapshot** (ou `scp import configuration`) | Arquivo disponível no Panorama |
| B2.i3 | Carregar só os contêineres alterados | Modo configure, na ordem de `70-importacao-xml-final.md` (Shared primeiro): `load config partial mode replace from-xpath <from> to-xpath <to> from <final>.xml`. **Nunca** Load named snapshot com o arquivo inteiro | Todos os contêineres carregados; avisos "Discarding" intermediários são esperados até o fim da lista |

Depois do B2.i3, siga para o B3. Alternativa (laboratório ou, se autorizado, produção) pela XML API:

| # | Ação | Comando | Resultado esperado |
|---|---|---|---|
| B2.0 | Fase 0 (só se `05-fase0-copias-locais.tsv` existir) | `CONFIRM_EXECUTE=yes PANORAMA_HOST=<prod> PANORAMA_API_KEY=<chave> PANORAMA_CA_CERT=<pem> ./run-xmlapi.sh 05-fase0-copias-locais.tsv` | `Concluído: <N0> de <N0>` |
| B2.1 | Fase 1 | `./run-xmlapi.sh 10-fase1-criar-shared.tsv` (mesmas variáveis) | `Concluído: <N1> de <N1>` |
| B2.2 | Fase 2 | `./run-xmlapi.sh 20-fase2-atualizar-referencias.tsv` (mesmas variáveis) | `Concluído: <N2> de <N2>` |
| B2.3 | Fase 3 | `./run-xmlapi.sh 30-fase3-excluir-copias-locais.tsv` | `Concluído: <N3> de <N3>` |
| B2.4 | Fase 4 (opcional nesta janela) | `./run-xmlapi.sh 40-fase4-excluir-nao-utilizados.tsv` | `Concluído: <N4> de <N4>` |

Qualquer `FALHA` interrompe o script. Não reexecute o arquivo nem pule linhas: vá para R1 (seção 6).

Se a fase 4 ficar para outra janela, a validação B3.3 deve usar o run da Etapa 5 (XML convertido). Peça a geração desse caso antes da janela.

### B3. Validação antes do commit

| # | Ação | Comando / caminho | Resultado esperado |
|---|---|---|---|
| B3.1 | Prévia | Commit > **Preview Changes** e **Change Summary** | Só objetos e as <n> regras com troca de membro; nenhuma regra criada, removida ou movida. **Qualquer outra diferença em regra (ação, zona, perfil) é No-go** |
| B3.2 | Validação do Panorama | **Validate Changes** (API: `type=op&cmd=<validate><full></full></validate>`) e **Validate Device Group Push** (<todos os DGs afetados>; API: `commit-all` com `<validate-only>yes</validate-only>`, ver `50-validacao.md`) | "Configuration is valid"; push validado sem erro em cada firewall |
| B3.3 | Validação da ferramenta | Exportar o candidate (Save + Export named snapshot) e rodar `validate --exported` como em A5 | **APROVADO**, inclusive "UUIDs idênticos". Reprovado (por exemplo, UUIDs regenerados pela carga): No-go e R1 |
| B3.4 | **Go / No-go** | Revisor e aprovador conferem B3.1 a B3.3 | Go registrado. No-go: R1 |

### B4. Commit e push gradual

| # | Ação | Comando / caminho | Resultado esperado |
|---|---|---|---|
| B4.1 | Commit só no Panorama | **Commit to Panorama** (descrição com a referência da mudança). API: `type=commit&cmd=<commit></commit>`, acompanhando com `type=op&cmd=<show><jobs><id>JOB</id></jobs></show>` | Job `FIN` / `OK` |
| B4.2 | Push piloto: **<DG-1>** | Push to Devices só do <DG-1>. API: `<commit-all><shared-policy><device-group><entry name="<DG-1>"/></device-group></shared-policy></commit-all>` | Push concluído nos firewalls do DG |
| B4.3 | Verificar <DG-1> | Em cada firewall: `show config pushed-shared-policy` e os testes do bloco <DG-1> em `80-…`, comparando com `baseline-<serial>.txt`. Monitorar o tráfego negado inesperado nos logs | Saídas **idênticas**; nenhum aumento de negação |
| B4.4 | Observação | Janela de observação combinada (sugestão: 30 a 60 min) | Sem incidente |
| B4.5 | **<DG-2>** | Push só do <DG-2> e verificação como B4.3 e B4.4 | Idêntico |
| B4.6 | **<DG-3>** | Push só do <DG-3> e verificação como B4.3 e B4.4 | Idêntico |
| B4.7 | **<DG-n>** | Push só do <DG-n> e verificação como B4.3 e B4.4. <observações do DG de maior impacto> | Idêntico |

A ordem vai do menor para o maior impacto: <justificar a ordem; ex.: o DG piloto só recebe alterações de Shared>. Se os dois firewalls de um DG forem um par HA, faça o push do DG inteiro, como na tabela. Caso contrário, é possível começar por um firewall do DG (`commit-all` com `<devices>`, documentado na API).

### B5. Pós-implantação

1. Exportar a running config do Panorama e rodar `validate --exported` sobre ela. Resultado esperado: **APROVADO**.
2. Guardar os logs do `run-xmlapi.sh`, as saídas dos testes antes e depois e o relatório da validação na pasta da mudança.
3. Seguir para a Etapa 10 (documentação final).

## 6. Rollback

| Nível | Quando | Procedimento | Resultado esperado |
|---|---|---|---|
| **R1** — antes do commit | Falha no `run-xmlapi.sh`, No-go em B3, ou validação reprovada | Interface web: **Config > Revert Changes** (Revert All Changes) ou Panorama > Setup > Operations > **Revert to running Panorama configuration**. CLI: `revert config` (consta nas hierarquias do guia; validar a forma em Panorama 11.1 no passo A9) | Preview Changes vazio; candidate = running = original |
| **R2** — após o commit, antes de qualquer push | Problema detectado após B4.1 | Panorama > Setup > Operations > **Load named Panorama configuration snapshot** `pre-limpeza-shared` com **Retain Rule UUIDs** marcada, depois **Commit to Panorama** (pela XML API, ver UUIDs no R2 abaixo). Não use `regenerate-rule-uuid-all`. Exporte a running e confira os UUIDs: `panorama-cleanup compare --exported --input <backup B1>.xml --modified <export após R2>.xml` | Running = backup, **com os mesmos UUIDs de regra**: o `compare` não lista nenhuma regra com `UUID DIFERENTE`; `plan` sobre o export igual ao aprovado |
| **R3** — após push de um ou mais DGs | Teste B4.3 divergente, aumento de negação ou incidente | R2 e depois **Push to Devices** dos DGs já enviados, na ordem inversa | Testes de política idênticos à linha de base |
| **R4** — Panorama indisponível | Panorama fora do ar durante a janela | Não altere os firewalls localmente. Aguarde o Panorama ou acione o suporte. O bundle B1.3 guarda a configuração dos firewalls | Firewalls mantêm a última configuração enviada |

**UUIDs no R2 (ensaio em laboratório Panorama 11.1.6-h7, 08/12/2026):** ao carregar uma
configuração, o Panorama mantém o UUID que a running já tem para cada regra de mesmo Device Group,
rulebase e nome, e ignora o UUID gravado no arquivo. Só a regra que não existe na running recebe
UUID novo. A limpeza não cria, não exclui e não renomeia regras, então no R2 todas as regras do
snapshot existem na running e mantêm o UUID. No ensaio, nas mesmas condições da produção, a carga
do snapshot pela XML API sem nenhuma opção de UUID, seguida de commit, devolveu a running idêntica
byte a byte à de antes da limpeza.
- Pela interface web, marque **Retain Rule UUIDs**
  ([Track Rules Within a Rulebase](https://docs.paloaltonetworks.com/pan-os/11-1/pan-os-admin/policy/enumeration-of-rules-within-a-rulebase)).
  Pela XML API, `<load><config><retain-rule-uuid>yes</retain-rule-uuid><from>…</from></config></load>`
  foi aceito no 11.1.6-h7 e aplicou os UUIDs do arquivo, embora o guia da CLI liste essa opção
  como introduzida no 12.1. Confirme a forma aceita na versão da produção antes de usá-la.
- Nunca use `regenerate-rule-uuid-all`.
- Se alguém tiver excluído ou renomeado regras depois do commit da limpeza, essas regras voltam com
  UUID novo, a menos que a carga use Retain Rule UUIDs.
- Em qualquer caso, confira com o `compare --exported`: nenhuma regra com `UUID DIFERENTE`.

**Gatilhos de rollback:**
- qualquer `FALHA` em `run-xmlapi.sh`;
- erro em Validate Changes ou Validate Device Group Push;
- `validate --exported` NÃO APROVADO;
- qualquer diferença entre a saída de um teste de política e a linha de base;
- aumento de tráfego negado;
- incidente reportado nos serviços dos DGs afetados;
- decisão do aprovador.

Fontes da interface web, PAN-OS 11.1 e Panorama:
- [Save and Export Panorama and Firewall Configurations](https://docs.paloaltonetworks.com/panorama/administration/administer-panorama/manage-panorama-and-firewall-configuration-backups/save-and-export-panorama-and-firewall-configurations)
- [Revert Panorama Configuration Changes](https://docs.paloaltonetworks.com/panorama/administration/administer-panorama/manage-panorama-and-firewall-configuration-backups/revert-panorama-configuration-changes)
- [Revert Changes (11.1)](https://docs.paloaltonetworks.com/ngfw/help/11-1/web-interface-basics/revert-changes)
- [Preview, Validate, or Commit Configuration Changes](https://docs.paloaltonetworks.com/panorama/administration/administer-panorama/preview-validate-or-commit-configuration-changes)
- [Panorama Commit, Validation, and Preview Operations (11.1)](https://docs.paloaltonetworks.com/panorama/11-1/panorama-admin/panorama-overview/panorama-commit-validation-and-preview-operations)
- [Commit](https://docs.paloaltonetworks.com/ngfw/api/pan-os-xml-api-request-types-and-actions/commit)
- [Commit-All](https://docs.paloaltonetworks.com/ngfw/api/pan-os-xml-api-request-types-and-actions/commit-all)
- [CLI Cheat Sheet: Panorama](https://docs.paloaltonetworks.com/ngfw/pan-os-cli-quick-start/cli-cheat-sheet-panorama)

CLI de firewall (`test security-policy-match`, `test nat-policy-match`, `set cli scripting-mode on`) e backup (`save config to`, `scp export configuration`): PAN-OS CLI Quick Start 11.1 (`docs/referencias/pan-os-11.1/ngfw-cli.md`).

## 7. Checklist final de homologação

Laboratório:
- [ ] Panorama de laboratório em PAN-OS <detail-version> com o backup original carregado (A1)
- [ ] Plano recalculado no laboratório idêntico ao aprovado (A2)
- [ ] As 4 fases aplicadas pela XML API sem nenhuma `FALHA`, com os logs guardados (A3)
- [ ] Preview, Validate Changes e Validate Device Group Push sem erros (A4)
- [ ] `validate --exported` sobre o candidate do laboratório: **APROVADO** (A5)
- [ ] Commit no laboratório concluído (A7)
- [ ] Teste de push e políticas em firewall de laboratório idênticos à linha de base (A8, se houver firewall)
- [ ] Ensaio de rollback R2 (e R3, se possível) concluído e conferido (A9)
- [ ] Sintaxe CLI confirmada em 11.1 (A6), **somente se a CLI for usada**

Documentação e decisões:
- [ ] <n> descrições locais substituídas pelas de Shared aceitas
- [ ] <n> objetos mantidos nos DGs aceitos, com motivo
- [ ] <N4> exclusões de não utilizados conferidas contra configuração local dos firewalls, scripts e integrações (`40-…`)
- [ ] Tags: nenhuma alteração (confirmado: <n>/<n> idênticas na Etapa 8)
- [ ] Janela de mudança, executor, revisor e aprovador definidos
- [ ] Servidor SCP e chave de API prontos; certificado do Panorama disponível

Produção (no dia):
- [ ] B0.1 a B0.4 concluídos (sem pendências, plano idêntico, linha de base salva, firewalls em sincronia)
- [ ] B1 backup e bundle exportados, com sha256 registrado

## 8. Critérios para autorizar a implantação

A implantação em produção só pode ser autorizada quando **todos** forem verdadeiros:

1. Etapa 8 com resultado **APROVADO** (<n>/<n>) sobre o XML final `<sha256>`.
2. Homologação em laboratório concluída: checklist da seção 7 completo, com `validate --exported` APROVADO no laboratório e ensaio de rollback bem-sucedido.
   **Variante sem laboratório (exceção):** se não houver laboratório, o usuário pode aprovar por escrito, para este backup, a implantação pela XML API sem a Fase A. Isso é uma exceção ao critério acima, registrada no documento da execução (`$W/docs/etapa-09.md`) com a data e o motivo. Nesse caso, o ensaio de rollback (A9) e o `validate --exported` no laboratório ficam como risco residual (seção 9), e B0 a B5 passam a ser o único teste: piloto em um DG e firewall, push gradual e testes de política por vsys.
3. Pré-verificação do dia (B0.2): o plano recalculado sobre a configuração de produção é **idêntico** ao aprovado. Qualquer diferença exige regenerar plano, comandos e validação.
4. Backups B1 concluídos e verificáveis.
5. Implantação pela **XML API** (`.tsv`). A CLI só pode ser usada se A6 confirmar a sintaxe em Panorama 11.1.
6. Decisões pendentes registradas: descrições, objetos mantidos nos DGs, conferência das exclusões e janela.
7. Equipe disponível durante todo o push gradual e o período de observação, com autoridade para acionar R1 a R3.

Situação frente ao critério da seção 18 do CLAUDE.md:

| Critério | Situação |
|---|---|
| Objetos elegíveis em Shared | <Sim / Não / Parcial — evidência> |
| Conflitos resolvidos | <Sim / Não / Parcial — evidência> |
| Nenhum objeto utilizado excluído | <Sim / Não / Parcial — evidência> |
| Nenhuma referência quebrada | <Sim / Não / Parcial — evidência> |
| Nenhuma alteração não autorizada em políticas | <Sim / Não / Parcial — evidência> |
| Diferenças documentadas | <Sim / Não / Parcial — evidência> |
| Comandos validados para a versão | <Sim / Não / Parcial — evidência> |
| Testes automatizados aprovados | <Sim / Não / Parcial — evidência> |
| Rollback documentado | <Sim / Não / Parcial — evidência> |

**Conclusão: <apto / não apto> para homologação em laboratório.** A autorização para produção depende dos itens 2 a 7 acima.

## 9. Riscos residuais

| Risco | Mitigação |
|---|---|
| Configuração de produção mudou desde o backup | B0.2: o plano recalculado tem de ser idêntico |
| `delete` sem checagem de dependência (CLI) | Usar XML API; a ordem das fases garante as dependências; validações B3 |
| Uso de objetos fora do Panorama (configuração local, scripts) | Conferência das exclusões; a fase 4 pode ir para outra janela |
| Premissa (grupos de Shared resolvem para o objeto do DG no firewall) | Testes de política antes e depois em cada firewall (B4.3), começando pelo piloto |
| `readonly` (IDs internos) | Alterações via API: o Panorama mantém os IDs; `validate --exported` ignora apenas essa seção |
| Firewalls multi-vsys (aviso do inventário: serial em mais de um DG) | Cenário não validado em equipamento: testes de política antes e depois **por vsys** em cada firewall afetado (A8, B0.3, B4.3) |
| Sem homologação em laboratório (variante aprovada pelo usuário) | A importação parcial, o rollback R2/R3 e o `validate --exported` nunca foram ensaiados com este XML; só a XML API tem homologação, em outra versão (11.1.x). Executar em janela aprovada, piloto primeiro, rollback R1 pronto, sem avançar a próximo DG antes de os testes de política passarem |
| Regras sem teste automático (<n> das <n> com referência renomeada) | Revisão manual no Preview Changes (B3.1) e monitoração de logs |
