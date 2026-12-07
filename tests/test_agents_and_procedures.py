"""Codex e procedimentos por sistema: arquivos presentes e alinhados (CLAUDE.md §21)."""
import pytest

from tests.conftest import PROJECT_ROOT

PROCEDURES = [f"docs/criar-projeto-{name}.md" for name in ("macos", "linux", "windows")]


def _read(path):
    return (PROJECT_ROOT / path).read_text(encoding="utf-8")


@pytest.mark.parametrize("path", PROCEDURES)
def test_procedure_covers_project_creation(path):
    text = _read(path)
    for required in ("PARADO", "modelo-AGENTS-projeto.md", "Estado da validação", "--workdir", "inventory", "input", "Codex", "Claude Code"):
        assert required in text, required
    for document in ("AGENTS.md", "CLAUDE.md", "README.md"):
        assert path in _read(document), document


def test_agents_file_keeps_hard_rules_and_fits_codex_limit():
    text = _read("AGENTS.md")
    for required in ("CLAUDE.md", "Nunca alterar políticas", "Nunca sobrescrever o XML original",
                     "UNKNOWN nunca são removidos", "§20"):
        assert required in text, required
    assert len(text.encode("utf-8")) < 16 * 1024  # o Codex soma os AGENTS.md e corta em 32 KiB


def test_codex_skill_uses_local_cli():
    codex = _read(".agents/skills/panorama-cleanup/SKILL.md")
    assert "claude-chat.md" not in codex
    assert "panorama-cleanup --version" in codex


@pytest.mark.parametrize("path", ["skill/plugin.md", ".agents/skills/panorama-cleanup/SKILL.md"])
def test_skill_never_reuses_a_project_folder(path):
    text = _read(path)
    assert "PARADO" in text and 'mkdir -p "$W/input"\ncp ' not in text


def test_skill_states_that_never_touch_types_stay_in_place():
    """A skill diz ao agente o que o planejador já garante (NEVER_TOUCH_TYPES)."""
    from panorama_cleanup.planner import NEVER_TOUCH_TYPES

    assert "external-list" in NEVER_TOUCH_TYPES and "profile-group" in NEVER_TOUCH_TYPES
    for path in (PROJECT_ROOT / "claude-plugin" / "skills" / "panorama-cleanup" / "SKILL.md",
                 PROJECT_ROOT / ".agents" / "skills" / "panorama-cleanup" / "SKILL.md"):
        text = path.read_text(encoding="utf-8")
        assert "External Dynamic Lists (EDL)" in text and "Security Profile Groups" in text
        assert "Não diga ao usuário que serão centralizados" in text


def test_plugin_skill_routes_claude_chat_to_bundled_tool():
    folder = PROJECT_ROOT / "claude-plugin" / "skills" / "panorama-cleanup"
    plugin = (folder / "SKILL.md").read_text(encoding="utf-8")
    chat = (folder / "claude-chat.md").read_text(encoding="utf-8")
    assert plugin.index("leia `claude-chat.md`") < plugin.index("git clone")
    assert 'scripts/run.py" --check' in chat
    assert (folder / "scripts" / "run.py").is_file()
