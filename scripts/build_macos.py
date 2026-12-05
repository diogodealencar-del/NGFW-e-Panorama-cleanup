"""Compila e verifica o app de macOS (interface) e a CLI portátil, e gera o .dmg.

Requer o Python universal2 do python.org (3.10 ou mais novo) num ambiente isolado, com lxml
universal2, openpyxl, defusedxml, pytest e PyInstaller (ver docs/macos-executable.md).

Etapas: suíte de testes; PyInstaller com --target-architecture universal2 (app .app em onedir e
CLI em onefile); conferência de que todo binário Mach-O tem arm64 e x86_64; assinatura ad-hoc
íntegra; testes de fumaça do pacote (abertura da interface, etapas 2 a 8 pelo worker, comparação
com CSV de tráfego e CLI), também na fatia x86_64 pelo Rosetta quando disponível; .dmg, licenças,
build-info.json e SHA256SUMS.txt. Nada é assinado com Developer ID nem notarizado.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
from importlib import metadata
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import sysconfig
import tempfile
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from panorama_cleanup import __version__  # noqa: E402

BUILD = ROOT / ".build" / "macos"
DIST = ROOT / "dist" / "macos"
APP_NAME = "Panorama Cleanup"
CLI_NAME = "panorama-cleanup"
BUNDLE_ID = "br.panorama-cleanup.desktop"
ARCHS = {"arm64", "x86_64"}
PACKAGES = ("lxml", "openpyxl", "et_xmlfile", "defusedxml", "pyinstaller")
TEST_PACKAGES = (*PACKAGES, "pytest")


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()


def run(args, **kwargs):
    return subprocess.run([str(a) for a in args], cwd=ROOT, check=True, **kwargs)


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def is_macho(path: Path) -> bool:
    try:
        with open(path, "rb") as fh:
            magic = fh.read(4)
    except OSError:
        return False
    return magic in (b"\xca\xfe\xba\xbe", b"\xbe\xba\xfe\xca", b"\xcf\xfa\xed\xfe", b"\xfe\xed\xfa\xcf")


def macho_report(paths) -> dict:
    """Arquiteturas e versão mínima do macOS (por arquitetura); falha se faltar arquitetura."""
    missing, minimums, count = [], {a: [] for a in ARCHS}, 0
    for path in paths:
        if path.is_symlink() or not path.is_file() or not is_macho(path):
            continue
        count += 1
        archs = set(subprocess.check_output(["lipo", "-archs", str(path)], text=True).split())
        if not ARCHS <= archs:
            missing.append(f"{path.relative_to(DIST)}: {' '.join(sorted(archs))}")
        for arch in ARCHS & archs:
            loads = subprocess.check_output(["otool", "-arch", arch, "-l", str(path)], text=True)
            found = re.findall(r"cmd LC_BUILD_VERSION\n\s+cmdsize \d+\n\s+platform \d+\n\s+minos (\S+)", loads)
            found += re.findall(r"cmd LC_VERSION_MIN_MACOSX\n\s+cmdsize \d+\n\s+version (\S+)", loads)
            minimums[arch] += [tuple(int(x) for x in v.split(".")) for v in found]
    if missing:
        raise RuntimeError("Binários sem arm64 e x86_64:\n" + "\n".join(missing[:20]))
    minimum = {a: ".".join(map(str, max(v))) if v else "desconhecida" for a, v in sorted(minimums.items())}
    return {"macho_files": count, "architectures": sorted(ARCHS), "minimum_macos": minimum}


def rosetta_available() -> bool:
    return subprocess.run(["arch", "-x86_64", "/usr/bin/true"], capture_output=True).returncode == 0


def smoke(app_bin: Path, cli: Path, arch: str | None) -> dict:
    """Fluxo completo pelo app empacotado, como a interface faz, sem cliques."""
    from desktop_support import atomic_json, begin_step, finish_step, new_session, step_request

    prefix = ["arch", f"-{arch}"] if arch else []
    evidence = {"arch": arch or platform.machine(), "steps": []}
    version = subprocess.check_output([*prefix, str(cli), "--version"], text=True).strip()
    if version != f"{CLI_NAME} {__version__}":
        raise RuntimeError("Versão inesperada da CLI: " + version)
    evidence["cli_version"] = version
    with tempfile.TemporaryDirectory(prefix="panorama-macos-") as temporary:
        base = Path(temporary)
        if arch is None:  # a interface só é aberta na arquitetura nativa
            ui = base / "ui.json"
            run([app_bin, "--ui-smoke", ui], timeout=120)
            evidence["ui"] = json.loads(ui.read_text(encoding="utf-8"))
            if not evidence["ui"].get("ui_created"):
                raise RuntimeError("A interface não abriu")
        fixture = ROOT / "tests" / "fixtures" / "xml" / "panorama_deps.xml"
        root, state = new_session(fixture, base / "Projeto com espaço")
        guide = root / "docs" / "referencias" / "pan-os-11.1" / "ngfw-cli.md"
        guide.parent.mkdir(parents=True)
        shutil.copyfile(ROOT / "tests" / "fixtures" / "guia-sintetico" / "ngfw-cli.md", guide)
        env = dict(os.environ, PATH="/usr/bin:/bin:/usr/sbin:/sbin")  # PATH de app aberto pelo Finder
        for step in ("inventory", "analyze", "plan", "convert", "cleanup", "commands", "validate"):
            request = base / f"{step}.json"
            _, basis = begin_step(root, step, step)
            atomic_json(request, step_request(root, step, step, basis))
            process = subprocess.run([*prefix, str(app_bin), "--engine", str(request)], timeout=300,
                                     env=env)
            result = json.loads(request.with_suffix(".result.json").read_text(encoding="utf-8"))
            if process.returncode or result["code"]:
                raise RuntimeError(f"Etapa {step} falhou no pacote:\n"
                                   + request.with_suffix(".log").read_text(encoding="utf-8")[-4000:])
            state, accepted = finish_step(root, step, step, basis, result["run"], True)
            if not accepted:
                raise RuntimeError(f"Etapa {step} não foi registrada no projeto")
            evidence["steps"].append(step)
        cli_dir = next((root / "cli").iterdir())
        if not (cli_dir / "APROVADO").is_file():
            raise RuntimeError("A Etapa 7 do pacote não gravou APROVADO")
        validate = json.loads((Path(state["runs"]["validate"]) / "manifest.json").read_text())
        evidence["validate_result"] = validate.get("result")
        final = json.loads((Path(state["runs"]["cleanup"]) / "manifest.json").read_text())
        final_xml = Path(final["output_xml"]["path"])
        if not final_xml.with_name(final_xml.name + ".sha256").is_file():
            raise RuntimeError("O XML final do pacote não tem .sha256")
        traffic = base / "traffic.csv"
        traffic.write_text("Rule,Device Group,Type,Action,Application\nRJ-R1,DG-RJ,TRAFFIC,allow,ssl\n",
                           encoding="utf-8")
        comparison = base / "comparison.json"
        atomic_json(comparison, {"step": "compare", "initial": str(fixture), "final": str(final_xml),
                                 "output": str(base / "comparison.xlsx"), "traffic_csv": str(traffic)})
        run([*prefix, app_bin, "--engine", comparison], timeout=180)
        result = json.loads(comparison.with_suffix(".result.json").read_text(encoding="utf-8"))
        if result["code"] or not Path(result["report"]).is_file():
            raise RuntimeError("A comparação do pacote falhou")
        evidence["comparison"] = result["summary"]
        cli_root = base / "cli-workdir"
        cli_root.mkdir()
        run([*prefix, cli, "--workdir", cli_root, "inventory", "--input", fixture], timeout=180,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        evidence["cli_inventory"] = len(list((cli_root / "output" / "reports").glob("*/manifest.json"))) == 1
        if not evidence["cli_inventory"]:
            raise RuntimeError("A CLI do pacote não gerou o inventário")
    return evidence


def notices(directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    for name in PACKAGES:
        dist = metadata.distribution(name)
        for item in dist.files or ():
            if any(part.lower().startswith(("license", "licence", "copying")) for part in item.parts):
                source = Path(dist.locate_file(item))
                if source.is_file():
                    shutil.copyfile(source, directory / f"{name}-{source.name}")
    runtime = Path(sys.base_prefix)
    for source, name in ((runtime / "lib" / f"python{sys.version_info[0]}.{sys.version_info[1]}" / "LICENSE.txt",
                          "Python-LICENSE.txt"),
                         (runtime / "lib" / "tk8.6" / "demos" / "license.terms", "Tcl-Tk-LICENSE.txt")):
        if source.is_file():
            shutil.copyfile(source, directory / name)


def package_version(name: str) -> str:
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return "ausente"


def source_fingerprint() -> str:
    """Identifica a árvore testada: arquivos versionados e novos (não ignorados), Python e pacotes."""
    names = subprocess.check_output(["git", "ls-files", "-z", "-co", "--exclude-standard"], cwd=ROOT)
    h = hashlib.sha256(json.dumps([sys.version, {n: package_version(n) for n in TEST_PACKAGES}]).encode())
    for name in sorted(set(names.split(b"\0")) - {b""}):
        path = ROOT / os.fsdecode(name)
        h.update(name + b"\0" + (sha256(path) if path.is_file() else "removido").encode() + b"\0")
    return h.hexdigest()


def source_tests(skip: bool) -> dict:
    report, record = BUILD / "source-tests.xml", BUILD / "source-tests.json"
    fingerprint = source_fingerprint()
    if skip:
        try:
            saved = json.loads(record.read_text(encoding="utf-8"))
            valid = saved == {"fingerprint": fingerprint, "report_sha256": sha256(report)}
        except (OSError, ValueError):
            valid = False
        if not valid:
            raise RuntimeError("--skip-tests recusado: não há relatório de testes desta árvore de fontes. "
                               "Rode o build sem --skip-tests.")
    else:
        record.unlink(missing_ok=True)
        report.unlink(missing_ok=True)
        run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--junitxml", report])
        if source_fingerprint() != fingerprint:
            raise RuntimeError("Os fontes mudaram durante os testes. Rode o build novamente.")
        record.write_text(json.dumps({"fingerprint": fingerprint, "report_sha256": sha256(report)}),
                          encoding="utf-8")
    suites = ET.parse(report).getroot().iter("testsuite")
    suites = list(suites)
    out = {k: sum(int(s.get(k, 0)) for s in suites) for k in ("tests", "failures", "errors", "skipped")}
    out["passed"] = out["tests"] - out["failures"] - out["errors"] - out["skipped"]
    if out["failures"] or out["errors"]:
        raise RuntimeError("A suíte de testes tem falhas")
    out["skip_reasons"] = [n.get("message", "") for s in suites for n in s.iter("skipped")]
    out["reused"], out["source_fingerprint"] = skip, fingerprint
    return out


def check_sources_unchanged(tests: dict) -> None:
    if source_fingerprint() != tests["source_fingerprint"]:
        raise RuntimeError("Os fontes mudaram durante o empacotamento: os testes não valem para este build. "
                           "Rode novamente.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--skip-tests", action="store_true",
                        help="usa o relatório .build/macos/source-tests.xml de uma execução anterior")
    args = parser.parse_args()
    if sys.platform != "darwin":
        raise SystemExit("Compile no macOS.")
    if not sysconfig.get_platform().endswith("universal2") or sys.version_info < (3, 10):
        raise SystemExit("Use o Python universal2 do python.org, 3.10 ou mais novo "
                         f"(atual: {sys.version.split()[0]} {sysconfig.get_platform()}).")
    BUILD.mkdir(parents=True, exist_ok=True)
    tests = source_tests(args.skip_tests)  # antes de apagar a distribuição anterior
    if DIST.exists():
        shutil.rmtree(DIST)
    DIST.mkdir(parents=True)

    common = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--log-level", "WARN",
              "--target-architecture", "universal2",
              "--distpath", BUILD / "dist", "--workpath", BUILD / "work", "--specpath", BUILD,
              "--paths", ROOT, "--collect-submodules", "panorama_cleanup",
              "--exclude-module", "pandas", "--exclude-module", "numpy", "--exclude-module", "pytest",
              "--add-data", f"{ROOT / 'config/settings.json'}:config",
              "--add-data", f"{ROOT / 'docs/modelo-etapa-09.md'}:docs",
              "--add-data", f"{ROOT / 'LICENSE'}:."]
    run([*common, "--windowed", "--onedir", "--name", APP_NAME,
         "--osx-bundle-identifier", BUNDLE_ID, ROOT / "desktop.py"])
    run([*common, "--console", "--onefile", "--name", CLI_NAME, ROOT / "scripts" / "portable_cli.py"])
    app = DIST / f"{APP_NAME}.app"
    cli = DIST / CLI_NAME
    shutil.copytree(BUILD / "dist" / f"{APP_NAME}.app", app, symlinks=True)
    shutil.copy2(BUILD / "dist" / CLI_NAME, cli)
    app_bin = app / "Contents" / "MacOS" / APP_NAME

    binaries = macho_report([*app.rglob("*"), cli])
    # Versão mínima declarada no bundle = a da fatia Intel (Apple Silicon só existe a partir do 11).
    # Alterar o Info.plist invalida a assinatura: o bundle é reassinado ad-hoc e conferido.
    minimum = binaries["minimum_macos"]["x86_64"]
    plist = app / "Contents" / "Info.plist"
    subprocess.run(["/usr/libexec/PlistBuddy", "-c", "Delete :LSMinimumSystemVersion", plist],
                   capture_output=True)
    run(["/usr/libexec/PlistBuddy", "-c", f"Add :LSMinimumSystemVersion string {minimum}", plist])
    run(["codesign", "--force", "--sign", "-", app], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for target in (app, cli):
        run(["codesign", "--verify", "--deep", "--strict", target])
    checks = {"native": smoke(app_bin, cli, None)}
    if platform.machine() == "arm64" and rosetta_available():
        checks["x86_64_rosetta"] = smoke(app_bin, cli, "x86_64")
    else:
        checks["x86_64_rosetta"] = "não executado (Rosetta indisponível ou build em Intel)"

    commit = git("rev-parse", "HEAD")
    info = {
        "version": __version__, "commit": commit, "source_dirty": bool(git("status", "--porcelain")),
        "built_at": datetime.now(timezone.utc).isoformat(), "python": platform.python_version(),
        "build_host": f"macOS {platform.mac_ver()[0]} {platform.machine()}", "binaries": binaries,
        "signature": "ad-hoc (sem Developer ID, sem notarização)", "checks": checks,
        "source_tests": tests, "packages": {n: metadata.version(n) for n in PACKAGES},
    }
    staging = BUILD / "dmg"
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir()
    shutil.copytree(app, staging / app.name, symlinks=True)
    shutil.copy2(cli, staging / CLI_NAME)
    os.symlink("/Applications", staging / "Applications")
    shutil.copyfile(ROOT / "docs" / "macos-executable.md", staging / "LEIA-ME.md")
    shutil.copyfile(ROOT / "LICENSE", staging / "LICENSE.txt")
    notices(staging / "licencas")
    info["sha256"] = {CLI_NAME: sha256(cli), f"{APP_NAME}.app/Contents/MacOS/{APP_NAME}": sha256(app_bin)}
    check_sources_unchanged(tests)  # depois da última leitura dos fontes
    (staging / "build-info.json").write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")
    shutil.copyfile(staging / "build-info.json", DIST / "build-info.json")

    dmg = DIST / f"PanoramaCleanup-v{__version__}-macos-universal.dmg"
    run(["hdiutil", "create", "-volname", f"{APP_NAME} {__version__}", "-srcfolder", staging,
         "-fs", "HFS+", "-format", "UDZO", "-ov", dmg], stdout=subprocess.DEVNULL)
    run(["hdiutil", "verify", dmg], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    sums = [f"{sha256(p)}  {p.name}" for p in (dmg, DIST / "build-info.json")]
    (DIST / "SHA256SUMS.txt").write_text("\n".join(sums) + "\n", encoding="utf-8")
    print(json.dumps(info, ensure_ascii=False, indent=2))
    print(dmg)
    return 0


if __name__ == "__main__":
    sys.exit(main())
