"""Regressões da revisão independente (GPT) de 04/12/2026."""
import io
import json
import os
import stat

import pytest
from lxml import etree

from desktop_support import new_session, write_guide
from panorama_cleanup import cli as cli_module
from panorama_cleanup import generate_cli as gen
from panorama_cleanup.cli import EXIT_ERROR, EXIT_OK, main
from panorama_cleanup.shared_converter import serialize
from panorama_cleanup.traffic_report import timestamp
from tests.test_portability import _commands, _latest, _pipeline

posix = pytest.mark.skipif(os.name == "nt", reason="permissões e links POSIX")


@posix
@pytest.mark.parametrize("link", [os.symlink, os.link])
def test_rejection_marker_never_writes_through_a_link(tmp_path, link):
    backup = tmp_path / "backup.xml"
    backup.write_text("<config/>", encoding="utf-8")
    out = tmp_path / "gen"
    out.mkdir()
    link(backup, out / gen.REJECTION_FILE)
    gen.write_rejection(out, "run", ["x"])
    assert backup.read_text(encoding="utf-8") == "<config/>"
    assert "NÃO APROVADA" in (out / gen.REJECTION_FILE).read_text(encoding="utf-8")


def test_no_approval_when_manifest_cannot_be_written(tmp_path, monkeypatch):
    work, *rest = _pipeline(tmp_path)
    original = cli_module.write_manifest

    def fail(ctx, settings, extra=None):
        if (extra or {}).get("stage") == "commands" and extra.get("status") == "ok":
            raise OSError("disco cheio")
        return original(ctx, settings, extra)

    monkeypatch.setattr(cli_module, "write_manifest", fail)
    with pytest.raises(OSError):
        _commands(work, *rest)
    out = sorted((work / "cli").iterdir())[-1]
    assert not (out / "APROVADO").exists()
    assert (out / "REPROVADO.txt").is_file()


def test_approval_hash_in_manifest_matches_file(tmp_path):
    from panorama_cleanup.run_context import sha256_file

    work, *rest = _pipeline(tmp_path)
    assert _commands(work, *rest) == EXIT_OK
    manifest = json.loads((_latest(work, "plan-commands") / "manifest.json").read_text(encoding="utf-8"))
    out = sorted((work / "cli").iterdir())[-1]
    assert manifest["command_files"]["APROVADO"] == sha256_file(out / "APROVADO")
    for name in ("01-precheck.md", "70-importacao-xml-final.md"):
        text = (out / name).read_text(encoding="utf-8")
        assert "Bloqueio de configuração obrigatório" in text
        assert "até a decisão de commit (ou o descarte do candidate)" in text


@pytest.mark.parametrize("tamper", ["omit", "invalid", "rejected"])
def test_import_precheck_refuses_tampered_generation(tmp_path, tamper):
    work, w, backup, plan, convert, cleanup = _pipeline(tmp_path)
    assert _commands(work, w, backup, plan, convert, cleanup) == EXIT_OK
    run = _latest(work, "plan-commands")
    manifest = json.loads((run / "manifest.json").read_text(encoding="utf-8"))
    if tamper == "omit":
        manifest["import_containers"] = manifest["import_containers"][:-1]
    elif tamper == "invalid":
        manifest["import_containers"][0] = "/config/["
    else:
        out = sorted((work / "cli").iterdir())[-1]
        (out / "REPROVADO.txt").write_text("x", encoding="utf-8")
    (run / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    assert main(w + ["compare", "--input", str(backup), "--modified", str(convert_copy(tmp_path, backup)),
                     "--exported", "--import-precheck", str(run)]) == EXIT_ERROR
    result = json.loads((_latest(work, "compare") / "manifest.json").read_text(encoding="utf-8"))
    assert result["status"] == "error"
    reason = {"omit": "difere da lista do roteiro", "invalid": "lista do roteiro",
              "rejected": "marcada como REPROVADA"}[tamper]
    assert reason in result["error"]


def _compare_error(work):
    return json.loads((_latest(work, "compare") / "manifest.json").read_text(encoding="utf-8"))["error"]


def convert_copy(tmp_path, backup):
    copy = tmp_path / "export.xml"
    copy.write_bytes(backup.read_bytes())
    return copy


@posix
def test_desktop_project_and_backup_copy_are_private(tmp_path):
    previous = os.umask(0o022)
    try:
        backup = tmp_path / "b.xml"
        backup.write_text("<config/>", encoding="utf-8")
        root, state = new_session(backup, tmp_path / "proj")
    finally:
        os.umask(previous)
    assert stat.S_IMODE(os.stat(root).st_mode) == 0o700
    assert stat.S_IMODE(os.stat(state["input"]).st_mode) == 0o600


@posix
def test_guide_import_does_not_follow_links(tmp_path):
    outside = tmp_path / "backup.xml"
    outside.write_text("original", encoding="utf-8")
    root = tmp_path / "proj"
    root.mkdir()
    target = write_guide(root, "11.1", "guia")
    target.unlink()
    os.symlink(outside, target)
    write_guide(root, "11.1", "novo")
    assert outside.read_text(encoding="utf-8") == "original" and target.read_text(encoding="utf-8") == "novo"
    other = tmp_path / "proj2"
    other.mkdir()
    (tmp_path / "fora").mkdir()
    os.symlink(tmp_path / "fora", other / "docs")
    with pytest.raises(ValueError):
        write_guide(other, "11.1", "x")
    assert not any((tmp_path / "fora").iterdir())


def test_serialize_keeps_comment_and_pi_text():
    source = b'<?xml version="1.0"?>\n<!-- ref &#65; --><config a="&#233;"><?p &#66;?><!-- &#67; --></config>\n'
    out = serialize(etree.parse(io.BytesIO(source)), source)
    for literal in (b"<!-- ref &#65; -->", b"<?p &#66;?>", b"<!-- &#67; -->", b'a="&#xE9;"'):
        assert literal in out


def test_serialize_keeps_non_ascii_comment_in_document_encoding():
    source = '<?xml version="1.0" encoding="utf-8"?>\n<config a="é"><!-- ação --></config>\n'.encode()
    out = serialize(etree.parse(io.BytesIO(source)), source)
    assert "<!-- ação -->".encode() in out and b'a="&#xE9;"' in out


def test_timestamps_with_offsets_are_compared_by_instant():
    a, b = timestamp("2026-01-01T10:00:00+03:00"), timestamp("2026-01-01T09:00:00+00:00")
    assert min(a, b) == a == "2026-01-01 07:00:00+00:00"
    assert timestamp("2026/11/10 10:00:00") == "2026-11-10 10:00:00"


# --- segunda revisão (correções de 04/12) --------------------------------------

@pytest.mark.parametrize("encoding,declared", [("utf-16", "UTF-16"), ("latin-1", "ISO-8859-1"),
                                               ("utf-8", "UTF-8")])
def test_serialize_output_rereads_with_same_comment(tmp_path, encoding, declared):
    source = f'<?xml version="1.0" encoding="{declared}"?>\n<config a="é"><!-- ação --><?p é?></config>\n'.encode(encoding)
    out = serialize(etree.parse(io.BytesIO(source)), source)
    root = etree.fromstring(out)
    assert [n.text for n in root] == [" ação ", "é"] and root.get("a") == "é"


def _generation(tmp_path):
    work, w, backup, plan, convert, cleanup = _pipeline(tmp_path)
    assert _commands(work, w, backup, plan, convert, cleanup) == EXIT_OK
    return work, w, backup, _latest(work, "plan-commands"), sorted((work / "cli").iterdir())[-1]


def _precheck(w, backup, run, tmp_path):
    return main(w + ["compare", "--input", str(backup), "--modified", str(convert_copy(tmp_path, backup)),
                     "--exported", "--import-precheck", str(run)])


@pytest.mark.parametrize("marker", ["absent", "empty", "other-run", "link"])
def test_import_precheck_requires_the_marker_of_this_generation(tmp_path, marker):
    if marker == "link" and os.name == "nt":
        pytest.skip("links POSIX")
    work, w, backup, run, out = _generation(tmp_path)
    approval = out / "APROVADO"
    original = approval.read_bytes()
    approval.unlink()
    if marker == "empty":
        approval.write_bytes(b"")
    elif marker == "other-run":
        files = {p.name: p for p in out.glob("*.tsv")}
        approval.write_bytes(gen.approval_text(files, "outro-run").encode("utf-8"))
    elif marker == "link":
        (tmp_path / "copia").write_bytes(original)
        os.symlink(tmp_path / "copia", approval)
    assert _precheck(w, backup, run, tmp_path) == EXIT_ERROR
    reason = "diferente do gerado" if marker in ("empty", "other-run") else "ausente, é um link"
    error = _compare_error(work)
    assert "APROVADO" in error and reason in error


def test_import_precheck_control_accepts_intact_generation(tmp_path):
    work, w, backup, run, _ = _generation(tmp_path)
    assert _precheck(w, backup, run, tmp_path) == EXIT_OK


@pytest.mark.parametrize("rejection_also_fails", [False, True])
def test_failed_publication_after_manifest_leaves_no_approval(tmp_path, monkeypatch,
                                                              rejection_also_fails):
    def fail(*args):
        raise OSError("falha ao publicar")

    def fail_rejection(*args):
        raise OSError("falha ao reprovar")

    monkeypatch.setattr(gen, "publish_approval", fail)
    if rejection_also_fails:
        monkeypatch.setattr(gen, "write_rejection", fail_rejection)
    work, w, backup, plan, convert, cleanup = _pipeline(tmp_path)
    with pytest.raises(OSError, match="falha ao publicar"):
        _commands(work, w, backup, plan, convert, cleanup)
    out = sorted((work / "cli").iterdir())[-1]
    assert not (out / "APROVADO").exists() and not list(out.glob(".*.tmp"))
    assert (out / "REPROVADO.txt").exists() is not rejection_also_fails
    assert _precheck(w, backup, _latest(work, "plan-commands"), tmp_path) == EXIT_ERROR
    expected = "ausente, é um link" if rejection_also_fails else "marcada como REPROVADA"
    assert expected in _compare_error(work)


def test_import_precheck_invalid_xpath_is_an_analysis_error():
    from panorama_cleanup.errors import AnalysisError

    tree = etree.fromstring("<config/>")
    with pytest.raises(AnalysisError, match="XPath inválido"):
        cli_module.import_precheck(tree, tree, ["/config/["])


@posix
def test_failed_copy_leaves_nothing_and_can_be_retried(tmp_path, monkeypatch):
    import desktop_support

    backup = tmp_path / "b.xml"
    backup.write_text("<config/>", encoding="utf-8")
    destination = tmp_path / "proj"

    def fail(*args):
        raise OSError("leitura falhou")

    with monkeypatch.context() as m:
        m.setattr(desktop_support.shutil, "copyfileobj", fail)
        with pytest.raises(OSError, match="leitura falhou"):
            new_session(backup, destination)
    assert not destination.exists() and backup.read_text(encoding="utf-8") == "<config/>"
    new_session(backup, destination)


def test_timestamp_out_of_range_is_ignored():
    assert timestamp("0001-01-01T00:00:00+01:00") == ""


def test_same_instant_in_two_offsets_counts_one_session(tmp_path):
    from panorama_cleanup import traffic_report

    class Element:
        def get(self, key, default=""):
            return default

    class Rule:
        base, name, scope, element = "pre-rulebase/security", "R1", "DG-A", Element()

    path = tmp_path / "t.csv"
    path.write_text("Rule,Type,Action,Serial Number,Virtual System,Session ID,Start Time\n"
                    "R1,TRAFFIC,allow,001,vsys1,7,2026-01-01T10:00:00+03:00\n"
                    "R1,TRAFFIC,allow,001,vsys1,7,2026-01-01T07:00:00+00:00\n", encoding="utf-8")
    counts, rules, *_ = traffic_report.traffic(path, [(Rule(), Rule(), "Igual")])
    assert counts["Linhas vinculadas"] == 2 and rules[1]["Sessões identificáveis"] == 1
