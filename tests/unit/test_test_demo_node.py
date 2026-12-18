from pathlib import Path

import pytest

from scripts import run_test_demo as demo


def test_node_is_discovered_from_nvm_when_terminal_path_is_missing_it(tmp_path, monkeypatch):
    node = tmp_path / "nvm" / "node.exe"
    node.parent.mkdir()
    node.touch()
    monkeypatch.setattr(demo.shutil, "which", lambda _: None)
    monkeypatch.setattr(demo, "_node_candidates", lambda: [node])
    assert demo.find_node() == str(node.resolve())


def test_existing_path_node_takes_precedence(tmp_path, monkeypatch):
    node = tmp_path / "node.exe"
    node.touch()
    monkeypatch.setattr(demo.shutil, "which", lambda _: str(node))
    monkeypatch.setattr(demo, "_node_candidates", lambda: [Path("unselected")])
    assert demo.find_node() == str(node.resolve())


def test_missing_node_reports_a_specific_dependency_error(monkeypatch):
    monkeypatch.setattr(demo.shutil, "which", lambda _: None)
    monkeypatch.setattr(demo, "_node_candidates", lambda: [])
    with pytest.raises(RuntimeError, match="Node.js"):
        demo.find_node()


@pytest.mark.skipif(demo.os.name != "nt", reason="Windows NVM discovery")
def test_persistent_nvm_config_is_used_if_not_inherited_by_terminal(monkeypatch):
    monkeypatch.delenv("NVM_SYMLINK", raising=False)
    monkeypatch.setattr(demo, "_windows_environment", lambda _: r"C:\development_test\node")
    assert Path(r"C:\development_test\node\node.exe") in demo._node_candidates()
