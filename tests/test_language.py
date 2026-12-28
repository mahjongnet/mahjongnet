import ast
import re
from pathlib import Path

import pytest

import mahjongnet
from mahjongnet import lang
from mahjongnet.cli import main
from mahjongnet.scoring import mcr, orama, zung_jung as zj

OTHERS = [code for code in lang.catalogs() if code != "en"]


HERE = Path(mahjongnet.__file__).parent
QUOTED = r"""("(?:[^"\\\\]|\\\\.)*")"""


def wanted():
    """Every text that's shown to people, in the code and the templates."""
    found = {p.name for rules in (zj, orama, mcr) for p in rules.PATTERNS.values()}
    for path in HERE.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            name = getattr(getattr(node, "func", None), "id", "") if isinstance(node, ast.Call) else ""
            if name in ("tr", "later", "many"):
                found.update(arg.value for arg in node.args[:2 if name == "many" else 1] if isinstance(arg, ast.Constant))
    for path in HERE.glob("templates/*.html"):
        source = path.read_text(encoding="utf-8")
        found.update(ast.literal_eval(s) for s in re.findall(r"\btr\(" + QUOTED, source))
        for pair in re.findall(r"\bmany\(" + QUOTED + r",\s*" + QUOTED, source):
            found.update(map(ast.literal_eval, pair))
    return found


@pytest.mark.parametrize("path", sorted(HERE.glob("templates/*.html")), ids=lambda path: path.name)
def test_templates_have_no_bare_words(path):
    source = re.sub(r"\{#.*?#\}|\{%.*?%\}|\{\{.*?\}\}", "", path.read_text(encoding="utf-8"), flags=re.S)
    words = re.sub(r"<[^>]*>", " ", re.sub("mahjongnet", "", source, flags=re.I))
    assert not re.search(r"[A-Za-z]{2}", words), words.split()


def test_indonesian_is_there():
    assert "id" in OTHERS


@pytest.mark.parametrize("code", OTHERS)
def test_complete(code):
    found = lang.catalogs()[code].texts
    assert set(found) == wanted(), "missing or left over"
    for english, other in found.items():
        assert set(re.findall(r"\{\w+\}", other)) <= set(re.findall(r"\{\w+\}", english)), english


@pytest.mark.parametrize("code", OTHERS)
def test_patterns_have_names_of_their_own(code):
    with lang.using(code):
        assert len({lang.tr(p.name) for p in zj.PATTERNS.values()}) == 44
        assert len({lang.tr(p.name) for p in orama.PATTERNS.values()}) == 37
        assert len({lang.tr(p.name) for p in mcr.PATTERNS.values()}) == 82


def test_words():
    with lang.using("id"):
        assert lang.tr("Seven Pairs") == "Tujuh Pasangan" and lang.decimal(17.071) == "17,07"
    with lang.using("xx"):
        assert lang.tr("Seven Pairs") == "Seven Pairs" and lang.decimal(17.071) == "17.07"


def test_command_line(capsys):
    main(["score", "70", "--winner", "1", "--discarder", "2"])
    assert capsys.readouterr().out.splitlines() == ["Hand value: 70", "Player 1: +210", "Player 2: -160", "Player 3: -25", "Player 4: -25"]
    main(["--language", "id", "patterns"])
    assert "Tujuh Pasangan" in capsys.readouterr().out
    with pytest.raises(SystemExit, match="tidak bisa dihitung bersama"):
        main(["--language", "id", "score", "seven-pairs", "all-triplets", "--winner", "1"])
