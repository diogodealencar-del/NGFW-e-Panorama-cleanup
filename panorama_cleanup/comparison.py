"""Read-only comparison of arbitrary Panorama XML backups and optional Traffic CSV."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
import ipaddress
import json
import os
from pathlib import Path
import re
import tempfile

from lxml import etree
from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.styles import Font, PatternFill
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.utils import get_column_letter

from panorama_cleanup.inventory import build_inventory, quote
from panorama_cleanup.policy_comparator import canonical, rulebases
# Só leitura do verificador independente: a mesma expansão de IP, porta e application.
from panorama_cleanup.rule_equivalence import ADDRESS_FIELDS, FAMILY, NAT_ADDRESS_PATHS, _Config, _leaves, _members
from panorama_cleanup.dependency_analyzer import check_precedence_setting
from panorama_cleanup.errors import AnalysisError
from panorama_cleanup.traffic_report import rule_uuid, traffic
from panorama_cleanup.xml_reader import parse_backup


def checksum(path):
    # hashlib.file_digest só existe a partir do Python 3.11; o projeto suporta 3.9.
    from panorama_cleanup.run_context import sha256_file
    return sha256_file(Path(path))


def markup(node):
    return "" if node is None else etree.tostring(node, encoding="unicode", with_tail=False)


def signature(node):
    return None if node is None else canonical(node)


def nodes_by_identity(children):
    seen, result = Counter(), {}
    for node in children:
        if isinstance(node, etree._Comment):
            key = ("comment()", None)
        elif isinstance(node, etree._ProcessingInstruction):
            key = ("processing-instruction()", None)
        else:
            key = (node.tag, node.get("name"))
        seen[key] += 1
        result[(*key, seen[key])] = node
    return result


def xml_changes(initial, final):
    def visit(a, b, path, preserve=False):
        if a is None or b is None:
            yield ("Adicionado" if a is None else "Removido", path, markup(a), markup(b),
                   a.sourceline if a is not None else None, b.sourceline if b is not None else None)
            node = b if a is None else a
            if node.tail and (preserve or node.tail.strip()):
                yield ("Texto após nó", path, a.tail if a is not None else "", b.tail if b is not None else "",
                       a.sourceline if a is not None else None, b.sourceline if b is not None else None)
            return

        def change(kind, loc, before, after):
            return kind, loc, before, after, a.sourceline, b.sourceline

        for key in sorted(set(a.attrib) | set(b.attrib)):
            if a.get(key) != b.get(key):
                yield change("Atributo", path + "/@" + key, a.get(key), b.get(key))
        space = "{http://www.w3.org/XML/1998/namespace}space"
        preserve_text = preserve or a.get(space) == "preserve" or b.get(space) == "preserve"

        def text(value, preserve_space):
            return value if value and (preserve_space or value.strip()) else ""

        if text(a.text, preserve_text) != text(b.text, preserve_text):
            yield change("Texto", path, a.text, b.text)
        if text(a.tail, preserve) != text(b.tail, preserve):
            yield change("Texto após nó", path, a.tail, b.tail)
        if isinstance(a, etree._ProcessingInstruction) and a.target != b.target:
            yield change("Alvo da instrução", path, a.target, b.target)
        left, right = nodes_by_identity(a), nodes_by_identity(b)

        def part(key):
            tag, name, occurrence = key
            base = tag if name is None else f"{tag}[@name={quote(name)}]"
            return f"{base}[{occurrence}]" if (tag, name, 2) in left or (tag, name, 2) in right else base

        before = [part(k) for k in left if k in right]
        after = [part(k) for k in right if k in left]
        if before != after:
            yield change("Ordem relativa", path, "\n".join(before), "\n".join(after))

        children = list(a) + list(b)
        if children and all(c.tag == "member" and not c.attrib and not len(c) and not text(c.tail, preserve_text) for c in children):
            values_a, values_b = ([c.text or "" for c in node] for node in (a, b))
            if values_a != values_b:
                yield change("Lista de membros", path, json.dumps(values_a, ensure_ascii=False), json.dumps(values_b, ensure_ascii=False))
            return
        for key in dict.fromkeys((*left, *right)):
            yield from visit(left.get(key), right.get(key), path + "/" + part(key), preserve_text)

    yield from visit(initial.getroot(), final.getroot(), "/config")
    for label, method in (("Prólogo", "getprevious"), ("Epílogo", "getnext")):
        def outside(tree):
            result = []
            node = getattr(tree.getroot(), method)()
            while node is not None:
                result.append(markup(node))
                node = getattr(node, method)()
            return result[::-1] if method == "getprevious" else result
        a, b = outside(initial), outside(final)
        if a != b:
            yield ("Nós externos à raiz", label, "\n".join(a), "\n".join(b), None, None)


@dataclass(frozen=True)
class Rule:
    scope: str
    base: str
    xpath: str
    position: int
    element: etree._Element

    @property
    def name(self):
        return self.element.get("name", "")


def rules(tree):
    return [Rule(scope, base, xpath, i, el) for (scope, base), rows in rulebases(tree).items()
            for i, (xpath, el) in enumerate(rows, 1)]


def rule_pairs(initial, final):
    a, b = rules(initial), rules(final)
    # Pair unique UUIDs first, including renamed/moved rules. Unpaired rules use
    # a unique XPath so replacing the UUID at a stable path remains visible.
    def unique(rows, key):
        counts = Counter(map(key, rows))
        return {key(r): r for r in rows if key(r) and counts[key(r)] == 1}

    uid = lambda r: rule_uuid(r.element.get("uuid", ""))
    by_id_a, by_id_b = unique(a, uid), unique(b, uid)
    matched = {id(r): by_id_b[key] for key, r in by_id_a.items() if key in by_id_b}
    matched_b = {id(r) for r in matched.values()}
    xpath = lambda r: r.xpath
    by_path_a = unique([r for r in a if id(r) not in matched], xpath)
    by_path_b = unique([r for r in b if id(r) not in matched_b], xpath)
    for path, rule in by_path_a.items():
        if path in by_path_b:
            matched[id(rule)] = by_path_b[path]
            matched_b.add(id(by_path_b[path]))

    old_order, new_order = {}, {}
    for old in a:
        new = matched.get(id(old))
        if new is not None and (old.scope, old.base) == (new.scope, new.base):
            key = old.scope, old.base
            old_order.setdefault(key, []).append(old)
            new_order.setdefault(key, []).append(old)
    moved = set()
    for key, old in old_order.items():
        new = sorted(new_order[key], key=lambda r: matched[id(r)].position)
        moved.update(id(r) for r, other in zip(old, new) if r is not other)

    result = []
    for old in a:
        new = matched.get(id(old))
        status = []
        if new is None:
            status.append("Removida")
        else:
            if (old.scope, old.base) != (new.scope, new.base):
                status.append("Movida")
            if id(old) in moved:
                status.append("Reordenada")
            if signature(old.element) != signature(new.element):
                status.append("Alterada")
        result.append((old, new, ", ".join(status) or "Igual"))
    result.extend((None, new, "Adicionada") for new in b if id(new) not in matched_b)
    return result


def rule_fields(pairs):
    for i, (old, new, status) in enumerate(pairs, 1):
        if status == "Igual":
            continue
        if old is None or new is None:
            yield i, "Regra inteira", markup(old.element) if old else "", markup(new.element) if new else ""
            continue
        a, b = old.element, new.element
        for key in sorted(set(a.attrib) | set(b.attrib)):
            if a.get(key) != b.get(key):
                yield i, "@" + key, a.get(key), b.get(key)
        if (old.scope, old.base) != (new.scope, new.base):
            yield i, "Escopo / rulebase", f"{old.scope} / {old.base}", f"{new.scope} / {new.base}"
        if "Reordenada" in status:
            yield i, "Posição", old.position, new.position
        for field in dict.fromkeys(c.tag for c in (*a, *b) if isinstance(c.tag, str)):
            x, y = a.findall(field), b.findall(field)
            if list(map(signature, x)) != list(map(signature, y)):
                yield i, field, "\n".join(map(markup, x)), "\n".join(map(markup, y))


def object_changes(initial, final):
    def inventory(tree):
        inv = build_inventory(tree)
        return {r.xpath: (r, e) for r, e in zip(inv.records, inv.elements)}
    a, b = inventory(initial), inventory(final)
    for path in sorted(a.keys() | b.keys()):
        rec_a, old = a.get(path, (None, None))
        rec_b, new = b.get(path, (None, None))
        if signature(old) == signature(new):
            continue
        record = rec_b or rec_a
        action = "Adicionado" if old is None else "Removido" if new is None else "Alterado"
        yield record.scope, record.object_type, record.name, action, path, markup(old), markup(new)


def _contexts(config, scope):
    found = [dg for dg in config.dgs if scope == "shared" or scope in config.chain(dg)]
    return found or [scope]


PREDEFINED_SERVICES = {"any", "application-default", "service-http", "service-https"}


def _is_address_literal(value):
    """any, IP/rede, range de IPs ou código de país (região predefinida)."""
    if value == "any" or re.fullmatch(r"[A-Z]{2}", value):
        return True
    try:
        for part in value.split("-") if value.count("-") == 1 else [value]:
            ipaddress.ip_network(part, strict=False)
        return True
    except ValueError:
        return False


def _unresolved(config, rule, context):
    """Referências cujo valor a expansão não conhece: não podem ser dadas como iguais."""
    problems = set()
    for path in (*ADDRESS_FIELDS, *NAT_ADDRESS_PATHS):
        for name in _members(rule, path):
            for kind, value in config.addresses(name, context):
                if kind == "literal" and not _is_address_literal(value):
                    problems.add(f"{path}: {value} sem definição de address (EDL, região ou referência ausente)")
                elif kind in ("cycle", "dynamic-empty", "address-sem-valor"):
                    problems.add(f"{path}: {name} ({kind})")
    for name in _members(rule, "service"):
        for item in config.services(name, context):
            if item[0] == "literal" and item[1] not in PREDEFINED_SERVICES:
                problems.add(f"service: {item[1]} sem definição")
            elif item[0] == "cycle":
                problems.add(f"service: {name} (ciclo)")
    for name in _members(rule, "application"):
        if any(item[0] == "cycle" for item in config.applications(name, context)):
            problems.add(f"application: {name} (ciclo)")
    return problems


def _dynamic_filters(config, rule, context):
    """Por campo, os filtros dos grupos dinâmicos alcançados pela regra, também dentro de estáticos."""
    out = {}
    for path in (*ADDRESS_FIELDS, *NAT_ADDRESS_PATHS):
        found, seen, queue = set(), set(), list(_members(rule, path))
        while queue:
            kind, element = config.lookup(queue.pop(), FAMILY["address"], context)
            if kind != "address-group" or id(element) in seen:
                continue
            seen.add(id(element))
            if element.find("dynamic") is not None:
                found.add(" ".join((element.findtext("dynamic/filter") or "").split()))
            else:
                queue.extend((m.text or "").strip() for m in element.findall("static/member"))
        if found:
            out[path] = found
    return out


def _chain_known(config, context):
    return not set(config.chain(context)[:-1]) - set(config.parent) - {"shared"}


def effective_changes(initial, final, pairs):
    """Por regra pareada: o que mudou no valor de IP, porta e application e o que não foi provado.

    Devolve {número: (marcas, texto)}. Marcas: "valores", "contextos", "não verificado";
    conjunto vazio significa sem diferença e tudo verificado. "valores" só marca diferença
    obtida com resolução válida: com precedência de ancestrais ou hierarquia desconhecida no
    contexto, a diferença é descrita como aparente dentro de "não verificado".
    """
    a, b = _Config(initial), _Config(final)
    general, precedence = [], False
    if any(set(c.dgs) - set(c.parent) for c in (a, b)):
        general.append("hierarquia de Device Groups incompleta em readonly")
    for tree in (initial, final):
        try:
            check_precedence_setting(tree)
        except AnalysisError:
            precedence = True
            general.append("precedência de objetos ancestrais configurada, não suportada")
            break
    result = {}
    for number, (old, new, _) in enumerate(pairs, 1):
        if old is None or new is None:
            continue
        before, after = set(_contexts(a, old.scope)), set(_contexts(b, new.scope))
        fields, apparent, unknown = Counter(), Counter(), set(general)
        for context in sorted(before & after):
            try:
                x, y = _leaves(a, old.element, context), _leaves(b, new.element, context)
                proven = not precedence and _chain_known(a, context) and _chain_known(b, context)
                (fields if proven else apparent).update(f for f in set(x) | set(y) if x.get(f) != y.get(f))
                unknown |= _unresolved(a, old.element, context) | _unresolved(b, new.element, context)
                i, f = _dynamic_filters(a, old.element, context), _dynamic_filters(b, new.element, context)
                unknown |= {f"{path}: filtro de grupo dinâmico mudou; membros registrados em execução não estão no XML"
                            for path in set(i) | set(f) if i.get(path) != f.get(path)}
            except Exception as exc:  # só este contexto fica sem prova; os demais continuam valendo
                unknown.add(f"falha na expansão em {context}: {type(exc).__name__}: {exc}")
        unknown |= {f"{name}: diferença aparente em {count} contexto(s), não comprovada"
                    for name, count in apparent.items()}
        flags, parts = set(), []
        if fields:
            flags.add("valores")
            parts.append("Mudaram: " + "; ".join(f"{n} ({c} contexto(s))" for n, c in sorted(fields.items())))
        if before != after:
            flags.add("contextos")
            parts.append("Device Groups onde a regra vale: saíram "
                         f"{sorted(before - after)}, entraram {sorted(after - before)}")
        if unknown:
            flags.add("não verificado")
            parts.append("Não verificado: " + "; ".join(sorted(unknown)))
        result[number] = flags, ". ".join(parts) or "Sem diferença em IP, porta e application"
    return result


def _target_allows(rule, serial, vsys):
    """Filtro de destino (target) da regra: True, False ou None quando o XML não decide."""
    target = rule.find("target")
    if target is None:
        return True
    if any(isinstance(c.tag, str) and c.tag not in ("negate", "devices") and (len(c) or (c.text or "").strip())
           for c in target):
        return None  # por tag ou forma não reconhecida
    negate = (target.findtext("negate") or "").strip()
    if negate not in ("", "yes", "no") or any(
            not e.get("name") for path in ("devices/entry", "devices/entry/vsys/entry") for e in target.findall(path)):
        return None  # incompleto: não serve de prova
    devices = target.findall("devices/entry")
    if not devices:
        return True
    matched = False
    for device in devices:
        if device.get("name") != serial:
            continue
        listed = {v.get("name") for v in device.findall("vsys/entry")}
        if listed and not vsys:
            return None
        matched = not listed or vsys in listed
    return matched != (negate == "yes")


def _applies(config, groups, rule, serial, vsys):
    """Num XML: "sim", "sim, sem conferência completa", "não" (comprovado) ou "sem dados"."""
    allowed = _target_allows(rule.element, serial, vsys)
    if allowed is False:
        return "não"
    if vsys and (listed := {dg for dg, names in groups.items() if vsys in names}):
        candidates, exact = listed, True
    elif vsys:
        # Só um DG sem vsys informado pode receber este vsys; todos informando outros o excluem.
        candidates = {dg for dg, names in groups.items() if not names}
        if not candidates:
            return "não"
        exact = len(groups) == 1
    else:
        candidates, exact = set(groups), len(groups) == 1 and not any(groups.values())
    unknown = False
    for dg in candidates:
        if rule.scope in config.chain(dg):
            return "sim" if exact and allowed else "sim, sem conferência completa"
        unknown = unknown or not _chain_known(config, dg)
    return "sem dados" if unknown else "não"


def device_checker(initial, final, pairs):
    """Confere se a regra com o nome do log vale no firewall (e vsys), nos XMLs que têm esse nome.

    check(regra, serial, nome, vsys) devolve (motivo da recusa, conferido). Só recusa quando todos
    os XMLs com o nome comprovam que a regra não vale ali; falta de dado não recusa.
    """
    sides = []
    for tree in (initial, final):
        config = _Config(tree)
        serials = {}
        for dg, element in config.dgs.items():
            for device in element.findall("devices/entry"):
                names = {v.get("name") for v in device.findall("vsys/entry")}
                serials.setdefault(device.get("name"), {})[dg] = names
        sides.append((config, serials))

    @lru_cache(maxsize=65536)  # o CSV repete muito a mesma combinação
    def check(number, serial, name, vsys):
        if not serial:
            return "", False
        # Só o identificador (vsysN) prova ou exclui; rótulo ou marcador de ausência não é comparável.
        vsys = vsys.lower() if re.fullmatch(r"vsys\d+", vsys, re.IGNORECASE) else ""
        named = [(config, serials, rule) for (config, serials), rule in zip(sides, pairs[number - 1][:2])
                 if rule is not None and rule.name == name]
        verdicts = {"não" if _target_allows(rule.element, serial, vsys) is False
                    else _applies(config, serials[serial], rule, serial, vsys) if serial in serials
                    else "sem dados" for config, serials, rule in named}
        if not verdicts or verdicts == {"não"}:
            return "Regra não se aplica ao firewall", True
        if (any(serials for _, serials in sides) and not any(serial in serials for _, serials in sides)
                and all(serials for _, serials, _ in named)):
            return "Firewall fora do inventário", True
        if "sim" in verdicts:
            return "", verdicts == {"sim"}  # conferência completa só com todos os XMLs confirmando
        return "", False

    return check


class Report:
    def __init__(self):
        self.book = Workbook(write_only=True)
        self.long_text = []

    def add(self, title, headers, rows):
        # Excel has a fixed row limit. Continue in another tab instead of truncating.
        page = 1
        ws, row_no = None, 0

        def append(values, heading=False):
            cells = []
            for index, value in enumerate(values, 1):
                if isinstance(value, str):
                    value = ILLEGAL_CHARACTERS_RE.sub(lambda m: f"\\u{ord(m[0]):04x}", value)
                    if len(value) > 15000:
                        ref = f"{ws.title}!{get_column_letter(index)}{row_no}"
                        self.long_text.extend((ref, n // 15000 + 1, value[n:n + 15000])
                                              for n in range(0, len(value), 15000))
                        value = f"Consulte Texto longo, referência {ref}"
                cell = WriteOnlyCell(ws, value=value)
                if isinstance(value, str):
                    cell.data_type = "s"  # Treat values from XML/CSV as data, including leading '='.
                if heading:
                    cell.fill = PatternFill("solid", fgColor="243F58")
                    cell.font = Font(color="FFFFFF", bold=True)
                cells.append(cell)
            ws.append(cells)

        def start_tab():
            nonlocal ws, row_no
            ws = self.book.create_sheet(title if page == 1 else f"{title} {page}")
            ws.freeze_panes = "A2"
            for index, name in enumerate(headers, 1):
                ws.column_dimensions[get_column_letter(index)].width = min(66, max(20, len(name) + 5))
            row_no = 1
            append(headers, heading=True)

        start_tab()
        for row in rows:
            if row_no == 1048576:
                ws.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{row_no}"
                page += 1
                start_tab()
            row_no += 1
            append(row)
        ws.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{row_no}"


def compare_report(initial: Path, final: Path, output: Path, traffic_csv: Path | None = None):
    sources = [initial.resolve(), final.resolve()] + ([traffic_csv.resolve()] if traffic_csv else [])
    initial, final = sources[:2]
    traffic_csv = sources[2] if len(sources) > 2 else None
    output = output.resolve()
    if output.suffix.casefold() != ".xlsx" or output in sources:
        raise ValueError("Escolha um arquivo .xlsx de destino separado dos arquivos de entrada.")
    if output.exists() and any(output.samefile(source) for source in sources):
        raise ValueError("O destino aponta para um arquivo de entrada.")
    hashes = [checksum(path) for path in sources]
    original, modified = parse_backup(initial), parse_backup(final)
    differences = list(xml_changes(original, modified))
    objects = list(object_changes(original, modified))
    pairs = rule_pairs(original, modified)
    fields = list(rule_fields(pairs))
    changed = {i for i, (_, _, status) in enumerate(pairs, 1) if status != "Igual"}
    effects = effective_changes(original, modified, pairs)
    hidden = {i for i, (flags, _) in effects.items() if "valores" in flags and i not in changed}
    rescoped = {i for i, (flags, _) in effects.items() if "contextos" in flags and i not in changed}
    unverified = {i for i, (flags, _) in effects.items() if "não verificado" in flags}
    report = Report()
    summary = [
        ("XML inicial", initial.name), ("SHA-256 inicial", hashes[0]),
        ("XML final", final.name), ("SHA-256 final", hashes[1]),
        ("Diferenças de XML", len(differences)), ("Regras com mudanças", len(changed)),
        ("Linhas de campos de regras", len(fields)),
        ("Regras iguais no XML com valores efetivos diferentes", len(hidden)),
        ("Regras iguais no XML com Device Groups diferentes", len(rescoped)),
        ("Regras com valores efetivos não verificados (total ou em parte)", len(unverified)),
        ("Critério de valores efetivos", "Expande somente IP, porta e application em cada Device Group (e compara negate, tradução de NAT e next-hop de PBF). Applications sem definição no XML são tratadas como App-IDs predefinidas; grupos dinâmicos usam só as tags do XML, e filtro alterado conta como não verificado. EDL, regiões customizadas e referências ausentes contam como não verificadas; com precedência de ancestrais ou hierarquia desconhecida, a diferença é aparente e não entra na contagem de mudanças. Applications customizadas são comparadas pela definição: a troca entre duas de definição idêntica não aparece. Não cobre profiles, tags, schedules, categorias de URL nem a lista de firewalls dos Device Groups."),
        ("Objetos adicionados", sum(r[3] == "Adicionado" for r in objects)),
        ("Objetos removidos", sum(r[3] == "Removido" for r in objects)),
        ("Objetos alterados", sum(r[3] == "Alterado" for r in objects)),
        ("Critério XML", "Compara nós, conteúdo, atributos e ordem. Ignora indentação de formatação. Subárvores novas ou removidas aparecem completas."),
        ("Critério de regras", "UUID único ou XPath único. As posições relativas consideram as regras presentes nos dois XMLs."),
        ("Escopo da aba Regras", "Políticas pre e post de Shared e Device Groups. Alterações em outras partes do XML aparecem em Mudanças XML."),
        ("Escopo", "Comparação offline de configuração. Mudança de referência ou conteúdo não simula o encaminhamento ou o resultado de um commit."),
    ]
    rule_stats, intervals, inferred = {}, {}, set()
    if traffic_csv:
        stats, rule_stats, flows, unlinked, intervals, coverage = traffic(
            traffic_csv, pairs, device_checker(original, modified, pairs))
        inferred = {i for i, stat in rule_stats.items() if stat["Nome único"]}
        summary += [("CSV de tráfego", traffic_csv.name), ("SHA-256 CSV", hashes[2]),
                    ("Primeiro horário legível", coverage[0] or "Indisponível"),
                    ("Último horário legível", coverage[1] or "Indisponível"),
                    ("Regras alteradas com tráfego observado", len(changed & rule_stats.keys())),
                    ("Dessas, com linhas vinculadas só pelo nome (inferido)", len(changed & inferred)),
                    ("Regras iguais no XML, valores diferentes, com linhas só pelo nome", len(hidden & inferred)),
                    ("Regras iguais no XML, valores efetivos diferentes, com tráfego", len(hidden & rule_stats.keys())),
                    ("Critério de vínculo", "Somente Security. UUID quando informado; na ausência, DG + nome ou nome único. O vínculo só por nome é inferido: serial, vsys e filtro de destino da regra, quando presentes e suficientes, são conferidos com os Device Groups (ver a contagem sem conferência), mas uma regra local do firewall com o mesmo nome não é distinguível."),
                    ("Sessões identificáveis", "Chave por regra: serial, vsys, ID e horário de início. Repeat Count não é somado como sessões."),
                    ("Cobertura", "O CSV representa o período e filtros exportados. Sem registro vinculado não comprova ausência de uso.")]
        summary += list(stats.items())
    else:
        summary.append(("CSV de tráfego", "Não informado"))
    report.add("Resumo", ("Indicador", "Resultado"), summary)
    report.add("Mudanças XML", ("Tipo", "Caminho XML", "Antes", "Depois", "Linha inicial", "Linha final"), differences)
    report.add("Objetos", ("Escopo", "Tipo", "Objeto", "Mudança", "XPath", "XML inicial", "XML final"), objects)
    stat_keys = ("Linhas", "Allow", "Deny", "Drop", "Outras", "Sessões identificáveis", "Linhas sem chave de sessão", "UUID", "DG + nome", "Nome único")

    def rule_rows():
        for i, (old, new, status) in enumerate(pairs, 1):
            r = new or old
            stat = rule_stats.get(i, {})
            visible = "CSV não informado" if not traffic_csv else "Fora do vínculo Traffic" if r.base.rsplit("/", 1)[-1] != "security" else ("Observado" if i not in inferred else "Observado (inferido pelo nome)" if stat["Nome único"] == stat["Linhas"] else "Observado (parte inferida pelo nome)") if stat else "Sem registro vinculado"
            yield (i, r.scope, r.base, old.name if old else "", new.name if new else "",
                   old.element.get("uuid", "") if old else "", new.element.get("uuid", "") if new else "",
                   status, old.position if old else None, new.position if new else None,
                   old.xpath if old else "", new.xpath if new else "", visible,
                   *(stat.get(k, 0) if traffic_csv and visible != "Fora do vínculo Traffic" else None for k in stat_keys),
                   *intervals.get(i, ("", "")), effects.get(i, ("", ""))[1])

    report.add("Regras", ("ID", "Escopo", "Rulebase", "Regra inicial", "Regra final", "UUID inicial", "UUID final", "Mudança no XML",
                          "Posição inicial", "Posição final", "XPath inicial", "XPath final", "Tráfego", *stat_keys,
                          "Primeiro horário", "Último horário", "Valores efetivos"), rule_rows())
    report.add("Campos de regras", ("ID da regra", "Campo", "Antes", "Depois"), fields)
    if traffic_csv:
        report.add("Fluxos observados", ("ID da regra", "Regra", "Mudança na regra", "Ação", "Zona origem", "Origem", "Zona destino", "Destino", "Aplicação", "Protocolo", "Porta destino", "Vínculo", "Linhas"),
                   ((key[0], (pairs[key[0] - 1][1] or pairs[key[0] - 1][0]).name,
                     pairs[key[0] - 1][2] + ("; valores efetivos mudaram" if key[0] in hidden else ""), key[1], *key[3:], key[2], count)
                    for key, count in flows.most_common()))
        report.add("Logs sem vínculo", ("Motivo", "Regra no log", "UUID", "DG no log", "Linhas"),
                   ((*key, count) for key, count in unlinked.most_common()))
    if report.long_text:
        report.add("Texto longo", ("Referência", "Parte", "Conteúdo"), list(report.long_text))
    with tempfile.NamedTemporaryFile(dir=output.parent, suffix=".xlsx", delete=False) as staging:
        temporary = Path(staging.name)
    try:
        report.book.save(temporary)
        if [checksum(path) for path in sources] != hashes:
            raise ValueError("Um arquivo de entrada mudou durante a análise. Execute a comparação novamente.")
        os.replace(temporary, output)
    finally:
        temporary.unlink(missing_ok=True)
    return {"xml_differences": len(differences), "rules_changed": len(changed),
            "rules_effect_changed": len(hidden), "rules_scope_changed": len(rescoped),
            "rules_not_verified": len(unverified),
            "inferred_rules_with_traffic": len(changed & inferred) if traffic_csv else None,
            "changed_rules_with_traffic": len(changed & rule_stats.keys()) if traffic_csv else None}
