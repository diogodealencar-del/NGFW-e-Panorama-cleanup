"""Achados opcionais F-02 e F-05 da revisão Business.

F-02: o verificador independente de regras preserva os bits de host de ip-netmask.
F-05: o decorador de manifest só converte em AnalysisError a falha de leitura do manifest.
"""

import pytest

from panorama_cleanup.cli import _manifest_fields
from panorama_cleanup.errors import AnalysisError
from panorama_cleanup.rule_equivalence import compare_rules
from panorama_cleanup.xml_reader import parse_backup


def _backup(tmp_path, name, value):
    path = tmp_path / name
    path.write_text(
        '<config version="11.1.0"><devices><entry name="localhost.localdomain"><device-group>'
        '<entry name="DG-A"><address><entry name="X"><ip-netmask>' + value + "</ip-netmask></entry>"
        '</address><post-rulebase><security><rules><entry name="R"><destination><member>X</member>'
        "</destination></entry></rules></security></post-rulebase></entry></device-group></entry>"
        '</devices><readonly><devices><entry name="localhost.localdomain"><device-group>'
        '<entry name="DG-A"><id>10</id></entry></device-group></entry></devices></readonly>'
        "<shared/></config>", encoding="utf-8")
    return parse_backup(path)


def _differences(tmp_path, before, after):
    result = compare_rules(_backup(tmp_path, "a.xml", before), _backup(tmp_path, "b.xml", after))
    return result.differences


# --- F-02 ----------------------------------------------------------------------

@pytest.mark.parametrize("before, after", [
    ("192.0.2.1/24", "192.0.2.2/24"),      # mesma rede, outro host
    ("192.0.2.1/24", "192.0.2.0/24"),      # com e sem bits de host
    ("2001:db8::1/64", "2001:db8::2/64"),
])
def test_host_bits_change_is_detected(tmp_path, before, after):
    assert _differences(tmp_path, before, after)


@pytest.mark.parametrize("before, after", [
    ("192.0.2.1", "192.0.2.1/32"),
    ("192.0.2.1/24", "192.0.2.1/24"),
    ("2001:db8::1", "2001:db8:0::1/128"),
])
def test_same_address_in_other_notation_is_equivalent(tmp_path, before, after):
    assert _differences(tmp_path, before, after) == []


# --- F-05 ----------------------------------------------------------------------

def _helper(manifest):
    return manifest["campo"]


def test_missing_manifest_field_is_an_analysis_error():
    @_manifest_fields
    def check(manifest):
        return manifest["input"]["sha256"]

    with pytest.raises(AnalysisError, match="check"):
        check({})


def test_program_bug_in_a_called_function_keeps_its_traceback():
    @_manifest_fields
    def check(manifest):
        return _helper(manifest)

    with pytest.raises(KeyError):
        check({})


# --- F-06 ----------------------------------------------------------------------

def test_docs_do_not_fix_the_number_of_integrity_checks():
    import re
    from tests.conftest import PROJECT_ROOT
    pattern = re.compile(r"\b\d+/\d+ verifica|\b(?:são|passa por|as) \d+ verifica", re.IGNORECASE)
    found = []
    for path in [PROJECT_ROOT / "README.md", PROJECT_ROOT / "panorama_cleanup" / "cli.py",
                 *sorted((PROJECT_ROOT / "docs").glob("*.md"))]:
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if pattern.search(line):
                found.append(f"{path.name}:{number}")
    assert found == []
