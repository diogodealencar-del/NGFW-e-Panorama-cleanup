"""Fase 0: cópia local de grupos de Shared que mudam de valor conforme o Device Group.

Problema: um grupo de Shared (G) com membro X vale outra coisa nos firewalls de um
DG que tem um X local (o nome mais próximo vence, D13). Esse X local não pode ser
renomeado nem movido: G passaria a usar o X de Shared e o IP mudaria nas regras do DG.

Solução (transparente por construção): na fase 0, G ganha uma cópia local idêntica
no DG. No DG, o nome G passa a resolver para a cópia, cujos membros resolvem no mesmo
contexto, com o mesmo valor. A partir daí o planejador trata a cópia como qualquer
objeto local em conflito: ela vai para Shared como G_DG (regras do DG atualizadas) e
o X local fica livre para ir para Shared como X_DG. O G de Shared não muda.

Uma cópia só é mantida se tiver uso no DG, se o planejamento conseguir movê-la
(RENAME_MOVE ou CONSOLIDATE) e se ao menos uma referência for atualizada para ela;
as demais são descartadas e o planejamento é refeito sem elas, até
estabilizar. Assim o XML final nunca contém cópias locais criadas aqui.

Toda a prova de equivalência continua no planejador (effective_model) sobre o XML com
as cópias, e a Etapa 8 compara o XML final com o original verdadeiro (rule_equivalence).
"""

from __future__ import annotations

import copy
from dataclasses import dataclass

from lxml import etree

from panorama_cleanup.analysis import run_analysis
from panorama_cleanup.dependency_analyzer import Resolver
from panorama_cleanup.duplicate_analyzer import NAME_FAMILY
from panorama_cleanup.errors import PanoramaCleanupError
from panorama_cleanup.inventory import quote
from panorama_cleanup.xml_reader import SHARED

LOCALIZABLE_TYPES = ("address-group", "service-group")
KEPT_ACTIONS = ("RENAME_MOVE", "CONSOLIDATE")


class LocalizationError(PanoramaCleanupError):
    """Cópias locais da fase 0 inconsistentes."""


@dataclass
class Localized:
    tree: object          # XML com as cópias locais (base do plano e das fases 1-3)
    analysis: object      # análise sobre esse XML
    plan: object
    pairs: list           # [(tipo, nome, device group)]


def shared_xpath(object_type: str, name: str) -> str:
    return f"/config/shared/{object_type}/entry[@name={quote(name)}]"


def candidate_pairs(an) -> list:
    """(tipo, nome, DG) dos grupos de Shared cujo valor efetivo muda no DG."""
    inv, resolver = an.inventory, Resolver(an.inventory)
    pairs = set()
    for i, contexts in an.duplicates.context_variants.items():
        rec = inv.records[i]
        if rec.scope != SHARED or rec.object_type not in LOCALIZABLE_TYPES:
            continue
        family = NAME_FAMILY[rec.object_type]
        types = {t for t, f in NAME_FAMILY.items() if f == family}
        for dg in contexts:
            if dg == SHARED:
                continue
            resolution, hits = resolver.resolve(rec.name, types, dg)
            if resolution == "resolved" and hits == [i]:
                pairs.add((rec.object_type, rec.name, dg))
    return sorted(pairs)


def localize(tree, pairs: list):
    """Cópia do XML com as cópias locais. O original não é alterado."""
    work = copy.deepcopy(tree)
    for object_type, name, dg in pairs:
        create_local_copy(work, object_type, name, dg)
    return work


def create_local_copy(tree, object_type: str, name: str, dg: str) -> str:
    """Copia shared/<tipo>/entry[name] para o DG; devolve o xpath da cópia."""
    from panorama_cleanup.shared_converter import (
        _append_entry, _child_indent, _indent_of, _reindent,
    )
    from panorama_cleanup.xml_reader import panorama_entry
    found = tree.xpath(shared_xpath(object_type, name))
    if len(found) != 1:
        raise LocalizationError(f"Fase 0: {object_type} {name!r} não encontrado em Shared")
    source = found[0]
    device = panorama_entry(tree.getroot())
    groups = device.xpath("device-group/entry[@name=$n]", n=dg)
    if len(groups) != 1:
        raise LocalizationError(f"Fase 0: Device Group {dg!r} não encontrado")
    container = groups[0].find(object_type)
    if container is None:
        container = etree.SubElement(groups[0], object_type)
    if container.xpath("entry[@name=$n]", n=name):
        raise LocalizationError(f"Fase 0: {dg} já tem {object_type} {name!r}")
    entry = copy.deepcopy(source)
    _reindent(entry, _indent_of(source), _child_indent(container))
    _append_entry(container, entry)
    return tree.getpath(entry)


def _local_copy_key(inv, object_type, name, dg):
    for k, r in enumerate(inv.records):
        if r.scope == dg and r.object_type == object_type and r.name == name:
            return k
    raise LocalizationError(f"Fase 0: cópia {dg}:{object_type}:{name} ausente do inventário")


def _useful(an, plan, key) -> bool:
    """A cópia só fica se o planejamento a move, se ela tem uso no DG e se ao menos uma
    referência (de regra ou de objeto) passa a apontar para ela. Sem uso, ou quando todas
    as referências que a alcançam resolvem para outro objeto no contexto, ela iria para
    Shared como objeto órfão: não é criada.

    Exceção: cópia que só fica sem uso depois das fases 1-3 (sem uso em cascata, issue
    #17). Ela continua necessária até a fase 3 (sem ela, o grupo local que a referencia
    mudaria de valor) e sai na fase 4 junto com quem a referenciava."""
    from panorama_cleanup.planner import CASCADE_REASON, DELETE_UNUSED
    d = plan.decisions[key]
    if d.action == DELETE_UNUSED and d.reason == CASCADE_REASON:
        return True
    if d.action not in KEPT_ACTIONS or an.usage[key].status == "UNUSED":
        return False
    return any(u["target"] == key for u in list(plan.rule_updates) + list(plan.object_updates))


def _localized_plan(original, pairs, cascade, rescued, max_rounds):
    from panorama_cleanup.planner import build_plan
    for _ in range(max_rounds):
        tree = localize(original, pairs) if pairs else original
        an = run_analysis(tree)
        keys = frozenset(_local_copy_key(an.inventory, *p) for p in pairs)
        plan = build_plan(an, forced_rename=keys, cascade_unused=cascade, cascade_used=rescued)
        keep = [p for p in pairs if _useful(an, plan, _local_copy_key(an.inventory, *p))]
        if keep == pairs:
            plan.localizations = [
                {"key": _local_copy_key(an.inventory, *p), "object_type": p[0], "name": p[1],
                 "dg": p[2], "source_xpath": shared_xpath(p[0], p[1])}
                for p in pairs]
            return Localized(tree, an, plan, pairs)
        pairs = keep
    raise LocalizationError(f"Fase 0 não estabilizou em {max_rounds} rodadas")


def unused_after_phases(lp) -> tuple:
    """Reanálise de uso do XML simulado depois das fases 1-3, com a mesma análise da
    Etapa 3: é o que uma segunda execução da cadeia encontraria. Devolve duas coleções de
    identidades (escopo, tipo, nome) do XML base do plano:
    - sem uso (UNUSED) que o plano não exclui;
    - com exclusão por não uso planejada mas alcançadas (a Etapa 6 as manteria)."""
    from panorama_cleanup.planner import DELETE_UNUSED, final_xpath
    from panorama_cleanup.report_generator import operation_rows, reference_update_rows
    from panorama_cleanup.shared_converter import apply_plan
    inv, plan = lp.analysis.inventory, lp.plan
    copies = [r for r in reference_update_rows(lp.analysis, plan)
              if r["applies_to"] == "cópia criada em Shared"]
    expected = apply_plan(lp.tree, operation_rows(lp.analysis, plan), copies,
                          phases=(1, 2, 3)).tree
    after = run_analysis(expected)
    status = {rec.xpath: u.status for rec, u in zip(after.inventory.records, after.usage)}
    unused, reached = set(), set()
    for key, d in plan.decisions.items():
        rec = inv.records[key]
        ident = (rec.scope, rec.object_type, rec.name)
        if d.action == DELETE_UNUSED:
            if status.get(rec.xpath, "UNUSED") != "UNUSED":
                reached.add(ident)
        elif status.get(final_xpath(inv, key, d)) == "UNUSED":
            unused.add(ident)
    return unused, reached


def plan_with_localization(original, max_rounds: int = 20) -> Localized:
    """Plano sobre o XML com as cópias locais úteis; determinístico.

    Converge numa execução só: enquanto houver objeto que fica sem uso depois das fases
    1-3 do plano (e que o planejador aceite excluir), ele entra no plano como exclusão
    por não uso e o plano é refeito. Identidade que o planejador não aceita (decisão
    rebaixada ou não elegível) não é proposta de novo.

    Se a exclusão em cascata deixa o objeto no lugar e a reanálise passa a vê-lo alcançado
    (a análise de uso não separa o contexto de cada DG), a cascata é desfeita para ele:
    volta à decisão original e fica em plan.cascade_blocked, para o relatório."""
    pairs = candidate_pairs(run_analysis(original))
    cascade, rescued, blocked = frozenset(), frozenset(), frozenset()
    for rounds in range(1, max_rounds + 1):
        lp = _localized_plan(original, pairs, cascade, rescued, max_rounds)
        unused, reached = unused_after_phases(lp)
        undo = reached & cascade
        new_unused = unused - cascade - blocked
        new_reached = reached - rescued - cascade
        if not new_unused and not new_reached and not undo:
            lp.plan.cascade_rounds = rounds
            lp.plan.cascade_blocked = sorted(blocked)
            return lp
        blocked = blocked | undo
        cascade = (cascade - undo) | new_unused
        rescued = rescued | new_reached
    raise LocalizationError(f"Exclusão em cascata não convergiu em {max_rounds} rodadas")
