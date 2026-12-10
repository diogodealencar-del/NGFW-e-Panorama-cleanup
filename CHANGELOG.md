# Changelog

Formato baseado em [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/). Versões seguem [SemVer](https://semver.org/lang/pt-BR/) enquanto o projeto estiver em 0.x: mudanças que alterem o plano ou a validação contam como mudança de versão menor.

## [0.3.14] - 2026-12-09

### Documentação
- A carga dos contêineres pela CLI (`load config partial`) foi ensaiada num Panorama de laboratório 11.1, com o mesmo resultado da XML API: `validate --exported` do candidate e da running exportada APROVADO, UUIDs das regras mantidos, sem diferença de valor efetivo.
- O roteiro gerado `70-importacao-xml-final.md` e o resumo do `00-LEIA-ME.md` avisam que a CLI pergunta `Do you want to continue? (y or n)` a cada carga e recomenda commit antes e depois: responder `y` em cada uma e não fazer commit entre as cargas, só depois das validações.
- Continuam não ensaiados: a importação do arquivo pela interface web, o push real, o rollback depois do push (R3) e a produção.

## [0.3.13] - 2026-12-09

### Documentação
- A importação do XML final (`load config partial` dos contêineres alterados) foi ensaiada num Panorama de laboratório 11.1. O ensaio carregou o backup, importou o XML final e carregou os contêineres do roteiro `70-importacao-xml-final.md` pela XML API, com `from-xpath` relativo e `[@name='…']` aceito. A carga manteve os UUIDs das regras. O `validate --exported` do candidate e da running exportada depois do commit deu APROVADO, com 0 diferenças de valor efetivo. Depois do commit, nenhum address-group ficou sem ID no `readonly`. O Validate Device Group Push respondeu válido. O roteiro gerado, o manifesto do plano (`recommended_interface`), a skill, a Etapa 9 modelo, a arquitetura e a homologação deixam de dizer que o caminho nunca foi executado e passam a dizer o que o ensaio cobriu.
- Continuam não ensaiados e registrados como tal (a forma pela CLI foi ensaiada depois, na 0.3.14): a forma do `from-xpath` pela CLI, o push real, o rollback depois do push (R3) e a execução em produção, que segue dependendo de aprovação, do pré-check B0.2i e do bloqueio de configuração. A XML API continua sendo o caminho recomendado.
- O modelo da Etapa 9 registra duas armadilhas do ensaio: validar o candidate contra a running do laboratório (e não contra o backup de produção, que reprova só por `mgt-config`, `deviceconfig` e UUIDs do laboratório), e manter o dispositivo no Device Group já commitado, com `vsys1`, para o Validate Device Group Push.

## [0.3.12] - 2026-12-08

### Documentação
- Corrige a causa atribuída na 0.3.11 aos UUIDs regenerados no rollback. O ensaio em laboratório Panorama 11.1 mostrou que a carga de configuração mantém o UUID da running para toda regra de mesmo Device Group, rulebase e nome, ignora o UUID do arquivo e só dá UUID novo à regra ausente da running. Os UUIDs que mudaram no primeiro rollback eram de regras que só existiam no laboratório. Num ensaio do R2 em condições de produção, a carga do snapshot pela XML API sem opção de UUID devolveu a running idêntica byte a byte à de antes da limpeza.
- O R2 volta a aceitar a carga pela XML API, mantém Retain Rule UUIDs na interface web e a conferência com `compare --exported`, e registra que `retain-rule-uuid` foi aceito pela XML API no 11.1.6-h7, embora o guia da CLI o liste como introduzido no 12.1. Corrigidos também o relatório de homologação, a arquitetura e os textos de risco gerados pela Etapa 7.

## [0.3.11] - 2026-12-08

### Documentação
- O rollback R2 do modelo da Etapa 9 passa a carregar o snapshot pela interface web com **Retain Rule UUIDs** marcada e a conferir os UUIDs com `compare --exported` contra o backup. No teste em laboratório Panorama 11.1, a carga do snapshot pela XML API sem opção de UUID restaurou a configuração, mas regenerou o UUID de parte das regras. O modelo registra que as opções `retain-rule-uuid` do `load config` constam no guia da CLI como introduzidas no 12.1 e que a opção da interface web ainda não foi ensaiada. O passo A9 e o relatório de homologação foram atualizados.

## [0.3.10] - 2026-12-08

### Validação
- `validate --exported` e `compare --exported` ignoram os atributos `admin`, `dirtyId` e `time` que o Panorama acrescenta a cada elemento alterado, e à raiz `<config>`, no candidate ainda não commitado lido pela XML API (`type=config&action=get`). Antes, essas marcações eram lidas como alteração e o candidate era reprovado, embora o roteiro mande validá-lo antes do commit. As marcações só são ignoradas quando o original não tem nenhuma delas; a remoção é registrada no relatório. O problema apareceu no teste em laboratório Panorama 11.1.

## [0.3.9] - 2026-12-08

### Segurança e integridade
- A fase 0 deixa de criar cópia local de grupo de Shared em Device Group onde a cópia não tem uso. Antes, essa cópia podia ir para Shared como `NOME_DG` e ficar como objeto órfão, sem referência, em vez de ser descartada. A cópia também é descartada quando nenhuma referência é atualizada para ela (todas as que a alcançam resolvem para outro objeto no contexto do DG). O valor efetivo das regras não muda: as decisões dos objetos do backup e as atualizações de referência em regras ficam iguais.

## [0.3.8] - 2026-12-08

### Skill
- A Etapa 4 explica que o `plan-objects.csv` tem uma linha por objeto do inventário mais uma por cópia local da fase 0 (`CREATE_LOCAL_COPY`), e que os campos do resumo do plano não somam o total do inventário. Evita que o agente trate essa diferença esperada como inconsistência e bloqueie a etapa. O critério continua sendo `plan-verification.csv` com 0 diferenças. O procedimento de uso traz a mesma explicação.

## [0.3.7] - 2026-12-07

### Skill
- O plugin inclui a ferramenta e direciona a skill selecionada no Claude Chat para o fluxo remoto. O inventário foi testado com o plugin extraído no macOS. O carregamento, o check do ambiente e o inventário com entrega do XLSX foram confirmados em sessão real do Claude Chat. A Etapa 7 fica indisponível no plugin público.

## [0.3.6] - 2026-12-07

### Skill
- O ZIP para o Claude.ai registra a skill como `panorama-cleanup-cloud`, com o mesmo nome no manifesto e na pasta raiz. A documentação indica como chamar essa variante e verificar o ambiente com `scripts/run.py --check`.

## [0.3.5] - 2026-12-07

### Skill
- A skill do plugin (Claude Code e Codex) confere, antes de tudo, se está no chat do claude.ai e, se estiver, para e indica o zip do release em vez de pedir `git clone` e `pipx`. No chat, a skill certa é o zip; README e procedimentos explicam a diferença.

### Uso e projeto
- CI executa, sem alteração, os blocos de `docs/criar-projeto-{linux,windows}.md` (seções 2 e 3) e de `docs/procedimento-windows-linux.md` (seções 5 a 7) com o XML fictício, em `ubuntu-latest` (bash) e `windows-latest` (PowerShell 7 e Windows PowerShell 5.1, padrão do Windows 10/11), até o APROVADO da Etapa 8 (`scripts/run_doc_procedures.py`). Os avisos de estado dos procedimentos passam a dizer o que a CI executa; uso em estação de usuário continua não executado.

## [0.3.4] - 2026-12-06

### Skill
- "Decisões padrão" passa a dizer que EDLs, Security Profiles e Security Profile Groups ficam onde estão (nunca movidos, renomeados, consolidados nem excluídos), como a ferramenta já fazia. Evita o agente anunciar a centralização de EDLs.

### Uso e projeto
- Plugin do Codex instalável direto do GitHub (`codex plugin marketplace add` e `codex plugin add`), pelo catálogo `.agents/plugins/marketplace.json`; substitui o link manual da skill nos procedimentos. O plugin traz só a skill: a ferramenta continua vindo do clone.

## [0.3.3] - 2026-12-06

### Segurança e integridade
- Nenhuma tag é criada, movida, renomeada, consolidada nem excluída pelo planejador, com ou sem `--keep-type`; o plano é recusado se alguma operação tocar em tag.
- O PLAN é interrompido quando o filtro de um address group dinâmico não é interpretado (vazio, ausente, duplicado ou com conteúdo além de texto).
- A criação em Shared segue a ordem das dependências (membros em Device Groups ancestrais ou consolidados vêm antes do grupo).
- Cópia local que não pode ser consolidada porque um membro é renomeado fica `PENDING_DECISION` quando o nome novo já existe, em vez de entrar em laço.
- O verificador independente de regras passa a distinguir os bits de host de `ip-netmask`.
- O decorador de manifest só converte em erro de análise a falha de leitura do próprio manifest; defeito de programação propaga com o traceback.

### Uso e projeto
- Instalação sem o clone (não editável) passa a funcionar com `--workdir`: a configuração padrão vai dentro do pacote. O guia oficial de CLI continua dependendo da pasta `docs/referencias/` do clone.
- Procedimentos por sistema (macOS, Linux, Windows) e suporte ao Codex (`AGENTS.md` e skill em `.agents/`).
- Correções do vínculo de tráfego e app.
- CI no GitHub Actions (Linux, macOS, Windows e Python 3.9; os testes do runner de shell são pulados no Windows), varredura de higiene do repositório público, `SECURITY.md`, `CONTRIBUTING.md` e modelos de issue e PR.

### Documentação
- Sem contagem fixa de verificações; descrição local nas consolidações, importação do XML final e tabela de módulos atualizadas; sem estatísticas nem datas de ambiente específico.

## [0.3.2]
- Nome `NOME_DG` para objetos em conflito, revisões independentes, app macOS e dados fictícios.

## [0.3.0]
- Nome por valor, herança de descrição, fase 0 (cópias locais de grupos de Shared) e verificador independente de regras.

## [0.2.5]
- Corrige a atualização de membro em grupo local sem uso e verifica os grupos remanescentes.
