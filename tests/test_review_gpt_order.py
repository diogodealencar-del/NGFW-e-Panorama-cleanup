"""Revisão GPT de 05/12/2026: ordem de criação dos grupos, convergência do plano e
filtro dinâmico duplicado ou com conteúdo além de texto."""

import json

import pytest

from panorama_cleanup.analysis import run_analysis
from panorama_cleanup.cli import EXIT_OK, main
from panorama_cleanup.errors import AnalysisError
from panorama_cleanup.planner import (
    CONSOLIDATE, MOVE, PENDING, build_plan, operation_sequence,
)
from panorama_cleanup.xml_reader import parse_backup


def addr(name, ip):
    return f'<entry name="{name}"><ip-netmask>{ip}</ip-netmask></entry>'


def group(name, *members):
    body = "".join(f"<member>{m}</member>" for m in members)
    return f'<entry name="{name}"><static>{body}</static></entry>'


def rule(name, destination, rulebase="post-rulebase"):
    return (f'<{rulebase}><security><rules><entry name="{name}"><destination>'
            f"<member>{destination}</member></destination></entry></rules></security></{rulebase}>")


def write(tmp_path, dgs, shared="", parents=None):
    groups = "".join(f'<entry name="{n}">{body}</entry>' for n, body in dgs.items())
    readonly = "".join(
        f'<entry name="{n}"><id>{10 + i}</id>'
        + (f"<parent-dg>{parents[n]}</parent-dg>" if n in (parents or {}) else "") + "</entry>"
        for i, n in enumerate(dgs))
    path = tmp_path / "b.xml"
    path.write_text(
        '<config version="11.1.0"><devices><entry name="localhost.localdomain">'
        f"<device-group>{groups}</device-group></entry></devices><readonly><devices>"
        f'<entry name="localhost.localdomain"><device-group>{readonly}</device-group></entry>'
        f"</devices></readonly><shared>{shared}</shared></config>", encoding="utf-8")
    return path


def planned(path):
    an = run_analysis(parse_backup(path))
    return an, build_plan(an)


def sequence(an, plan, wanted):
    """[(escopo, nome)] das operações do tipo pedido, na ordem de execução."""
    records = an.inventory.records
    return [(records[k].scope, records[k].name)
            for _, op, k, _ in operation_sequence(an.inventory, plan) if op == wanted]


def decision(an, plan, scope, name):
    (i,) = [i for i, r in enumerate(an.inventory.records) if (r.scope, r.name) == (scope, name)]
    return plan.decisions[i]


def full_chain(tmp_path, backup):
    """Etapas 2 a 6 e 8; devolve o resultado da validação final."""
    work = tmp_path / "work"
    work.mkdir()
    w, b = ["--workdir", str(work)], str(backup)

    def latest(kind):
        runs = sorted(p for p in (work / "output" / "reports").iterdir()
                      if p.name.split("-", 1)[1].startswith(kind + "-"))
        return runs[-1]

    assert main(w + ["inventory", "--input", b]) == EXIT_OK
    assert main(w + ["analyze", "--input", b, "--inventory", str(latest("inventory"))]) == EXIT_OK
    assert main(w + ["plan", "--input", b, "--analysis", str(latest("analyze"))]) == EXIT_OK
    plan = latest("plan")
    assert main(w + ["apply", "--input", b, "--plan", str(plan)]) == EXIT_OK
    convert = latest("apply")
    assert main(w + ["apply", "--stage", "cleanup", "--input", b, "--plan", str(plan),
                     "--from-run", str(convert)]) == EXIT_OK
    cleanup = latest("apply-cleanup")
    final = json.loads((cleanup / "manifest.json").read_text(encoding="utf-8"))["output_xml"]["path"]
    assert main(w + ["validate", "--input", b, "--modified", final, "--plan", str(plan),
                     "--convert-run", str(convert), "--cleanup-run", str(cleanup)]) == EXIT_OK
    return json.loads((latest("validate") / "manifest.json").read_text(encoding="utf-8"))["result"]


# --- 1: ordem das operações --------------------------------------------------

def _nested(tmp_path):
    return write(tmp_path, {
        "DG-Z": "<address>" + addr("X", "192.0.2.1/32") + "</address><address-group>"
                + group("G-PAI", "X") + "</address-group>",
        "DG-A": "<address-group>" + group("G-FILHO", "G-PAI") + "</address-group>"
                + rule("R", "G-FILHO"),
    }, parents={"DG-A": "DG-Z"})


def test_member_group_of_ancestor_dg_is_created_first(tmp_path):
    an, plan = planned(_nested(tmp_path))
    assert decision(an, plan, "DG-A", "G-FILHO").action == MOVE
    created = sequence(an, plan, "CREATE_SHARED")
    assert created.index(("DG-Z", "G-PAI")) < created.index(("DG-A", "G-FILHO"))
    deleted = sequence(an, plan, "DELETE_LOCAL_COPY")
    assert deleted.index(("DG-A", "G-FILHO")) < deleted.index(("DG-Z", "G-PAI"))


def test_nested_device_groups_full_chain(tmp_path):
    assert full_chain(tmp_path, _nested(tmp_path)) == "APROVADO"


def test_group_waits_for_the_definition_its_member_is_consolidated_into(tmp_path):
    # G-IN de DG-B (um nível) é consolidado no G-IN de DG-A, que tem três níveis: G-OUT
    # precisa esperar a cadeia de DG-A, que é a que passa a existir em Shared.
    x = "<address>" + addr("X", "192.0.2.1/32") + "</address>"
    path = write(tmp_path, {
        "DG-A": x + "<address-group>" + group("G-IN", "G-M1") + group("G-M1", "G-M2")
                + group("G-M2", "X") + "</address-group>" + rule("RA", "G-IN"),
        "DG-B": x + "<address-group>" + group("G-IN", "X") + group("G-M1", "G-M2")
                + group("G-M2", "X") + group("G-OUT", "G-IN")
                + "</address-group>" + rule("RB", "G-OUT"),
    })
    an, plan = planned(path)
    assert decision(an, plan, "DG-B", "G-IN").action == CONSOLIDATE
    created = sequence(an, plan, "CREATE_SHARED")
    assert created.index(("DG-A", "G-IN")) < created.index(("DG-B", "G-OUT"))


# --- 4: convergência ---------------------------------------------------------

def _stuck(tmp_path):
    """G de DG-A precisa de membro renomeado e o nome novo já existe em Shared com o valor."""
    return write(tmp_path, {
        "DG-A": "<address>" + addr("X", "192.0.2.2/32") + "</address><address-group>"
                + group("G", "X") + "</address-group>" + rule("R", "G"),
        "DG-B": rule("RB", "G"),  # mantém o G e o X de Shared em uso
    }, shared="<address>" + addr("X", "192.0.2.1/32") + addr("Y", "192.0.2.2/32")
              + "</address><address-group>" + group("G", "X") + group("G_DG-A", "Y")
              + "</address-group>" + rule("S", "G_DG-A", "pre-rulebase"))


def test_copy_that_cannot_be_consolidated_is_left_pending(tmp_path):
    an, plan = planned(_stuck(tmp_path))
    d = decision(an, plan, "DG-A", "G")
    assert d.action == PENDING and "G_DG-A" in d.reason
    assert all(v[3] == 0 for v in plan.verification)
    (u,) = [u for u in plan.object_updates if an.inventory.records[u["source"]].name == "G"]
    assert (u["old"], u["new"]) == ("X", "X_DG-A")


def test_pending_copy_full_chain(tmp_path):
    assert full_chain(tmp_path, _stuck(tmp_path)) == "APROVADO"


# --- 3: filtro ambíguo -------------------------------------------------------

@pytest.mark.parametrize("dynamic", [
    "<dynamic><filter>'T'</filter><filter>'U' and</filter></dynamic>",
    "<dynamic><filter>'T'</filter><filter>'U'</filter></dynamic>",
    "<dynamic><filter>'T'</filter></dynamic><dynamic><filter>'U'</filter></dynamic>",
    "<dynamic><filter>'T'<filter>'U'</filter></filter></dynamic>",
    "<dynamic><filter>'T'<!-- x -->or 'U'</filter></dynamic>",
    "<dynamic><filter>'T'<x/></filter></dynamic>",
])
def test_ambiguous_dynamic_filter_stops_the_planner(tmp_path, dynamic):
    path = write(tmp_path, {
        "DG-A": f'<address-group><entry name="GRP-DUP">{dynamic}</entry></address-group>'})
    with pytest.raises(AnalysisError, match="GRP-DUP.*DG-A"):
        planned(path)
