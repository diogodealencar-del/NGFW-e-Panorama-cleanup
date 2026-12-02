"""Modo COMPARE: relatório de diferenças entre dois XMLs, sem plano (XMLs sintéticos)."""

import csv
import json
from io import StringIO

from lxml import etree
from xml.sax.saxutils import escape

from panorama_cleanup.cli import main
from panorama_cleanup.xml_compare import VERDICT_CLEAN, VERDICT_DIFF, compare_trees


RO = ("<readonly><devices><entry name='localhost.localdomain'><device-group>"
      "<entry name='DG-A'><id>11</id></entry></device-group></entry></devices></readonly>")


def make(shared_objects="", dg_objects="", rules=None, extra="", readonly=RO):
    rules = rules if rules is not None else [
        ("R1", "11111111-1111-1111-1111-111111111111", "SRV", "svc-web"),
        ("R2", "22222222-2222-2222-2222-222222222222", "SRV", "svc-web"),
    ]
    rule_xml = "".join(
        f'<entry name="{n}" uuid="{u}"><source><member>{s}</member></source>'
        f"<service><member>{v}</member></service><action>allow</action></entry>"
        for n, u, s, v in rules)
    xml = f"""<config version="11.1.0">
  <mgt-config><devices><entry name="000000000001"/></devices></mgt-config>
  <devices><entry name="localhost.localdomain">
    <device-group>
      <entry name="DG-A">
        {dg_objects}
        <post-rulebase><security><rules>{rule_xml}</rules></security></post-rulebase>
      </entry>
    </device-group>
  </entry></devices>
  <shared>{shared_objects}</shared>
  {readonly}{extra}
</config>"""
    return etree.ElementTree(etree.fromstring(xml.encode()))


ADDR = '<address><entry name="{n}"><ip-netmask>{v}</ip-netmask>{d}</entry></address>'
SVC = ('<service><entry name="svc-web"><protocol><tcp><port>80</port></tcp></protocol>'
       "</entry></service>")


def addr(name, value, desc=""):
    d = f"<description>{escape(desc)}</description>" if desc else ""
    return ADDR.format(n=name, v=value, d=d)


BASE_DG = addr("SRV", "192.0.2.1") + SVC


def test_same_file_has_no_differences():
    c = compare_trees(make(dg_objects=BASE_DG), make(dg_objects=BASE_DG))
    assert c.verdict == VERDICT_CLEAN
    assert c.summary["field_changes"] == 0 and c.summary["rules_identical"] == 2
    assert not c.attention and c.summary["objects_added"] == c.summary["objects_removed"] == 0


def test_equivalent_rename_is_low_risk_with_equal_effective_value():
    # SRV local passa a SRV-1 em Shared, mesmo valor, e as regras trocam o nome
    mod = make(shared_objects=addr("SRV-1", "192.0.2.1"), dg_objects=SVC,
               rules=[("R1", "11111111-1111-1111-1111-111111111111", "SRV-1", "svc-web"),
                      ("R2", "22222222-2222-2222-2222-222222222222", "SRV-1", "svc-web")])
    c = compare_trees(make(dg_objects=BASE_DG), mod)
    assert c.summary["field_changes"] == 2
    assert {x["risk"] for x in c.rule_changes} == {"BAIXO"}
    assert all(x["effective"] == "igual em todos os contextos" for x in c.rule_changes)
    assert c.verdict == VERDICT_CLEAN
    removed = [o for o in c.object_changes if o["change"] == "Removido"]
    assert removed and "192.0.2.1" in removed[0]["value_original"]
    assert "SRV-1 (mesmo valor)" in removed[0]["visible_equivalent"]


def test_rename_that_changes_value_is_high_risk():
    mod = make(shared_objects=addr("SRV-1", "10.9.9.9"), dg_objects=SVC,
               rules=[("R1", "11111111-1111-1111-1111-111111111111", "SRV-1", "svc-web"),
                      ("R2", "22222222-2222-2222-2222-222222222222", "SRV", "svc-web")])
    c = compare_trees(make(dg_objects=BASE_DG), mod)
    changed = [x for x in c.rule_changes if x["field"] == "source"]
    assert any(x["risk"] == "ALTO" and x["effective"].startswith("DIFERE") for x in changed)
    assert c.verdict == VERDICT_DIFF and c.summary["field_changes_effective_differ"] >= 1


def test_non_reference_field_change_is_flagged():
    mod = make(dg_objects=BASE_DG)
    mod.getroot().find(".//entry[@name='R1']/action").text = "deny"
    c = compare_trees(make(dg_objects=BASE_DG), mod)
    ch = [x for x in c.rule_changes if x["field"] == "action"]
    assert ch and ch[0]["risk"] == "ALTO" and ch[0]["kind"] == "campo sem referência a objeto"
    assert c.verdict == VERDICT_DIFF


def test_added_removed_renamed_and_reordered_rules():
    r1 = ("R1", "11111111-1111-1111-1111-111111111111", "SRV", "svc-web")
    r2 = ("R2", "22222222-2222-2222-2222-222222222222", "SRV", "svc-web")
    r3 = ("R3", "33333333-3333-3333-3333-333333333333", "SRV", "svc-web")
    base = make(dg_objects=BASE_DG, rules=[r1, r2])
    removed = compare_trees(base, make(dg_objects=BASE_DG, rules=[r1]))
    assert [r["status"] for r in removed.rules] == ["idêntica", "REMOVIDA"]
    added = compare_trees(base, make(dg_objects=BASE_DG, rules=[r1, r2, r3]))
    assert "ADICIONADA" in [r["status"] for r in added.rules]
    renamed = compare_trees(base, make(dg_objects=BASE_DG, rules=[("R1x",) + r1[1:], r2]))
    assert "RENOMEADA" in [r["status"] for r in renamed.rules]
    reordered = compare_trees(base, make(dg_objects=BASE_DG, rules=[r2, r1]))
    assert "REORDENADA" in [r["status"] for r in reordered.rules]
    assert any(o["relative_order_preserved"] == "NÃO" for o in reordered.rule_order)
    assert all(c.verdict == VERDICT_DIFF for c in (removed, added, renamed, reordered))


def test_removed_object_still_referenced_is_new_unresolved_reference():
    # o objeto SRV some e a regra continua apontando para ele
    c = compare_trees(make(dg_objects=BASE_DG), make(dg_objects=SVC))
    assert c.summary["new_unresolved_references"] >= 1
    assert c.verdict == VERDICT_DIFF


def test_description_only_change_is_informative():
    c = compare_trees(make(dg_objects=addr("SRV", "192.0.2.1", "a") + SVC),
                      make(dg_objects=addr("SRV", "192.0.2.1", "b") + SVC))
    mod = [o for o in c.object_changes if o["change"] == "Modificado"]
    assert len(mod) == 1 and mod[0]["risk"] == "INFORMATIVO" and mod[0]["changed_attributes"] == "descrição"
    assert c.verdict == VERDICT_CLEAN


def test_section_outside_objects_and_policies_is_compared():
    c = compare_trees(make(dg_objects=BASE_DG, extra="<panorama><x>1</x></panorama>"),
                      make(dg_objects=BASE_DG, extra="<panorama><x>2</x></panorama>"))
    assert any(s["section"] == "/config/panorama" and s["status"] == "DIFERENTE" for s in c.sections)
    assert c.verdict == VERDICT_DIFF


def test_exported_ignores_readonly_and_predefined():
    orig = make(dg_objects=BASE_DG)
    mod = make(dg_objects=BASE_DG, readonly=RO.replace("<id>11</id>", "<id>12</id>"),
               extra="<predefined><application/></predefined>")
    assert compare_trees(orig, mod).verdict == VERDICT_DIFF
    c = compare_trees(orig, mod, exported=True)
    assert c.verdict == VERDICT_CLEAN
    assert any("predefined" in w for w in c.warnings)


def test_inputs_trees_are_not_modified():
    orig, mod = make(dg_objects=BASE_DG), make(dg_objects=BASE_DG, extra="<predefined/>")
    before = etree.tostring(orig)
    compare_trees(orig, mod, exported=True)
    assert etree.tostring(orig) == before


def _run(project, orig_tree, mod_tree, *flags):
    a, b = project.input_dir / "orig.xml", project.input_dir / "mod.xml"
    a.write_bytes(etree.tostring(orig_tree, xml_declaration=True, encoding="utf-8"))
    b.write_bytes(etree.tostring(mod_tree, xml_declaration=True, encoding="utf-8"))
    code = main(["--config", str(project.root / "config" / "settings.json") if hasattr(project, "root")
                 else str(project.input_dir.parent / "config" / "settings.json"),
                 "compare", "--input", str(a), "--modified", str(b), *flags])
    return code, a, b


def test_cli_writes_reports_and_never_touches_inputs(project):
    hostile = '<script>alert(1)</script> =CMD() \ufffd'
    orig = make(dg_objects=addr("SRV", "192.0.2.1", "x") + SVC)
    mod = make(dg_objects=addr("SRV", "192.0.2.1", hostile) + SVC)
    a, b = project.input_dir / "orig.xml", project.input_dir / "mod.xml"
    a.write_bytes(etree.tostring(orig))
    b.write_bytes(etree.tostring(mod))
    import hashlib
    sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
    before = (sha(a), sha(b))
    code = main(["--config", str(project.input_dir.parent / "config" / "settings.json"),
                 "compare", "--input", str(a), "--modified", str(b)])
    assert code == 0 and (sha(a), sha(b)) == before
    run = next(project.reports_dir.glob("*-compare-*"))
    names = {p.name for p in run.iterdir()}
    assert {"compare-report.html", "compare-report.xlsx", "compare-rules.csv",
            "compare-rule-field-changes.csv", "compare-object-changes.csv",
            "compare-group-effective-diffs.csv", "manifest.json"} <= names
    page = (run / "compare-report.html").read_text(encoding="utf-8")
    assert "<script>alert(1)</script>" not in page and "alert(1)" in page
    assert "<script>alert" not in page.replace("<script>\ndocument", "")
    manifest = json.loads((run / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["status"] == "ok" and manifest["modified"]["sha256"] == before[1]
    rows = list(csv.DictReader(StringIO((run / "compare-object-changes.csv").read_text(encoding="utf-8"))))
    assert rows[0]["description_modified"] == hostile.replace("&#xFFFD;", "�")
    from openpyxl import load_workbook
    ws = load_workbook(run / "compare-report.xlsx")["object-changes"]
    cell = next(c for row in ws.iter_rows(min_row=2) for c in row if str(c.value).startswith("<script>"))
    assert cell.data_type == "s"


def test_cli_rejects_same_file(project):
    a = project.input_dir / "orig.xml"
    a.write_bytes(etree.tostring(make(dg_objects=BASE_DG)))
    code = main(["--config", str(project.input_dir.parent / "config" / "settings.json"),
                 "compare", "--input", str(a), "--modified", str(a)])
    assert code == 1


# ------------------------------------------------- detalhe por nó (xml_diff, vindo do PR #2)

def test_change_inside_existing_section_is_located_by_node():
    """Caso que antes só aparecia como 'DIFERENTE': serial trocado dentro de mgt-config."""
    orig, mod = make(dg_objects=BASE_DG), make(dg_objects=BASE_DG)
    mod.getroot().find("mgt-config/devices/entry").set("name", "000000000002")
    c = compare_trees(orig, mod)
    assert [s["status"] for s in c.sections if s["section"] == "/config/mgt-config"] == ["DIFERENTE"]
    got = {(n["kind"], n["xpath"]) for n in c.section_changes}
    assert got == {
        ("Removido", "/config/mgt-config/devices/entry[@name='000000000001']"),
        ("Adicionado", "/config/mgt-config/devices/entry[@name='000000000002']"),
    }
    assert all(n["section"] == "/config/mgt-config" for n in c.section_changes)
    assert c.summary["section_node_changes"] == 2 and c.verdict == VERDICT_DIFF


def test_node_detail_text_and_member_list():
    c = compare_trees(make(dg_objects=BASE_DG, extra="<panorama><x>1</x><m><member>a</member></m></panorama>"),
                      make(dg_objects=BASE_DG, extra="<panorama><x>2</x><m><member>b</member></m></panorama>"))
    rows = {(n["kind"], n["xpath"]): (n["before"], n["after"]) for n in c.section_changes}
    assert rows[("Texto", "/config/panorama/x")] == ("1", "2")
    assert rows[("Lista de membros", "/config/panorama/m")] == ('["a"]', '["b"]')


def test_objects_and_rulebases_stay_out_of_node_detail():
    """Mudanças em objetos e regras são cobertas pelas tabelas próprias, não pelo detalhe por nó."""
    mod = make(dg_objects=addr("SRV", "192.0.2.9") + SVC)
    c = compare_trees(make(dg_objects=BASE_DG), mod)
    assert c.section_changes == []


def test_exported_readonly_is_not_detailed_by_node():
    ro2 = RO.replace("<id>11</id>", "<id>99</id>")
    c = compare_trees(make(dg_objects=BASE_DG), make(dg_objects=BASE_DG, readonly=ro2), exported=True)
    assert not any("readonly" in n["xpath"] for n in c.section_changes)


def test_identical_files_have_no_node_detail():
    assert compare_trees(make(dg_objects=BASE_DG), make(dg_objects=BASE_DG)).section_changes == []


def test_node_changes_unit_order_attribute_and_whitespace():
    from panorama_cleanup.xml_diff import node_changes
    a = etree.fromstring('<r k="1"><a name="x"/><b/>\n  </r>')
    b = etree.fromstring('<r k="2"><b/><a name="x"/></r>')
    kinds = {k for k, *_ in node_changes(a, b, "/r")}
    assert kinds == {"Atributo", "Ordem relativa"}  # indentação não conta
    same = etree.fromstring("<r><a>1</a></r>")
    assert list(node_changes(same, etree.fromstring("<r>\n <a>1</a>\n</r>"), "/r")) == []


def test_node_changes_names_with_quotes_build_valid_xpath():
    from panorama_cleanup.xml_diff import element_path
    root = etree.fromstring("""<config><e name="it's"><x/></e></config>""")
    path = element_path(root.find("e/x"))
    assert path == '/config/e[@name="it\'s"]/x'
    assert root.getroottree().xpath(path)


def test_long_node_detail_is_cut_in_html_and_xlsx_but_full_in_csv(project):
    big = "<panorama><blob>" + "A" * 40000 + "</blob></panorama>"
    orig, mod = make(dg_objects=BASE_DG), make(dg_objects=BASE_DG, extra=big)
    orig.getroot().append(etree.fromstring("<panorama/>"))
    code, _, _ = _run(project, orig, mod)
    assert code == 0
    run = next(project.reports_dir.glob("*-compare-*"))
    rows = list(csv.DictReader(StringIO((run / "compare-section-node-changes.csv").read_text(encoding="utf-8"))))
    full = next(r for r in rows if r["kind"] == "Adicionado")
    assert full["after"].count("A") == 40000
    page = (run / "compare-report.html").read_text(encoding="utf-8")
    assert "Detalhe por nó das seções diferentes" in page and "texto completo no CSV" in page
    assert "A" * 40000 not in page
    from openpyxl import load_workbook
    ws = load_workbook(run / "compare-report.xlsx")["section-node-changes"]
    assert max(len(str(c.value or "")) for row in ws.iter_rows() for c in row) <= 32767


def test_duplicated_uuid_falls_back_to_name_pairing():
    u = "11111111-1111-1111-1111-111111111111"
    rules = [("R1", u, "SRV", "svc-web"), ("R2", u, "SRV", "svc-web")]
    c = compare_trees(make(dg_objects=BASE_DG, rules=rules),
                      make(dg_objects=BASE_DG, rules=list(reversed(rules))))
    assert {r["matched_by"] for r in c.rules} == {"nome"}
    assert {(r["rule"], r["rule_modified"]) for r in c.rules} == {("R1", "R1"), ("R2", "R2")}
