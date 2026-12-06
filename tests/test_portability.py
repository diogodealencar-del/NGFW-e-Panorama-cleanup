"""Portabilidade (Windows/Linux): arquivos de comando em LF, Etapa 7 sem bash, console."""

import csv
import io
import sys

import pytest

from panorama_cleanup import cli
from panorama_cleanup.cli import EXIT_OK, main
from tests.conftest import FIXTURES, PROJECT_ROOT, _posix_bash_works

# Guia sintético (versionado): a Etapa 7 roda em qualquer clone, sem o guia oficial da Palo Alto
# (fora do git). A pasta de trabalho tem precedência sobre PROJECT_ROOT na busca do guia.
SYNTHETIC_GUIDE = FIXTURES.parent / "guia-sintetico" / "ngfw-cli.md"


def _latest(work, kind):
    runs = sorted(p for p in (work / "output" / "reports").iterdir() if p.name.split("-", 1)[1].startswith(kind + "-"))
    return runs[-1]


def _pipeline(tmp_path):
    """Etapas 2 a 6 sobre a fixture, numa pasta de trabalho isolada."""
    work = tmp_path / "work"
    guide = work / "docs" / "referencias" / "pan-os-11.1" / "ngfw-cli.md"
    guide.parent.mkdir(parents=True)
    guide.write_bytes(SYNTHETIC_GUIDE.read_bytes())
    backup = tmp_path / "backup.xml"
    backup.write_bytes((FIXTURES / "panorama_deps.xml").read_bytes())
    w = ["--workdir", str(work)]
    assert main(w + ["inventory", "--input", str(backup)]) == EXIT_OK
    assert main(w + ["analyze", "--input", str(backup), "--inventory", str(_latest(work, "inventory"))]) == EXIT_OK
    assert main(w + ["plan", "--input", str(backup), "--analysis", str(_latest(work, "analyze"))]) == EXIT_OK
    plan = _latest(work, "plan")
    assert main(w + ["apply", "--input", str(backup), "--plan", str(plan)]) == EXIT_OK
    convert = _latest(work, "apply")
    assert main(w + ["apply", "--stage", "cleanup", "--keep-type", "tag", "--input", str(backup),
                     "--plan", str(plan), "--from-run", str(convert)]) == EXIT_OK
    cleanup = _latest(work, "apply-cleanup")
    return work, w, backup, plan, convert, cleanup


def _commands(work, w, backup, plan, convert, cleanup):
    return main(w + ["plan", "--stage", "commands", "--input", str(backup), "--plan", str(plan),
                     "--convert-run", str(convert), "--cleanup-run", str(cleanup)])


def test_command_files_use_lf_and_missing_bash_is_pending(tmp_path, monkeypatch):
    work, *rest = _pipeline(tmp_path)
    import shutil
    monkeypatch.setattr(shutil, "which", lambda name, *a, **k: None if name == "bash" else "/x")
    assert _commands(work, *rest) == EXIT_OK

    cli_dir = sorted((work / "cli").iterdir())[-1]
    for path in cli_dir.iterdir():
        if path.suffix in (".sh", ".cli", ".tsv", ".md"):
            assert b"\r" not in path.read_bytes(), path.name

    checks = list(csv.reader(open(_latest(work, "plan-commands") / "generation-checks.csv",
                                  encoding="utf-8", newline="")))
    bash_row = next(r for r in checks if r[0].startswith("run-xmlapi.sh: sintaxe bash"))
    assert bash_row[1] == "PENDENTE" and "Git Bash ou WSL" in bash_row[2]


def test_console_does_not_break_on_legacy_codepage(monkeypatch):
    stream = io.TextIOWrapper(io.BytesIO(), encoding="cp1252")
    monkeypatch.setattr(sys, "stdout", stream)
    cli._safe_console()
    print("Conferência → OK ✓ ação")
    stream.flush()
    assert b"Confer\xeancia" in stream.buffer.getvalue()


def test_command_writers_never_use_platform_newlines():
    """No macOS/Linux o teste acima passaria mesmo com write_text; esta guarda impede a regressão.

    Path.write_text/open sem newline= gravam CRLF no Windows. Em generate_cli, todo texto vai
    por _write_lf (LF) ou por open(..., newline="") (CSV/TSV, quebra controlada pelo código).
    """
    import re
    source = (PROJECT_ROOT / "panorama_cleanup" / "generate_cli.py").read_text(encoding="utf-8")
    assert ".write_text(" not in source
    for call in re.findall(r"open\([^)]*\"w\"[^)]*\)", source):
        assert "newline=" in call, call


def test_missing_run_xml_is_a_clean_error(tmp_path, capsys):
    work, w, backup, plan, convert, cleanup = _pipeline(tmp_path)
    for xml in (work / "output" / "xml" / cleanup.name).glob("*.final.xml"):
        xml.unlink()
    code = _commands(work, w, backup, plan, convert, cleanup)
    err = capsys.readouterr().err
    assert code == cli.EXIT_ERROR
    assert "ausente ou ilegível" in err and "Traceback" not in err


def test_approved_generation_writes_approval_with_tsv_hashes(tmp_path):
    from panorama_cleanup.run_context import sha256_file

    work, *rest = _pipeline(tmp_path)
    assert _commands(work, *rest) == EXIT_OK
    cli_dir = sorted((work / "cli").iterdir())[-1]
    assert not (cli_dir / "REPROVADO.txt").exists()
    approval = (cli_dir / "APROVADO").read_text(encoding="utf-8").splitlines()
    listed = {line.split("  ", 1)[1]: line.split("  ", 1)[0] for line in approval
              if not line.startswith("#")}
    tsvs = {p.name: sha256_file(p) for p in cli_dir.glob("*.tsv")}
    assert tsvs and listed == tsvs
    # Amarra o formato gravado ao que o script gerado confere (modo conferência: nada é enviado).
    import shutil
    import subprocess
    if _posix_bash_works():
        for name in tsvs:
            result = subprocess.run(["bash", str(cli_dir / "run-xmlapi.sh"), str(cli_dir / name)],
                                    capture_output=True, text=True, env={"PATH": "/usr/bin:/bin"})
            assert result.returncode == 0 and "confere com o APROVADO" in result.stdout, name


def test_rejected_generation_is_marked_and_not_approved(tmp_path, monkeypatch):
    """F-01: os arquivos de uma geração reprovada não podem parecer prontos para uso."""
    from panorama_cleanup import generate_cli as gen

    work, *rest = _pipeline(tmp_path)
    original = gen.write_command_files

    def corrupt(*args, **kwargs):
        files = original(*args, **kwargs)
        tsv = next(p for n, p in files.items() if n.endswith(".tsv"))
        with open(tsv, "a", encoding="utf-8", newline="") as fh:
            fh.write("linha\tmalformada\n")
        return files

    monkeypatch.setattr(gen, "write_command_files", corrupt)
    assert _commands(work, *rest) != EXIT_OK
    cli_dir = sorted((work / "cli").iterdir())[-1]
    assert not (cli_dir / "APROVADO").exists()
    rejection = (cli_dir / "REPROVADO.txt").read_text(encoding="utf-8")
    assert "NÃO APROVADA" in rejection and "5 colunas" in rejection


def test_import_precheck_blocks_drift_in_replaced_containers(tmp_path):
    """Deriva pós-backup num contêiner a substituir: o plano não muda, mas a importação a apagaria.

    O plano só codifica operações de objeto e referência; a ação de uma regra alterada depois do
    backup não muda a lista operations. A pré-verificação estrita da importação tem de bloquear.
    """
    import json

    from panorama_cleanup.cli import EXIT_ERROR

    work, w, backup, plan, convert, cleanup = _pipeline(tmp_path)
    assert _commands(work, w, backup, plan, convert, cleanup) == EXIT_OK
    commands_run = _latest(work, "plan-commands")
    containers = json.loads((commands_run / "manifest.json").read_text(encoding="utf-8"))["import_containers"]
    assert any("DG-RJ']/post-rulebase/security" in c for c in containers)

    same = tmp_path / "export-igual.xml"
    same.write_bytes(backup.read_bytes())
    drift = tmp_path / "export-deriva.xml"
    text = backup.read_text(encoding="utf-8")
    assert text.count("<action>allow</action>") >= 1
    drift.write_text(text.replace("<action>allow</action>", "<action>deny</action>", 1),
                     encoding="utf-8")

    def precheck(exported, label):
        rc = main(w + ["compare", "--input", str(backup), "--modified", str(exported),
                       "--exported", "--import-precheck", str(commands_run)])
        manifest = json.loads((_latest(work, "compare") / "manifest.json").read_text(encoding="utf-8"))
        return rc, manifest["import_precheck"]

    rc, result = precheck(same, "igual")
    assert rc == EXIT_OK and result["result"] == "IDÊNTICO" and result["differing"] == []
    import time
    time.sleep(1.1)  # run_id tem resolução de segundo
    rc, result = precheck(drift, "deriva")
    assert rc == EXIT_ERROR and result["result"] == "DIFERENTE"
    assert any("DG-RJ']/post-rulebase/security" in c for c in result["differing"])


def test_cli_validated_when_reference_is_newer_than_backup(tmp_path):
    """CLAUDE.md §16 (03/12/2026): referência >= backup permite presumir a compatibilidade."""
    import json

    work, *rest = _pipeline(tmp_path)
    assert _commands(work, *rest) == EXIT_OK
    run = _latest(work, "plan-commands")
    manifest = json.loads((run / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["cli_validated_for_version"] is True
    checks = list(csv.reader(open(run / "generation-checks.csv", encoding="utf-8", newline="")))
    row = next(r for r in checks if r[0].startswith("CLI validada para PAN-OS 11.1"))
    assert row[1] == "OK" and "não testada" in row[2]
    cli_dir = sorted((work / "cli").iterdir())[-1]
    assert "CLI CONFERIDA" in (cli_dir / "10-fase1-criar-shared.cli").read_text(encoding="utf-8")
    assert "conferida, compatibilidade presumida" in (cli_dir / "00-LEIA-ME.md").read_text(encoding="utf-8")
