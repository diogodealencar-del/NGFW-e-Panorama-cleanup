---
name: panorama-cleanup
description: {{DESCRIPTION}}
---

<!-- Gerado por scripts/build_skill.py a partir de skill/. Não edite este arquivo: edite skill/ e rode o build. -->

# Saneamento de objetos do Panorama (panorama-cleanup {{VERSION}})

Conduz a ferramenta `panorama-cleanup` sobre um backup XML do Panorama, etapa por etapa, com aprovação explícita entre etapas. Prioridade absoluta: o comportamento das políticas de cada firewall não pode mudar. O valor efetivo de cada objeto, resolvido pela herança Shared > DG ancestral > DG, deve ser idêntico antes e depois.

{{AMBIENTE_CHAT}}

{{REGRAS}}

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

{{ETAPAS}}
