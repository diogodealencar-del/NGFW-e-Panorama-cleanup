"""O executor dos procedimentos de Linux e Windows (scripts/run_doc_procedures.py).

Aqui só a extração e as travas; a execução de verdade roda no job de CI dos roteiros.
"""

import importlib.util

import pytest

from tests.conftest import PROJECT_ROOT

_spec = importlib.util.spec_from_file_location("run_doc_procedures", PROJECT_ROOT / "scripts" / "run_doc_procedures.py")
runner = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(runner)


@pytest.mark.parametrize("shell", ["bash", "pwsh", "powershell"])
def test_every_documented_block_is_found(shell):
    parts = runner.scripts_for(shell)
    assert set(parts) == {"criar", "inventario", "etapas"}
    assert "panorama-cleanup --workdir" in parts["inventario"]
    for step in ("inventory", "analyze", "--stage cleanup", "--stage commands", "validate"):
        assert step in parts["etapas"], step
    # Os blocos saem como estão no documento, sem nada do executor.
    doc = "linux" if shell == "bash" else "windows"
    text = (PROJECT_ROOT / "docs" / f"criar-projeto-{doc}.md").read_text(encoding="utf-8")
    assert parts["criar"] in text


def test_missing_or_duplicated_block_stops():
    with pytest.raises(runner.ProcedureError):
        runner.block("docs/criar-projeto-linux.md", "99.", "bash")


def test_unclosed_fence_stops():
    with pytest.raises(runner.ProcedureError):
        runner.blocks("## 1.\n```bash\necho x\n")


def test_refuses_outside_ci_without_home(monkeypatch):
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    with pytest.raises(SystemExit):
        runner.main(["--shell", "bash"])


def test_refuses_home_that_is_not_empty(tmp_path):
    (tmp_path / "algo").write_text("x", encoding="utf-8")
    with pytest.raises(SystemExit):
        runner.main(["--shell", "bash", "--home", str(tmp_path)])


def test_home_only_with_bash(tmp_path):
    with pytest.raises(SystemExit):
        runner.main(["--shell", "pwsh", "--home", str(tmp_path)])


def test_refuses_when_a_target_already_exists(tmp_path, monkeypatch, capsys):
    home = tmp_path / "home"
    home.mkdir()
    real = tmp_path / "running-config.xml"
    real.write_text("backup real", encoding="utf-8")
    monkeypatch.setattr(runner, "targets", lambda shell, h: {"origem": real, "clone": tmp_path / "nao-existe"})
    monkeypatch.setattr(runner, "run", lambda *a, **k: pytest.fail("não podia executar nada"))
    assert runner.main(["--shell", "bash", "--home", str(home)]) == 2
    assert real.read_text(encoding="utf-8") == "backup real"
    assert "PARADO" in capsys.readouterr().err


@pytest.mark.parametrize("shell", ["pwsh", "powershell"])
def test_windows_powershell_51_runs_the_same_windows_blocks(shell):
    assert runner.scripts_for(shell) == runner.scripts_for("pwsh")
    assert runner.targets(shell, PROJECT_ROOT)["projeto"].parts[:2] == runner.targets("pwsh", PROJECT_ROOT)["projeto"].parts[:2]
