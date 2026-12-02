"""Diferenças nó a nó entre dois elementos XML (somente leitura).

Usado pelo modo COMPARE para detalhar as seções fora de objetos e rulebases que
xml_compare marca como DIFERENTE. Adaptado de panorama_cleanup/comparison.py do PR #2
(source/windows-v0.3.0): mesmo critério de identidade (tag + @name + ocorrência), de
ordem relativa e de listas de <member>.

Critério: compara atributos, texto, ordem relativa e filhos. Ignora espaço em branco de
indentação, salvo com xml:space="preserve". Subárvore adicionada ou removida aparece
inteira numa linha. Não interpreta semântica: só diz onde e o que mudou.
"""

from __future__ import annotations

import json
from collections import Counter

from lxml import etree

from panorama_cleanup.inventory import quote

_SPACE = "{http://www.w3.org/XML/1998/namespace}space"

ADDED, REMOVED = "Adicionado", "Removido"


def markup(node) -> str:
    if node is None:
        return ""
    return etree.tostring(node, encoding="unicode", with_tail=False)


def element_path(node) -> str:
    """XPath legível por nome (tag[@name='x']) do elemento até a raiz."""
    parts = []
    while node is not None:
        name = node.get("name") if isinstance(node.tag, str) else None
        tag = node.tag if isinstance(node.tag, str) else "node()"
        parts.append(tag if name is None else f"{tag}[@name={quote(name)}]")
        node = node.getparent()
    return "/" + "/".join(reversed(parts))


def _identity(children) -> dict:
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


def _text(value, preserve) -> str:
    return value if value and (preserve or value.strip()) else ""


def _line(node):
    return node.sourceline if node is not None else None


def node_changes(a, b, path: str):
    """Gera (tipo, caminho, antes, depois, linha_a, linha_b) entre os elementos a e b."""

    def visit(a, b, path, preserve=False):
        if a is None or b is None:
            yield (ADDED if a is None else REMOVED, path, markup(a), markup(b), _line(a), _line(b))
            return

        def change(kind, loc, before, after):
            return kind, loc, before, after, a.sourceline, b.sourceline

        for key in sorted(set(a.attrib) | set(b.attrib)):
            if a.get(key) != b.get(key):
                yield change("Atributo", f"{path}/@{key}", a.get(key), b.get(key))
        keep = preserve or a.get(_SPACE) == "preserve" or b.get(_SPACE) == "preserve"
        if _text(a.text, keep) != _text(b.text, keep):
            yield change("Texto", path, a.text, b.text)
        if isinstance(a, etree._ProcessingInstruction) and a.target != b.target:
            yield change("Alvo da instrução", path, a.target, b.target)

        left, right = _identity(a), _identity(b)

        def part(key):
            tag, name, n = key
            base = tag if name is None else f"{tag}[@name={quote(name)}]"
            repeated = (tag, name, 2) in left or (tag, name, 2) in right
            return f"{base}[{n}]" if repeated else base

        before = [part(k) for k in left if k in right]
        after = [part(k) for k in right if k in left]
        if before != after:
            yield change("Ordem relativa", path, "\n".join(before), "\n".join(after))

        children = list(a) + list(b)
        if children and all(c.tag == "member" and not c.attrib and not len(c) for c in children):
            va, vb = [c.text or "" for c in a], [c.text or "" for c in b]
            if va != vb:
                yield change("Lista de membros", path, json.dumps(va, ensure_ascii=False),
                             json.dumps(vb, ensure_ascii=False))
            return
        for key in dict.fromkeys((*left, *right)):
            yield from visit(left.get(key), right.get(key), f"{path}/{part(key)}", keep)

    yield from visit(a, b, path)
