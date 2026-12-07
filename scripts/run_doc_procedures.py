"""Executa, sem alterar uma linha, os blocos de comando dos procedimentos de Linux e Windows (§21).

Extrai dos documentos os blocos de código e os roda como estão, com o XML fictício
`tests/fixtures/xml/panorama_deps.xml` no lugar do backup:

1. `docs/criar-projeto-<so>.md`, seções 2 e 3: cria o projeto `cliente-exemplo` e roda o inventário.
   Confere permissões, sha256 da cópia e o `AGENTS.md`.
2. A seção 2 de novo, na mesma pasta: tem de recusar e não tocar em nada.
3. `docs/procedimento-windows-linux.md`, seções 5, 6 e 7: Etapas 2 a 8 em `cliente-panorama`.
   Confere 55 objetos no inventário e APROVADO na Etapa 8.

Os blocos gravam em caminhos fixos do usuário (`~/Downloads/running-config.xml`,
`~/panorama-cleanup`, `~/panorama-trabalho`, `C:\\pc`). Por isso o script só roda num runner
do GitHub Actions (`GITHUB_ACTIONS=true`) ou, no bash, com `--home` apontando para uma pasta
vazia, que vira o HOME dos blocos. Recusa se qualquer destino já existir.

`--shell pwsh` usa o PowerShell 7; `--shell powershell`, o Windows PowerShell 5.1, que é o padrão
do Windows 10/11. Os blocos de Windows são os mesmos nos dois.

Uso: python scripts/run_doc_procedures.py --shell bash|pwsh|powershell [--home PASTA_VAZIA]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIXTURE = ROOT / "tests" / "fixtures" / "xml" / "panorama_deps.xml"
SYNTHETIC_GUIDE = ROOT / "tests" / "fixtures" / "guia-sintetico" / "ngfw-cli.md"
GUIDE = ROOT / "docs" / "referencias" / "pan-os-11.1" / "ngfw-cli.md"
EXPECTED_OBJECTS = 55

FENCE = re.compile(r"^```(\w*)\s*$")


class ProcedureError(Exception):
    pass


def blocks(markdown: str) -> list:
    """(título h2, título h3 ou '', linguagem, código) de cada bloco cercado, na ordem."""
    found, h2, h3, lang, code = [], "", "", None, []
    for line in markdown.splitlines():
        if lang is not None:
            if line.strip() == "```":
                found.append((h2, h3, lang, "\n".join(code) + "\n"))
                lang, code = None, []
            else:
                code.append(line)
            continue
        fence = FENCE.match(line)
        if fence:
            lang = fence.group(1)
            continue
        if line.startswith("## "):
            h2, h3 = line[3:].strip(), ""
        elif line.startswith("### "):
            h3 = line[4:].strip()
    if lang is not None:
        raise ProcedureError("bloco de código sem fechamento")
    return found


def block(doc: str, h2_prefix: str, lang: str, h3: str = "") -> str:
    """O único bloco `lang` da seção cujo h2 começa com `h2_prefix` (e, se dado, sob o h3 `h3`)."""
    matches = [c for t2, t3, lg, c in blocks((ROOT / doc).read_text(encoding="utf-8"))
               if t2.startswith(h2_prefix) and lg == lang and (not h3 or t3 == h3)]
    if len(matches) != 1:
        raise ProcedureError(f"{doc}: esperado 1 bloco {lang} em '{h2_prefix}' {h3!r}, achei {len(matches)}")
    return matches[0]


def scripts_for(shell: str) -> dict:
    """Os trechos a executar, extraídos dos documentos."""
    if shell == "bash":
        so, lang, h3 = "linux", "bash", "Linux (bash)"
    else:
        so, lang, h3 = "windows", "powershell", "Windows (PowerShell)"
    criar = f"docs/criar-projeto-{so}.md"
    proc = "docs/procedimento-windows-linux.md"
    return {
        "criar": block(criar, "2.", lang),
        "inventario": block(criar, "3.", lang),
        "etapas": block(proc, "5.", lang, h3) + block(proc, "6.", lang, h3) + block(proc, "7.", lang, h3),
    }


PRELUDE = {
    "bash": "set -e\n",
    # Comando nativo com código de saída diferente de zero interrompe o script (PowerShell 7.3+).
    "pwsh": "$ErrorActionPreference = 'Stop'\n$PSNativeCommandUseErrorActionPreference = $true\n",
    # O 5.1 não tem essa opção: uma etapa que falhe deixa a seguinte sem run e o erro aparece
    # adiante; o código de saída do último comando vira o do script (SUFFIX) e os manifests
    # de cada etapa são conferidos depois.
    "powershell": "$ErrorActionPreference = 'Stop'\n",
}
SUFFIX = {"bash": "", "pwsh": "", "powershell": "\nexit $LASTEXITCODE\n"}


def run(shell: str, code: str, env: dict, workdir: Path) -> subprocess.CompletedProcess:
    print(f"----- executando ({shell}) -----\n{code}----- fim do bloco -----", flush=True)
    if shell == "bash":
        path = workdir / "bloco.sh"
        path.write_text(PRELUDE[shell] + code, encoding="utf-8", newline="\n")
        cmd = ["bash", "--noprofile", "--norc", str(path)]
    else:
        path = workdir / "bloco.ps1"
        path.write_text(PRELUDE[shell] + code + SUFFIX[shell], encoding="utf-8-sig")
        cmd = [shell, "-NoProfile", "-NonInteractive", "-File", str(path)]
        if shell == "powershell":
            # Só para rodar o arquivo temporário; quem cola os blocos no console não precisa.
            cmd[1:1] = ["-ExecutionPolicy", "Bypass"]
            # Aberto a partir do PowerShell 7 (o passo do Actions), o 5.1 herdaria o PSModulePath
            # do 7 e carregaria módulos incompatíveis (Get-FileHash some). Sem a variável, ele
            # monta o próprio caminho, como quando o usuário abre o Windows PowerShell pelo menu.
            env = {k: v for k, v in env.items() if k.upper() != "PSMODULEPATH"}
    proc = subprocess.run(cmd, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
    print(proc.stdout, end="")
    print(proc.stderr, end="", file=sys.stderr)
    print(f"----- código de saída: {proc.returncode} -----", flush=True)
    return proc


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def latest_manifest(work: Path, kind: str) -> dict:
    pattern = re.compile(rf"^\d{{8}}T\d{{6}}Z-{re.escape(kind)}-[0-9a-f]{{8}}$")
    runs = sorted(p for p in (work / "output" / "reports").iterdir() if pattern.match(p.name))
    if not runs:
        raise ProcedureError(f"nenhum run {kind} em {work}")
    return json.loads((runs[-1] / "manifest.json").read_text(encoding="utf-8"))


def check_private(shell: str, folder: Path, files: list) -> None:
    """Pasta e backup só do usuário: 700/600 no POSIX; no Windows, uma única ACE, a do usuário."""
    if shell == "bash":
        for path, mode in [(folder, 0o700), (folder / "input", 0o700)] + [(f, 0o600) for f in files]:
            actual = path.stat().st_mode & 0o777
            if actual != mode:
                raise ProcedureError(f"{path}: permissão {oct(actual)}, esperado {oct(mode)}")
        return
    out = subprocess.run(["icacls", str(folder)], capture_output=True, text=True, errors="replace").stdout
    aces = [line.strip() for line in out.splitlines()[:-2] if ":" in line and "(" in line]
    user = os.environ.get("USERNAME", "").lower()
    if not aces or any(user not in a.lower() for a in aces):
        raise ProcedureError(f"ACL de {folder} não é só do usuário:\n{out}")


def targets(shell: str, home: Path) -> dict:
    trabalho = home / "panorama-trabalho" if shell == "bash" else Path("C:/pc")
    return {
        "origem": home / "Downloads" / "running-config.xml",
        "clone": home / "panorama-cleanup",
        "projeto": trabalho / "cliente-exemplo",
        "etapas": trabalho / "cliente-panorama",
    }


def link_clone(clone: Path) -> None:
    if os.name == "nt":
        subprocess.run(["cmd", "/c", "mklink", "/J", str(clone), str(ROOT)], check=True, capture_output=True)
    else:
        clone.symlink_to(ROOT, target_is_directory=True)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--shell", choices=("bash", "pwsh", "powershell"), required=True)
    parser.add_argument("--home", type=Path, help="pasta vazia usada como HOME dos blocos (só bash)")
    args = parser.parse_args(argv)

    env = dict(os.environ)
    if args.home:
        if args.shell != "bash":
            parser.error("--home só vale com --shell bash")
        home = args.home.resolve()
        if not home.is_dir() or any(home.iterdir()):
            parser.error(f"--home tem de ser uma pasta vazia: {home}")
        env["HOME"] = str(home)
    elif os.environ.get("GITHUB_ACTIONS") != "true":
        parser.error("fora do GitHub Actions, informe --home com uma pasta vazia: os blocos gravam "
                     "em ~/Downloads, ~/panorama-cleanup e ~/panorama-trabalho")
    else:
        home = Path.home()

    t = targets(args.shell, home)
    existing = [str(p) for p in t.values() if p.exists() or p.is_symlink()]
    if existing:
        print("PARADO: destino já existe: " + ", ".join(existing), file=sys.stderr)
        return 2

    try:
        parts = scripts_for(args.shell)
        t["origem"].parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(FIXTURE, t["origem"])
        link_clone(t["clone"])
        if not GUIDE.exists():
            GUIDE.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(SYNTHETIC_GUIDE, GUIDE)

        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            # 1. Criar o projeto (seção 2) e a primeira etapa (seção 3), como um único script.
            if run(args.shell, parts["criar"] + parts["inventario"], env, tmp).returncode != 0:
                raise ProcedureError("criação do projeto ou inventário falhou")
            projeto = t["projeto"]
            backups = list((projeto / "input").iterdir())
            if len(backups) != 1:
                raise ProcedureError(f"esperado 1 backup em input/, achei {len(backups)}")
            backup = backups[0]
            check_private(args.shell, projeto, [backup] if args.shell == "bash" else [])
            if sha256(backup) != sha256(FIXTURE):
                raise ProcedureError("sha256 da cópia difere do original")
            agents = (projeto / "AGENTS.md").read_text(encoding="utf-8-sig")
            if agents.rstrip().splitlines()[-1].strip() != str(t["clone"]).replace("/", os.sep):
                raise ProcedureError("AGENTS.md não termina com o caminho do clone")
            inv = latest_manifest(projeto, "inventory")
            if inv["status"] != "ok" or inv["objects"] != EXPECTED_OBJECTS:
                raise ProcedureError(f"inventário: {inv['status']}, {inv['objects']} objetos")

            # 2. Repetir a seção 2: tem de recusar sem tocar no projeto.
            before = {p: sha256(p) for p in (backup, projeto / "AGENTS.md")}
            again = run(args.shell, parts["criar"], env, tmp)
            refused = "PARADO" in again.stdout if args.shell == "bash" else again.returncode != 0
            if not refused or {p: sha256(p) for p in before} != before:
                raise ProcedureError("a segunda criação na mesma pasta não foi recusada")
            if len(list((projeto / "input").iterdir())) != 1:
                raise ProcedureError("a segunda criação gravou outro backup em input/")

            # 3. Etapas 2 a 8 do procedimento.
            if run(args.shell, parts["etapas"], env, tmp).returncode != 0:
                raise ProcedureError("as Etapas 2 a 8 não terminaram com código 0")
            etapas = t["etapas"]
            inv = latest_manifest(etapas, "inventory")
            if inv["objects"] != EXPECTED_OBJECTS:
                raise ProcedureError(f"Etapa 2: {inv['objects']} objetos, esperado {EXPECTED_OBJECTS}")
            val = latest_manifest(etapas, "validate")
            if val.get("result") != "APROVADO":
                raise ProcedureError(f"Etapa 8: {val.get('result')}")
    except (ProcedureError, OSError, subprocess.CalledProcessError, KeyError, json.JSONDecodeError) as exc:
        print(f"FALHOU: {exc}", file=sys.stderr)
        return 1

    print(f"OK ({args.shell}): projeto criado com permissões restritas e sha256 conferido; segunda "
          f"criação recusada; inventário com {EXPECTED_OBJECTS} objetos; Etapa 8 APROVADO.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
