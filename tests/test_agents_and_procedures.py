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


def test_codex_skill_matches_plugin_skill():
    assert _read(".agents/skills/panorama-cleanup/SKILL.md") == _read(
        "claude-plugin/skills/panorama-cleanup/SKILL.md")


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


def test_plugin_skill_stops_in_claude_ai_chat_and_points_to_release_zip():
    plugin = (PROJECT_ROOT / "claude-plugin" / "skills" / "panorama-cleanup" / "SKILL.md").read_text(encoding="utf-8")
    check = plugin.index("test -d /mnt/user-data")
    # A conferência vem antes de qualquer pergunta ou instalação.
    assert check < plugin.index("git clone") and check < plugin.index("Confidencialidade")
    assert "releases/latest" in plugin and "sem-guia.zip" in plugin
    assert "Não peça `git clone` nem `pipx`" in plugin
