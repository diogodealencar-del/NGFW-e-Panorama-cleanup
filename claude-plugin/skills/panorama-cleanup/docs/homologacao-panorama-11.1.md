# Homologação em Panorama 11.1: comportamentos observados

Registro do primeiro teste das fases 0 a 4 em um Panorama real de laboratório. O laboratório nem
sempre estará disponível: este documento serve de referência para corrigir a ferramenta e os
procedimentos (`docs/modelo-etapa-09.md`) quando não houver onde testar.

Dados do ambiente (endereços, nomes, seriais, Device Groups) foram omitidos de propósito.

## 1. Contexto

| Item | Valor |
|---|---|
| Data | 13/11/2026 |
| Panorama de laboratório | PAN-OS 11.1.x (`detail-version` da configuração: 11.1.z) |
| Backup de origem | Panorama de produção, PAN-OS 11.1.y |
| Versão da ferramenta | 0.3.0 + correções desta homologação |
| Plano | N operações; Device Groups filhos diretos de Shared |
| Firewalls conectados ao laboratório | nenhum |

A diferença de versão (11.1.x × 11.1.y) significa que o teste comprova o procedimento, não o
comportamento exato da 11.1.y.

## 2. Resultado

| Fase | Arquivo | Operações | Resultado |
|---|---|---:|---|
| 0 | `05-fase0-copias-locais.tsv` | N | todas aceitas |
| 1 | `10-fase1-criar-shared.tsv` | N | todas aceitas |
| 2 | `20-fase2-atualizar-referencias.tsv` | N | todas aceitas |
| 3 | `30-fase3-excluir-copias-locais.tsv` | N | todas aceitas |
| 4 | `40-fase4-excluir-nao-utilizados.tsv` | N | todas aceitas |

- As quantidades do ambiente foram substituídas por `N`. As contagens medem coisas diferentes: N são as operações do plano (`plan.json`) e N são
  as chamadas da XML API geradas na Etapa 7. A correspondência por fase foi conferida em 30/11/2026
  só em outro backup (também N operações no plano), não no run desta homologação: fase 0 =
  N CREATE_LOCAL_COPY; fase 1 = N CREATE_SHARED + N SET_DESCRIPTION (N); fase 2 = N
  chamadas para N atualizações de referência (agrupadas por campo, `action=edit` na lista de
  membros); fase 3 = N DELETE_LOCAL_COPY; fase 4 = só as exclusões confirmadas na Etapa 6 com
  os tipos de `--keep-type` mantidos (N nos runs de outro backup, de N DELETE_UNUSED). Os
  números por fase desta homologação (N e N nas fases 1 e 3) vêm de outro backup e não
  foram recontados: a confirmar.
- Tempo: vários minutos para N operações (0,4 a 0,5 s por operação; uma conexão HTTPS por
  operação).
- **Validate Changes** do Panorama: "Configuration is valid".
- `validate --exported` sobre o candidate real: **APROVADO**.
- Candidate real comparado ao XML final simulado pela ferramenta: `shared` e todos os
  `device-group` idênticos (C14N). Só diferem `/config/readonly` e `devices/entry/platform`, mantidos
  pelo próprio Panorama.
- Commit no Panorama de laboratório concluído; push não executado (sem firewalls conectados).

## 3. Chamadas da XML API confirmadas

| Finalidade | Chamada |
|---|---|
| Versão e modelo | `type=op&cmd=<show><system><info></info></system></show>` |
| Alterações pendentes | `type=op&cmd=<check><pending-changes></pending-changes></check>` (resultado `yes`/`no`) |
| Descartar o candidate | `type=op&cmd=<revert><config></config></revert>` |
| Snapshot nomeado | `type=op&cmd=<save><config><to>NOME.xml</to></config></save>` |
| Exportar a running | `type=export&category=configuration` |
| Importar arquivo de configuração | `type=import&category=configuration`, upload multipart no campo `file` |
| Carga parcial | `type=op&cmd=<load><config><partial><from>ARQ.xml</from><from-xpath>shared</from-xpath><to-xpath>/config/shared</to-xpath><mode>replace</mode></partial></config></load>` (`from-xpath` relativo, sem `/config`) |
| Ler o candidate | `type=config&action=get&xpath=/config` |
| Validate Changes | `type=op&cmd=<validate><full></full></validate>` (gera job do tipo `Validate`) |
| Validate Device Group Push | `type=commit&action=all&cmd=<commit-all><shared-policy><validate-only>yes</validate-only><device-group><entry name="DG"/></device-group></shared-policy></commit-all>` |
| Commit no Panorama | `type=commit&cmd=<commit><description>…</description></commit>` |
| Acompanhar job | `type=op&cmd=<show><jobs><id>N</id></jobs></show>` |

## 4. Armadilhas encontradas

1. **`<validate-only></validate-only>` vazio é recusado** (erro 17, "validate-only is invalid"). O
   guia da CLI 11.1 documenta `validate-only <yes|no>`. Corrigido no gerador (`50-validacao.md`).
2. **Sem firewall conectado, a validação de push não conclui nada**: cada firewall aparece como
   `not connected` e o job termina em `FAIL`.
3. **`type=config&action=show` devolve a running**, não o candidate. O candidate é lido com
   `action=get`.
4. **A leitura por `action=get` inclui `/config/predefined`** (conteúdo embutido do Panorama), que o
   export de configuração não traz. `validate --exported` passou a ignorar essa seção quando ela não
   existe no original.
5. **`type=op&cmd=<show><config><candidate>…`** foi recusado ("Request is not a valid XML").
6. **`type=export&category=configuration&from=<snapshot>`** devolveu a running, não o snapshot
   nomeado. A forma de exportar um snapshot nomeado pela API não foi confirmada; usar a interface
   web (Export named Panorama configuration snapshot) ou exportar a running logo depois de salvar.
7. **O backup completo traz a gerência da produção** (IP de gerência, gateway, HA, administradores,
   log collector). Carregá-lo inteiro no laboratório faria o laboratório assumir o IP da produção
   no commit e perder o acesso. Carregar só `shared`, `template`, `template-stack` e `device-group`.
8. **A carga parcial seção a seção emite avisos "Discarding"**: ao carregar `shared` antes de
   `device-group`, a validação intermediária reclama de regras dos DGs que referenciam objetos ainda
   ausentes. Depois de carregar todas as seções, o estado final ficou idêntico ao backup.
9. **A carga não usa os UUIDs do arquivo.** Regra que já existe na running (mesmo Device Group,
   rulebase e nome) mantém o UUID da running; regra ausente da running recebe UUID novo (item 13).
   Como o laboratório não tem as regras da produção, os UUIDs diferem dos do backup. Por isso a
   linha de base do laboratório é a running exportada depois da carga, e o plano é recalculado
   sobre ela: a lista `operations` saiu idêntica à do plano aprovado.
10. **Laço de execução com `| grep` mascara falhas**: o código de saída passa a ser o do `grep`, e o
    laço seguiria para a fase seguinte depois de uma falha. Testar o código de saída do próprio
    `run-xmlapi.sh`.
11. **zsh interativo**: sem `setopt interactivecomments`, um comentário com parênteses na mesma
    linha de um comando gera "number expected". Instruções para o operador não devem ter
    comentários na linha dos comandos.
12. **O candidate não commitado lido por `action=get` marca cada elemento alterado**, e a raiz
    `<config>`, com os atributos `admin`, `dirtyId` e `time` (teste de 08/12/2026, depois de aplicar
    as fases 0 a 4). Na 0.3.9 o `validate --exported` lia essas marcações como alteração e
    reprovava o candidate; sem elas, aprovava. A partir da 0.3.10 o `--exported` as ignora quando o
    original não tem nenhuma. Depois do commit elas somem da running exportada.
13. **UUIDs na carga e no rollback** (ensaios de 08/12/2026, 11.1.6-h7).
    - No primeiro rollback, a carga do snapshot do laboratório pela XML API, sem opção de UUID,
      restaurou tudo, exceto o UUID de parte das regras. Eram exatamente as regras que só existiam no laboratório:
      a carga parcial do backup as tinha removido, e a carga do snapshot as recriou com UUID novo.
      Todas as regras que existiam na running mantiveram o UUID.
    - No ensaio do R2 em condições de produção (backup carregado, snapshot, fases 0 a 4, commit,
      carga do snapshot pela XML API sem opção, commit), a running voltou idêntica byte a byte à de
      antes da limpeza: nenhuma regra com `UUID DIFERENTE` e plano idêntico ao aprovado.
    - `<load><config><retain-rule-uuid>yes</retain-rule-uuid><from>…</from></config></load>` foi
      aceito e aplicou os UUIDs do arquivo (essas regras voltaram aos UUIDs originais), embora o guia da CLI
      liste `retain-rule-uuid` como introduzido no 12.1.

## 5. O que este teste não cobriu

- Push para firewalls e testes de política antes e depois (`80-testes-de-politica.cli`).
- Implantação pela importação do XML final (`load config partial` dos contêineres alterados a partir
  do XML final, no mesmo Panorama): ensaiada no laboratório em 09/12/2026 (carga parcial pela XML API
  com `from-xpath` relativo e `[@name='…']`; UUIDs mantidos; `validate --exported` do candidate e da
  running exportada APROVADO, usando como base a running do laboratório e não o backup de produção;
  nenhum address-group ficou sem ID no `readonly` depois do commit; Validate Device Group Push válido
  com o dispositivo no Device Group já commitado). Não ensaiados: a forma do `from-xpath` pela CLI, a
  opção Retain Rule UUIDs da carga pela interface web na importação e o push real. Produção segue
  dependendo de aprovação, B0.2i e bloqueio de configuração.
- Rollback R2 pela interface web (ensaiado só pela XML API; ver item 13) e R3, que depende de push.
- Arquivos `.cli` (CLI do Panorama 11.1 continua não validada; usar a XML API).
- Comportamento exato do PAN-OS 11.1.y.
- Ganho de desempenho com conexão HTTPS reutilizada ou `action=multi-config` (não implementados).
- O `run-xmlapi.sh` mudou depois desta homologação (30/11/2026): passou a exigir o `APROVADO` da
  geração e a ler a chave de um arquivo temporário (`-H @arquivo`). As mudanças foram testadas só
  com `curl` falso nos testes automatizados; a primeira execução real deve ser conferida no
  laboratório (ou na primeira fase, no candidate).
