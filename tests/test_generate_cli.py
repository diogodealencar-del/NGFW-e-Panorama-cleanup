import subprocess

import pytest
from lxml import etree

from panorama_cleanup.generate_cli import (
    ApiOp, CommandError, build_api_ops, cli_commands, same_config, simulate_xmlapi, xpath_tokens,
)
from tests.test_cleanup import converted
from tests.conftest import FIXTURES, needs_bash

DG = "/config/devices/entry[@name='localhost.localdomain']/device-group/entry[@name='DG-RJ']"


def op(action, xpath, element=""):
    return ApiOp(1, 1, "CREATE_SHARED", action, xpath, element, "", "")


def test_xpath_tokens():
    assert xpath_tokens("/config/shared/address/entry[@name='A B']") == ["shared", "address", "A B"]
    assert xpath_tokens(f"{DG}/post-rulebase/security/rules/entry[@name='R 1']/destination") == [
        "device-group", "DG-RJ", "post-rulebase", "security", "rules", "R 1", "destination"]
    with pytest.raises(CommandError):
        xpath_tokens("/config/devices/entry[@name='localhost.localdomain']/template/entry[@name='T']")


def test_create_address_cli():
    el = "<entry name=\"WEB 01\"><ip-netmask>192.0.2.1</ip-netmask><description>srv web</description>" \
         "<tag><member>PROD</member></tag></entry>"
    assert cli_commands(op("set", "/config/shared/address", el)) == [
        'set shared address "WEB 01" ip-netmask 192.0.2.1',
        'set shared address "WEB 01" description "srv web"',
        'set shared address "WEB 01" tag [ PROD ]',
    ]


def test_create_service_and_group_cli():
    svc = "<entry name=\"TCP-443\"><protocol><tcp><port>443</port><override><no/></override></tcp></protocol></entry>"
    assert cli_commands(op("set", "/config/shared/service", svc)) == [
        "set shared service TCP-443 protocol tcp port 443",
        "set shared service TCP-443 protocol tcp override no",
    ]
    grp = "<entry name=\"G\"><static><member>A</member><member>B C</member></static></entry>"
    assert cli_commands(op("set", "/config/shared/address-group", grp)) == [
        'set shared address-group G static [ A "B C" ]']


def test_rule_field_edit_cli_preserves_order():
    xpath = f"{DG}/post-rulebase/security/rules/entry[@name='R1']/destination"
    el = "<destination><member>Z</member><member>A_DG-RJ</member></destination>"
    assert cli_commands(ApiOp(1, 2, "UPDATE_RULE_REFERENCE", "edit", xpath, el, "", "")) == [
        'delete device-group DG-RJ post-rulebase security rules R1 destination',
        'set device-group DG-RJ post-rulebase security rules R1 destination [ Z A_DG-RJ ]',
    ]


def test_leaf_field_edit_cli():
    xpath = f"{DG}/post-rulebase/nat/rules/entry[@name='N1']/service"
    assert cli_commands(ApiOp(1, 2, "UPDATE_RULE_REFERENCE", "edit", xpath,
                              "<service>S_DG-RJ</service>", "", ""))[-1] == (
        "set device-group DG-RJ post-rulebase nat rules N1 service S_DG-RJ")


def test_delete_cli():
    assert cli_commands(ApiOp(1, 3, "DELETE_LOCAL_COPY", "delete",
                              f"{DG}/address/entry[@name='X']", "", "", "")) == [
        "delete device-group DG-RJ address X"]


@pytest.mark.parametrize("text", ["linha1\nlinha2", 'com "aspas"', "com [colchete]", "Máquina",
                                  "barra \\ invertida"])
def test_unsafe_values_have_no_cli(text):
    el = etree.Element("entry", name="X")
    etree.SubElement(el, "description").text = text
    with pytest.raises(CommandError):
        cli_commands(op("set", "/config/shared/address", etree.tostring(el, encoding="unicode")))


def test_api_ops_reproduce_converted_and_final():
    from panorama_cleanup.analysis import run_analysis
    from panorama_cleanup.cleanup import deletion_operations, review_candidates
    from panorama_cleanup.shared_converter import apply_plan

    original, ops, res, values = converted(FIXTURES / "panorama_deps.xml")
    cands = review_candidates(res.tree, run_analysis(res.tree), ops, values)
    confirmed = deletion_operations(cands)
    final = apply_plan(res.tree, confirmed, [], phases=(4,)).tree
    api = build_api_ops(ops, confirmed, res.tree, final, original)
    wrapped = [o for o in api if o.action == "set" and o.xpath == "/config/shared"]
    assert {etree.fromstring(o.element).tag for o in wrapped} == {"application-group", "application-filter"}
    assert sorted(line for o in wrapped for line in cli_commands(o)) == [
        "set shared application-filter FILTER-1 risk [ 5 ]",
        "set shared application-group APPS-WEB members [ web-browsing ]",
    ]
    assert same_config(simulate_xmlapi(original, [o for o in api if o.phase < 4]), res.tree)
    assert same_config(simulate_xmlapi(original, api), final)
    assert not same_config(simulate_xmlapi(original, api[:-1]), final)


@needs_bash
def test_runner_dry_run_sends_nothing(tmp_path):
    from panorama_cleanup.generate_cli import RUNNER

    runner = tmp_path / "run-xmlapi.sh"
    runner.write_text(RUNNER, encoding="utf-8")
    tsv = tmp_path / "ops.tsv"
    tsv.write_text("seq\tphase\taction\txpath\telement\n1\t1\tdelete\t/config/shared/address/entry[@name='X']\t\n", encoding="utf-8")
    result = subprocess.run(["bash", str(runner), str(tsv)], capture_output=True, text=True,
                            env={"PATH": "/usr/bin:/bin"})
    assert result.returncode == 0
    assert "nada será enviado" in result.stdout
    assert subprocess.run(["bash", "-n", str(runner)]).returncode == 0


class _Meta(dict):
    """meta mínimo para documents(): qualquer chave ausente vira um texto fixo."""

    def __missing__(self, key):
        return "X"


@pytest.mark.parametrize("counts, expected", [
    ({0: 94, 1: 10, 2: 5, 3: 12, 4: 7, 5: 3},
     ["05-fase0-copias-locais", "10-fase1-criar-shared", "20-fase2-atualizar-referencias",
      "30-fase3-excluir-copias-locais", "40-fase4-excluir-nao-utilizados",
      "41-fase4-excluir-tags-nao-utilizadas"]),
    ({0: 0, 1: 10, 2: 5, 3: 12, 4: 7, 5: 0},
     ["10-fase1-criar-shared", "20-fase2-atualizar-referencias",
      "30-fase3-excluir-copias-locais", "40-fase4-excluir-nao-utilizados"]),
])
def test_readme_order_lists_every_phase_file(counts, expected):
    """Regressão: a fase 0 era gravada mas não constava da ordem de execução do LEIA-ME."""
    import re
    from panorama_cleanup.generate_cli import documents

    readme = documents(_Meta(device_groups=["DG-RJ"], containers=[]), counts)["00-LEIA-ME.md"]
    order = readme.split("## Ordem de execução", 1)[1].split("\n\n", 2)[1]
    rows = [line for line in order.splitlines() if line.startswith("| ") and "Passo" not in line
            and not line.startswith("| — |")]
    stems = [m.group(1) for line in rows for m in [re.search(r"`(\d\d-fase[^`.]+)\.tsv`", line)] if m]
    assert stems == expected
    assert [line.split("|")[1].strip() for line in rows] == [str(i) for i in range(len(rows))]
    assert rows[0].startswith("| 0 | `01-precheck.md`") and "02-backup.cli" in rows[1]
    assert "60-commit-e-push.md" in rows[-1]
    if counts[0]:
        assert f"| `05-fase0-copias-locais.tsv` / `.cli` | {counts[0]} |" in readme


def test_validation_doc_uses_validate_only_yes_and_lists_dgs():
    """Regressão: <validate-only></validate-only> vazio é recusado pelo Panorama 11.1."""
    from panorama_cleanup.generate_cli import documents

    meta = _Meta(device_groups=["DG-RJ", 'DG "X"'], containers=[])
    doc = documents(meta, {0: 0, 1: 1, 2: 1, 3: 1, 4: 1, 5: 0})["50-validacao.md"]
    assert "<validate-only></validate-only>" not in doc.split("A forma vazia", 1)[0]
    assert ("<commit-all><shared-policy><validate-only>yes</validate-only><device-group>"
            '<entry name="DG-RJ"/><entry name="DG &quot;X&quot;"/></device-group>'
            "</shared-policy></commit-all>") in doc
    assert "type=op&cmd=<validate><full></full></validate>" in doc


def test_stage9_template_lists_every_phase_file():
    """Regressão: o modelo da Etapa 9 omitia a fase 0 em A3 e B2."""
    from panorama_cleanup.generate_cli import PHASE_FILES
    from tests.conftest import PROJECT_ROOT

    text = (PROJECT_ROOT / "docs" / "modelo-etapa-09.md").read_text(encoding="utf-8")
    lab = next(line for line in text.splitlines() if line.startswith("| A3 |"))
    prod = "\n".join(line for line in text.splitlines() if line.startswith("| B2."))
    for key, stem, _ in PHASE_FILES:
        if key == 5:
            continue  # tags: nunca removidas (docs/arquitetura.md)
        assert f"{stem}.tsv" in prod, stem
        assert (f"{stem}.tsv" if key == 0 else f"`{stem[:3]}…`") in lab, stem
    assert "<validate-only></validate-only>" not in text


# --- run-xmlapi.sh: aprovação da geração (F-01) e chave fora dos argumentos (F-08) ---------

FAKE_CURL = r'''#!/usr/bin/env bash
# curl falso: registra argv e o conteúdo de cada "-H @arquivo"; nunca acessa a rede.
printf '%s\n' "$@" >> "$FAKE_DIR/argv.log"
for a in "$@"; do
  case "$a" in @*) cat "${a#@}" >> "$FAKE_DIR/headers.log" ;; esac
done
echo '<response status="success" code="20"><msg>command succeeded</msg></response>'
'''

TSV = ("seq\tphase\taction\txpath\telement\n"
       "1\t1\tdelete\t/config/shared/address/entry[@name='X']\t\n"
       "2\t1\tdelete\t/config/shared/address/entry[@name='Y']\t\n")


def _runner_env(tmp_path, approve=True, reject=False):
    import hashlib
    from panorama_cleanup.generate_cli import APPROVAL_FILE, REJECTION_FILE, RUNNER

    gen_dir = tmp_path / "gen"
    gen_dir.mkdir()
    (gen_dir / "run-xmlapi.sh").write_text(RUNNER, encoding="utf-8")
    tsv = gen_dir / "10-fase1.tsv"
    tsv.write_text(TSV, encoding="utf-8")
    if approve:
        digest = hashlib.sha256(tsv.read_bytes()).hexdigest()
        (gen_dir / APPROVAL_FILE).write_text(f"# comentário\n{digest}  {tsv.name}\n", encoding="utf-8")
    if reject:
        (gen_dir / REJECTION_FILE).write_text("reprovado\n", encoding="utf-8")
    fake = tmp_path / "bin"
    fake.mkdir()
    (fake / "curl").write_text(FAKE_CURL, encoding="utf-8")
    (fake / "curl").chmod(0o755)
    env = {"PATH": f"{fake}:/usr/bin:/bin", "FAKE_DIR": str(tmp_path), "CONFIRM_EXECUTE": "yes",
           "PANORAMA_HOST": "panorama.invalid", "PANORAMA_API_KEY": "CHAVE-FICTICIA-123"}
    return gen_dir, tsv, env


def _run(gen_dir, tsv, env):
    return subprocess.run(["bash", str(gen_dir / "run-xmlapi.sh"), str(tsv)],
                          capture_output=True, text=True, env=env)


@needs_bash
def test_runner_sends_approved_file_and_key_never_in_argv(tmp_path):
    gen_dir, tsv, env = _runner_env(tmp_path)
    result = _run(gen_dir, tsv, env)
    assert result.returncode == 0, result.stderr
    assert "Concluído: 2 de 2" in result.stdout  # o curl não consumiu o stdin do laço
    argv = (tmp_path / "argv.log").read_text(encoding="utf-8")
    assert "CHAVE-FICTICIA-123" not in argv
    assert (tmp_path / "headers.log").read_text(encoding="utf-8").splitlines() == ["X-PAN-KEY: CHAVE-FICTICIA-123"] * 2


@needs_bash
@pytest.mark.parametrize("approve, reject, tamper", [
    (False, False, False),   # sem APROVADO
    (True, True, False),     # REPROVADO.txt presente
    (True, False, True),     # .tsv alterado depois da aprovação
])
def test_runner_refuses_without_valid_approval(tmp_path, approve, reject, tamper):
    gen_dir, tsv, env = _runner_env(tmp_path, approve=approve, reject=reject)
    if tamper:
        tsv.write_text(TSV + "3\t1\tdelete\t/config/shared/address/entry[@name='Z']\t\n", encoding="utf-8")
    result = _run(gen_dir, tsv, env)
    assert result.returncode == 3
    assert "RECUSADO" in result.stderr
    assert not (tmp_path / "argv.log").exists()  # nada foi enviado


@needs_bash
def test_runner_dry_run_refused_when_rejected(tmp_path):
    gen_dir, tsv, env = _runner_env(tmp_path, reject=True)
    env.pop("CONFIRM_EXECUTE")
    result = _run(gen_dir, tsv, env)
    assert result.returncode == 3 and not (tmp_path / "argv.log").exists()


# --- roteiro de push: hierarquia calculada do backup (F-02) -------------------------------

def test_hierarchy_note_reports_nested_and_unknown_dgs():
    from panorama_cleanup.generate_cli import hierarchy_note

    flat = hierarchy_note([("DG-RJ", "shared"), ("DG-BH", "shared")])
    assert "todos os DGs são filhos diretos de Shared" in flat
    nested = hierarchy_note([("DG-BH", "shared"), ("DG-BH-FILIAL", "DG-BH")])
    assert "filhos diretos" not in nested and "`DG-BH-FILIAL` (filho de `DG-BH`)" in nested
    unknown = hierarchy_note([("DG-X", "UNKNOWN")])
    assert "filhos diretos" not in unknown and "DESCONHECIDA" in unknown and "`DG-X`" in unknown
    assert "filhos diretos" not in hierarchy_note(None)


def test_commit_doc_uses_fixture_hierarchy():
    """Regressão: o texto fixo dizia que todos os DGs eram filhos diretos de Shared."""
    from panorama_cleanup.generate_cli import documents
    from panorama_cleanup.xml_reader import parse_backup, read_device_groups

    tree = parse_backup(FIXTURES / "panorama_deps.xml")
    dgs, _ = read_device_groups(tree)
    meta = _Meta(device_groups=[d.name for d in dgs], containers=[],
                 dg_parents=[(d.name, d.parent) for d in dgs])
    doc = documents(meta, {0: 0, 1: 1, 2: 1, 3: 1, 4: 1, 5: 0})["60-commit-e-push.md"]
    assert "todos os DGs são filhos diretos" not in doc
    assert "`DG-BH-FILIAL` (filho de `DG-BH`)" in doc


def test_import_containers_drop_nested_and_put_shared_first():
    from panorama_cleanup.generate_cli import import_containers

    dg = "/config/devices/entry[@name='localhost.localdomain']/device-group/entry[@name='DG-RJ']"
    got = import_containers([f"{dg}/address", "/config/shared/address", "/config/shared",
                             f"{dg}/post-rulebase/security", "/config/shared/service"])
    assert got == ["/config/shared", f"{dg}/address", f"{dg}/post-rulebase/security"]


def test_import_doc_is_main_path_with_integrity_check():
    from panorama_cleanup.generate_cli import documents

    dg = "/config/devices/entry[@name='localhost.localdomain']/device-group/entry[@name='DG-RJ']"
    meta = _Meta(device_groups=["DG-RJ"], containers=[f"{dg}/address", "/config/shared/address"],
                 final_name="b.final.xml", final_sha="abc")
    docs = documents(meta, {0: 0, 1: 1, 2: 1, 3: 1, 4: 1, 5: 0})
    assert "70-alternativa-load-config-partial.md" not in docs
    doc = docs["70-importacao-xml-final.md"]
    assert "shasum -a 256 -c b.final.xml.sha256" in doc and "validate --exported" in doc
    assert "(y or n)" in doc and "não** faça commit entre as cargas" in doc
    assert doc.index("`shared/address`") < doc.index("device-group/entry[@name='DG-RJ']/address`")
    readme = docs["00-LEIA-ME.md"]
    assert readme.index("importação do XML final (ensaiada no laboratório, não em produção)") < readme.index(
        "## Ordem de execução pela XML API")


def test_commit_or_push_lines_detects_commit_all_and_push(tmp_path):
    """F-06: a verificação também pega commit-all (push do Panorama), push e ação fora de config."""
    from panorama_cleanup.generate_cli import commit_or_push_lines

    ok_tsv = tmp_path / "10.tsv"
    ok_tsv.write_text("seq\tphase\taction\txpath\telement\n1\t1\tset\t/config/shared/address\t<x/>\n", encoding="utf-8")
    ok_cli = tmp_path / "10.cli"
    ok_cli.write_text("# commit não é executado aqui\nset shared address X ip-netmask 198.51.100.11\n"
                      "set shared address X description \"commit later\"\n", encoding="utf-8")
    assert commit_or_push_lines({"10.tsv": ok_tsv, "10.cli": ok_cli}) == []
    for text in ("commit\n", "commit-all shared-policy device-group DG\n", "push\n", "  Commit force\n"):
        bad = tmp_path / "x.cli"
        bad.write_text(text, encoding="utf-8")
        assert commit_or_push_lines({"x.cli": bad}), text
    bad_tsv = tmp_path / "x.tsv"
    bad_tsv.write_text("seq\tphase\taction\txpath\telement\n1\t1\tcommit\t\t\n", encoding="utf-8")
    assert commit_or_push_lines({"x.tsv": bad_tsv})
