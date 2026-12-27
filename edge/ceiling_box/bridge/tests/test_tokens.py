"""The tool that gives every box its token."""

import pytest
import yaml

from box_bridge.config import load_tokens
from tools import tokens

CONFIG = """\
polygons: {motorbike: [[0, 0], [1, 0], [1, 1]]}
data_dir: data
zones:
  - id: 1
    class: motorbike
    height_mm: 2400
    sonar_node: sonar-m1
    zone_node: zone-m-1
    boxes:
      - {id: box-1, bay: M1-01, sensor_index: 0}
      - {id: box-2, bay: M1-02, sensor_index: 1}
"""


@pytest.fixture
def folder(tmp_path):
    (tmp_path / "config.yaml").write_text(CONFIG, encoding="utf-8")
    return tmp_path


def run(folder):
    return tokens.main(["--config", str(folder / "config.yaml")])


def test_every_box_gets_a_random_token_that_is_not_shown(folder, capsys):
    assert run(folder) == 0
    made = load_tokens(folder / "box-tokens.yaml", ["box-1", "box-2"])
    shown = capsys.readouterr()
    assert "2" in shown.out and "box-tokens.yaml" in shown.out
    assert not any(token in shown.out + shown.err for token in made.values())


def test_a_token_that_is_there_is_kept(folder):
    """The boxes have it burnt in."""
    path = folder / "box-tokens.yaml"
    path.write_text(f"box-1: {'k' * 20}\nbox-old: {'o' * 20}\n", encoding="utf-8")
    assert run(folder) == 0
    kept = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert (kept["box-1"], kept["box-old"]) == ("k" * 20, "o" * 20)
    assert set(kept) == {"box-1", "box-2", "box-old"}


def test_a_second_run_changes_nothing(folder):
    run(folder)
    before = (folder / "box-tokens.yaml").read_bytes()
    assert run(folder) == 0
    assert (folder / "box-tokens.yaml").read_bytes() == before


@pytest.mark.parametrize("text", ["just text", "box-1: [", "box-1: short\n"])
def test_a_file_that_is_not_understood_is_left_alone(folder, capsys, text):
    path = folder / "box-tokens.yaml"
    path.write_text(text, encoding="utf-8")
    assert run(folder) == 2
    assert path.read_text(encoding="utf-8") == text
    error = capsys.readouterr().err
    assert error.startswith("tokens: ") and "short" not in error


def test_a_wrong_config_is_said_shortly(tmp_path, capsys):
    assert tokens.main(["--config", str(tmp_path / "none.yaml")]) == 2
    assert capsys.readouterr().err.startswith("tokens: ")
