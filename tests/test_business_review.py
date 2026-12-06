"""Achados F-01, F-03 e F-04 da revisão Business.

F-01: nenhuma tag é excluída, mesmo sem --keep-type na Etapa 6.
F-03: filtro de grupo dinâmico não interpretado interrompe o PLAN.
F-04: a documentação versionada não traz estatísticas nem data de backup real.
"""

import csv
import json
import re

import pytest

from panorama_cleanup.analysis import run_analysis
from panorama_cleanup.cli import EXIT_ERROR, EXIT_OK, main
from panorama_cleanup.errors import AnalysisError
from panorama_cleanup.planner import (
    DELETE_UNUSED, KEEP, KEEP_LOCAL, Decision, Plan, PlanError, build_plan, check_tag_invariant,
)
from panorama_cleanup.xml_reader import parse_backup
from tests.conftest import FIXTURES, PROJECT_ROOT

SYNTHETIC_GUIDE = FIXTURES.parent / "guia-sintetico" / "ngfw-cli.md"


def _latest(work, kind):
    runs = sorted(p for p in (work / "output" / "reports").iterdir()
                  if p.name.split("-", 1)[1].startswith(kind + "-"))
    return runs[-1]


def _rows(path):
    with open(path, encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def _tags(tree):
    """{(escopo, nome)} de todas as tags de Shared e dos Device Groups."""
    found = {("shared", e.get("name")) for e in tree.xpath("/config/shared/tag/entry")}
    for dg in tree.xpath("/config/devices/entry/device-group/entry"):
        found |= {(dg.get("name"), e.get("name")) for e in dg.xpath("tag/entry")}
    return found


def _backup_with_unused_tags(tmp_path):
    """Fixture fictícia mais uma tag sem uso em DG-RJ, idêntica à tag sem uso de Shared."""
    text = (FIXTURES / "panorama_deps.xml").read_text(encoding="utf-8")
    anchor = '<tag><entry name="RJ-TAG"/>'
    assert text.count(anchor) == 1
    path = tmp_path / "backup.xml"
    path.write_text(text.replace(anchor, anchor + '<entry name="UNUSED-TAG"/>'), encoding="utf-8")
    return path


# --- F-01 -------------------------------------------------------------------

def test_full_chain_without_keep_type_never_deletes_tags(tmp_path):
    work = tmp_path / "work"
    guide = work / "docs" / "referencias" / "pan-os-11.1" / "ngfw-cli.md"
    guide.parent.mkdir(parents=True)
    guide.write_bytes(SYNTHETIC_GUIDE.read_bytes())
    backup = _backup_with_unused_tags(tmp_path)
    original_tags = _tags(parse_backup(backup))
    assert {("shared", "UNUSED-TAG"), ("DG-RJ", "UNUSED-TAG"), ("DG-RJ", "RJ-TAG")} <= original_tags
    w, b = ["--workdir", str(work)], str(backup)

    assert main(w + ["inventory", "--input", b]) == EXIT_OK
    assert main(w + ["analyze", "--input", b, "--inventory", str(_latest(work, "inventory"))]) == EXIT_OK
    assert main(w + ["plan", "--input", b, "--analysis", str(_latest(work, "analyze"))]) == EXIT_OK
    plan = _latest(work, "plan")
    operations = json.loads((plan / "plan.json").read_text(encoding="utf-8"))["operations"]
    assert [o for o in operations if o.get("object_type") == "tag"] == []

    assert main(w + ["apply", "--input", b, "--plan", str(plan)]) == EXIT_OK
    convert = _latest(work, "apply")
    assert main(w + ["apply", "--stage", "cleanup", "--input", b, "--plan", str(plan),
                     "--from-run", str(convert)]) == EXIT_OK
    cleanup = _latest(work, "apply-cleanup")
    assert [r for r in _rows(cleanup / "deleted-objects.csv") if r["object_type"] == "tag"] == []
    manifest = json.loads((cleanup / "manifest.json").read_text(encoding="utf-8"))
    final = manifest["output_xml"]["path"]
    assert original_tags <= _tags(parse_backup(final))

    assert main(w + ["plan", "--stage", "commands", "--input", b, "--plan", str(plan),
                     "--convert-run", str(convert), "--cleanup-run", str(cleanup)]) == EXIT_OK
    assert list(work.rglob("APROVADO"))
    assert list(work.rglob("41-fase4-excluir-tags*")) == []

    assert main(w + ["validate", "--input", b, "--modified", final, "--plan", str(plan),
                     "--convert-run", str(convert), "--cleanup-run", str(cleanup)]) == EXIT_OK
    result = json.loads((_latest(work, "validate") / "manifest.json").read_text(encoding="utf-8"))
    assert result["result"] == "APROVADO"


def test_unused_tags_are_kept_by_the_planner(tmp_path):
    an = run_analysis(parse_backup(_backup_with_unused_tags(tmp_path)))
    plan = build_plan(an)
    got = {(r.scope, r.name): plan.decisions[i].action
           for i, r in enumerate(an.inventory.records)
           if r.object_type == "tag" and r.name in ("UNUSED-TAG", "RJ-TAG")}
    assert got == {("shared", "UNUSED-TAG"): KEEP, ("DG-RJ", "UNUSED-TAG"): KEEP_LOCAL,
                   ("DG-RJ", "RJ-TAG"): KEEP_LOCAL}


def test_tag_invariant_refuses_tag_deletion(tmp_path):
    an = run_analysis(parse_backup(_backup_with_unused_tags(tmp_path)))
    key = next(i for i, r in enumerate(an.inventory.records) if r.object_type == "tag")
    plan = Plan({key: Decision(key, DELETE_UNUSED, "", "", -1, "teste")}, [], [], [])
    with pytest.raises(PlanError, match="tag"):
        check_tag_invariant(an.inventory, plan)


# --- F-03 -------------------------------------------------------------------

def _dynamic_backup(tmp_path, dynamic):
    path = tmp_path / "dyn.xml"
    path.write_text(
        '<config version="11.1.0"><devices><entry name="localhost.localdomain"><device-group>'
        '<entry name="DG-A"><address-group><entry name="GRP-DYN-TESTE">'
        f"{dynamic}</entry></address-group></entry></device-group></entry></devices>"
        "<shared/></config>", encoding="utf-8")
    return path


UNPARSED = [
    "<dynamic><filter>'T' and</filter></dynamic>",
    "<dynamic><filter>('T'</filter></dynamic>",
    "<dynamic><filter>'T' 'U'</filter></dynamic>",
    "<dynamic><filter>'T</filter></dynamic>",
    "<dynamic><filter></filter></dynamic>",
    "<dynamic/>",
]


@pytest.mark.parametrize("dynamic", UNPARSED)
def test_unparsed_dynamic_filter_stops_the_planner(tmp_path, dynamic):
    an = run_analysis(parse_backup(_dynamic_backup(tmp_path, dynamic)))
    with pytest.raises(AnalysisError, match="GRP-DYN-TESTE.*DG-A"):
        build_plan(an)


@pytest.mark.parametrize("expression", [
    "'T'", "'T' and 'U'", "('T' or 'U') and not 'V'", '"T" OR "U"', "T",
])
def test_valid_dynamic_filter_still_plans(tmp_path, expression):
    path = _dynamic_backup(tmp_path, f"<dynamic><filter>{expression}</filter></dynamic>")
    build_plan(run_analysis(parse_backup(path)))


def test_plan_mode_fails_without_a_plan(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    b = str(_dynamic_backup(tmp_path, UNPARSED[0]))
    w = ["--workdir", str(work)]
    assert main(w + ["inventory", "--input", b]) == EXIT_OK
    # ANALYZE continua terminando, com aviso: só o PLAN é bloqueado.
    assert main(w + ["analyze", "--input", b, "--inventory", str(_latest(work, "inventory"))]) == EXIT_OK
    assert main(w + ["plan", "--input", b, "--analysis", str(_latest(work, "analyze"))]) == EXIT_ERROR
    run = _latest(work, "plan")
    manifest = json.loads((run / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["status"] == "error" and "GRP-DYN-TESTE" in json.dumps(manifest)
    assert not (run / "plan.json").exists()


# --- F-04 -------------------------------------------------------------------

def test_docs_do_not_describe_a_real_backup():
    # Só padrões genéricos: gravar aqui os valores removidos os devolveria ao repositório.
    patterns = (r"backup real de \d{1,2}/\d{1,2}",
                r"\b\d+ (?:address-groups|grupos de Shared|grupos novos)\b")
    found = []
    for path in [PROJECT_ROOT / "README.md", *sorted((PROJECT_ROOT / "docs").glob("*.md"))]:
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if any(re.search(p, line) for p in patterns):
                found.append(f"{path.name}:{number}")
    assert found == []
