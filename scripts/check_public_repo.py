"""Varredura de higiene do repositório público (CLAUDE.md §20).

Falha se algum arquivo versionado tiver um IPv4 público (roteável na internet) que não seja
das faixas de documentação (RFC 5737). Endereços privados (RFC 1918) dos exemplos e das
fixtures fictícias são aceitos, porque sem os backups não há como distingui-los de reais.
Não substitui a conferência contra os backups reais, que usa uma lista de termos fora do
repositório (§20); serve para pegar o erro óbvio em CI.

Uso: python scripts/check_public_repo.py [--allow ARQUIVO:IP ...]
"""

from __future__ import annotations

import argparse
import ipaddress
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
IPV4 = re.compile(r"(?<![\w.])(?:\d{1,3}\.){3}\d{1,3}(?![\w]|\.\d)")
ALLOWED = [ipaddress.ip_network(n) for n in (
    "192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/24", "127.0.0.0/8", "0.0.0.0/8")]
SKIP_PARTS = ("docs/referencias/",)
SKIP_SUFFIXES = (".png", ".icns", ".zip", ".dmg", ".pdf", ".xlsx", ".gz", ".ico")


def tracked_files() -> list:
    out = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True).stdout
    return [p for p in out.decode().split("\0") if p]


def is_mask(address: ipaddress.IPv4Address) -> bool:
    bits = format(int(address), "032b")
    return bits == "1" * bits.count("1") + "0" * bits.count("0")


def findings(files: list, allow: set) -> list:
    found = []
    for name in files:
        if name.endswith(SKIP_SUFFIXES) or any(part in name for part in SKIP_PARTS):
            continue
        try:
            text = (ROOT / name).read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for number, line in enumerate(text.splitlines(), 1):
            for match in IPV4.findall(line):
                try:
                    address = ipaddress.ip_address(match)
                except ValueError:
                    continue
                if (not address.is_global or any(address in net for net in ALLOWED) or is_mask(address)
                        or f"{name}:{match}" in allow):
                    continue
                found.append((name, number, match))
    return found


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--allow", action="append", default=[], metavar="ARQUIVO:IP")
    args = parser.parse_args(argv)
    found = findings(tracked_files(), set(args.allow))
    for name, number, ip in found:
        print(f"{name}:{number}: IPv4 público fora das faixas de documentação: {ip}")
    if found:
        print(f"{len(found)} ocorrência(s). Use exemplos de 192.0.2.0/24, 198.51.100.0/24 ou 203.0.113.0/24.")
        return 1
    print("Nenhum IPv4 público fora das faixas de documentação nos arquivos versionados.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
