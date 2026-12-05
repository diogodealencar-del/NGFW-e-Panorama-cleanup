"""--skip-tests só reaproveita o relatório da mesma árvore de fontes."""
import importlib.util
import subprocess

import pytest

from tests.conftest import PROJECT_ROOT


def _module(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("build_macos", PROJECT_ROOT / "scripts" / "build_macos.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    root = tmp_path / "repo"
    root.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    (root / ".gitignore").write_text(".build/\n", encoding="utf-8")
    (root / "code.py").write_text("x = 1\n", encoding="utf-8")
    build = root / ".build"
    build.mkdir()
    monkeypatch.setattr(module, "ROOT", root)
    monkeypatch.setattr(module, "BUILD", build)

    def fake_pytest(args, **kwargs):
        (build / "source-tests.xml").write_text(
            '<testsuites><testsuite tests="1" failures="0" errors="0" skipped="0"/></testsuites>', encoding="utf-8")

    monkeypatch.setattr(module, "run", fake_pytest)
    return module, root, build


def test_skip_tests_reuses_only_the_same_tree(tmp_path, monkeypatch):
    module, root, build = _module(tmp_path, monkeypatch)
    with pytest.raises(RuntimeError, match="recusado"):
        module.source_tests(True)
    assert not module.source_tests(False)["reused"]
    assert module.source_tests(True)["passed"] == 1
    (root / "new_file.py").write_text("y = 2\n", encoding="utf-8")  # arquivo novo, não versionado
    with pytest.raises(RuntimeError, match="recusado"):
        module.source_tests(True)


def test_skip_tests_rejects_a_replaced_report(tmp_path, monkeypatch):
    module, _, build = _module(tmp_path, monkeypatch)
    module.source_tests(False)
    (build / "source-tests.xml").write_text("<testsuites/>", encoding="utf-8")
    with pytest.raises(RuntimeError, match="recusado"):
        module.source_tests(True)


def test_sources_changed_during_packaging_are_rejected(tmp_path, monkeypatch):
    module, root, _ = _module(tmp_path, monkeypatch)
    tests = module.source_tests(False)
    module.check_sources_unchanged(tests)
    (root / "code.py").write_text("x = 2\n", encoding="utf-8")
    with pytest.raises(RuntimeError, match="empacotamento"):
        module.check_sources_unchanged(tests)


def test_rejected_reuse_keeps_previous_distribution():
    source = (PROJECT_ROOT / "scripts" / "build_macos.py").read_text(encoding="utf-8")
    assert source.index("tests = source_tests(args.skip_tests)") < source.index("shutil.rmtree(DIST)")
    assert (source.index('staging / "LICENSE.txt"') < source.index("    check_sources_unchanged(tests)")
            < source.index('"hdiutil", "create"'))
