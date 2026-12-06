"""No Windows o padrão de texto é cp1252: todo read_text/write_text dos testes declara encoding."""

import ast

from tests.conftest import PROJECT_ROOT


def test_every_text_io_call_in_tests_declares_its_encoding():
    missing = []
    for path in sorted((PROJECT_ROOT / "tests").glob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and node.func.attr in ("read_text", "write_text")
                    and not any(k.arg == "encoding" for k in node.keywords)):
                missing.append(f"{path.name}:{node.lineno}")
    assert missing == []
