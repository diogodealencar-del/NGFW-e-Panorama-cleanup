"""Regras de negócio da 0.3.0 (pedido do usuário):

1. objetos sem uso são excluídos;
2. mesmo nome com valor diferente: NOME_DG;
3. local e Shared com mesmo nome e valor: o local sai; a descrição de Shared prevalece e,
   se só o local tiver descrição, ela é copiada para o objeto de Shared;
4. todo o restante vai para Shared, inclusive membros presos a grupos de Shared que
   mudam de valor por Device Group (fase 0: cópia local do grupo);
e, acima de tudo: nenhum IP, porta ou application muda em nenhuma regra.
"""

import copy

from lxml import etree

from panorama_cleanup.localization import plan_with_localization
from panorama_cleanup.naming import conflict_name, valid_name
from panorama_cleanup.planner import (
    CONSOLIDATE, COPY_UPDATE_ACTIONS, KEEP, PENDING, RENAME_MOVE,
)
from panorama_cleanup.report_generator import operation_rows
from panorama_cleanup.rule_equivalence import compare_rules
from panorama_cleanup.shared_converter import apply_plan
from panorama_cleanup.xml_reader import parse_backup
from tests.test_planner import addr, panorama, rule, write  # noqa: F401  (fixture)


def _plan(path):
    original = parse_backup(path)
    lp = plan_with_localization(original)
    return original, lp


def _decision(lp, scope, name, object_type=None):
    for i, r in enumerate(lp.analysis.inventory.records):
        if (r.scope, r.name) == (scope, name) and object_type in (None, r.object_type):
            return lp.plan.decisions[i]
    raise KeyError((scope, name))


def _apply(original, lp, phases=(0, 1, 2, 3)):
    inv = lp.analysis.inventory
    copies = [dict(source_xpath=inv.records[u["source"]].xpath, field=u["field"], old=u["old"],
                   new=u["new"])
              for u in lp.plan.object_updates if lp.plan.decisions[u["source"]].action in COPY_UPDATE_ACTIONS]
    ops = operation_rows(lp.analysis, lp.plan)
    tree = original if 0 in phases else lp.tree
    return apply_plan(tree, ops, copies, phases=phases), ops


def _svc(name, port, proto="tcp"):
    return (f'<entry name="{name}"><protocol><{proto}><port>{port}</port></{proto}>'
            "</protocol></entry>")


# --- regra 2: nome ------------------------------------------------------------------

def test_conflict_name_by_device_group():
    assert conflict_name("SVC-APP-UDP-1494", "Filial_A") == "SVC-APP-UDP-1494_Filial_A"
    assert conflict_name("app.exemplo.com", "Filial_A") == "app.exemplo.com_Filial_A"
    assert conflict_name("389", "Filial_B") == "389_Filial_B"
    assert not valid_name("X:1")


def test_ipv6_conflict_renames_by_dg(write):
    path = write(panorama({
        "DG-A": "<address>" + addr("V6", "2001:db8::1") + "</address>" + rule("RA", "V6"),
    }, shared="<address>" + addr("V6", "2001:db8::2") + "</address>"))
    _, lp = _plan(path)
    d = _decision(lp, "DG-A", "V6")
    assert (d.action, d.new_name) == (RENAME_MOVE, "V6_DG-A")


def test_services_with_different_source_port_get_one_name_per_dg(write):
    other = ('<entry name="U"><protocol><udp><port>9996</port><source-port>9996</source-port>'
             "</udp></protocol></entry>")
    path = write(panorama({
        "DG-A": "<service>" + _svc("U", "9996", "udp") + "</service>",
        "DG-B": "<service>" + other + "</service>",
    }, shared=""))
    original = parse_backup(path)
    for r in original.xpath("//device-group/entry"):
        r.append(etree.fromstring(
            '<post-rulebase><security><rules><entry name="R%s"><service><member>U</member>'
            "</service></entry></rules></security></post-rulebase>" % r.get("name")))
    lp = plan_with_localization(original)
    assert _decision(lp, "DG-A", "U").new_name == "U_DG-A"
    assert _decision(lp, "DG-B", "U").new_name == "U_DG-B"
    result, _ = _apply(original, lp)
    assert compare_rules(original, result.tree).ok


def test_equal_values_in_two_dgs_conflicting_with_shared_get_one_object_each(write):
    path = write(panorama({
        "DG-A": "<address>" + addr("SRV", "10.1.1.1") + "</address>" + rule("RA", "SRV"),
        "DG-B": "<address>" + addr("SRV", "10.1.1.1") + "</address>" + rule("RB", "SRV"),
        "DG-C": rule("RC", "SRV"),
    }, shared="<address>" + addr("SRV", "10.9.9.9") + "</address>"))
    original, lp = _plan(path)
    a, b = _decision(lp, "DG-A", "SRV"), _decision(lp, "DG-B", "SRV")
    assert (a.action, a.new_name) == (RENAME_MOVE, "SRV_DG-A")
    assert (b.action, b.new_name) == (RENAME_MOVE, "SRV_DG-B")
    assert {(u["source_name"], u["new"]) for u in lp.plan.rule_updates} == {
        ("RA", "SRV_DG-A"), ("RB", "SRV_DG-B")}
    result, _ = _apply(original, lp)
    assert compare_rules(original, result.tree).ok
    for name in ("SRV_DG-A", "SRV_DG-B"):
        assert len(result.tree.xpath(f"/config/shared/address/entry[@name='{name}']")) == 1


def test_same_name_and_value_without_conflict_still_becomes_one_object(write):
    path = write(panorama({
        "DG-A": "<address>" + addr("SRV", "10.1.1.1") + "</address>" + rule("RA", "SRV"),
        "DG-B": "<address>" + addr("SRV", "10.1.1.1") + "</address>" + rule("RB", "SRV"),
    }))
    original, lp = _plan(path)
    assert _decision(lp, "DG-B", "SRV").new_name == "SRV"
    assert lp.plan.rule_updates == []


def test_existing_shared_object_with_same_new_name_and_value_is_reused(write):
    path = write(panorama({
        "DG-A": "<address>" + addr("SRV", "10.1.1.1") + "</address>" + rule("RA", "SRV"),
    }, shared="<address>" + addr("SRV", "10.9.9.9") + addr("SRV_DG-A", "10.1.1.1") + "</address>"
              + rule("RS", "SRV_DG-A", rulebase="pre-rulebase")))
    original, lp = _plan(path)
    d = _decision(lp, "DG-A", "SRV")
    assert (d.action, d.new_name) == (CONSOLIDATE, "SRV_DG-A")
    result, _ = _apply(original, lp)
    assert compare_rules(original, result.tree).ok


# --- regra 3: descrição ------------------------------------------------------------

def _addr_desc(name, ip, desc=None):
    d = f"<description>{desc}</description>" if desc is not None else ""
    return f'<entry name="{name}"><ip-netmask>{ip}</ip-netmask>{d}</entry>'


def test_description_copied_only_when_shared_has_none(write):
    path = write(panorama({
        "DG-A": "<address>" + _addr_desc("A", "10.1.1.1", "local A") + _addr_desc("B", "10.1.1.2", "local B")
                + "</address>" + rule("RA", "A", "B"),
    }, shared="<address>" + _addr_desc("A", "10.1.1.1") + _addr_desc("B", "10.1.1.2", "shared B")
              + "</address>" + rule("RS", "A", "B", rulebase="pre-rulebase")))
    original, lp = _plan(path)
    assert _decision(lp, "DG-A", "A").action == CONSOLIDATE
    assert [(x["description"]) for x in lp.plan.descriptions] == ["local A"]
    result, _ = _apply(original, lp)
    t = result.tree
    assert t.xpath("/config/shared/address/entry[@name='A']/description/text()") == ["local A"]
    assert t.xpath("/config/shared/address/entry[@name='B']/description/text()") == ["shared B"]
    assert not t.xpath("//device-group//address/entry")
    assert compare_rules(original, t).ok


def test_unused_local_duplicate_of_kept_shared_object_is_consolidated(write):
    path = write(panorama({
        "DG-A": "<address>" + _addr_desc("A", "10.1.1.1", "só local") + "</address>",
    }, shared="<address>" + _addr_desc("A", "10.1.1.1") + "</address>"
              + rule("RS", "A", rulebase="pre-rulebase")))
    original, lp = _plan(path)
    assert _decision(lp, "shared", "A").action == KEEP
    assert _decision(lp, "DG-A", "A").action == CONSOLIDATE
    result, _ = _apply(original, lp)
    assert result.tree.xpath("/config/shared/address/entry[@name='A']/description/text()") == ["só local"]


# --- fase 0: membro preso a grupo de Shared -------------------------------------------

def _pinned(write):
    # Grupo G de Shared contém X; o DG-A tem X local com outro IP, então nos firewalls do
    # DG-A o G vale 10.1.1.1. DG-B usa o G de Shared (10.9.9.9).
    return write(panorama({
        "DG-A": "<address>" + addr("X", "10.1.1.1") + "</address>" + rule("RA", "G"),
        "DG-B": rule("RB", "G"),
    }, shared="<address>" + addr("X", "10.9.9.9") + "</address>"
              "<address-group><entry name=\"G\"><static><member>X</member></static></entry></address-group>"))


def test_phase0_frees_member_pinned_by_shared_group(write):
    original, lp = _plan(_pinned(write))
    assert lp.pairs == [("address-group", "G", "DG-A")]
    assert (_decision(lp, "DG-A", "X").action, _decision(lp, "DG-A", "X").new_name) == (RENAME_MOVE, "X_DG-A")
    g = _decision(lp, "DG-A", "G")
    assert (g.action, g.new_name) == (RENAME_MOVE, "G_DG-A")
    assert all(v[3] == 0 for v in lp.plan.verification)

    result, ops = _apply(original, lp)
    t = result.tree
    assert not t.xpath("//device-group/entry/address/entry|//device-group/entry/address-group/entry")
    assert t.xpath("/config/shared/address-group/entry[@name='G_DG-A']/static/member/text()") == ["X_DG-A"]
    assert t.xpath("/config/shared/address-group/entry[@name='G']/static/member/text()") == ["X"]
    assert compare_rules(original, t).ok
    assert [o["operation"] for o in ops if o["phase"] == 0] == ["CREATE_LOCAL_COPY"]


def test_phase0_on_original_equals_phases_1_3_on_base(write):
    from panorama_cleanup.policy_comparator import canonical
    original, lp = _plan(_pinned(write))
    full, _ = _apply(original, lp, phases=(0, 1, 2, 3))
    base, _ = _apply(original, lp, phases=(1, 2, 3))
    assert canonical(full.tree.getroot()) == canonical(base.tree.getroot())


def test_phase0_not_used_when_group_is_used_by_shared_rule(write):
    # A regra de Shared usa G em todos os DGs: não há como dar outro nome ao G só no DG-A
    # sem mexer na regra. O X local fica, e nada muda nas regras.
    path = write(panorama({
        "DG-A": "<address>" + addr("X", "10.1.1.1") + "</address>",
        "DG-B": "",
    }, shared="<address>" + addr("X", "10.9.9.9") + "</address>"
              "<address-group><entry name=\"G\"><static><member>X</member></static></entry></address-group>"
              + rule("RS", "G", rulebase="pre-rulebase")))
    original, lp = _plan(path)
    assert lp.pairs == []
    assert _decision(lp, "DG-A", "X").action not in (RENAME_MOVE, CONSOLIDATE)
    result, _ = _apply(original, lp)
    assert compare_rules(original, result.tree).ok



def test_phase0_skips_copy_of_group_unused_in_the_dg(write):
    # G de Shared muda de valor no DG-A (X local), mas nada no DG-A usa G: a cópia local
    # não teria uso. Ela não é criada (antes ia para Shared como G_DG-A, órfã); o X local
    # vai para Shared como X_DG-A e nenhuma regra muda.
    path = write(panorama({
        "DG-A": "<address>" + addr("X", "10.1.1.1") + "</address>" + rule("RA", "X"),
        "DG-B": rule("RB", "G"),
    }, shared="<address>" + addr("X", "10.9.9.9") + "</address>"
              "<address-group><entry name=\"G\"><static><member>X</member></static></entry></address-group>"))
    original, lp = _plan(path)
    assert lp.pairs == []
    assert (_decision(lp, "DG-A", "X").action, _decision(lp, "DG-A", "X").new_name) == (RENAME_MOVE, "X_DG-A")
    assert all(v[3] == 0 for v in lp.plan.verification)
    result, ops = _apply(original, lp)
    t = result.tree
    assert not t.xpath("/config/shared/address-group/entry[@name='G_DG-A']")
    assert t.xpath("/config/shared/address-group/entry[@name='G']/static/member/text()") == ["X"]
    assert compare_rules(original, t).ok
    assert not [o for o in ops if o["phase"] == 0]

# --- verificador independente -----------------------------------------------------------

def test_rule_equivalence_detects_ip_port_and_app_changes(write):
    path = write(panorama({
        "DG-A": "<address>" + addr("X", "10.1.1.1") + "</address>"
                "<service>" + _svc("S", "8080") + "</service>"
                "<post-rulebase><security><rules><entry name=\"R\"><destination><member>X</member>"
                "</destination><service><member>S</member></service><application><member>ssh</member>"
                "</application></entry></rules></security></post-rulebase>",
    }))
    original = parse_backup(path)
    assert compare_rules(original, copy.deepcopy(original)).ok
    for xpath, value in (("//address/entry[@name='X']/ip-netmask", "10.1.1.2"),
                         ("//service/entry[@name='S']//port", "8081"),
                         ("//rules/entry[@name='R']/application/member", "web-browsing")):
        changed = copy.deepcopy(original)
        changed.xpath(xpath)[0].text = value
        r = compare_rules(original, changed)
        assert not r.ok and len(r.differences) == 1


def test_service_differing_only_by_override_is_renamed_and_identical_is_consolidated(write):
    over = ('<entry name="S"><protocol><tcp><port>1494</port><override><no/></override></tcp>'
            "</protocol></entry>")
    path = write(panorama({
        "DG-A": "<service>" + _svc("S", "1494") + "</service>",
        "DG-B": "<service>" + over + "</service>",
    }, shared="<service>" + over + "</service>"))
    original = parse_backup(path)
    for r in original.xpath("//device-group/entry"):
        r.append(etree.fromstring(
            '<post-rulebase><security><rules><entry name="R%s"><service><member>S</member></service>'
            "</entry></rules></security></post-rulebase>" % r.get("name")))
    lp = plan_with_localization(original)
    a, b = _decision(lp, "DG-A", "S"), _decision(lp, "DG-B", "S")
    assert (a.action, a.new_name) == (RENAME_MOVE, "S_DG-A")
    assert (b.action, b.new_name) == (CONSOLIDATE, "S")
    result, _ = _apply(original, lp)
    assert compare_rules(original, result.tree).ok


def test_three_dgs_two_equal_one_different_without_shared_homonym_each_get_own_name(write):
    """CLAUDE.md §5B: sem homônimo em Shared e com divergência entre DGs, um objeto por DG."""
    def dg(name, port):  # o objeto precisa ser usado; sem uso seria apenas candidato a exclusão
        return ("<service>" + _svc("S", port) + "</service><post-rulebase><security><rules>"
                f'<entry name="R{name}"><service><member>S</member></service></entry>'
                "</rules></security></post-rulebase>")
    path = write(panorama({"DG-A": dg("A", "1000"), "DG-B": dg("B", "1000"),
                           "DG-C": dg("C", "2000")}, shared=""))
    original = parse_backup(path)
    lp = plan_with_localization(original)
    for dg in ("DG-A", "DG-B", "DG-C"):
        d = _decision(lp, dg, "S")
        assert (d.action, d.new_name) == (RENAME_MOVE, "S_" + dg)
    result, _ = _apply(original, lp)
    assert compare_rules(original, result.tree).ok
    for dg in ("DG-A", "DG-B", "DG-C"):
        members = result.tree.xpath(
            f"//device-group/entry[@name='{dg}']//rules/entry/service/member/text()")
        assert members == ["S_" + dg]


def _no_orphan_copy(original, lp, name):
    # A cópia não é criada nem vai para Shared; nenhuma regra muda.
    assert lp.pairs == []
    assert all(v[3] == 0 for v in lp.plan.verification)
    result, ops = _apply(original, lp)
    assert not result.tree.xpath(f"/config/shared/address-group/entry[@name='{name}']")
    assert not [o for o in ops if o["phase"] == 0]
    assert compare_rules(original, result.tree).ok


def test_phase0_discards_used_copy_without_redirected_reference(write):
    # O G de Shared muda de valor no DG-A, e o P de Shared (que contém G) é usado: a cópia
    # de G no DG-A conta como usada. Mas no DG-A o nome P resolve para o P local, então
    # nenhuma referência passa a apontar para a cópia; ela iria órfã para Shared (G_DG-A).
    path = write(panorama({
        "DG-A": "<address>" + addr("X", "192.0.2.1") + "</address>"
                '<address-group><entry name="P"><static><member>X</member></static></entry>'
                "</address-group>" + rule("RA", "P"),
        "DG-B": rule("RB", "P"),
    }, shared="<address>" + addr("X", "198.51.100.9") + "</address>"
              '<address-group><entry name="G"><static><member>X</member></static></entry>'
              '<entry name="P"><static><member>G</member></static></entry></address-group>'))
    original, lp = _plan(path)
    assert (_decision(lp, "DG-A", "X").action, _decision(lp, "DG-A", "X").new_name) == (RENAME_MOVE, "X_DG-A")
    _no_orphan_copy(original, lp, "G_DG-A")


def test_phase0_copy_referenced_only_by_object_deleted_as_unused_is_kept(write):
    # Limitação conhecida (issue #17): a cópia de G no DG-A conta como usada (H, do DG pai,
    # é usado no DG-B), e a única referência atualizada para ela vem de U, grupo sem uso do
    # DG-A. A cópia é mantida: sem ela, U mudaria de valor na fase 3. G_DG-A fica sem
    # referência em Shared depois da Etapa 6. A exclusão em cascata também não a resolve:
    # se a cópia ficasse no DG-A para sair na fase 4, a análise de uso (que não separa o
    # contexto de cada DG) a veria alcançada por H e a Etapa 6 a manteria; por isso a
    # cascata é desfeita para ela e fica registrada em cascade_blocked.
    path = write(panorama({
        "DG-P": '<address-group><entry name="H"><static><member>G</member></static></entry>'
                "</address-group>",
        "DG-A": "<address>" + addr("X", "192.0.2.1") + "</address>"
                '<address-group><entry name="U"><static><member>G</member></static></entry>'
                "</address-group>" + rule("RA", "X"),
        "DG-B": rule("RB", "H"),
    }, shared="<address>" + addr("X", "198.51.100.9") + "</address>"
              '<address-group><entry name="G"><static><member>X</member></static></entry></address-group>',
        parents={"DG-A": "DG-P", "DG-B": "DG-P"}))
    original, lp = _plan(path)
    assert lp.pairs == [("address-group", "G", "DG-A")]
    assert (_decision(lp, "DG-A", "X").action, _decision(lp, "DG-A", "X").new_name) == (RENAME_MOVE, "X_DG-A")
    assert _decision(lp, "DG-A", "U").action == "DELETE_UNUSED"
    assert (_decision(lp, "DG-A", "G").action, _decision(lp, "DG-A", "G").new_name) == (RENAME_MOVE, "G_DG-A")
    assert ("DG-A", "address-group", "G") in lp.plan.cascade_blocked
    assert all(v[3] == 0 for v in lp.plan.verification)
    result, _ = _apply(original, lp)
    assert compare_rules(original, result.tree).ok


def test_cascade_unused_converges_in_one_run(write, tmp_path):
    # Padrão real (0.3.13): a cópia GRP do DG-A seria consolidada no GRP de Shared, o que
    # cancelou a exclusão por não uso do GRP de Shared. Depois o membro M do DG-A foi
    # renomeado (M_DG-A), a cópia deixou de poder ser consolidada e foi para Shared como
    # GRP_DG-A, mas o cancelamento ficou: o GRP de Shared sobrava sem uso, e só uma segunda
    # execução da cadeia o excluía. Agora sai no mesmo plano.
    from panorama_cleanup.planner import CASCADE_REASON
    path = write(panorama({
        "DG-A": "<address>" + addr("M", "192.0.2.1") + "</address>"
                '<address-group><entry name="GRP"><static><member>M</member></static></entry>'
                "</address-group>" + rule("RA", "GRP"),
    }, shared="<address>" + addr("M", "198.51.100.9") + "</address>"
              '<address-group><entry name="GRP"><static><member>M</member></static></entry></address-group>'))
    original, lp = _plan(path)
    assert lp.plan.cascade_rounds == 2
    d = _decision(lp, "shared", "GRP", "address-group")
    assert (d.action, d.reason) == ("DELETE_UNUSED", CASCADE_REASON)
    assert _decision(lp, "shared", "M", "address").action == "DELETE_UNUSED"
    assert all(v[3] == 0 for v in lp.plan.verification)
    result, _ = _apply(original, lp, phases=(0, 1, 2, 3, 4))
    assert compare_rules(original, result.tree).ok
    assert sorted(result.tree.xpath("/config/shared/*/entry/@name")) == ["GRP_DG-A", "M_DG-A"]
    # Segunda execução sobre o resultado: nada mais a excluir.
    final = tmp_path / "final.xml"
    final.write_bytes(etree.tostring(result.tree))
    _, lp2 = _plan(final)
    assert not [d for d in lp2.plan.decisions.values() if d.action == "DELETE_UNUSED"]
    assert lp2.plan.cascade_rounds == 1


def test_cascade_blocked_copy_is_reported_as_residual(write):
    # Caso que a cascata não resolve numa execução: R do DG-B (valor diferente do R de
    # Shared) só é referenciado por U, grupo sem uso do DG-B. O plano leva R para Shared
    # como R_DG-B e U sai na fase 4: R_DG-B fica órfão. Excluir R no lugar não é aceito,
    # porque a análise de uso (sem contexto por DG) o vê alcançado pelo grupo S de Shared,
    # usado no DG-C. A cascata é desfeita (cascade_blocked) e a Etapa 6 relata o resíduo.
    from panorama_cleanup.analysis import run_analysis
    from panorama_cleanup.cleanup import residual_unused
    path = write(panorama({
        "DG-B": "<address>" + addr("R", "192.0.2.7") + "</address>"
                '<address-group><entry name="U"><static><member>R</member></static></entry>'
                "</address-group>",
        "DG-C": rule("RC", "S"),
    }, shared="<address>" + addr("R", "198.51.100.7") + "</address>"
              '<address-group><entry name="S"><static><member>R</member></static></entry></address-group>'))
    original, lp = _plan(path)
    assert ("DG-B", "address", "R") in lp.plan.cascade_blocked
    assert all(v[3] == 0 for v in lp.plan.verification)
    result, _ = _apply(original, lp, phases=(0, 1, 2, 3, 4))
    assert compare_rules(original, result.tree).ok
    residual = residual_unused(result.tree, run_analysis(result.tree))
    assert [(r["scope"], r["name"], r["etapa6"]) for r in residual] == [
        ("shared", "R_DG-B", "excluiria")]
