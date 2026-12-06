"""Plugin do Codex instalável pelo GitHub: catálogo do repositório e manifesto (docs da OpenAI,
"Package your plugin", seção Marketplace metadata)."""

import json

from tests.conftest import PROJECT_ROOT

MARKETPLACE = PROJECT_ROOT / ".agents" / "plugins" / "marketplace.json"


def _load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def test_marketplace_points_to_the_plugin_inside_the_repository():
    data = _load(MARKETPLACE)
    assert data["name"] == "panorama-tools"
    (entry,) = data["plugins"]
    assert entry["name"] == "panorama-cleanup"
    assert {"installation", "authentication"} <= set(entry["policy"]) and entry["category"]
    path = entry["source"]["path"]
    assert entry["source"]["source"] == "local" and path.startswith("./")
    root = (PROJECT_ROOT / path).resolve()
    assert root.is_relative_to(PROJECT_ROOT) and (root / ".codex-plugin" / "plugin.json").is_file()


def test_codex_and_claude_manifests_agree_and_ship_the_skill():
    plugin = PROJECT_ROOT / "claude-plugin"
    codex = _load(plugin / ".codex-plugin" / "plugin.json")
    claude = _load(plugin / ".claude-plugin" / "plugin.json")
    assert codex["name"] == claude["name"] == "panorama-cleanup"
    assert codex["version"] == claude["version"]
    assert (plugin / codex["skills"] / "panorama-cleanup" / "SKILL.md").is_file()
