"""Exclusão em cascata pela cadeia completa (0.3.15): Etapa 6 e validate.

As regras de aceite afrouxadas para a cascata (cascade_ok na Etapa 6; CASCADE_REASON no
validate) são exercidas aqui pelos comandos reais, com testes negativos: sem o motivo de
cascata, as mesmas exclusões continuam reprovando.
"""

import csv
import json

import pytest

from panorama_cleanup.cli import EXIT_ERROR, EXIT_OK, main
from panorama_cleanup.xml_reader import parse_backup
from tests.test_planner import addr, panorama, rule

GRP = '<address-group><entry name="GRP"><static><member>M</member></static></entry></address-group>'
# GRP de Shared só é usado pelo DG-A, que tem M próprio: a cópia do DG-A vai para Shared como
# GRP_DG-A (membro M_DG-A) e o GRP de Shared fica sem uso depois das fases 1-3 (cascata).
# A cópia GRP do DG-C, sem uso e idêntica, é consolidada no GRP de Shared (alvo em cascata).
CASCADE = panorama({
    "DG-A": "<address>" + addr("M", "192.0.2.1") + "</address>" + GRP + rule("RA", "GRP"),
    "DG-C": GRP,
}, shared="<address>" + addr("M", "198.51.100.9") + "</address>" + GRP)
# R do DG-B só é referenciado por U, sem uso; S de Shared (membro R) é usado no DG-C. A
# cascata é desfeita para R e a cópia R_DG-B fica sem uso no XML final (resíduo avisado).
RESIDUAL = panorama({
    "DG-B": "<address>" + addr("R", "192.0.2.7") + "</address>"
            '<address-group><entry name="U"><static><member>R</member></static></entry></address-group>',
    "DG-C": rule("RC", "S"),
}, shared="<address>" + addr("R", "198.51.100.7") + "</address>"
          '<address-group><entry name="S"><static><member>R</member></static></entry></address-group>')


def _chain(project, xml):
    backup = project.input_dir / "cascade.xml"
    backup.write_text(xml, encoding="utf-8")
    config = str(project.root / "config" / "settings.json")
    seen = set()

    def step(*args):
        assert main(["--config", config, *args]) == EXIT_OK, args
        (d,) = set(project.reports_dir.iterdir()) - seen
        seen.add(d)
        return d

    inv = step("inventory", "--input", str(backup))
    an = step("analyze", "--input", str(backup), "--inventory", str(inv))
    plan = step("plan", "--input", str(backup), "--analysis", str(an))
    conv = step("apply", "--input", str(backup), "--plan", str(plan))
    clean = step("apply", "--stage", "cleanup", "--keep-type", "tag", "--input", str(backup),
                 "--plan", str(plan), "--from-run", str(conv))
    return backup, config, plan, conv, clean


def _manifest(d):
    return json.loads((d / "manifest.json").read_text(encoding="utf-8"))


def _validate(config, backup, plan, conv, clean):
    final = _manifest(clean)["output_xml"]["path"]
    return main(["--config", config, "validate", "--input", str(backup), "--modified", final,
                 "--plan", str(plan), "--convert-run", str(conv), "--cleanup-run", str(clean)])


def test_cascade_chain_deletes_and_validate_approves(project):
    backup, config, plan, conv, clean = _chain(project, CASCADE)
    p = _manifest(plan)["summary"]
    assert p["cascade_rounds"] == 2 and p["cascade_unused"] >= 1 and p["cascade_blocked"] == 0
    m = _manifest(clean)
    assert m["status"] == "ok" and m["checks_passed"] == m["checks_total"]
    assert m["residual_unused"] == 0
    final = parse_backup(m["output_xml"]["path"])
    assert sorted(final.xpath("/config/shared/*/entry/@name")) == ["GRP_DG-A", "M_DG-A"]
    assert not final.xpath("//device-group/entry/*/entry")
    assert _validate(config, backup, plan, conv, clean) == EXIT_OK


def test_validate_rejects_cascade_deletions_without_cascade_reason(project, monkeypatch):
    # Negativo: sem reconhecer o motivo de cascata, a consolidação da cópia do DG-C no GRP de
    # Shared, excluído em cascata, volta a ser ERRO no validate.
    backup, config, plan, conv, clean = _chain(project, CASCADE)
    import panorama_cleanup.final_validation as fv
    monkeypatch.setattr(fv, "CASCADE_REASON", "outro motivo")
    assert _validate(config, backup, plan, conv, clean) == EXIT_ERROR
    (out,) = [d for d in project.reports_dir.iterdir() if "-validate-" in d.name]
    with open(out / "object-comparison.csv", encoding="utf-8", newline="") as fh:
        errors = [r for r in csv.DictReader(fh) if "ERRO" in r.values()]
    details = " | ".join(" ".join(r.values()) for r in errors)
    assert "objeto que a substitui não existe" in details


def test_end_to_end_check_rejects_used_deletion_outside_cascade(project):
    # Negativo da Etapa 6: exclusão de objeto USED no XML base (aqui o GRP do DG-A, usado pela
    # regra RA) só passa se estiver em cascade_ok; fora dele, reprova.
    from panorama_cleanup.localization import plan_with_localization
    from panorama_cleanup.xml_validator import validate_end_to_end
    backup, config, plan, conv, clean = _chain(project, CASCADE)
    lp = plan_with_localization(parse_backup(backup))
    final = parse_backup(_manifest(clean)["output_xml"]["path"])
    deleted = ["/config/devices/entry[@name='localhost.localdomain']/device-group/entry"
               "[@name='DG-A']/address-group/entry[@name='GRP']"]
    usage = {r.xpath: u.status for r, u in zip(lp.analysis.inventory.records, lp.analysis.usage)}
    assert usage[deleted[0]] == "USED"
    name = "ponta a ponta: nenhum objeto USED ou UNKNOWN excluído"
    check = lambda ok: [c for c in validate_end_to_end(lp.tree, final, {}, deleted, ok)  # noqa: E731
                        if c.name == name][0]
    assert not check(frozenset()).passed
    assert check(frozenset(deleted)).passed


def test_residual_unused_is_reported_and_validate_still_approves(project):
    backup, config, plan, conv, clean = _chain(project, RESIDUAL)
    assert _manifest(plan)["summary"]["cascade_blocked"] == 1
    m = _manifest(clean)
    assert m["status"] == "ok" and m["residual_unused"] == 1
    assert m["residual_deletable"] == 1
    with open(clean / "residual-unused-objects.csv", encoding="utf-8", newline="") as fh:
        assert [(r["scope"], r["name"], r["etapa6"]) for r in csv.DictReader(fh)] == [
            ("shared", "R_DG-B", "excluiria")]
    assert _validate(config, backup, plan, conv, clean) == EXIT_OK
    (out,) = [d for d in project.reports_dir.iterdir() if "-validate-" in d.name]
    assert _manifest(out)["residual_unused"] == 1 and _manifest(out)["residual_deletable"] == 1


# --- adulteração com o motivo de cascata preservado (revisão adversarial da 0.3.15) ---------

SHARED_GRP = "/config/shared/address-group/entry[@name='GRP']"


def _validation_errors(project):
    (out,) = [d for d in project.reports_dir.iterdir() if "-validate-" in d.name]
    with open(out / "object-comparison.csv", encoding="utf-8", newline="") as fh:
        return [r for r in csv.DictReader(fh) if r["status"] == "ERRO"]


def _tamper_original(monkeypatch, change):
    """Altera a análise do ORIGINAL vista pelo validate_final (a primeira run_analysis)."""
    import dataclasses

    import panorama_cleanup.final_validation as fv
    real, calls = fv.run_analysis, []

    def fake(tree):
        an = real(tree)
        calls.append(1)
        if len(calls) == 1:
            k = [r.xpath for r in an.inventory.records].index(SHARED_GRP)
            change(an, k, dataclasses.replace)
        return an
    monkeypatch.setattr(fv, "run_analysis", fake)


def test_cascade_target_is_planned_as_cascade_deletion(project):
    # Premissa dos testes abaixo: o GRP de Shared é o alvo da consolidação da cópia do DG-C e
    # sai em cascata.
    backup, config, plan, conv, clean = _chain(project, CASCADE)
    decisions = {d["xpath"]: d for d in json.loads((plan / "plan.json").read_text(encoding="utf-8"))["decisions"]}
    from panorama_cleanup.planner import CASCADE_REASON
    assert decisions[SHARED_GRP]["action"] == "DELETE_UNUSED"
    assert decisions[SHARED_GRP]["reason"] == CASCADE_REASON
    dg_c = [d for d in decisions.values() if d["scope"] == "DG-C" and d["name"] == "GRP"][0]
    assert (dg_c["action"], dg_c["target_scope"], dg_c["target_name"]) == (
        "CONSOLIDATE", "shared", "GRP")


def test_validate_rejects_plan_json_with_edited_decisions(project):
    # plan.json e manifest editados juntos (hash recalculado): as decisões têm de ser as
    # recalculadas sobre o backup, mesmo com as operações intactas.
    import hashlib
    backup, config, plan, conv, clean = _chain(project, CASCADE)
    pj = json.loads((plan / "plan.json").read_text(encoding="utf-8"))
    for d in pj["decisions"]:
        if d["scope"] == "DG-C" and d["name"] == "GRP":
            d["target_name"] = "OUTRO"
    (plan / "plan.json").write_text(json.dumps(pj, indent=1, ensure_ascii=False) + "\n",
                                    encoding="utf-8")
    m = _manifest(plan)
    m["outputs"]["plan.json"] = hashlib.sha256((plan / "plan.json").read_bytes()).hexdigest()
    (plan / "manifest.json").write_text(json.dumps(m), encoding="utf-8")
    assert _validate(config, backup, plan, conv, clean) == EXIT_ERROR
    (out,) = [d for d in project.reports_dir.iterdir() if "-validate-" in d.name]
    assert "decisões do plano aprovado diferem" in _manifest(out)["error"]


def test_validate_rejects_cascade_target_with_other_value(project, monkeypatch):
    backup, config, plan, conv, clean = _chain(project, CASCADE)

    def change(an, k, replace):
        an.inventory.records[k] = replace(an.inventory.records[k], value_sha256="0" * 64)
    _tamper_original(monkeypatch, change)
    assert _validate(config, backup, plan, conv, clean) == EXIT_ERROR
    assert any("tinha outro valor" in r["detail"] for r in _validation_errors(project))


def test_validate_rejects_unknown_cascade_deletion(project, monkeypatch):
    backup, config, plan, conv, clean = _chain(project, CASCADE)

    def change(an, k, replace):
        an.usage[k] = replace(an.usage[k], status="UNKNOWN")
    _tamper_original(monkeypatch, change)
    assert _validate(config, backup, plan, conv, clean) == EXIT_ERROR
    details = [r["detail"] for r in _validation_errors(project)]
    assert "excluído, mas era UNKNOWN no original" in details
    assert any("era UNKNOWN no original: " in d for d in details)


def test_validate_rejects_cascade_target_absent_from_original(project, monkeypatch):
    # Alvo fictício listado como excluído (CSV da Etapa 6 e decisão adulterados): reprova.
    import panorama_cleanup.final_validation as fv
    backup, config, plan, conv, clean = _chain(project, CASCADE)
    fake_target = "/config/shared/address-group/entry[@name='FICTICIO']"
    real = fv.validate_final

    def tampered(original, final, auth, **kw):
        auth.deleted_unused.add(fake_target)
        auth.decisions[fake_target] = dict(auth.decisions[SHARED_GRP], name="FICTICIO",
                                           xpath=fake_target)
        for d in auth.decisions.values():
            if d["scope"] == "DG-C" and d["name"] == "GRP":
                d["target_name"] = "FICTICIO"
        return real(original, final, auth, **kw)
    monkeypatch.setattr(fv, "validate_final", tampered)
    assert _validate(config, backup, plan, conv, clean) == EXIT_ERROR
    assert any("não existia no original" in r["detail"] for r in _validation_errors(project))


def test_end_to_end_check_never_accepts_unknown_or_absent_in_cascade(project):
    from panorama_cleanup.localization import plan_with_localization
    from panorama_cleanup.xml_validator import validate_end_to_end
    backup, config, plan, conv, clean = _chain(project, CASCADE)
    lp = plan_with_localization(parse_backup(backup))
    final = parse_backup(_manifest(clean)["output_xml"]["path"])
    absent = ["/config/shared/address/entry[@name='NAO_EXISTE']"]
    name = "ponta a ponta: nenhum objeto USED ou UNKNOWN excluído"
    (c,) = [c for c in validate_end_to_end(lp.tree, final, {}, absent, frozenset(absent))
            if c.name == name]
    assert not c.passed


def _rehash(run_dir, name):
    import hashlib
    m = _manifest(run_dir)
    m["outputs"][name] = hashlib.sha256((run_dir / name).read_bytes()).hexdigest()
    (run_dir / "manifest.json").write_text(json.dumps(m), encoding="utf-8")


def _rewrite_csv(path, rows):
    with open(path, encoding="utf-8", newline="") as fh:
        columns = csv.DictReader(fh).fieldnames
    with open(path, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=columns)
        w.writeheader()
        w.writerows(rows)


def _csv(path):
    with open(path, encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def test_validate_rejects_edited_stage6_deletion_list(project):
    # deleted-objects.csv da Etapa 6 e o manifest editados juntos: o validate refaz a revisão
    # da Etapa 6 sobre o XML convertido e reprova a lista que não coincide com ela.
    backup, config, plan, conv, clean = _chain(project, CASCADE)
    rows = _csv(clean / "deleted-objects.csv")
    assert any(r["xpath"] == SHARED_GRP for r in rows)
    _rewrite_csv(clean / "deleted-objects.csv", [r for r in rows if r["xpath"] != SHARED_GRP])
    _rehash(clean, "deleted-objects.csv")
    assert _validate(config, backup, plan, conv, clean) == EXIT_ERROR
    (out,) = [d for d in project.reports_dir.iterdir() if "-validate-" in d.name]
    (check,) = [r for r in _csv(out / "validation-checks.csv")
                if r["check"].startswith("exclusões da Etapa 6 idênticas")]
    assert check["result"] != "OK" and SHARED_GRP in check["detail"]


def test_validate_approves_and_runs_stage6_review_check(project):
    backup, config, plan, conv, clean = _chain(project, CASCADE)
    assert _validate(config, backup, plan, conv, clean) == EXIT_OK
    (out,) = [d for d in project.reports_dir.iterdir() if "-validate-" in d.name]
    (check,) = [r for r in _csv(out / "validation-checks.csv")
                if r["check"].startswith("exclusões da Etapa 6 idênticas")]
    assert check["result"] == "OK"


def test_validate_rejects_edited_copy_reference_updates(project):
    # reference-updates.csv do plano e o manifest editados juntos: as linhas têm de ser as
    # recalculadas (são as aplicadas às cópias criadas em Shared).
    backup, config, plan, conv, clean = _chain(project, CASCADE)
    rows = _csv(plan / "reference-updates.csv")
    copy_rows = [r for r in rows if r["applies_to"] == "cópia criada em Shared"]
    assert copy_rows
    copy_rows[0]["new"] = "OUTRO"
    _rewrite_csv(plan / "reference-updates.csv", rows)
    _rehash(plan, "reference-updates.csv")
    assert _validate(config, backup, plan, conv, clean) == EXIT_ERROR
    (out,) = [d for d in project.reports_dir.iterdir() if "-validate-" in d.name]
    assert "atualizações de referência do plano aprovado diferem" in _manifest(out)["error"]


def test_end_to_end_check_never_accepts_existing_unknown_in_cascade(project, monkeypatch):
    # Objeto que existe no original, marcado UNKNOWN e incluído em cascade_ok: reprova.
    import dataclasses

    import panorama_cleanup.xml_validator as xv
    from panorama_cleanup.localization import plan_with_localization
    backup, config, plan, conv, clean = _chain(project, CASCADE)
    lp = plan_with_localization(parse_backup(backup))
    final = parse_backup(_manifest(clean)["output_xml"]["path"])
    deleted = [SHARED_GRP]
    real, calls = xv.run_analysis, []

    def fake(tree):
        an = real(tree)
        calls.append(1)
        if len(calls) == 1:
            k = [r.xpath for r in an.inventory.records].index(SHARED_GRP)
            an.usage[k] = dataclasses.replace(an.usage[k], status="UNKNOWN")
        return an
    monkeypatch.setattr(xv, "run_analysis", fake)
    name = "ponta a ponta: nenhum objeto USED ou UNKNOWN excluído"
    (c,) = [c for c in xv.validate_end_to_end(lp.tree, final, {}, deleted, frozenset(deleted))
            if c.name == name]
    assert not c.passed and SHARED_GRP in c.detail
