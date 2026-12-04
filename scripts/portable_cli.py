"""Ponto de entrada do executável de linha de comando portátil (macOS e Windows).

Sem --workdir nem PANORAMA_CLEANUP_HOME, a pasta de trabalho é a pasta atual do terminal,
nunca a pasta temporária onde o executável se extrai.
"""
import os
from pathlib import Path

from panorama_cleanup.cli import main


if __name__ == "__main__":
    os.environ.setdefault("PANORAMA_CLEANUP_HOME", str(Path.cwd()))
    raise SystemExit(main())
