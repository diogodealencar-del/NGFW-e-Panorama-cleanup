"""Vínculo por firewall, valores sem prova, pedido ao worker e bloqueio entre janelas."""
import errno
import json
import os
import subprocess
import sys
import types

import pytest
from lxml import etree

import desktop_support as support
from panorama_cleanup.comparison import device_checker, effective_changes
from tests.conftest import PROJECT_ROOT


class _Rule:
    def __init__(self, tree):
        self.element, self.scope = tree.getroot().find(".//rules/entry"), "DG"
        self.name = self.element.get("name")


def _tree(devices='<entry name="S1"><vsys><entry name="vsys1"/></vsys></entry>', rule="", name="R",
          shared="", dg="", panorama="", parent="<entry name='DG'/>"):
    body = rule or "<source><member>any</member></source>"
    return etree.ElementTree(etree.fromstring(
        f"<config><shared>{shared}</shared><devices><entry name='localhost.localdomain'>{panorama}<device-group>"
        f"<entry name='DG'><devices>{devices}</devices>{dg}<pre-rulebase><security><rules>"
        f"<entry name='{name}'>{body}</entry></rules></security></pre-rulebase></entry></device-group></entry></devices>"
        f"<readonly><devices><entry name='localhost.localdomain'><device-group>{parent}</device-group>"
        "</entry></devices></readonly></config>"))


def _pairs(a, b):
    return [(_Rule(a), _Rule(b), "")]


def _check(a, b=None, serial="S1", name="R", vsys="vsys1"):
    b = a if b is None else b
    return device_checker(a, b, _pairs(a, b))(1, serial, name, vsys)


def test_vsys_absent_from_the_only_device_group_is_rejected():
    assert _check(_tree(), vsys="vsys2") == ("Regra não se aplica ao firewall", True)
    assert _check(_tree()) == ("", True)
    assert _check(_tree(devices="<entry name='S1'/>")) == ("", True)  # sem dados de vsys: vale o serial


def test_missing_inventory_on_the_named_side_never_rejects():
    initial = _tree(devices="<entry name='OTHER'/>")
    assert _check(initial, _tree(name="NEW")) == ("", False)
    assert _check(_tree(devices=""), _tree(name="NEW")) == ("", False)
    assert _check(_tree(), serial="UNKNOWN") == ("Firewall fora do inventário", True)


def test_incomplete_hierarchy_does_not_hide_the_side_that_confirms():
    broken = _tree(parent="<entry name='DG'><parent-dg>GHOST</parent-dg></entry>")
    assert _check(broken, _tree()) == ("", True)


@pytest.mark.parametrize("target, expected", [
    ("<negate>no</negate>", ("", True)),
    ("<negate>no</negate><devices><entry name='S1'/></devices>", ("", True)),
    ("<negate>no</negate><devices><entry name='S2'/></devices>", ("Regra não se aplica ao firewall", True)),
    ("<negate>yes</negate><devices><entry name='S1'/></devices>", ("Regra não se aplica ao firewall", True)),
    ("<devices><entry name='S1'><vsys><entry name='vsys9'/></vsys></entry></devices>",
     ("Regra não se aplica ao firewall", True)),
    ("<tags><member>t</member></tags>", ("", False)),
])
def test_rule_target_is_honoured(target, expected):
    assert _check(_tree(rule=f"<target>{target}</target>")) == expected


def _address(ip):
    return f"<address><entry name='H'><ip-netmask>{ip}</ip-netmask></entry></address>"


def test_difference_under_ancestor_precedence_is_not_counted_as_proven():
    setting = "<setting><ancestor-objects-precedence>yes</ancestor-objects-precedence></setting>"
    rule = "<source><member>H</member></source>"
    a, b = (_tree(rule=rule, shared=_address("192.0.2.1"), dg=_address(ip), panorama=setting)
            for ip in ("192.0.2.2", "192.0.2.3"))
    flags, text = effective_changes(a, b, _pairs(a, b))[1]
    assert flags == {"não verificado"} and "diferença aparente" in text


@pytest.mark.parametrize("member", ["D", "G"])  # direto e dentro de um grupo estático
def test_changed_dynamic_filter_is_not_reported_as_equal(member):
    def tree(expression):
        shared = ("<address><entry name='H'><ip-netmask>192.0.2.1</ip-netmask><tag><member>t1</member></tag></entry>"
                  "</address><address-group><entry name='G'><static><member>D</member></static></entry>"
                  f"<entry name='D'><dynamic><filter>{expression}</filter></dynamic></entry></address-group>")
        return _tree(rule=f"<source><member>{member}</member></source>", shared=shared)
    a, b = tree("'t1'"), tree("'t1' or 't2'")
    assert effective_changes(a, b, _pairs(a, b))[1][0] == {"não verificado"}
    assert effective_changes(a, a, _pairs(a, a))[1][0] == set()


def _project(tmp_path):
    source = tmp_path / "original.xml"
    source.write_bytes(b'<config version="11.1.0"><shared/></config>')
    root, _ = support.new_session(source, tmp_path / "projeto")
    return root


def _report(root, name):
    return str(root / "output" / "reports" / name)


def _finish(root, step, name, basis):
    _, basis = support.begin_step(root, step, name)
    support.finish_step(root, step, name, basis, _report(root, name), True)


def test_worker_refuses_a_superseded_approval_before_generating(tmp_path):
    root = _project(tmp_path)
    _finish(root, "inventory", "inventory-1", {})
    _, basis = support.begin_step(root, "analyze", "window-a")
    request = support.step_request(root, "analyze", "window-a", basis)
    assert support.approved_state(root, request)["runs"] == basis
    for broken in ({k: v for k, v in request.items() if k != "ticket"}, {**request, "basis": {}}):
        with pytest.raises(ValueError, match="Nada foi gerado"):
            support.approved_state(root, broken)
    _finish(root, "inventory", "inventory-2", {})
    path = tmp_path / "request.json"
    support.atomic_json(path, request)
    process = subprocess.run([sys.executable, str(PROJECT_ROOT / "desktop.py"), "--engine", str(path)],
                             timeout=120, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    result = json.loads(path.with_suffix(".result.json").read_text(encoding="utf-8"))
    assert process.returncode == 1 and "Nada foi gerado" in result["error"]
    assert not list((root / "output" / "reports").glob("*/manifest.json"))


def test_approved_state_keeps_runs_outside_the_basis(tmp_path):
    """A Etapa 7 lê o inventário, que não é pré-requisito direto dela."""
    root = _project(tmp_path)
    state = support.load_session(root)
    state["runs"] = {name: _report(root, name) for name in ("inventory", "analyze", "plan", "convert", "cleanup")}
    support.atomic_json(root / "desktop-session.json", state)
    _, basis = support.begin_step(root, "commands", "window-a")
    approved = support.approved_state(root, support.step_request(root, "commands", "window-a", basis))
    assert approved["runs"]["inventory"] == _report(root, "inventory")


def test_autofilled_final_xml_is_revalidated(tmp_path):
    root = _project(tmp_path)
    state = support.load_session(root)
    state["runs"] = {"cleanup": _report(root, "cleanup-1")}
    support.atomic_json(root / "desktop-session.json", state)
    filled = (_report(root, "cleanup-1"), "final.xml")
    assert not support.stale_autofill(root, filled, "final.xml")
    state["runs"] = {}
    support.atomic_json(root / "desktop-session.json", state)
    assert support.stale_autofill(root, filled, "final.xml")
    assert not support.stale_autofill(root, filled, "outro.xml")
    assert not support.stale_autofill(root, None, "final.xml")


def _fake_windows(monkeypatch, failures):
    def locking(fd, mode, size):
        if mode == 2 and failures:
            code = failures.pop(0) if len(failures) > 1 else failures[0]
            if code:
                raise OSError(code, "simulado")
            failures.clear()

    monkeypatch.setitem(sys.modules, "msvcrt", types.SimpleNamespace(locking=locking, LK_NBLCK=2, LK_UNLCK=0))
    monkeypatch.setattr(support, "os", types.SimpleNamespace(name="nt"))


@pytest.mark.parametrize("failures, error", [
    ([errno.EINVAL], "Não foi possível bloquear"),
    ([errno.EACCES], "Outra janela mantém"),
    ([errno.EACCES, 0], None),
])
def test_windows_lock_retries_only_contention_and_gives_up(tmp_path, monkeypatch, failures, error):
    _fake_windows(monkeypatch, failures)
    lock = support.session_lock(tmp_path, timeout=0.3)
    if error:
        with pytest.raises(OSError, match=error):
            lock.__enter__()
    else:
        with lock:
            pass


def _skill_block():
    text = (PROJECT_ROOT / "skill" / "plugin.md").read_text(encoding="utf-8")
    return text.split("## Novo Panorama / novo backup", 1)[1].split("```sh\n", 1)[1].split("```", 1)[0]


@pytest.mark.skipif(os.name == "nt", reason="bloco sh; no Windows vale o procedimento próprio")
@pytest.mark.parametrize("system", ["real", "Linux"])  # "Linux": uname simulado
def test_skill_block_creates_a_private_project_once(tmp_path, system):
    clone = tmp_path / "panorama-cleanup" / "docs"
    clone.mkdir(parents=True)
    (clone / "modelo-AGENTS-projeto.md").write_text("Clone da ferramenta:\n", encoding="utf-8")
    export = tmp_path / "export.xml"
    export.write_text("<config/>", encoding="utf-8")
    script = _skill_block().replace("<cliente>-<panorama>", "cliente-exemplo").replace(
        "<AAAAMMDD>", "20260101").replace("<export>.xml", str(export))
    if system == "Linux":
        script = "uname() { echo Linux; }\n" + script
    env = {**os.environ, "HOME": str(tmp_path)}
    first = subprocess.run(["bash", "-c", script], env=env, capture_output=True, text=True)
    project = tmp_path / "panorama-trabalho" / "cliente-exemplo"
    backup = project / "input" / "cliente-exemplo-20260101.xml"
    assert first.returncode == 0, first.stderr
    assert (project.stat().st_mode & 0o777, backup.stat().st_mode & 0o777) == (0o700, 0o600)
    assert str(tmp_path / "panorama-cleanup") in (project / "AGENTS.md").read_text(encoding="utf-8")
    export.write_text("<config changed='yes'/>", encoding="utf-8")
    second = subprocess.run(["bash", "-c", script], env=env, capture_output=True, text=True)
    assert "PARADO" in second.stdout and backup.read_text(encoding="utf-8") == "<config/>"


def test_shared_rule_without_device_groups_keeps_a_proven_change():
    def tree(ip):
        return etree.ElementTree(etree.fromstring(
            f"<config><shared>{_address(ip)}<pre-rulebase><security><rules><entry name='R'><source><member>H</member>"
            "</source></entry></rules></security></pre-rulebase></shared><devices><entry name='localhost.localdomain'/>"
            "</devices></config>"))

    def rule(t):
        r = _Rule(t)
        r.scope = "shared"
        return r
    a, b = tree("192.0.2.1"), tree("192.0.2.2")
    assert effective_changes(a, b, [(rule(a), rule(b), "")])[1][0] == {"valores"}


@pytest.mark.parametrize("outcome", ["sucesso", "falha", "superado"])
def test_app_poll_records_the_run_as_a_path(tmp_path, monkeypatch, outcome):
    tk = pytest.importorskip("tkinter")
    from tkinter import messagebox
    import desktop

    root = _project(tmp_path)
    seen = {}

    def scenario(app):
        state, app.basis = support.begin_step(root, "inventory", "mine")
        app.set_project(root, state)
        if outcome == "superado":
            support.begin_step(root, "inventory", "other")
        run = _report(root, "inventory-1")
        request = tmp_path / "request.json"
        code = 1 if outcome == "falha" else 0
        support.atomic_json(request.with_suffix(".result.json"), {"code": code, "run": run, "error": ""})
        app.ticket, app.current_step, app.request_path, app.log_offset = "mine", "inventory", request, 0
        app.process = types.SimpleNamespace(poll=lambda: code, returncode=code)
        app.poll()
        seen.update(runs=support.load_session(root)["runs"], last=app.last_run, run=run)
        app.destroy()

    for name in ("showerror", "showinfo", "showwarning", "askyesno"):
        monkeypatch.setattr(messagebox, name, lambda *a, **k: False)
    monkeypatch.setattr(tk.Tk, "mainloop", lambda app, n=0: scenario(app))
    try:
        desktop.gui()
    except tk.TclError as exc:
        pytest.skip(f"sem ambiente gráfico: {exc}")
    assert seen["runs"] == ({"inventory": seen["run"]} if outcome == "sucesso" else {})
    assert seen["last"] == (("inventory", seen["run"]) if outcome == "falha" else None)


def test_session_rejects_a_run_that_is_not_a_path():
    with pytest.raises(TypeError, match="caminho"):
        support.accept_result({"runs": {}}, "inventory", ("inventory", "x"), True)


@pytest.mark.parametrize("vsys, expected", [
    ("Financeiro", ("", False)), ("-", ("", False)), ("VSYS1", ("", True)),
    ("vsys2", ("Regra não se aplica ao firewall", True)),
])
def test_only_a_vsys_identifier_excludes_a_rule(vsys, expected):
    assert _check(_tree(), vsys=vsys) == expected


def test_one_confirming_side_does_not_hide_the_unchecked_one():
    assert _check(_tree(), _tree(devices="<entry name='OTHER'/>")) == ("", False)


def test_target_excludes_even_without_device_assignments():
    rule = "<target><devices><entry name='S2'/></devices></target>"
    assert _check(_tree(devices="", rule=rule)) == ("Regra não se aplica ao firewall", True)
    assert _check(_tree(devices="", rule=rule), serial="S2") == ("", False)


@pytest.mark.parametrize("target", [
    "<devices><entry/></devices>", "<negate>talvez</negate><devices><entry name='S2'/></devices>",
])
def test_incomplete_target_is_not_proof(target):
    assert _check(_tree(rule=f"<target>{target}</target>")) == ("", False)


def test_link_counters_appear_even_when_zero(tmp_path):
    from panorama_cleanup.traffic_report import traffic
    log = tmp_path / "t.csv"
    log.write_text("Rule,Type,Action\n", encoding="utf-8")
    counts = traffic(log, [])[0]
    assert counts["Linhas vinculadas só pelo nome"] == 0
    assert "Linhas só pelo nome sem conferência completa de firewall" in dict(counts.items())


@pytest.mark.parametrize("other", ["conclui", "começa"])
def test_same_step_in_another_window_during_confirmation_blocks_the_start(tmp_path, other):
    root = _project(tmp_path)
    _finish(root, "inventory", "inventory-1", {})
    confirmed = support.approval(support.load_session(root), "analyze")
    if other == "conclui":
        _finish(root, "analyze", "analyze-b", {})
    else:
        support.begin_step(root, "analyze", "window-b")
    with pytest.raises(ValueError, match="durante a confirmação"):
        support.begin_step(root, "analyze", "window-a", confirmed)


@pytest.mark.skipif(os.name == "nt", reason="bloqueio POSIX")
def test_posix_lock_gives_up_after_the_deadline(tmp_path):
    with support.session_lock(tmp_path):
        with pytest.raises(TimeoutError, match="Outra janela mantém"):
            support.session_lock(tmp_path, timeout=0.2).__enter__()
    with support.session_lock(tmp_path, timeout=0.2):
        pass


def test_window_follows_the_other_one_and_revalidates_after_saving(tmp_path, monkeypatch):
    tk = pytest.importorskip("tkinter")
    from tkinter import filedialog, messagebox
    import desktop

    root = _project(tmp_path)
    final = tmp_path / "final.xml"
    final.write_text("<config/>", encoding="utf-8")
    run = root / "output" / "reports" / "cleanup-1"
    run.mkdir(parents=True)
    support.atomic_json(run / "manifest.json", {"output_xml": {"path": str(final)}})
    state = support.load_session(root)
    state["runs"] = {"inventory": _report(root, "inventory-1"), "cleanup": str(run)}
    support.atomic_json(root / "desktop-session.json", state)
    errors, started, seen = [], [], {}

    def other_window_while_saving(**kwargs):
        support.begin_step(root, "inventory", "window-b")
        return str(tmp_path / "saida.xlsx")

    def find(widget, text):
        for child in widget.winfo_children():
            if child.winfo_class() == "TButton" and child.cget("text") == text:
                return child
            if found := find(child, text):
                return found

    def scenario(app):
        app.set_project(root, support.load_session(root))
        app.start_worker = lambda *args: started.append(args)
        app.open_comparison()
        find(app, "Gerar relatório Excel").invoke()
        app.watch_session()
        seen["runs"] = app.session["runs"]
        app.destroy()

    monkeypatch.setattr(filedialog, "asksaveasfilename", other_window_while_saving)
    monkeypatch.setattr(messagebox, "showerror", lambda title, text, **k: errors.append(text))
    monkeypatch.setattr(tk.Tk, "mainloop", lambda app, n=0: scenario(app))
    try:
        desktop.gui()
    except tk.TclError as exc:
        pytest.skip(f"sem ambiente gráfico: {exc}")
    assert not started and "invalidou" in errors[0]
    assert seen["runs"] == {}
