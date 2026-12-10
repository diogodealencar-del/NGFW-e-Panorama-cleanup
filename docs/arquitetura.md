# Decisões de arquitetura

Registro das decisões tomadas a partir da Etapa 1. Cada decisão referencia a seção do `CLAUDE.md` que a motiva.

## D1. Pacote `panorama_cleanup/` com módulos independentes (§9)

Os nove módulos da §9 existem como arquivos separados dentro de um pacote importável. Na Etapa 1 eles eram apenas placeholders documentados, sem lógica (registro histórico: hoje todos estão implementados). O pacote é executado com `python -m panorama_cleanup`, sem instalação, e o código é compatível com Python 3.9+ porque o ambiente atual é 3.9.6.

Módulos de infraestrutura criados na Etapa 1:

| Módulo | Responsabilidade |
|---|---|
| `config.py` | Lê `config/settings.json` e resolve os diretórios do projeto. Chaves ausentes ou desconhecidas geram erro, nunca um valor padrão silencioso. |
| `safety.py` | Guarda de escrita. Recusa gravar no arquivo de entrada, em `input/`, fora dos diretórios permitidos ou por cima de arquivo existente. Também confere o hash da entrada ao fim do run. |
| `run_context.py` | Identifica cada execução (`run_id`) e grava `manifest.json` com o SHA-256 da entrada. |
| `logging_setup.py` | Um log por execução em `logs/<run_id>.log`. |
| `environment.py` | Valida a versão do Python e as dependências do `requirements.txt`. |
| `errors.py` | Exceções da ferramenta (`ConfigError`, `SafetyViolation`). |
| `cli.py` | Interface dos seis modos (os cinco da sequência e o `compare`). |
| `comparison.py` | Comparação somente leitura de dois XMLs do Panorama e, opcionalmente, de um CSV de tráfego (modo `compare`). |
| `traffic_report.py` | Resume as linhas observadas do CSV de tráfego do PAN-OS para um par de inventários de regras. |
| `desktop.py`, `desktop_support.py` | Aplicativo de mesa (Windows e macOS): etapas independentes, sessões gravadas e processos isolados, sem modelo, servidor nem chave de API. |
| `scripts/build_macos.py` | Compila e verifica o app de macOS e a CLI portátil e gera o `.dmg`. |

## D2. `input/` é somente leitura para a ferramenta (§8, §14)

Toda escrita passa por `safety.ensure_writable_target`. Caminhos são resolvidos (`resolve()`) antes da checagem, o que bloqueia `..` e links simbólicos que apontem para `input/`. A configuração também é recusada se algum diretório de saída ficar dentro de `input/` ou o contiver.

## D3. Rastreabilidade por `run_id` (§13)

Formato: `AAAAMMDDTHHMMSSZ-<modo>-<8 hex do SHA-256 da entrada>`, sempre em UTC. Cada execução grava artefatos apenas em pastas próprias:

| Destino | Conteúdo |
|---|---|
| `output/reports/<run_id>/` | relatórios e `manifest.json` |
| `output/xml/<run_id>/` | XML transformado (somente modo APPLY) |
| `cli/<run_id>/` | comandos PAN-OS CLI / XML API gerados |
| `rollback/<run_id>/` | material de rollback |
| `logs/<run_id>.log` | log da execução |

Arquivos existentes nunca são sobrescritos.

## D4. Modos sem encadeamento (§10)

Cada modo é um subcomando (`inventory`, `analyze`, `plan`, `apply`, `validate` e, fora da sequência, `compare`) e nenhum chama o seguinte. Todos estão implementados; o código 3 fica como salvaguarda para um modo declarado sem implementação, que encerra sem gravar nada.

Códigos de saída: `0` ok, `1` erro, `2` uso inválido (argparse), `3` não implementado.

## D5. Configuração em JSON

O Python 3.9 não traz `tomllib`, e o JSON evita depender do PyYAML. Parâmetros específicos de versão do PAN-OS (por exemplo, limite de tamanho de nome) **não** foram colocados na configuração: serão definidos nas etapas seguintes, com base na documentação da versão identificada no backup (§16).

## D6. Leitura segura de XML (preparação para a Etapa 2)

`defusedxml` não protege o `lxml` (o módulo `defusedxml.lxml` está descontinuado). A leitura com `lxml` deverá usar um parser configurado explicitamente: `resolve_entities=False`, `no_network=True`, sem remover espaços em branco.

## D7. Backups fora do controle de versão

O `.gitignore` exclui `input/*` e todos os artefatos gerados, porque contêm configuração sensível dos firewalls, além de chaves de API e registros de execução de cliente.

## D8. Leitura em duas passagens (Etapa 2)

O backup passa primeiro pelo `defusedxml` com `forbid_dtd`, `forbid_entities` e `forbid_external`. Só então é lido pelo `lxml` com parser restrito (D6). Qualquer DOCTYPE é recusado: backups do Panorama não têm DTD.

## D9. Estrutura inesperada interrompe a leitura

Mais de um `/config/devices/entry`, ausência de `version` ou raiz diferente de `<config>` geram `XmlReadError`. Problemas de hierarquia (DG sem entrada em `readonly`, pai inexistente, ciclo) não interrompem: o DG recebe pai `UNKNOWN` e um aviso, e as etapas seguintes não poderão tratá-lo automaticamente.

## D10. Registro de objeto

Cada objeto guarda escopo, tipo (caminho XML do contêiner, ex.: `profiles/virus`), nome, `value` (folhas `caminho=texto` na ordem do XML, sem `description`, `tag` e `disable-override`), `value_sha256`, membros, descrição, tags, XPath absoluto (no formato da XML API) e linha de origem. Atributos de elementos internos entram no caminho, para que entradas aninhadas não percam o nome.

## D11. Nada fica invisível

Contêineres com `<entry>` que não estão na lista de tipos conhecidos são inventariados com `recognized=no` e geram aviso. A contagem por contêiner é conferida contra um `count()` XPath direto. Qualquer divergência faz o modo terminar com erro.

## D12. Relatórios de inventário

Em `output/reports/<run_id>/`: `inventory.csv`, `inventory.xlsx` (abas Execução, Resumo, Device Groups, Inventário, Avisos), `inventory.html` (resumo; o detalhe fica no CSV/XLSX), `device-groups.csv`, `inventory-summary.csv`, `inventory-warnings.csv` e `manifest.json`, com o SHA-256 de cada saída. No XLSX, texto vindo do XML é sempre gravado como texto, nunca como fórmula.

## D13. Resolução de nomes por contexto (Etapa 3, revisada)

Evidências na documentação oficial (pesquisa de 03/11/2026):

- [Manage Precedence of Inherited Objects (Panorama 11.1)](https://docs.paloaltonetworks.com/panorama/11-1/panorama-admin/manage-firewalls/manage-device-groups/manage-precedence-of-inherited-objects): por padrão, as regras de um DG descendente usam os valores dos objetos desse DG, não os herdados de ancestrais ou de Shared.
- [KB kA10g000000ClvoCAC](https://knowledgebase.paloaltonetworks.com/KCSArticleDetail?id=kA10g000000ClvoCAC): com o mesmo nome em Shared e no DG, só a cópia do DG é enviada ao firewall. A opção "Objects defined in ancestors will take higher precedence" vem desativada.
- [Device Group Push to a Multi-VSYS Firewall](https://docs.paloaltonetworks.com/panorama/administration/manage-firewalls/manage-device-groups/device-group-push-to-a-multi-vsys-firewall): se existem as duas cópias, vale a do DG ("Panorama location").

Regra aplicada: toda definição (regra ou objeto) no escopo S vale em S e em cada DG descendente. Em cada contexto, o nome é resolvido do contexto para cima, e o mais próximo vence. Isso inclui os membros de grupos de Shared: nos firewalls de um DG que tenha um objeto de mesmo nome, o grupo de Shared contém o valor do DG (`resolution=override`, confirmada).

**Inferência:** nenhuma página descreve membros de grupo explicitamente. A regra decorre de só existir a cópia do DG no firewall. Recomenda-se confirmar em um firewall de um DG afetado antes da execução (Etapa 9).

Se o backup contiver um elemento de precedência com valor diferente de `no`, a análise é interrompida (`AnalysisError`).

## D17. Critério de transparência (requisito do usuário, 03/11/2026)

A limpeza deve ser transparente para os firewalls. Não se alteram regras nem os valores de address, service etc. que elas usam. Para cada contexto de DG (ou seja, para cada firewall), o conteúdo efetivo, totalmente expandido, de cada referência de regra antes e depois tem de ser idêntico. Esse é o critério de equivalência das Etapas 4, 5 e 8.

O relatório `context-dependent-objects.csv` lista os grupos cujo valor efetivo já muda conforme o DG. Eles são o principal risco de uma centralização ingênua: renomear e mover o membro sobreposto mudaria o conteúdo do grupo nos firewalls daquele DG.

## D14. Mapeamento de campos de regra

Os campos de regra que referenciam objetos estão em `RULE_FIELD_TYPES`, e os que comprovadamente não referenciam (zonas, interfaces, ações, portas, flags, `target`) estão em `RULE_NON_REFERENCE`. Um campo fora das duas listas é tratado por coincidência de nome, como referência possível, e gera aviso. No backup, o único campo nessa situação é `pbf: action/forward/nexthop/ip-address`.

Também usam coincidência de nome, sempre como referência possível: o conteúdo de Security Profiles, Log Forwarding Profiles, aplicações customizadas, EDLs, tipos não reconhecidos e templates.

## D15. Classificação

- **USED:** alcançável a partir de regra por referências confirmadas. Regra desabilitada conta como referência e é sinalizada em `rule_disabled`.
- **UNKNOWN:** alcançável só por algum caminho com referência possível, tipo não reconhecido ou hierarquia desconhecida.
- **UNUSED:** nenhum caminho a partir de regras ou templates. `usage_reason` diferencia "nenhuma referência" de "referenciado apenas por objetos não utilizados", e `member_of` lista os grupos que o contêm.
- **DUPLICATE / CONFLICT:** mesmo nome na mesma família de tipos (address+address-group, service+service-group, application/-group/-filter) em mais de um lugar. É DUPLICATE quando todos têm o mesmo tipo e o mesmo valor efetivo. Valores ou tipos diferentes resultam em CONFLICT, com `value_cluster` agrupando os iguais.
- **POSSIBLE_DUPLICATE:** nomes diferentes com o mesmo valor efetivo (address, address-group, service, service-group, application-group). Nunca é consolidado automaticamente.

O valor efetivo de grupos resolve cada membro no escopo do grupo, de forma recursiva e sem considerar a ordem dos membros. A normalização é mínima: IP sem máscara = /32 ou /128, FQDN sem diferença de caixa. Qualquer outra diferença literal é tratada como valor diferente, porque o erro seguro é renomear demais, nunca consolidar o que é diferente.

## D16. ANALYZE exige o inventário da Etapa 2

`analyze --inventory output/reports/<run_id>` verifica que:
- o run é um INVENTORY concluído com sucesso;
- foi gerado a partir do mesmo arquivo (sha256);
- o `inventory.csv` não foi alterado (hash do manifest);
- o inventário recalculado é idêntico, com os mesmos XPath e valores na mesma ordem.

Qualquer divergência interrompe a análise.

## D18. Nomes gerados (Etapa 4)

Decisão do usuário de 03/12/2026 (substitui os nomes por valor da 0.3.0): `NOME_DEVICEGROUP` para todos os tipos (CLAUDE.md §6, `naming.py`). Em nome com conflito, cada DG ganha o próprio objeto, mesmo com valor igual ao de outro DG. Nome inválido fica PENDING_DECISION. Se o nome novo coincidir com um objeto de Shared de mesmo valor, a cópia é consolidada nele (CONSOLIDATE com renomeação das referências do DG); com valor diferente, PENDING_DECISION. Limite de 63 caracteres, conforme [Create an Address Object (PAN-OS 11.1)](https://docs.paloaltonetworks.com/pan-os/11-1/pan-os-admin/policy/use-address-object-to-represent-ip-addresses/create-an-address-object) e [Objects > Address Groups](https://docs.paloaltonetworks.com/ngfw/help/11-1/objects/objects-address-groups). O limite é aplicado a todos os tipos renomeáveis. O sufixo é o nome do DG e segue o mesmo conjunto de `naming.py` (letras, números, espaço, `.`, `_`, `-`). O nome original é mantido como está, já que o PAN-OS o aceitou.

O nome é recusado (PENDING_DECISION) se passar do limite ou se já existir na mesma família de nomes (address/address-group, service/service-group, application/-group/-filter) em qualquer escopo, ou no próprio plano. Nada é truncado.

## D19. Plano provado por simulação

O plano (`planner.py`) propõe uma decisão por objeto. `effective_model.py` simula 4 estados intermediários, na ordem de execução:

1. cópias criadas em Shared;
2. referências atualizadas;
3. cópias locais excluídas;
4. objetos não usados excluídos.

Em cada estado, cada referência de regra é expandida até os valores finais em cada contexto de DG (cada firewall) e comparada com o original. Qualquer diferença rebaixa as decisões envolvidas para KEEP_LOCAL e repete o processo até não sobrar diferença. Também se exige que todo objeto continue resolvendo seus membros e tags no próprio escopo: um objeto em Shared só pode referenciar objetos de Shared.

Regras de decisão:
- **CONSOLIDATE:** só quando a cópia e o objeto mantido têm o mesmo tipo, as mesmas tags e a mesma expansão em cada contexto onde a cópia vale. A comparação é feita no contexto do consumidor, não no escopo de definição.
- **RENAME_MOVE:** só quando toda referência ao objeto é confirmada e vem do próprio DG ou de descendentes. Se uma regra ou objeto de Shared usa o objeto por sobreposição, ele fica no DG (KEEP_LOCAL), porque renomeá-lo mudaria o valor nos firewalls.
- **Tags:** nunca são renomeadas, alteradas, adicionadas ou removidas em objetos ou regras (requisito do usuário). Tags em conflito ficam no DG, e tags sem uso não são excluídas. `check_tag_invariant` recusa o plano se alguma operação tocar em tag.
- **Filtros dinâmicos:** se o filtro de algum address group dinâmico não for interpretado (inclusive vazio, ausente, duplicado ou com elementos ou comentários dentro de `<filter>`), o PLAN termina com erro: sem interpretar o filtro não há como provar que os membros não mudam. O ANALYZE apenas avisa.
- **Ordem das operações:** um grupo é criado depois dos seus membros, resolvidos pela cadeia de Device Groups (inclusive ancestrais) e, se o membro for consolidado, pela definição mantida; a exclusão segue a ordem inversa das dependências do XML.
- **Cópia presa:** cópia consolidada com membro renomeado vai para Shared com nome próprio; se esse nome já existir, fica PENDING_DECISION.
- **Exclusão:** um objeto de Shared marcado como não usado que passa a representar cópias unificadas não é excluído.

## D20. Descrições em consolidações

Desde a 0.3.0 (regra 3 do usuário): se o objeto mantido e a cópia tiverem descrição, fica a do objeto mantido; se só a cópia tiver, ela é copiada para o objeto mantido na fase 1 (`SET_DESCRIPTION`), antes de a cópia ser excluída na fase 3. Com várias cópias, vale a primeira por ordem de DG e nome. Descrição não altera comportamento; as Etapas 5 e 8 só aceitam a descrição que o plano lista.

Também desde a 0.3.0: cópia local **sem uso** idêntica a um objeto de Shared de mesmo nome que continua existindo é consolidada nele (fase 3) em vez de esperar a exclusão de não utilizados.

## D21. Aplicação do plano (Etapa 5)

- **Plano aceito:** `apply --plan` só aceita um run PLAN com status ok, gerado sobre o mesmo arquivo (sha256), com os hashes de `plan.json`, `reference-updates.csv`, `renamed-objects.csv` e `deleted-objects.csv` iguais aos do manifest e com 0 diferenças na verificação. Além disso, o plano recalculado sobre o XML atual tem de ser idêntico ao aprovado.
- **Fases aplicadas:** só as fases 1 a 3. A fase 4 (exclusão de não utilizados) é da Etapa 6.
- **Pré-condições:** cada operação verifica a sua (elemento único no XPath, nome esperado, membro presente, nome livre em Shared) e interrompe com `ApplyError` se ela falhar.
- **Gravação:** sai byte a byte igual ao original quando não há alteração (mesma declaração, ASCII com referências `&#xHH;`). Assim, o `diff` do sistema mostra apenas as mudanças planejadas. Entradas copiadas para Shared são reindentadas no nível de destino.
- **Validação:** o arquivo gravado é relido do disco e passa pelas verificações de integridade (`xml_validator.py`, `policy_comparator.py`; lista em `integrity-checks.csv`). Uma falha marca o run como error e o XML não deve ser usado.

## D22. Remoção de não utilizados (Etapa 6)

`apply --stage cleanup --plan <plano> --from-run <run APPLY convert>` aplica só a fase 4 sobre o XML convertido.

**Pré-condições do run de conversão:** mesmo backup e mesmo plano, todas as verificações aprovadas e XML convertido íntegro (sha256 do manifest).

**Prova exigida para cada candidato** (`cleanup.py`):
1. existe no mesmo XPath, com o mesmo valor do original;
2. a reanálise do XML convertido o classifica como UNUSED, com tipo reconhecido;
3. toda referência de entrada vem de objeto também removido (reaplicado até estabilizar);
4. o nome não aparece como texto nem como valor de atributo fora de Shared e dos Device Groups (templates, configuração do Panorama, mgt-config; `readonly` não entra porque só tem IDs internos). O atributo é um sinal conservador (por exemplo, `<entry name="X">` de mesmo nome em template): na dúvida, o objeto é mantido.

**Validações:** as verificações da Etapa 5 (convertido x final) mais as de ponta a ponta (original x final): políticas, valor efetivo e nenhum objeto USED ou UNKNOWN excluído. A lista completa fica em `integrity-checks.csv`; este texto não fixa a quantidade.

A análise de uso não separa o uso por DG. Um objeto alcançado só por um grupo de Shared usado em outro DG fica USED e é mantido. É uma limitação conservadora: mantém mais do que o necessário, nunca exclui a mais.

## D23. Seção readonly e forma de execução

`/config/readonly` guarda IDs internos que o Panorama mantém (por exemplo, um por address-group de Shared e de DG). O XML transformado não edita essa seção, porque não há documentação de como os IDs são gerados. Depois da conversão:
- N address-groups novos em Shared ficam sem ID;
- os IDs dos grupos removidos dos DGs e dos N grupos de Shared excluídos ficam órfãos.

Conclusão: o XML final é o **modelo validado do estado de destino**; o arquivo inteiro não deve ser importado no Panorama. A execução recomendada é pelos comandos da Etapa 7, com os quais o Panorama mantém `readonly` sozinho. Importar o XML diretamente só seria aceitável depois de testar em laboratório (Etapa 9).

**Atualização (30/11/2026, D30):** em produção não haverá acesso à API, e o caminho definido pelo usuário é a importação do XML final por `load config partial` só dos contêineres alterados (nunca o arquivo inteiro). A condição desta decisão continua valendo: **nenhuma implantação em produção antes do ensaio aprovado no laboratório**, que precisa confirmar os IDs do `readonly` (grupos novos e órfãos), os UUIDs das regras e a forma do `from-xpath`.

## D24. Geração de comandos (Etapa 7)

`plan --stage commands --plan <plano> --convert-run <apply> --cleanup-run <apply cleanup>` gera os arquivos em `cli/<run_id>/` e não executa nada. Os runs informados precisam estar íntegros e encadeados: mesmo backup, mesmo plano e hashes conferidos.

- **Forma principal: Panorama XML API** (`type=config`):
  - criação: `action=set` no contêiner, com a entry copiada do XML convertido;
  - referências: `action=edit` na lista de membros do campo, preservando a ordem;
  - exclusões: `action=delete`.

  Se o contêiner de destino não existir, o `set` vai para o ancestral existente com o contêiner dentro do elemento (merge), sem supor criação implícita de nós.
- **Prova:** `simulate_xmlapi` aplica as operações sobre o original. O resultado tem de ser idêntico (C14N) ao XML convertido, nas fases 1 a 3, e ao final, nas fases 1 a 4.
- **CLI:** linhas `set`/`delete` derivadas da hierarquia do XML, no formato de `set cli config-output-format set`.
  - A atualização de referência apaga e recria a lista do campo na ordem do XML final.
  - Valores com quebra de linha, aspas, colchetes, barra invertida ou caracteres fora do ASCII não geram CLI. Não há documentação de escape para esses casos, então a operação fica só na XML API.
  - Não há página oficial com a sintaxe por objeto em 11.1; a validação em laboratório é obrigatória.
- **`run-xmlapi.sh`:** executa um `.tsv` por vez, para no primeiro erro e registra as respostas. Só envia algo com `CONFIRM_EXECUTE=yes`. A chave vai no cabeçalho `X-PAN-KEY`, lido de um arquivo temporário com permissão 600 (`-H @arquivo`, curl 7.55 ou mais novo), nunca nos argumentos do `curl` (visíveis no `ps`). Não se usa `-H @-`: o stdin do `curl` dentro do laço é o próprio `.tsv`. A verificação do certificado TLS fica ativa por padrão.
- **Aprovação da geração:** os arquivos são gravados antes das verificações finais. Se todas as verificações bloqueantes passam, a geração grava `APROVADO` com o sha256 de cada `.tsv`; se alguma falha (ou a geração é interrompida por erro), grava `REPROVADO.txt` com os motivos. O `run-xmlapi.sh` recusa enviar (código 3) sem `APROVADO`, com `REPROVADO.txt` presente ou com `.tsv` alterado depois da geração. Os `.cli` não têm trava automática; o `00-LEIA-ME.md` manda conferir o `APROVADO`.
- **Hierarquia no roteiro de push:** o `60-commit-e-push.md` descreve a hierarquia lida do backup (DGs aninhados listados com o pai; hierarquia desconhecida sinalizada), em vez de supor que todos os DGs são filhos diretos de Shared.
- **Guarda de escrita:** todo arquivo de `cli/<run_id>/` passa por `safety.ensure_writable_target` antes de ser gravado (D2). Exceção: o `REPROVADO.txt`, que precisa ser gravado mesmo sobre um diretório parcial.
- **Separação:** uma exclusão de tag iria para arquivo próprio (`41-...`), mas o plano não gera essa operação.
- **Commit e push:** só documentados (`60-commit-e-push.md`), nunca nos arquivos executáveis. Isso é verificado na geração.

## D25. Conferência da CLI contra o guia oficial

`cli_reference.py` lê as linhas `set ...` da hierarquia de comandos do PAN-OS CLI Quick Start 11.1 (`docs/referencias/pan-os-11.1/ngfw-cli.md`), reunindo as quebras de linha do PDF. Depois compara cada linha gerada, palavra por palavra:
- palavra-chave: tem de ser idêntica;
- variável `<...>`: aceita qualquer valor, mas uma lista de opções `<a|b>` restringe;
- lista `[ ... ]`: obrigatória onde o guia a define;
- `delete`: aceito quando o caminho é prefixo de uma linha `set` documentada.

**Corrigido na Etapa 9:** a conferência é feita **por seção de versão** (`check_by_version`). O guia tem hierarquias 11.1, 11.2, 12.1 e 12.2; as de 11.x são de firewall, e só as de 12.x incluem Panorama (`device-group`). Uma linha só é considerada validada para a versão do backup se constar na seção dessa versão; caso contrário, fica PENDENTE (laboratório). A verificação "nenhuma linha fora de qualquer hierarquia" continua obrigatória.

O guia também corrigiu e complementou os arquivos gerados:
- o comando de saída é `set cli config-output-format set` (antes estava escrito, por erro, `config-output-mode`);
- `set cli scripting-mode on` é necessário para colar mais de ~20 linhas;
- `delete` pela CLI não verifica dependências;
- o backup usa `save config to <nome>` e `scp export configuration from <nome>.xml to <usuario@host:caminho>`.

## D26. Validação final independente (Etapa 8)

`validate --input <original> --modified <final> --plan --convert-run --cleanup-run` parte só dos dois XMLs e das alterações autorizadas registradas:
- decisões do `plan.json`;
- renomeações aplicadas em `reference-updates.csv` da conversão;
- exclusões confirmadas em `deleted-objects.csv` da Etapa 6.

O XML informado precisa ter o sha256 do run de cleanup. As verificações cobrem seis áreas:

| Área | O que é verificado |
|---|---|
| Estrutura | Raiz e versão, seções de primeiro nível, Device Groups, e todas as seções não relacionadas (templates, template stacks, deviceconfig, log-collector, panorama, mgt-config, readonly, partes não-objeto de Shared e de cada DG) idênticas em C14N. |
| Políticas | Mesmas rulebases, quantidade, ordem e UUIDs das regras. Comparação campo a campo: só são aceitas as renomeações de membro autorizadas, e campos que não referenciam objetos (ação, zonas, flags, alvo, tags, descrição) não podem mudar. |
| Objetos | Cada objeto do original tem exatamente o destino do plano, com conteúdo idêntico. Nenhum objeto do final fica sem origem autorizada. |
| Referências | Nenhuma referência nova sem resolução ou ambígua. Valor efetivo idêntico por firewall. Membros e tags resolvem no próprio escopo. Shared referencia só Shared. |
| Tags | Todas presentes e idênticas no mesmo escopo, nenhuma nova, tags dos objetos e campos tag/group-tag das regras inalterados. |
| Centralização | Todo objeto restante em DG tem motivo documentado. |

Qualquer falha resulta em NÃO APROVADO, e o modo termina com código 1.

## D27. Homologação (Etapa 9)

- **Testes de política:** `policy_tests.py` gera `test security-policy-match` / `test nat-policy-match` para as regras com referência renomeada e para até 40 regras por DG que usam objetos consolidados ou movidos, nos contextos de firewall de cada DG. O método é comparar a saída antes e depois, sem prever resultado. A sintaxe é conferida contra a hierarquia operacional 11.1 (firewall), aceitando subconjuntos dos parâmetros documentados na ordem documentada.
- **`validate --exported`:** valida um XML exportado do Panorama após a implantação. Dispensa o sha256 do XML gerado e exclui da comparação `/config/readonly`, cujos IDs o Panorama mantém (D23), e `/config/predefined` quando o original não a tem (conteúdo embutido que a leitura do candidate pela XML API devolve; `final_validation.strip_exported_predefined`). Também remove os atributos `admin`, `dirtyId` e `time`, que o Panorama põe em cada elemento alterado e na raiz do candidate ainda não commitado, quando o original não tem nenhum deles (`final_validation.strip_exported_change_marks`). Todo o resto segue as mesmas verificações da validação final.

## D28. Fase 0: cópia local de grupos de Shared que variam por DG (0.3.0)

Um grupo de Shared com membro X vale outra coisa nos firewalls de um DG que tem X local (D13). Esse X local não podia ser renomeado (a regra do DG passaria a usar o X de Shared) e ficava no DG. `localization.py` cria, na fase 0, uma cópia idêntica do grupo nesse DG: no DG o nome passa a resolver para a cópia, com o mesmo valor. A cópia vai para Shared como `GRUPO_DG` (sempre com nome próprio, nunca consolidada no grupo de origem), as regras do DG passam a usá-la, e o X fica livre para ir a Shared como `X_DG`. O grupo de Shared original não muda. Só ficam as cópias que o plano consegue mover; o planejamento é refeito até estabilizar, e o XML final nunca contém cópias da fase 0.

Não há cópia quando uma regra de Shared usa o grupo: a mesma regra vale em todos os DGs e não pode apontar para nomes diferentes por DG sem alterar a regra.

Ajustes no planejador e no simulador que acompanham a fase 0:
- referência de um objeto de outro escopo que, no contexto, está sombreado por uma cópia local, ou que nenhuma regra alcança naquele contexto (`used_contexts`), não impede renomear o alvo;
- grupos remanescentes de Shared são comparados nos DGs onde alguma regra os usa; objetos de DG continuam comparados sempre no próprio DG, com ou sem uso;
- cópia consolidada cujo membro seria renomeado passa a RENAME_MOVE (não há onde aplicar a troca).

A Etapa 5 prova que fases 0-3 sobre o original verdadeiro produzem exatamente o XML gravado; a Etapa 7 simula a XML API das fases 0-4 sobre o original.

## D29. Verificador independente de regras (0.3.0)

`rule_equivalence.py` compara o XML original verdadeiro com o XML gerado, regra a regra, em cada DG onde a regra vale: IPs de origem e destino (address e address-group estáticos e dinâmicos, recursivos), portas (service e service-group), applications (grupos e customizadas), negate, endereços traduzidos de NAT e next-hop de PBF, além do mesmo conjunto, ordem e UUID das regras. Não usa inventário, analisador, planejador nem simulador (só lxml), para que um defeito no modelo de planejamento não aprove o próprio resultado. É bloqueio nas Etapas 5, 6 e 8.

## D30. Ajustes da revisão independente de 30/11/2026

- **Exclusão por não uso em Shared:** mesma regra dos Device Groups. Só tipos reconhecidos de `MOVABLE_TYPES` recebem DELETE_UNUSED; os demais (por exemplo `region`, `dynamic-user-group`) ficam KEEP, por falta de evidência de que a análise cubra todos os seus usos. Na fixture de testes, o plano e as exclusões confirmadas não mudaram.
- **CSV × XLSX:** os CSVs são dados brutos. Vários são relidos pela própria ferramenta e comparados com o recálculo (`inventory.csv`, `object-classification.csv`, os CSVs de operações do plano, `reference-updates.csv`, `deleted-objects.csv`; ver `cli.py`), e um prefixo `'` alteraria os valores e quebraria essa comparação. Por isso, e para manter um formato único, nenhum CSV recebe neutralização de fórmulas. Para leitura humana, use o `.xlsx` (células sempre texto) ou o `.html`. Ao abrir um CSV no Excel, importe como texto; não abra com duplo clique um CSV de backup de origem desconhecida.
- **Manifests malformados:** campo ausente ou de tipo errado num manifest ou relatório de run anterior vira `AnalysisError` com manifest de erro, em vez de traceback.
- **Consultas por nome:** as buscas por Device Group em `final_validation.py` comparam o atributo diretamente, e a verificação da fase 0 usa `quote()`, aceitando nomes com aspas.
- **Implantação por importação (caminho de produção, condicionado a ensaio no laboratório; ver a atualização da D23):** o operador importa o XML final no Panorama de produção; a importação foi ensaiada no laboratório (Panorama 11.1) e ainda não em produção; a XML API continua sendo o caminho recomendado. Em produção valem a aprovação, o B0.2i e o bloqueio de configuração. A Etapa 6 grava `<final>.xml.sha256` (formato `sha256sum -c`) só quando aprova o XML. A Etapa 7 gera `70-importacao-xml-final.md` com a lista de contêineres para `load config partial`: sem os contidos em outro da lista (carregar `shared` já substitui `shared/address`) e com Shared antes dos Device Groups. Verificação bloqueante: todo contêiner a carregar existe no XML final. A carga parcial substitui o contêiner inteiro; no laboratório manteve o UUID da running para regra de mesmo Device Group, rulebase e nome (UUID novo só para regra ausente da running); o `validate --exported` sobre o candidate exportado é a prova antes do commit.
- **Guia sintético nos testes:** `tests/fixtures/guia-sintetico/ngfw-cli.md` tem só as formas mínimas geradas pela fixture, no layout de seções do guia oficial. Os testes de ponta a ponta da Etapa 7 (APROVADO, REPROVADO.txt, run-xmlapi.sh) rodam em qualquer clone; a conferência de sintaxe real continua exigindo o guia oficial (fora do git).
- **Limitação: importação do guia no aplicativo de mesa.** O caminho é validado e a gravação é feita depois, pelo próprio caminho; uma troca de pasta entre as duas operações não é detectada. A pasta do projeto é criada só para o dono (POSIX), então a corrida exige o mesmo usuário ou o administrador.
- **Limitação: quebra de linha em valores (XML API).** Um valor com tabulação ou quebra de linha (por exemplo, descrição com várias linhas) reprova a geração dos `.tsv` inteira (`CommandError`), sem enviar nada. Não afeta o XML final nem a importação; afeta só a alternativa pela XML API.
- **Limitação: texto só com espaços.** A serialização do elemento (`compact`) e a comparação C14N (`canonical`) descartam texto composto só de espaços. Uma `<description> </description>` não iria no `element` da XML API e a diferença não seria acusada pela simulação. Nenhum valor de política é afetado. Não confirmado se o Panorama preserva esse texto.
- **Pré-verificação estrita da importação:** a igualdade da lista `operations` não protege a importação, porque o plano só codifica operações de objeto e referência: uma regra alterada depois do backup (por exemplo, a ação) deixa o plano idêntico, e a carga apagaria a alteração (comprovado na fixture em 30/11/2026). Por isso `compare --import-precheck <run plan-commands>` compara em C14N, entre o backup e a exportação atual, cada contêiner que o `load config partial` substituirá (lista gravada no manifest da Etapa 7 como `import_containers`) e encerra com erro se algum diferir. Antes de comparar, a geração é recusada se tiver `REPROVADO.txt`, se o `APROVADO` ou o roteiro `70-importacao-xml-final.md` não conferirem com o sha256 do manifest (o do roteiro calculado sobre os mesmos bytes de onde a lista é lida) ou se a lista do manifest diferir da do roteiro.
- **UUID na carga de configuração (documentação oficial 11.1):** [Track Rules Within a Rulebase](https://docs.paloaltonetworks.com/pan-os/11-1/pan-os-admin/policy/enumeration-of-rules-within-a-rulebase) diz que, ao carregar uma configuração com UUIDs, o Panorama considera iguais as regras com mesmo nome, rulebase e Device Group; UUIDs novos são atribuídos ao carregar com regeneração ou quando a regra não existe na running; e, na carga de snapshot nomeado pela interface web, sem a opção **Retain Rule UUIDs** o Panorama atribui UUIDs novos. O comportamento do `load config partial` pela CLI não está documentado. No laboratório (11.1.6-h7), a carga manteve o UUID da running para toda regra de mesmo nome, rulebase e Device Group, ignorou o UUID do arquivo e deu UUID novo só às regras ausentes da running; com `retain-rule-uuid` (aceito pela XML API, embora o guia da CLI o liste como do 12.1), aplicou os UUIDs do arquivo. O `validate --exported` (UUIDs idênticos) é o bloqueio antes do commit.
- **Caminho de produção (decisão do usuário, 30/11/2026):** importação do XML final por `load config partial`, **ensaiada no laboratório (09/12/2026), ainda não em produção** (UUIDs mantidos, `readonly` ajustado pelo Panorama no commit, `from-xpath` com `[@name='…']` aceito pela XML API); a carga pela CLI também foi ensaiada (pergunta `(y or n)` a cada carga); a importação pela interface web e o push real não foram ensaiados. A XML API continua sendo o caminho recomendado. O manifesto da Etapa 7 registra isso em `recommended_interface`.
- **Dados enviados ao provedor do modelo:** no plugin do Claude Code a ferramenta roda localmente e o backup não é enviado inteiro, mas o que o agente lê (trechos de relatórios, logs e saídas) vai para o provedor. README e skill dizem isso; a alternativa sem envio é rodar a ferramenta no terminal, sem agente.
- **Varredura da Etapa 6 dentro de Shared e dos DGs:** antes, Shared e os DGs ficavam inteiros fora da varredura por texto. Agora só os contêineres de objeto inventariados, `log-settings/profiles` e as rulebases ficam de fora (cobertos pela análise de dependências); o restante do escopo (por exemplo `admin-role`, contêineres não reconhecidos, demais filhos de `log-settings`) é varrido. Na fixture, as exclusões confirmadas não mudaram.
- **Serialização:** o XML gravado preserva o BOM e os comentários e instruções de processamento fora do elemento raiz (antes eram descartados em silêncio). DOCTYPE continua recusado na leitura.
- **Verificação de commit e push na Etapa 7:** nos `.tsv`, a ação tem de ser `set`, `edit` ou `delete`; nos `.cli`, nenhum comando pode começar por `commit` (inclui `commit-all`, o push do Panorama) ou `push`.


## D31. Exclusão em cascata numa execução (0.3.15)

Antes, um objeto que só ficava sem uso depois da consolidação (as referências que o alcançavam passavam, pelo próprio plano, para outro objeto de mesmo valor, ou saíam com objetos excluídos) continuava no XML final, e só uma segunda execução da cadeia o excluía. Nada avisava.

**Plano** (`localization.plan_with_localization`): depois que o plano estabiliza, as fases 1-3 são simuladas sobre o XML e a análise de uso da Etapa 3 roda de novo sobre o resultado. O que ficou UNUSED e é elegível à exclusão por não uso entra no plano como `DELETE_UNUSED` (motivo "sem uso depois da consolidação") e o plano é refeito, até não aparecer nada novo. Essas exclusões passam pela mesma prova de transparência das demais. O resumo do plano registra `cascade_rounds`, `cascade_unused` e `cascade_blocked`.

**Cópia sem uso consolidada:** a exclusão por não uso planejada que a reanálise depois das fases 1-3 vê alcançada pelo nome de um objeto que vai para Shared com o mesmo nome (MOVE) é consolidada nele quando idêntica (regra 3); sem isso, a Etapa 6 a manteria.

**Cascata desfeita (`cascade_blocked`):** se o objeto, ficando no lugar para sair na fase 4, passa a ser visto como alcançado pela reanálise (a análise de uso não separa o contexto de cada DG, D22), a cascata é desfeita para ele e ele segue a decisão original. A cópia que ele gera em Shared pode ficar sem uso (issue #17 é um caso).

**Etapa 6:** só aceita excluir um objeto que não era UNUSED no original se o plano o marcou como cascata e a reanálise do XML convertido o confirmou UNUSED. O `validate` (Etapa 8) aplica a mesma regra e aceita a consolidação cujo alvo saiu em cascata só se o alvo existia no original, foi planejado como exclusão em cascata, não era UNKNOWN e tinha o mesmo valor da cópia. Objeto UNKNOWN nunca é aceito como cascata (CLAUDE.md §7). O motivo de cascata não é confiado ao arquivo: `load_approved_plan` exige que as decisões do `plan.json` sejam idênticas às recalculadas sobre o backup, como já exigia das operações, porque o manifesto não é assinado; o mesmo vale para o `reference-updates.csv` do plano. O `validate` também refaz a revisão da Etapa 6 sobre o XML convertido e exige que as exclusões listadas pela Etapa 6 sejam exatamente as que ela confirma.

**Resíduo:** a Etapa 6 grava `residual-unused-objects.csv` e `residual_unused` no manifesto, com os objetos classificados UNUSED no XML final. A coluna `etapa6` aplica a eles a mesma revisão da Etapa 6 (texto fora das áreas analisadas, referência de objeto que fica) e diz se ela confirmaria a exclusão; `residual_deletable` conta esses. Não é previsão exata de uma nova execução, que refaz o plano. É informativo e não reprova.
