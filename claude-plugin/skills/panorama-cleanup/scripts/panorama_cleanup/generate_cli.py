"""Geração de comandos para reproduzir no Panorama as operações validadas (Etapa 7).

Fonte: o plano aprovado (fases 1-3), as exclusões confirmadas na Etapa 6 (fase 4)
e os XMLs convertido e final, já validados. Nada é executado aqui.

Duas formas para cada operação, na mesma ordem:

- Panorama XML API (principal): type=config com action=set (cria a entry no
  contêiner), action=edit (substitui a lista de membros de um campo, preservando a
  ordem do XML final) e action=delete. XPaths e elementos vêm literalmente do XML.
- PAN-OS CLI (modo configure): linhas set/delete derivadas da hierarquia do XML, no
  mesmo formato exibido por "set cli config-output-format set". Valores que a CLI não
  representa com segurança (quebra de linha, aspas, colchetes, barra invertida,
  caracteres fora do ASCII) não geram linha de CLI; a operação fica só na XML API.

simulate_xmlapi() aplica as operações da XML API sobre o XML original e o resultado
precisa ser idêntico (C14N) ao XML final validado.
"""

from __future__ import annotations

import copy
from pathlib import Path
import os
import re
import uuid
from dataclasses import dataclass
from xml.sax.saxutils import escape

from lxml import etree

from panorama_cleanup.policy_comparator import canonical

SAFE_TOKEN = re.compile(r"^[A-Za-z0-9_.:/-]+$")
UNSAFE_CHARS = re.compile(r'[\n\r\t"\[\]\\]|[^\x20-\x7e]')
_STEP = re.compile(r"""^([\w-]+)(?:\[@name=(?:'([^']*)'|"([^"]*)")\])?$""")


@dataclass(frozen=True)
class ApiOp:
    seq: int
    phase: int
    operation: str          # CREATE_SHARED | UPDATE_RULE_REFERENCE | UPDATE_OBJECT_REFERENCE
                            # | DELETE_LOCAL_COPY | DELETE_UNUSED
    action: str             # set | edit | delete
    xpath: str
    element: str            # XML compacto (vazio para delete)
    target: str             # objeto ou regra afetada (para leitura humana)
    detail: str


class CommandError(Exception):
    """Operação não pôde ser convertida em comando."""


# --- XML API ---------------------------------------------------------------------

def compact(el) -> str:
    """Elemento em uma linha, sem espaços de formatação (para o parâmetro element)."""
    c = copy.deepcopy(el)
    for x in c.iter():
        if x.text is not None and not x.text.strip():
            x.text = None
        if x.tail is not None and not x.tail.strip():
            x.tail = None
    c.tail = None
    return etree.tostring(c, encoding="unicode")


def build_api_ops(operations, cleanup_deletions, converted, final, original=None) -> list:
    """Operações da XML API na ordem do plano (fases 1-3) e da Etapa 6 (fase 4).

    original: XML de partida. Se o contêiner de destino de uma criação ainda não existir,
    o set é feito no ancestral existente com o contêiner dentro do elemento (o set faz
    merge no nó indicado; não se supõe criação implícita de nós intermediários).
    """
    ops, edited = [], set()
    existing = set()
    if original is not None:
        existing = {original.getpath(e) for e in original.iter() if isinstance(e.tag, str)}
    for op in sorted(operations, key=lambda o: int(o["seq"])):
        phase, kind = int(op["phase"]), op["operation"]
        if phase not in (0, 1, 2, 3):
            continue
        if kind == "CREATE_LOCAL_COPY":
            source_tree = original if original is not None else converted
            found = source_tree.xpath(op["source"])
            if len(found) != 1:
                raise CommandError(f"Grupo de Shared da fase 0 não encontrado: {op['source']}")
            container = op["xpath"].rsplit("/entry[", 1)[0]
            target, element = container, compact(found[0])
            if original is not None and container not in existing and not original.xpath(container):
                parent, tag = container.rsplit("/", 1)
                target, element = parent, f"<{tag}>{element}</{tag}>"
            existing.add(container)
            ops.append(ApiOp(int(op["seq"]), 0, kind, "set", target, element,
                             f"{op['scope']}:{op['name']}",
                             f"cópia local idêntica de {op['source']} (sai na fase 3)"))
        elif kind == "CREATE_SHARED":
            container = f"/config/shared/{op['object_type']}"
            xpath = f"{container}/entry[@name={_q(op['new_name'])}]"
            found = converted.xpath(xpath)
            if len(found) != 1:
                raise CommandError(f"Objeto criado não encontrado no XML convertido: {xpath}")
            target, element = container, compact(found[0])
            if original is not None:
                steps = op["object_type"].split("/")
                while steps and f"/config/shared/{'/'.join(steps)}" not in existing:
                    element = f"<{steps[-1]}>{element}</{steps[-1]}>"
                    steps = steps[:-1]
                    target = "/config/shared" + ("/" + "/".join(steps) if steps else "")
                existing.add(container)
            ops.append(ApiOp(int(op["seq"]), 1, kind, "set", target, element,
                             f"shared:{op['new_name']}",
                             f"cria em Shared (origem {op['scope']}:{op['name']})"))
        elif kind == "SET_DESCRIPTION":
            found = converted.xpath(f"{op['xpath']}/description")
            if len(found) != 1 or (found[0].text or "") != op["value"]:
                raise CommandError(f"Descrição planejada não encontrada no XML convertido: {op['xpath']}")
            ops.append(ApiOp(int(op["seq"]), 1, kind, "set", op["xpath"], compact(found[0]),
                             op["xpath"], f"descrição copiada de {op['source']}"))
        elif kind in ("UPDATE_RULE_REFERENCE", "UPDATE_OBJECT_REFERENCE"):
            xpath = f"{op['xpath']}/{op['field']}"
            if xpath in edited:
                continue
            found = converted.xpath(xpath)
            if len(found) != 1:
                raise CommandError(f"Campo não encontrado no XML convertido: {xpath}")
            edited.add(xpath)
            renames = [f"{o['name']} -> {o['new_name']}" for o in operations
                       if o["operation"] == kind and o["xpath"] == op["xpath"] and o["field"] == op["field"]]
            ops.append(ApiOp(int(op["seq"]), 2, kind, "edit", xpath, compact(found[0]),
                             op["source"] or op["xpath"],
                             f"campo {op['field']}: " + "; ".join(renames)))
        elif kind == "DELETE_LOCAL_COPY":
            ops.append(ApiOp(int(op["seq"]), 3, kind, "delete", op["xpath"], "",
                             f"{op['scope']}:{op['name']}",
                             f"remove cópia local; passa a valer shared:{op['new_name']}"))
        else:
            raise CommandError(f"Operação inesperada na fase {phase}: {kind}")
    for d in sorted(cleanup_deletions, key=lambda d: int(d["seq"])):
        ops.append(ApiOp(int(d["seq"]), 4, "DELETE_UNUSED", "delete", d["xpath"], "",
                         f"{d['scope']}:{d['name']}", f"remove {d['object_type']} não utilizado"))
    return ops


def simulate_xmlapi(tree, api_ops) -> etree._ElementTree:
    """Semântica documentada: set faz merge no XPath, edit substitui o nó, delete remove."""
    work = copy.deepcopy(tree)
    for op in api_ops:
        if op.action == "set":
            (node,) = work.xpath(op.xpath)
            _merge(node, etree.fromstring(op.element))
        elif op.action == "edit":
            (node,) = work.xpath(op.xpath)
            node.getparent().replace(node, etree.fromstring(op.element))
        elif op.action == "delete":
            (node,) = work.xpath(op.xpath)
            node.getparent().remove(node)
    return work


def _merge(node, element) -> None:
    """Merge de set: entry nova é acrescentada; contêiner existente recebe os filhos."""
    if element.tag != "entry":
        current = node.find(element.tag)
        if current is None:
            node.append(element)
            return
        if not len(element):
            current.text = element.text   # set em folha existente substitui o valor
            return
        for child in list(element):
            _merge(current, child)
        return
    if node.xpath("entry[@name=$n]", n=element.get("name")):
        raise CommandError(f"set sobre entry existente: {element.get('name')}")
    node.append(element)


def same_config(a, b) -> bool:
    return canonical(a.getroot()) == canonical(b.getroot())


# --- PAN-OS CLI --------------------------------------------------------------------

def xpath_tokens(xpath: str) -> list:
    """Tokens de CLI a partir do XPath (formato XML API)."""
    steps = _split_steps(xpath)
    if steps[0] != ("config", None):
        raise CommandError(f"XPath fora de /config: {xpath}")
    steps = steps[1:]
    tokens = []
    if steps[:1] == [("shared", None)]:
        tokens, steps = ["shared"], steps[1:]
    elif (len(steps) >= 4 and steps[0] == ("devices", None) and steps[1][0] == "entry"
          and steps[2] == ("device-group", None) and steps[3][0] == "entry"):
        tokens, steps = ["device-group", steps[3][1]], steps[4:]
    else:
        raise CommandError(f"Escopo não suportado: {xpath}")
    for tag, name in steps:
        tokens.append(name if tag == "entry" else tag)
    return tokens


def _split_steps(xpath: str) -> list:
    parts, buf, quote = [], "", None
    for ch in xpath.strip("/"):
        if quote:
            buf += ch
            if ch == quote:
                quote = None
        elif ch in "'\"":
            quote = ch
            buf += ch
        elif ch == "/":
            parts.append(buf)
            buf = ""
        else:
            buf += ch
    parts.append(buf)
    steps = []
    for p in parts:
        m = _STEP.match(p)
        if not m:
            raise CommandError(f"Passo de XPath não suportado: {p}")
        steps.append((m.group(1), m.group(2) if m.group(2) is not None else m.group(3)))
    return steps


def cli_safe(value: str) -> bool:
    return not UNSAFE_CHARS.search(value)


def token(value: str) -> str:
    if not cli_safe(value):
        raise CommandError(f"Valor não representável com segurança na CLI: {value!r}")
    return value if SAFE_TOKEN.match(value) else f'"{value}"'


def element_set_lines(prefix: list, el) -> list:
    """Linhas 'set' para os filhos de el, sob o prefixo (formato config-output-format set)."""
    lines = []
    children = [c for c in el if isinstance(c.tag, str)]
    if not children:
        return [prefix]
    for child in children:
        lines += _lines(prefix, child)
    return lines


def _lines(prefix, el) -> list:
    children = [c for c in el if isinstance(c.tag, str)]
    text = (el.text or "").strip()
    if not children:
        return [prefix + [el.tag, text]] if text else [prefix + [el.tag]]
    if all(c.tag == "member" for c in children):
        return [prefix + [el.tag, "["] + [(c.text or "").strip() for c in children] + ["]"]]
    out = []
    for c in children:
        if c.tag == "entry":
            sub = [x for x in c if isinstance(x.tag, str)]
            name = c.get("name", "")
            if not sub:
                out.append(prefix + [el.tag, name])
            for x in sub:
                out += _lines(prefix + [el.tag, name], x)
        else:
            out += _lines(prefix + [el.tag], c)
    return out


def render(tokens: list) -> str:
    return " ".join(t if t in ("[", "]") else token(t) for t in tokens)


def cli_commands(op: ApiOp) -> list:
    """Linhas de CLI equivalentes à operação; CommandError se não houver forma segura."""
    if op.action == "delete":
        return ["delete " + render(xpath_tokens(op.xpath))]
    el = etree.fromstring(op.element)
    if op.action == "set" and el.tag != "entry":
        return ["set " + render(line) for line in _lines(xpath_tokens(op.xpath), el)]
    if op.action == "set":
        prefix = xpath_tokens(op.xpath) + [el.get("name", "")]
        return ["set " + render(line) for line in element_set_lines(prefix, el)]
    # edit de campo: apaga a lista inteira e recria na ordem do XML final.
    tokens = xpath_tokens(op.xpath)
    lines = ["delete " + render(tokens)]
    lines += ["set " + render(line) for line in _lines(tokens[:-1], el)]
    return lines


def _q(value: str) -> str:
    from panorama_cleanup.inventory import quote
    return quote(value)


# --- arquivos de execução ---------------------------------------------------------

PHASE_FILES = (
    (0, "05-fase0-copias-locais", "Criar cópias locais de grupos de Shared que variam por DG"),
    (1, "10-fase1-criar-shared", "Criar objetos em Shared"),
    (2, "20-fase2-atualizar-referencias", "Atualizar referências em regras e grupos locais"),
    (3, "30-fase3-excluir-copias-locais", "Excluir cópias locais nos Device Groups"),
    (4, "40-fase4-excluir-nao-utilizados", "Excluir objetos não utilizados (exceto tags)"),
    (5, "41-fase4-excluir-tags-nao-utilizadas", "Excluir tags não utilizadas (PENDENTE de decisão)"),
)
SOURCES = {
    "cli_output": "https://docs.paloaltonetworks.com/ngfw/pan-os-cli-quick-start/cli-cheat-sheet-panorama",
    "xmlapi_actions": "https://docs.paloaltonetworks.com/ngfw/api/pan-os-xml-api-request-types-and-actions",
    "xmlapi_config": "https://docs.paloaltonetworks.com/ngfw/api/pan-os-xml-api-request-types-and-actions/configuration-api",
    "xmlapi_commit": "https://docs.paloaltonetworks.com/ngfw/api/pan-os-xml-api-request-types-and-actions/commit",
    "xmlapi_commit_all": "https://docs.paloaltonetworks.com/ngfw/api/pan-os-xml-api-request-types-and-actions/commit-all",
    "xmlapi_auth": "https://docs.paloaltonetworks.com/pan-os/11-1/pan-os-panorama-api/pan-os-api-authentication",
    "scp": "https://docs.paloaltonetworks.com/pan-os/11-1/pan-os-cli-quick-start/use-the-cli/use-secure-copy-to-import-and-export-files/export-a-saved-configuration-from-one-firewall-and-import-it-into-another",
    "load_partial": "https://docs.paloaltonetworks.com/ngfw/pan-os-cli-quick-start/use-the-cli/load-a-partial-configuration",
    "commit_gui": "https://docs.paloaltonetworks.com/panorama/administration/administer-panorama/preview-validate-or-commit-configuration-changes",
    "cli_guide": "PAN-OS CLI Quick Start, Version 11.1 & later (docs/referencias/pan-os-11.1/ngfw-cli.md)",
}
RISK = {
    "CREATE_LOCAL_COPY": "baixo: cópia idêntica; no DG o nome passa a resolver para ela com o mesmo valor",
    "CREATE_SHARED": "baixo: objeto novo em Shared; o local de mesmo nome continua valendo até a fase 3",
    "SET_DESCRIPTION": "baixo: só o texto de descrição do objeto mantido; nenhum valor muda",
    "UPDATE_RULE_REFERENCE": "médio: edita a lista de membros de um campo da regra (mesmo valor efetivo)",
    "UPDATE_OBJECT_REFERENCE": "médio: edita a lista de membros de um grupo local (mesmo valor efetivo)",
    "DELETE_LOCAL_COPY": "baixo: o DG passa a usar o objeto de Shared de valor idêntico",
    "DELETE_UNUSED": "médio: sem referência no backup; uso fora do Panorama não é visível",
}


def file_key(op: ApiOp, inv_types: dict) -> int:
    if op.phase == 4 and inv_types.get(op.xpath) == "tag":
        return 5
    return op.phase


def _write_lf(path: Path, text: str) -> None:
    """Grava texto UTF-8 com quebra de linha LF em qualquer sistema.

    No Windows, a gravação em modo texto converteria "\n" em "\r\n"; o run-xmlapi.sh
    deixaria de funcionar no bash e os arquivos (e seus sha256) mudariam conforme o SO.
    """
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)



def _cli_header_notice(meta) -> list:
    if meta["cli_validated"]:
        return [
            f"# CLI CONFERIDA contra a hierarquia de Panorama {meta['cli_newer_versions'] or meta['cli_version']} do PAN-OS CLI Quick Start",
            f"# (versão de referência >= backup {meta['panos']}; CLAUDE.md §16: compatibilidade presumida, NÃO testada",
            f"# em Panorama {meta['cli_version']}). Prefira a XML API (.tsv); em caso de recusa de comando, pare e use a XML API.",
        ]
    return [
        f"# ATENÇÃO: CLI NÃO VALIDADA PARA PANORAMA {meta['panos']}. As linhas correspondem à",
        f"# hierarquia de Panorama {meta['cli_other_versions'] or '-'} do PAN-OS CLI Quick Start; o guia não",
        f"# traz a hierarquia de Panorama {meta['cli_version']} (cli-syntax-check.csv). Use a XML API (.tsv).",
        f"# Só use este arquivo após confirmar a sintaxe em um Panorama {meta['cli_version']} de laboratório.",
    ]


def _cli_sources_text(meta, s) -> str:
    if meta["cli_validated"]:
        return (f"- **CLI — conferida, compatibilidade presumida**: das {meta['cli_checked']} linhas, "
                f"{meta['cli_in_target']} constam na hierarquia {meta['cli_version']} do {s['cli_guide']} e "
                f"{meta['cli_in_newer']} constam na hierarquia de Panorama {meta['cli_newer_versions'] or '-'} "
                f"(versão de referência superior ao backup; CLAUDE.md §16 permite presumir a compatibilidade). "
                f"**Não foi testada em Panorama {meta['cli_version']}**: um comando documentado só em versão "
                f"superior pode ser recusado. Detalhe em `cli-syntax-check.csv`. A XML API continua sendo a "
                f"forma de implantação homologada.")
    return (f"- **CLI — não validada para Panorama {meta['cli_version']}**: das {meta['cli_checked']} linhas, "
            f"{meta['cli_in_target']} constam na hierarquia {meta['cli_version']} do {s['cli_guide']} e "
            f"{meta['cli_other']} constam apenas na hierarquia de Panorama {meta['cli_other_versions'] or '-'}. "
            f"A seção {meta['cli_version']} desse guia é a hierarquia de firewall e não inclui `device-group` "
            f"nem os objetos de Shared do Panorama. Detalhe em `cli-syntax-check.csv`. Pela regra do projeto, "
            f"comandos de versão inferior à do backup não são presumidos válidos: a CLI só pode ser usada "
            f"depois de confirmada em um Panorama {meta['cli_version']} de laboratório (ver `50-validacao.md`).")


def _cli_validation_need(meta) -> str:
    return "recomendada antes de usar qualquer `.cli`" if meta["cli_validated"] else "obrigatória antes de usar qualquer `.cli`"


def _cli_validation_reason(meta) -> str:
    if meta["cli_validated"]:
        return (f"as linhas foram conferidas contra a hierarquia {meta['cli_newer_versions'] or meta['cli_version']} "
                f"(`cli-syntax-check.csv`), sem teste em Panorama {meta['cli_version']}.")
    return f"o guia não traz a hierarquia de Panorama {meta['cli_version']} (`cli-syntax-check.csv`)."


def write_command_files(out_dir, api_ops, inv_types, meta: dict, guard=None) -> dict:
    """Grava os arquivos de comandos; devolve {nome: caminho} e o índice de comandos.

    guard(path) valida cada destino ANTES da gravação (safety.ensure_writable_target);
    devolve o caminho a gravar. Sem guard (testes unitários), grava direto.
    """
    import csv

    def target(name: str) -> Path:
        path = out_dir / name
        return guard(path) if guard else path

    out_dir.mkdir(parents=True, exist_ok=True)
    groups = {key: [] for key, _, _ in PHASE_FILES}
    for op in api_ops:
        groups[file_key(op, inv_types)].append(op)

    files, index = {}, []
    for key, stem, title in PHASE_FILES:
        ops = groups[key]
        if key in (0, 5) and not ops:
            continue
        tsv = target(f"{stem}.tsv")
        with open(tsv, "w", encoding="utf-8", newline="") as fh:
            fh.write("seq\tphase\taction\txpath\telement\n")
            for op in ops:
                for field in (op.xpath, op.element):
                    if "\t" in field or "\n" in field:
                        raise CommandError(f"Tab ou quebra de linha no seq {op.seq}")
                fh.write(f"{op.seq}\t{op.phase}\t{op.action}\t{op.xpath}\t{op.element}\n")
        files[tsv.name] = tsv

        cli = target(f"{stem}.cli")
        lines = [
            f"# {title}",
            f"# Gerado pelo run {meta['run_id']} a partir do plano {meta['plan_run']}.",
            "# Interface: PAN-OS CLI do Panorama, modo de configuração (entrar com: configure).",
            *_cli_header_notice(meta),
            "# Antes de colar: no modo operacional, 'set cli scripting-mode on' (o guia limita a colagem",
            "# sem scripting mode a ~20 linhas). Cole em blocos e confira a saída de cada bloco.",
            "# 'delete' pela CLI NÃO verifica dependências (guia 11.1, Modify the Configuration):",
            "# execute as fases na ordem e não pule arquivos.",
            "# NÃO contém commit. Operações sem forma segura na CLI estão indicadas: use o .tsv",
            "# correspondente com run-xmlapi.sh.",
            "",
        ]
        for op in ops:
            lines.append(f"# seq {op.seq} | {op.operation} | {op.target} | {op.detail}")
            try:
                commands = cli_commands(op)
                lines += commands
                cli_text = " && ".join(commands)
            except CommandError as exc:
                lines.append(f"# SEM CLI SEGURA ({exc}); usar XML API: {tsv.name} seq {op.seq}")
                cli_text = ""
            lines.append("")
            api_text = f"type=config action={op.action} xpath={op.xpath}" + (
                f" element={op.element}" if op.element else "")
            common = dict(seq=op.seq, phase=op.phase, file=stem, operation=op.operation,
                          target=op.target, purpose=op.detail, risk=RISK[op.operation])
            index.append(dict(common, interface="Panorama XML API",
                              context="HTTPS POST /api/ com X-PAN-KEY (run-xmlapi.sh)",
                              command=api_text,
                              expected_result='resposta status="success"; candidate config alterado',
                              validation=_validation(op)))
            index.append(dict(common, interface="PAN-OS CLI", context="Panorama, modo configure",
                              command=cli_text or "(sem forma segura; usar XML API)",
                              expected_result="comando aceito sem erro; candidate config alterado",
                              validation=_validation(op)))
        _write_lf(cli, "\n".join(lines) + "\n")
        files[cli.name] = cli

    columns = ("seq", "phase", "file", "operation", "interface", "context", "target", "command",
               "purpose", "expected_result", "validation", "risk")
    idx = target("commands-index.csv")
    with open(idx, "w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=columns)
        writer.writeheader()
        writer.writerows(index)
    files[idx.name] = idx

    runner = target("run-xmlapi.sh")
    _write_lf(runner, RUNNER)
    runner.chmod(0o750)
    files[runner.name] = runner

    for name, text in documents(meta, {k: len(v) for k, v in groups.items()}).items():
        path = target(name)
        _write_lf(path, text)
        files[name] = path
    return files


CONFIG_ACTIONS = frozenset({"set", "edit", "delete"})
COMMIT_VERBS = ("commit", "push")


def commit_or_push_lines(files: dict) -> list:
    """Linhas executáveis que fariam commit ou push (devem ser nenhuma).

    .tsv: a ação tem de ser set, edit ou delete (o run-xmlapi.sh fixa type=config).
    .cli: nenhum comando pode começar por commit (inclui commit-all, o push do Panorama) ou push.
    """
    bad = []
    for name, path in files.items():
        if not name.endswith((".cli", ".tsv")):
            continue
        lines = Path(path).read_text(encoding="utf-8").splitlines()
        if name.endswith(".tsv"):
            bad += [f"{name}: {line}" for line in lines[1:]
                    if (line.split("\t") + ["", "", ""])[2] not in CONFIG_ACTIONS]
        else:
            bad += [f"{name}: {line}" for line in lines
                    if line.strip() and not line.lstrip().startswith("#")
                    and line.split()[0].lower().startswith(COMMIT_VERBS)]
    return bad


APPROVAL_FILE, REJECTION_FILE = "APROVADO", "REPROVADO.txt"


def _stage_lf(path: Path, text: str) -> Path:
    """Grava o conteúdo num temporário exclusivo ao lado do destino (é aqui que falta de espaço
    aparece); a publicação depois é só um os.replace."""
    temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        with open(temporary, "x", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
    except BaseException:
        discard_staged(temporary)
        raise
    return temporary


def discard_staged(temporary) -> None:
    if temporary is not None and os.path.lexists(temporary):
        os.unlink(temporary)


def _replace_lf(path: Path, text: str) -> None:
    """Publica o arquivo por substituição atômica no mesmo diretório.

    os.replace troca a entrada do diretório: um link simbólico ou físico plantado com esse nome
    é substituído, nunca seguido (o destino do link, por exemplo o backup, não é tocado).
    """
    temporary = _stage_lf(path, text)
    try:
        os.replace(temporary, path)
    finally:
        discard_staged(temporary)


def approval_text(files: dict, run_id: str) -> str:
    """Conteúdo do APROVADO: sha256 de cada .tsv, no formato do sha256sum."""
    from panorama_cleanup.run_context import sha256_file

    lines = [f"# Geração {run_id} aprovada em todas as verificações bloqueantes.",
             "# O run-xmlapi.sh só envia um .tsv cujo sha256 conste abaixo."]
    lines += [f"{sha256_file(p)}  {name}" for name, p in sorted(files.items())
              if name.endswith(".tsv")]
    return "\n".join(lines) + "\n"


def stage_approval(path: Path, text: str) -> Path:
    """Prepara o APROVADO num temporário, antes de o manifest ser gravado."""
    return _stage_lf(path, text)


def publish_approval(staged: Path, path: Path) -> Path:
    """Publica o marcador exigido pelo run-xmlapi.sh: última operação de uma geração aprovada.

    Só ocorre quando as verificações bloqueantes passaram e relatórios e manifest já foram
    gravados. Formato das linhas de dados igual ao do sha256sum, conferido linha a linha pelo script.
    """
    os.replace(staged, path)
    return path


def write_rejection(out_dir, run_id: str, reasons: list) -> Path | None:
    """Marca uma geração reprovada; o run-xmlapi.sh recusa executar quando ele existe.

    Grava mesmo sobre um diretório parcial (falha no meio da geração). Não passa pela
    guarda de sobrescrita: é o aviso de reprovação e não pode deixar de ser gravado.
    """
    if out_dir is None or not Path(out_dir).is_dir():
        return None
    path = Path(out_dir) / REJECTION_FILE
    approval = Path(out_dir) / APPROVAL_FILE
    if os.path.lexists(approval):
        approval.unlink()
    text = (f"GERAÇÃO {run_id} NÃO APROVADA. NÃO EXECUTE NENHUM ARQUIVO DESTE DIRETÓRIO.\n"
            "O run-xmlapi.sh recusa a execução enquanto este arquivo existir.\n\n"
            "Verificações que falharam:\n" + "".join(f"- {r}\n" for r in reasons))
    _replace_lf(path, text)
    return path


def _validation(op: ApiOp) -> str:
    if op.action == "delete":
        return f"type=config action=get xpath={op.xpath} retorna resultado vazio"
    return f"type=config action=get xpath={op.xpath} retorna o elemento igual ao do .tsv"


RUNNER = r'''#!/usr/bin/env bash
# Executa UM arquivo .tsv de operações da Panorama XML API, em ordem, parando no primeiro erro.
# Altera apenas o candidate config. NÃO faz commit nem push.
#
# Uso:  PANORAMA_HOST=<host> PANORAMA_API_KEY=<chave> ./run-xmlapi.sh <arquivo.tsv>
#       Sem CONFIRM_EXECUTE=yes apenas lista o que seria enviado (nada é enviado).
# TLS:  PANORAMA_CA_CERT=<arquivo.pem> para validar o certificado do Panorama.
#       PANORAMA_INSECURE=yes desativa a validação (curl -k); use só em laboratório.
# Aprovação: só envia se o diretório do .tsv tiver o APROVADO gravado pela ferramenta, com o
#       sha256 deste .tsv, e não tiver REPROVADO.txt (geração que falhou nas verificações).
# Chave: vai num arquivo temporário (-H @arquivo; curl 7.55+), nunca nos argumentos do curl (ps).
set -euo pipefail

[ $# -eq 1 ] || { echo "uso: $0 <arquivo.tsv>" >&2; exit 2; }
FILE=$1
[ -f "$FILE" ] || { echo "arquivo não encontrado: $FILE" >&2; exit 2; }
DIR=$(cd "$(dirname "$FILE")" && pwd)
NAME=$(basename "$FILE")
TOTAL=$(($(wc -l < "$FILE") - 1))

if [ -e "$DIR/REPROVADO.txt" ]; then
  echo "RECUSADO: a geração destes comandos NÃO foi aprovada ($DIR/REPROVADO.txt)." >&2
  echo "Nada foi enviado. Corrija a causa e gere os comandos de novo." >&2
  exit 3
fi
sha256_of() {
  if command -v sha256sum >/dev/null 2>&1; then sha256sum "$1" | cut -d' ' -f1
  elif command -v shasum >/dev/null 2>&1; then shasum -a 256 "$1" | cut -d' ' -f1
  else return 1; fi
}
APPROVED=no
if [ -f "$DIR/APROVADO" ]; then
  SUM=$(sha256_of "$FILE") || { echo "sem sha256sum/shasum para conferir $NAME" >&2; exit 3; }
  if grep -qxF "$SUM  $NAME" "$DIR/APROVADO"; then APPROVED=yes; fi
fi

if [ "${CONFIRM_EXECUTE:-}" != "yes" ]; then
  echo "Conferência (nada será enviado): $FILE com $TOTAL operações"
  tail -n +2 "$FILE" | cut -f1-4 | head -n 20
  echo "..."
  if [ "$APPROVED" = yes ]; then
    echo "Aprovação: $NAME confere com o APROVADO da geração."
  else
    echo "AVISO: $NAME não confere com o APROVADO da geração; a execução será recusada." >&2
  fi
  echo "Para executar: CONFIRM_EXECUTE=yes PANORAMA_HOST=... PANORAMA_API_KEY=... $0 $FILE"
  exit 0
fi

if [ "$APPROVED" != yes ]; then
  echo "RECUSADO: $NAME sem aprovação válida (APROVADO ausente ou sha256 diferente)." >&2
  echo "Nada foi enviado. Use somente arquivos de uma geração aprovada e sem alteração." >&2
  exit 3
fi
: "${PANORAMA_HOST:?defina PANORAMA_HOST}"
: "${PANORAMA_API_KEY:?defina PANORAMA_API_KEY}"
HDR=$(umask 077; mktemp)
trap 'rm -f "$HDR"' EXIT
printf 'X-PAN-KEY: %s\n' "$PANORAMA_API_KEY" > "$HDR"
HDR_ARG=$HDR
if command -v cygpath >/dev/null 2>&1; then HDR_ARG=$(cygpath -w "$HDR"); fi
TLS=()
if [ -n "${PANORAMA_CA_CERT:-}" ]; then
  TLS=(--cacert "$PANORAMA_CA_CERT")
elif [ "${PANORAMA_INSECURE:-}" = "yes" ]; then
  echo "AVISO: validação de certificado desativada (PANORAMA_INSECURE=yes)" >&2
  TLS=(-k)
fi
LOG="${FILE%.tsv}.$(date -u +%Y%m%dT%H%M%SZ).log"
DONE=0

while IFS=$'\t' read -r seq phase action xpath element; do
  args=(--data-urlencode "type=config" --data-urlencode "action=$action" --data-urlencode "xpath=$xpath")
  if [ -n "$element" ]; then
    args+=(--data-urlencode "element=$element")
  fi
  resp=$(curl -sS ${TLS[@]+"${TLS[@]}"} -X POST "https://${PANORAMA_HOST}/api/" \
           -H "@$HDR_ARG" "${args[@]}") || {
    echo "FALHA de comunicação no seq $seq. Execução interrompida; nada foi commitado." >&2
    exit 1
  }
  printf '%s\t%s\t%s\t%s\n' "$seq" "$action" "$xpath" "$resp" >> "$LOG"
  case "$resp" in
    *'status="success"'*) DONE=$((DONE + 1)) ;;
    *) echo "FALHA no seq $seq ($action $xpath): $resp" >&2
       echo "Execução interrompida após $DONE de $TOTAL operações; nada foi commitado." >&2
       echo "Log: $LOG" >&2
       exit 1 ;;
  esac
done < <(tail -n +2 "$FILE")

echo "Concluído: $DONE de $TOTAL operações de $FILE. Log: $LOG. Nenhum commit foi feito."
'''


def hierarchy_note(dg_parents) -> str:
    """Texto sobre a hierarquia dos DGs para o roteiro de push, calculado do backup.

    dg_parents: lista de (DG, pai) com pai "shared", outro DG ou "unknown".
    """
    from panorama_cleanup.xml_reader import SHARED, UNKNOWN

    if not dg_parents:
        return ("   Hierarquia dos DGs não informada nesta geração: confira no Panorama quais DGs têm\n"
                "   DGs filhos e informe cada DG filho explicitamente no push.")
    nested = [(dg, parent) for dg, parent in dg_parents if parent not in (SHARED, UNKNOWN)]
    unknown = [dg for dg, parent in dg_parents if parent == UNKNOWN]
    lines = []
    if not nested and not unknown:
        lines.append("   Neste backup todos os DGs são filhos diretos de Shared.")
    if nested:
        lines.append("   Neste backup há DGs aninhados; o push para o DG pai não inclui os firewalls dos")
        lines.append("   DGs filhos. Informe cada DG explicitamente:")
        lines += [f"   - `{dg}` (filho de `{parent}`)" for dg, parent in nested]
    if unknown:
        lines.append("   Hierarquia DESCONHECIDA no backup (sem readonly/parent-dg confiável) para: "
                     + ", ".join(f"`{dg}`" for dg in unknown)
                     + ". Confira a hierarquia no Panorama antes do push.")
    return "\n".join(lines)


def documents(meta: dict, counts: dict) -> dict:
    s = SOURCES
    dgs = " ".join(meta["device_groups"])
    dg_entries = "".join(f'<entry name="{escape(dg, {chr(34): "&quot;"})}"/>'
                         for dg in meta["device_groups"])
    backup = meta["backup_name"]
    # A tabela sai de PHASE_FILES: todo arquivo de fase gravado (write_command_files pula só
    # as chaves 0 e 5 quando vazias) tem de aparecer no roteiro, na ordem de execução.
    interfaces = {0: "XML API (recomendado) ou CLI", 1: "XML API (recomendado) ou CLI",
                  2: "XML API (recomendado) ou CLI", 3: "XML API ou CLI", 4: "XML API ou CLI",
                  5: "**pendente de decisão**"}
    steps = [("`01-precheck.md`", "conferência do estado do Panorama", "CLI + ferramenta local"),
             ("`02-backup.cli`", "backup", "PAN-OS CLI")]
    for key, stem, _ in PHASE_FILES:
        if key in (0, 5) and not counts.get(key):
            continue
        steps.append((f"`{stem}.tsv` / `.cli`", str(counts.get(key, 0)), interfaces[key]))
    steps += [("`50-validacao.md`", "validação sem commit", "interface web + XML API"),
              ("`60-commit-e-push.md`", "commit e push controlados", "**somente após aprovação**")]
    step_rows = "".join(f"| {i} | {f} | {n} | {itf} |\n" for i, (f, n, itf) in enumerate(steps))
    readme = f"""# Execução da limpeza no Panorama

Gerado pelo run `{meta['run_id']}`. Versão identificada no backup: **PAN-OS {meta['panos']}**
(detail-version {meta['panos_detail']}).

Origem, rastreável por sha256:
- backup original `{meta['input_sha']}`;
- plano `{meta['plan_run']}`;
- conversão `{meta['convert_run']}` (XML `{meta['converted_sha']}`);
- remoção `{meta['cleanup_run']}` (XML final `{meta['final_sha']}`).

**Nada aqui foi executado.** Os arquivos alteram apenas o candidate config; commit e push estão
documentados em `60-commit-e-push.md` e exigem aprovação.

**Aprovação da geração.** Este roteiro é gravado antes das verificações finais. Use os arquivos
somente se o diretório tiver o arquivo `APROVADO` (gravado só quando todas as verificações
bloqueantes passaram, com o sha256 de cada `.tsv`). Se existir `REPROVADO.txt`, a geração falhou:
não execute nada. O `run-xmlapi.sh` confere isso sozinho e recusa enviar um `.tsv` sem aprovação
ou alterado depois da geração. Os `.cli` não têm essa trava: confira o `APROVADO` antes de colar.

## Implantação em produção: importação do XML final (ensaiada no laboratório, não em produção)

O arquivo implantado é o XML final `{meta['final_name']}` (sha256 `{meta['final_sha']}`), gerado e
provado pela ferramenta. **Caminho ensaiado no laboratório (Panorama 11.1), ainda não em produção:**
a carga parcial dos contêineres, o `validate --exported` do candidate e da running exportada depois
do commit (APROVADO, UUIDs idênticos) e o Validate Device Group Push passaram no ensaio, também com
a carga pela CLI (que pergunta `(y or n)` a cada carga). Não foram ensaiados a importação pela
interface web nem o push real. Em produção valem a aprovação, o pré-check B0.2i e o
bloqueio de configuração. A XML API continua sendo o caminho recomendado. Roteiro completo em `70-importacao-xml-final.md`; em resumo:

1. `01-precheck.md` logo antes da janela, inclusive a pré-verificação estrita da importação
   (`compare --import-precheck` = IDÊNTICO).
2. Etapa 8 (`validate`) **APROVADO** para este XML final e conferência do arquivo com
   `{meta['final_name']}.sha256` (gravado pela Etapa 6 ao lado do XML).
3. `02-backup.cli`.
4. Importar o arquivo e carregar **só** os contêineres alterados (`load config partial`), sem commit.
5. Preview Changes e Validate Changes; exportar o candidate e rodar `validate --exported`.
   **Só com APROVADO** seguir. Se reprovar (inclusive por UUID de regra alterado), descartar o
   candidate (Revert Changes): nada chegou aos firewalls.
6. `80-testes-de-politica.cli` (linha de base) e `60-commit-e-push.md`, executados pelo operador.

## Ordem de execução pela XML API (alternativa, por exemplo no laboratório)

| Passo | Arquivo | Operações | Interface |
|---|---|---|---|
{step_rows}| — | `80-testes-de-politica.cli` | testes antes/depois em cada firewall | CLI do firewall (operacional) |

O procedimento completo de homologação, implantação e rollback parte do modelo
`docs/modelo-etapa-09.md` da ferramenta, preenchido com os dados desta execução.

Cada arquivo deve ser executado inteiro e na ordem; o `run-xmlapi.sh` para no primeiro erro.
Pela CLI, ative `set cli scripting-mode on` antes de colar e lembre que `delete` pela CLI não
verifica dependências: a ordem das fases é o que garante que nenhuma referência fica quebrada.
Se algo falhar, não continue: descarte o candidate config e reavalie. O Revert All Changes (interface web)
descarta também alterações pendentes de outros administradores; para desfazer só as alterações do
administrador que executou os comandos, o guia da XML API 11.1 documenta o revert parcial por
administrador e Device Group (PAN-OS and Panorama API Usage Guide 11.1, operational commands):
`type=op&cmd=<revert><config><partial><admin><member>ADMIN</member></admin><device-group><member>DG</member></device-group>`
`<no-template/><no-template-stack/><no-log-collector-group/><no-log-collector/><device-and-network>excluded</device-and-network>`
`</partial></config></revert>`. As alterações em Shared não pertencem a um Device Group: confirme no candidate,
antes de depender desse comando, que o revert parcial também as desfaz.
O detalhe de cada comando (sintaxe, contexto, finalidade, resultado esperado, validação e risco)
está em `commands-index.csv`.

## Importação × XML API

- **Importação (caminho principal em produção):** dispensa acesso à API no Panorama de produção.
  Substitui contêineres inteiros: qualquer alteração feita no Panorama depois do backup nesses
  contêineres é perdida (por isso o `01-precheck.md` é obrigatório). No laboratório (11.1), a carga
  manteve o UUID da running para toda regra de mesmo Device Group, rulebase e nome, e deu UUID
  novo só às regras ausentes da running; a carga do XML final no mesmo Panorama ainda não foi
  ensaiada. O `validate --exported` confere os UUIDs antes do commit.
- **XML API:** altera só o necessário, operação por operação, e foi homologada no laboratório.
- Os XPaths e os elementos vêm literalmente do XML validado. Aplicados em sequência sobre o
  backup, reproduzem exatamente o XML final; isso foi verificado por simulação neste run.
- A atualização de referências usa `action=edit` sobre a lista de membros do campo, o que
  preserva a ordem dos membros. Na CLI, a mesma operação exige apagar e recriar a lista.
- {meta['cli_missing']} operação(ões) não têm forma segura na CLI (valor com caractere fora do
  ASCII, aspas, colchetes, barra invertida ou caractere de controle). Elas aparecem como comentário no `.cli` e devem ser feitas pela XML API.
- A seção `readonly` (IDs internos) é mantida pelo próprio Panorama. Por isso a importação carrega
  só os contêineres alterados (`load config partial`), nunca o XML final inteiro.

## Sintaxe e fontes

- **XML API** (ações set, edit, delete; `type=config`): [Request Types and Actions]({s['xmlapi_actions']}),
  [Configuration (API)]({s['xmlapi_config']}), [Autenticação com X-PAN-KEY]({s['xmlapi_auth']}).
{_cli_sources_text(meta, s)} O guia
  também documenta `set cli config-output-format set`, `set cli scripting-mode on` (necessário para
  colar mais de ~20 linhas) e avisa que `delete` pela CLI não verifica dependências.
- **Por isso a forma de implantação é a XML API**: as ações são genéricas da API e os XPaths e
  elementos saem literalmente do backup PAN-OS {meta['panos']}, ou seja, do esquema do próprio
  Panorama.
- **Backup**: `save config to` e `scp export configuration` ([Secure Copy, PAN-OS 11.1]({s['scp']})).
- **Commit**: [Commit]({s['xmlapi_commit']}), [Commit-All]({s['xmlapi_commit_all']}),
  [Preview, Validate or Commit]({s['commit_gui']}).
- **Alternativa de importação controlada**: [Load a Partial Configuration]({s['load_partial']}).
"""
    precheck = f"""# 0. Pré-verificação (obrigatória)

O plano foi provado sobre o backup `{backup}` (sha256 `{meta['input_sha']}`). A execução só é válida
se o Panorama estiver exatamente nesse estado.

**Bloqueio de configuração obrigatório:** antes da exportação usada na pré-verificação, combine com a equipe um bloqueio de configuração; nenhum outro administrador ou integração altera o Panorama até a decisão de commit (ou o descarte do candidate). Uma alteração feita nesse intervalo seria sobrescrita sem que a pré-verificação a visse.

1. Na interface web, abra **Commit > Preview Changes** e confirme que **não há alterações pendentes**
   no candidate config. Se houver, pare.
2. Exporte a configuração atual (passos do arquivo `02-backup.cli`).
3. Na estação, rode a ferramenta sobre o arquivo exportado, numa pasta de trabalho **nova**
   (`W`), separada da usada no plano aprovado:

```sh
panorama-cleanup --workdir W inventory --input W/input/<exportado>.xml
panorama-cleanup --workdir W analyze   --input W/input/<exportado>.xml --inventory W/output/reports/<run inventory>
panorama-cleanup --workdir W plan      --input W/input/<exportado>.xml --analysis  W/output/reports/<run analyze>
```

   No Windows (PowerShell), os mesmos comandos com caminhos do Windows; ver
   `docs/procedimento-windows-linux.md` da ferramenta.

4. Compare o `plan.json` gerado com o do plano aprovado `{meta['plan_run']}`: a lista `operations`
   deve ser **idêntica**. Se o sha256 do arquivo exportado for igual a `{meta['input_sha']}`, o estado
   é o mesmo. Se for diferente e o plano mudar, **não execute**: os comandos precisam ser regenerados.
5. **Para a importação (obrigatório):** o passo 4 não basta, porque o plano só contém operações
   de objeto e referência. Uma regra alterada depois do backup (ação, zona, perfil) não muda o plano,
   mas a carga substituiria o contêiner e apagaria essa alteração. Rode a pré-verificação estrita,
   que compara cada contêiner a substituir entre o backup e o arquivo exportado agora:

```sh
panorama-cleanup --workdir W compare --input <backup original {backup}> --modified W/input/<exportado>.xml \
  --exported --import-precheck W/output/reports/{meta['run_id']}
```

   Resultado exigido: `PRÉ-VERIFICAÇÃO DA IMPORTAÇÃO: IDÊNTICO` (código de saída 0). Com `DIFERENTE`,
   **não importe**: a lista dos contêineres que mudaram está em `import-precheck.csv`; gere tudo de
   novo a partir do arquivo exportado agora.
6. Confirme que as exclusões da fase 4 não são usadas fora do Panorama (configuração local dos
   firewalls, scripts, integrações). A lista está em `40-fase4-excluir-nao-utilizados.cli`.
"""
    backup_cli = f"""# 1. Backup antes de qualquer alteração
# Fonte: {s['cli_guide']}, "Export a Saved Configuration from One Firewall and Import it into
# Another"; {s['scp']}
# Contexto: CLI do Panorama.

# Modo configure: grava um snapshot nomeado da configuração.
configure
save config to pre-limpeza-shared
exit

# Modo operacional: exporta o snapshot para um servidor SCP (ajuste usuário, host e caminho).
# No guia 11.1, o snapshot salvo como "fw1-config" é exportado como "fw1-config.xml".
scp export configuration from pre-limpeza-shared.xml to <usuario>@<host>:<caminho>

# Resultado esperado: arquivo pre-limpeza-shared.xml no servidor de destino.
# Validação: o arquivo abre como XML e contém <config version="{meta['panos']}">.
# Risco: nenhum (somente leitura da configuração).
"""
    validation = f"""# 7. Validação antes de qualquer commit

1. Na interface web: **Commit > Preview Changes** e **Change Summary**. A quantidade e o tipo de
   alterações devem corresponder a `commands-index.csv`, sem nenhuma regra criada, removida
   ou reordenada.
2. **Commit > Validate Changes** (valida o commit no Panorama sem aplicar) e resolver qualquer erro.
   Equivalente na XML API (aceito por Panorama 11.1 em laboratório; resultado esperado
   "Configuration is valid"):

```
type=op&cmd=<validate><full></full></validate>
```

3. **Validate Device Group Push** para os Device Groups {dgs}.
   Equivalente na XML API (somente validação, sem push), documentado em
   [Commit-All]({s['xmlapi_commit_all']}); `validate-only` recebe `yes` (guia da CLI 11.1:
   `commit-all shared-policy … validate-only <yes|no>`). A forma vazia
   `<validate-only></validate-only>` é recusada pelo Panorama 11.1 ("validate-only is invalid").

```
type=commit&action=all&cmd=<commit-all><shared-policy><validate-only>yes</validate-only><device-group>{dg_entries}</device-group></shared-policy></commit-all>
```

   Os firewalls precisam estar conectados: sem conexão, o resultado de cada firewall é
   `not connected` e a validação não conclui nada.
   O resultado de cada validação é acompanhado por `type=op&cmd=<show><jobs><id>JOB</id></jobs></show>`
   ([Commit]({s['xmlapi_commit']})).
4. Validação de sintaxe da CLI ({_cli_validation_need(meta)}): {_cli_validation_reason(meta)} Carregue o XML final em um
   Panorama {meta['panos']} de laboratório, rode `set cli config-output-format set` (modo
   operacional) e `show` em modo configure, e compare as linhas exibidas com as dos arquivos `.cli`.
5. Exporte o candidate config e rode a Etapa 8 (VALIDATE) da ferramenta comparando-o ao XML final
   validado (sha256 `{meta['final_sha']}`).
"""
    commit = f"""# 8. Commit e push controlados — NÃO EXECUTAR SEM APROVAÇÃO

Nenhum arquivo deste diretório faz commit ou push. Esta seção só documenta o procedimento.

1. Commit somente no Panorama (sem push): interface web **Commit > Commit to Panorama**, ou XML API
   `type=commit&cmd=<commit></commit>` ([Commit]({s['xmlapi_commit']})). Acompanhar o job até
   `FIN`/`OK` com `type=op&cmd=<show><jobs><id>JOB</id></jobs></show>`.
2. Push por Device Group, um de cada vez, começando por um DG piloto. Interface web: **Commit >
   Push to Devices**. Na XML API ([Commit-All]({s['xmlapi_commit_all']})):

```
type=commit&action=all&cmd=<commit-all><shared-policy><device-group><entry name="<DG>"/></device-group></shared-policy></commit-all>
```

   DGs afetados: {dgs}. As alterações em Shared atingem todos os DGs, inclusive os sem objetos locais.
   A documentação avisa que a XML API faz push só para firewalls ligados diretamente ao DG informado.
{hierarchy_note(meta.get("dg_parents"))}
3. Após cada push, no firewall: `show config pushed-shared-policy` ([CLI Cheat Sheet]({s['cli_output']})),
   e conferir regras e objetos afetados (Etapa 9).
"""
    load_partial = f"""# Implantação em produção: importação do XML final

> **ENSAIADO NO LABORATÓRIO (PANORAMA 11.1), AINDA NÃO EM PRODUÇÃO.** No ensaio, a carga parcial dos
> contêineres pela XML API manteve os UUIDs das regras, o `validate --exported` do candidate e da
> running exportada deu APROVADO e o Validate Device Group Push respondeu "Configuration is valid".
> A carga pela CLI também foi ensaiada (22 cargas, mesmo resultado). Não foram ensaiados a
> importação do arquivo pela interface web nem o push real. Em produção, todos os passos de
> validação abaixo, o pré-check do item 1.2 e o bloqueio de configuração continuam obrigatórios.

**Use este roteiro só se a pasta `cli/{meta['run_id']}` tiver o arquivo `APROVADO` e não tiver
`REPROVADO.txt`.** Este documento é gravado antes das verificações finais da geração.

O arquivo implantado é o XML final `{meta['final_name']}`, sha256 `{meta['final_sha']}`
(run `{meta['cleanup_run']}`). Ele substitui, no candidate config, só os contêineres alterados,
pelo comando documentado em [Load a Partial Configuration]({s['load_partial']}). Nada aqui faz
commit ou push: isso é feito pelo operador, depois das validações, conforme `60-commit-e-push.md`.

## 1. Antes da janela

**Bloqueio de configuração obrigatório:** antes da exportação usada na pré-verificação, combine com a equipe um bloqueio de configuração; nenhum outro administrador ou integração altera o Panorama até a decisão de commit (ou o descarte do candidate). Uma alteração feita nesse intervalo seria sobrescrita sem que a pré-verificação a visse.

1. A Etapa 8 (`validate`) da ferramenta deu **APROVADO** para este XML final.
2. `01-precheck.md` executado **logo antes** da janela, **inclusive o passo 5**
   (`compare --import-precheck` com resultado IDÊNTICO). Qualquer alteração feita depois do backup
   nos contêineres abaixo seria apagada pela carga.
3. Integridade do arquivo, na pasta do XML final (o `.sha256` é gravado pela Etapa 6 só quando ela
   aprova o XML):
   - macOS: `shasum -a 256 -c {meta['final_name']}.sha256`
   - Linux / Git Bash: `sha256sum -c {meta['final_name']}.sha256`
   - Windows (PowerShell): `(Get-FileHash {meta['final_name']} -Algorithm SHA256).Hash` deve ser
     `{meta['final_sha']}` (comparação sem diferença de maiúsculas).
   Resultado esperado: `OK`. Qualquer diferença: **pare**; o arquivo não é o validado.
   O `.sha256` ao lado do arquivo detecta corrupção, não troca: confira também que o sha256 do
   arquivo é exatamente `{meta['final_sha']}`, o deste documento e do manifest da Etapa 6.
4. Backup: `02-backup.cli`.

## 2. Importar e carregar (sem commit)

1. Importar o arquivo para o Panorama: interface web, Panorama > Setup > Operations >
   **Import named Panorama configuration snapshot**, ou ([Secure Copy]({s['scp']})):
   `scp import configuration from <usuario>@<host>:<caminho>/{meta['final_name']}`
2. **Não** use Load named configuration snapshot com o arquivo inteiro: ele substituiria toda a
   configuração (gerência, templates, `readonly`), muito além do que a limpeza alterou.
3. Em modo configure, para cada contêiner da lista abaixo, **primeiro os de `shared`, depois os de
   `devices`**:
   `load config partial mode replace from-xpath <from> to-xpath <to> from {meta['final_name']}`
   (from-xpath começa em `shared` ou `devices`; to-xpath começa em `/config`).
   No ensaio, a XML API e a CLI aceitaram o `from-xpath` relativo com `[@name='…']` (sem aspas e
   sem `/config`). **A CLI pergunta `Do you want to continue? (y or n)` a cada carga e recomenda
   commit antes e depois**: responda `y` em cada uma e **não** faça commit entre as cargas (o
   candidate só é commitado depois das validações do item 3). Se o Panorama recusar o comando,
   pare (não edite o XML) e registre a mensagem.
   No laboratório, a carga seção a seção emitiu avisos "Discarding" na validação intermediária
   (regras referindo objetos ainda não carregados); o estado final ficou correto depois de carregar
   todas as seções. Carregue a lista inteira antes de validar.

Contêineres alterados (from-xpath | to-xpath):

""" + "\n".join(f"- `{c[len('/config/'):]}` | `{c}`" for c in import_containers(meta["containers"])) + f"""

## 3. Validar antes de qualquer commit

1. Commit > **Preview Changes** / **Change Summary**: só objetos e referências. **Qualquer**
   diferença em regra além da troca de membros prevista (ação, zona, perfil, regra criada, removida
   ou reordenada) é No-go: descarte o candidate.
2. **Validate Changes** e **Validate Device Group Push** (detalhes em `50-validacao.md`).
3. Exportar o candidate (Panorama > Setup > Operations > **Save named Panorama configuration
   snapshot** e depois **Export named Panorama configuration snapshot**) e rodar
   `validate --exported` da ferramenta contra o XML final (sha256 `{meta['final_sha']}`).
4. **Só com APROVADO** seguir para `80-testes-de-politica.cli` (linha de base) e `60-commit-e-push.md`.
   Com NÃO APROVADO, inclusive por UUID de regra diferente, descarte o candidate
   (Config > **Revert Changes**): nada foi commitado nem enviado aos firewalls.

## Riscos

- Substituição integral dos contêineres listados (inclusive rulebases dos DGs com referências
  atualizadas): alterações posteriores ao backup nesses contêineres são perdidas (item 1.2).
- UUID das regras: no laboratório (11.1), a carga parcial manteve o UUID da running para toda regra
  de mesmo Device Group, rulebase e nome, e deu UUID novo só às regras ausentes da running. A documentação do PAN-OS 11.1 ([Track Rules Within a Rulebase](https://docs.paloaltonetworks.com/pan-os/11-1/pan-os-admin/policy/enumeration-of-rules-within-a-rulebase)) diz que o
  Panorama considera iguais as regras com mesmo nome, rulebase e Device Group ao carregar uma
  configuração, e que na carga de snapshot nomeado pela interface web a opção **Retain Rule UUIDs**
  mantém os UUIDs. O comportamento do `load config partial` pela CLI não está documentado. O
  `validate --exported` acusa UUID diferente antes do commit (item 3.3).
- `readonly` não é tocado pela carga parcial. Ele guarda IDs internos por address-group: grupos novos
  ficam sem ID e os dos grupos excluídos ficam órfãos no XML final (D23). O `validate --exported`
  ignora o `readonly`. No ensaio, depois do commit nenhum address-group ficou sem ID no `readonly`
  (o Panorama atribuiu os IDs dos grupos novos sozinho) e o commit passou sem erro; confirme
  em cada ambiente (Validate Changes, commit e nova exportação).
- Alternativa que altera só o necessário, operação por operação: XML API (`run-xmlapi.sh`), ver
  `00-LEIA-ME.md`.
"""
    return {
        "00-LEIA-ME.md": readme, "01-precheck.md": precheck, "02-backup.cli": backup_cli,
        "50-validacao.md": validation, "60-commit-e-push.md": commit,
        "70-importacao-xml-final.md": load_partial,
    }


def import_containers(containers) -> list:
    """Contêineres para o load config partial: sem os contidos em outro da lista, shared primeiro.

    Carregar um contêiner substitui tudo abaixo dele; repetir um descendente seria redundante.
    Shared vem antes dos Device Groups, cujas regras referenciam objetos de Shared.
    """
    kept = [c for c in containers
            if not any(c != other and c.startswith(other + "/") for other in containers)]
    return sorted(kept, key=lambda c: not c.startswith("/config/shared"))


def changed_containers(api_ops) -> list:
    """Contêineres de objeto ou rulebase tocados (para a alternativa load config partial)."""
    out = []
    for op in api_ops:
        path = op.xpath if op.action == "set" else op.xpath.rsplit("/entry[", 1)[0]
        if op.action == "edit":
            path = op.xpath.split("/rules/entry[")[0] if "/rules/entry[" in op.xpath \
                else op.xpath.rsplit("/entry[", 1)[0]
        if path not in out:
            out.append(path)
    return out
