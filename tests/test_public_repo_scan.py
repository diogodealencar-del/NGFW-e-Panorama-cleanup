"""A varredura de higiene do repositório público (scripts/check_public_repo.py)."""

import importlib.util

from tests.conftest import PROJECT_ROOT

_spec = importlib.util.spec_from_file_location("check_public_repo", PROJECT_ROOT / "scripts" / "check_public_repo.py")
scan = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(scan)


def _scan(tmp_path, text, monkeypatch):
    (tmp_path / "a.md").write_text(text, encoding="utf-8")
    monkeypatch.setattr(scan, "ROOT", tmp_path)
    return scan.findings(["a.md"], set())


def test_public_address_is_reported(tmp_path, monkeypatch):
    # Montados em partes: o próprio teste não pode conter um IPv4 público literal.
    first, second = ".".join(["8"] * 4), ".".join(["1"] * 4)
    assert _scan(tmp_path, f"servidor {first} e {second}", monkeypatch) == [("a.md", 1, first), ("a.md", 1, second)]


def test_documentation_private_loopback_and_mask_are_accepted(tmp_path, monkeypatch):
    text = "192.0.2.1 198.51.100.7 203.0.113.9 172.31.254.253 172.30.99.98 127.0.0.1 0.0.0.0 255.255.255.0"
    assert _scan(tmp_path, text, monkeypatch) == []


def test_version_like_text_is_not_an_address(tmp_path, monkeypatch):
    assert _scan(tmp_path, "PAN-OS 11.2.4 e versão 7.7.7.7abc", monkeypatch) == []


def test_the_repository_itself_is_clean():
    assert scan.findings(scan.tracked_files(), set()) == []
