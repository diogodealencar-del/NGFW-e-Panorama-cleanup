import csv
from contextlib import closing
from pathlib import Path
import tempfile
import unittest

import pytest
from openpyxl import load_workbook

from panorama_cleanup.comparison import compare_report


RULE_UUID = "c0ff0011-1234-4321-8765-001234567abc"


def config(name, address):
    return f'''<config version="11.1.0">
    <shared><address><entry name="HOST"><ip-netmask>{address}</ip-netmask></entry></address></shared>
    <devices><entry name="localhost.localdomain"><device-group>
      <entry name="A"><post-rulebase><security><rules>
        <entry name="{name}" uuid="{RULE_UUID}"><source><member>HOST</member></source><action>allow</action></entry>
        <entry name="DUP"><action>allow</action></entry>
      </rules></security></post-rulebase></entry>
      <entry name="B"><post-rulebase><security><rules>
        <entry name="DUP"><action>allow</action></entry>
      </rules></security></post-rulebase></entry>
    </device-group></entry></devices></config>'''


class ComparisonTest(unittest.TestCase):
    def test_rule_rename_and_traffic_linkage(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            initial, final, logs, output = (root / name for name in ("original.xml", "final.xml", "traffic.csv", "result.xlsx"))
            initial.write_text(config("OLD", "192.0.2.1"), encoding="utf-8")
            final.write_text(config("NEW", "192.0.2.2"), encoding="utf-8")
            start = "2026/11/10 10:00:00"
            with logs.open("w", newline="", encoding="utf-8-sig") as out:
                rows = csv.writer(out, delimiter=";")
                rows.writerow(("Rule", "UUID for rule", "Device Group", "Serial #", "Virtual System", "Session ID", "Start Time", "Generate Time", "Type", "Action", "Application"))
                for row in (
                    ("OLD", RULE_UUID, "A", "123", "vsys1", "25", start, start, "TRAFFIC", "allow", "=1+1"),
                    ("OLD", RULE_UUID, "A", "123", "vsys1", "25", start, "2026/11/10 10:01:00", "TRAFFIC", "allow", "=1+1"),
                    ("OLD", "unknown-id", "A", "123", "vsys1", "26", start, start, "TRAFFIC", "deny", "ssl"),
                    ("DUP", "", "", "123", "vsys1", "27", start, start, "TRAFFIC", "deny", "ssl"),
                    ("DUP", "", "B", "123", "vsys1", "28", start, start, "TRAFFIC", "deny", "ssl"),
                    ("OLD", "", "", "123", "vsys1", "25", "2026/11/10 10:10:00", "2026/11/10 10:11:00", "TRAFFIC", "allow", "ssl"),
                    ("OLD", RULE_UUID, "A", "123", "vsys1", "29", start, start, "THREAT", "alert", "ssl"),
                    ("linha incompleta",),
                ):
                    rows.writerow(row)
            result = compare_report(initial, final, output, logs)
            self.assertEqual(result["rules_changed"], 1)
            self.assertEqual(result["changed_rules_with_traffic"], 1)
            with closing(load_workbook(output, read_only=True)) as wb:
                summary = dict(wb["Resumo"].values)
                self.assertEqual(summary["Objetos alterados"], 1)
                self.assertEqual(summary["Linhas vinculadas"], 4)
                self.assertEqual(summary["Linhas sem vínculo"], 2)
                self.assertEqual(summary["Linhas com colunas inválidas"], 1)
                headers, *records = wb["Regras"].values
                row = next(dict(zip(headers, r)) for r in records if r[4] == "NEW")
                self.assertEqual(row["Regra inicial"], "OLD")
                self.assertEqual(row["Linhas"], 3)
                self.assertEqual(row["Sessões identificáveis"], 2)
                self.assertEqual(row["UUID"], 2)
                self.assertEqual(row["Nome único"], 1)
                cells = [c for r in wb["Fluxos observados"].iter_rows() for c in r if c.value == "=1+1"]
                self.assertEqual([c.data_type for c in cells], ["s"])

    def test_report_destination_and_invalid_csv(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            initial, output, logs = (root / name for name in ("original.xml", "result.xlsx", "bad.csv"))
            initial.write_text(config("OLD", "192.0.2.1"), encoding="utf-8")
            logs.write_text("a,b\n1,2\n", encoding="utf-8")
            output.write_bytes(b"existing report")
            with self.assertRaisesRegex(ValueError, "cabeçalho"):
                compare_report(initial, initial, output, logs)
            self.assertEqual(output.read_bytes(), b"existing report")
            with self.assertRaisesRegex(ValueError, "destino"):
                compare_report(initial, initial, initial)


def _traffic_config(address, parent=True):
    readonly = ("<readonly><devices><entry name=\"localhost.localdomain\"><device-group>"
                "<entry name=\"A\"/><entry name=\"B\"/></device-group></entry></devices></readonly>") if parent else ""
    return f'''<config version="11.1.0">
    <shared><address><entry name="HOST"><ip-netmask>{address}</ip-netmask></entry></address></shared>
    <devices><entry name="localhost.localdomain"><device-group>
      <entry name="A"><devices><entry name="SERIAL-A"/></devices><post-rulebase><security><rules>
        <entry name="ONLY-A"><source><member>HOST</member></source><action>allow</action></entry>
      </rules></security></post-rulebase></entry>
      <entry name="B"><devices><entry name="SERIAL-B"/></devices></entry>
    </device-group></entry></devices>{readonly}</config>'''


def _run(tmp_path, before, after, rows):
    initial, final, logs, output = (tmp_path / n for n in ("a.xml", "b.xml", "t.csv", "r.xlsx"))
    initial.write_text(before, encoding="utf-8")
    final.write_text(after, encoding="utf-8")
    with logs.open("w", newline="", encoding="utf-8") as out:
        writer = csv.writer(out)
        writer.writerow(("Rule", "Serial #", "Type", "Action"))
        writer.writerows(rows)
    result = compare_report(initial, final, output, logs)
    with closing(load_workbook(output, read_only=True)) as wb:
        summary = dict(wb["Resumo"].values)
        headers, *records = wb["Regras"].values
        rules = [dict(zip(headers, r)) for r in records]
        unlinked = [r[0] for r in list(wb["Logs sem vínculo"].values)[1:]]
    return result, summary, rules, unlinked


def test_object_value_change_is_flagged_on_unchanged_rule(tmp_path):
    result, summary, rules, _ = _run(tmp_path, _traffic_config("192.0.2.1"), _traffic_config("192.0.2.2"),
                                     [("ONLY-A", "SERIAL-A", "TRAFFIC", "allow")])
    assert result["rules_changed"] == 0
    assert result["rules_effect_changed"] == 1 and result["rules_not_verified"] == 0
    assert rules[0]["Mudança no XML"] == "Igual"
    assert rules[0]["Valores efetivos"].startswith("Mudaram: source")
    assert summary["Regras iguais no XML, valores efetivos diferentes, com tráfego"] == 1
    assert result["rules_scope_changed"] == 0


def test_incomplete_hierarchy_is_never_reported_as_equal(tmp_path):
    xml = _traffic_config("192.0.2.1", parent=False)
    result, _, rules, _ = _run(tmp_path, xml, xml, [])
    assert result["rules_effect_changed"] == 0 and result["rules_not_verified"] == 1
    assert "incompleta" in rules[0]["Valores efetivos"]


def test_name_only_link_is_checked_against_serial_and_marked_inferred(tmp_path):
    xml = _traffic_config("192.0.2.1")
    result, summary, rules, unlinked = _run(tmp_path, xml, xml, [
        ("ONLY-A", "SERIAL-A", "TRAFFIC", "allow"),
        ("ONLY-A", "SERIAL-B", "TRAFFIC", "allow"),
        ("ONLY-A", "SERIAL-X", "TRAFFIC", "allow"),
    ])
    assert summary["Linhas vinculadas"] == 1
    assert sorted(unlinked) == ["Firewall fora do inventário", "Regra não se aplica ao firewall"]
    assert rules[0]["Tráfego"] == "Observado (inferido pelo nome)"
    assert result["inferred_rules_with_traffic"] == 0  # a regra não mudou no XML


@pytest.mark.parametrize("member", ["MISSING-OBJECT", "EDL-LIST"])
def test_unresolved_reference_is_never_reported_as_equal(tmp_path, member):
    xml = _traffic_config("192.0.2.1").replace("<member>HOST</member>", f"<member>{member}</member>")
    result, _, rules, _ = _run(tmp_path, xml, xml, [])
    assert result["rules_not_verified"] == 1
    assert member in rules[0]["Valores efetivos"]


def test_ancestor_precedence_is_never_reported_as_equal(tmp_path):
    xml = _traffic_config("192.0.2.1").replace(
        "<device-group>\n      <entry", "<deviceconfig><ancestor-precedence>yes</ancestor-precedence></deviceconfig><device-group>\n      <entry", 1)
    result, _, rules, _ = _run(tmp_path, xml, xml, [])
    assert result["rules_not_verified"] == 1 and "precedência" in rules[0]["Valores efetivos"]


def test_scope_change_is_counted_apart_from_value_change(tmp_path):
    before = _traffic_config("192.0.2.1")
    rule = '<shared><pre-rulebase><security><rules><entry name="S"><source><member>any</member></source></entry></rules></security></pre-rulebase>'
    before = before.replace("<shared>", rule)
    after = before.replace('<entry name="B"><devices>', '<entry name="C"/><entry name="B"><devices>').replace(
        '<entry name="A"/><entry name="B"/>', '<entry name="A"/><entry name="B"/><entry name="C"/>')
    result, _, _, _ = _run(tmp_path, before, after, [])
    assert (result["rules_effect_changed"], result["rules_scope_changed"], result["rules_not_verified"]) == (0, 1, 0)


def test_mixed_link_is_marked_and_old_name_needs_the_initial_side(tmp_path):
    before = _traffic_config("192.0.2.1").replace('name="ONLY-A"', 'name="ONLY-A" uuid="c0ff0011-1234-4321-8765-001234567abc"')
    after = before.replace('name="ONLY-A"', 'name="RENAMED"')
    initial, final, logs, output = (tmp_path / n for n in ("a.xml", "b.xml", "t.csv", "r.xlsx"))
    initial.write_text(before, encoding="utf-8")
    final.write_text(after, encoding="utf-8")
    with logs.open("w", newline="", encoding="utf-8") as out:
        writer = csv.writer(out)
        writer.writerow(("Rule", "UUID for rule", "Serial #", "Type", "Action"))
        writer.writerows([("ONLY-A", "c0ff0011-1234-4321-8765-001234567abc", "SERIAL-A", "TRAFFIC", "allow"),
                          ("ONLY-A", "", "SERIAL-A", "TRAFFIC", "allow"),
                          ("RENAMED", "", "SERIAL-B", "TRAFFIC", "allow")])
    result = compare_report(initial, final, output, logs)
    assert result["inferred_rules_with_traffic"] == 1
    with closing(load_workbook(output, read_only=True)) as wb:
        headers, *records = wb["Regras"].values
        assert dict(zip(headers, records[0]))["Tráfego"] == "Observado (parte inferida pelo nome)"
        flows = list(wb["Fluxos observados"].values)
        assert sorted(r[flows[0].index("Vínculo")] for r in flows[1:]) == ["Nome único", "UUID"]
        assert [r[0] for r in list(wb["Logs sem vínculo"].values)[1:]] == ["Regra não se aplica ao firewall"]


def test_vsys_selects_the_device_group(tmp_path):
    xml = _traffic_config("192.0.2.1").replace(
        '<entry name="SERIAL-A"/>', '<entry name="SERIAL-M"><vsys><entry name="vsys1"/></vsys></entry>').replace(
        '<entry name="SERIAL-B"/>', '<entry name="SERIAL-M"><vsys><entry name="vsys2"/></vsys></entry>')
    initial, logs, output = (tmp_path / n for n in ("a.xml", "t.csv", "r.xlsx"))
    initial.write_text(xml, encoding="utf-8")
    with logs.open("w", newline="", encoding="utf-8") as out:
        writer = csv.writer(out)
        writer.writerow(("Rule", "Serial #", "Virtual System", "Type", "Action"))
        writer.writerows([("ONLY-A", "SERIAL-M", "vsys1", "TRAFFIC", "allow"), ("ONLY-A", "SERIAL-M", "vsys2", "TRAFFIC", "allow")])
    compare_report(initial, initial, output, logs)
    with closing(load_workbook(output, read_only=True)) as wb:
        summary = dict(wb["Resumo"].values)
        assert (summary["Linhas vinculadas"], summary["Linhas sem vínculo"]) == (1, 1)
