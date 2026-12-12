import json

from calltrace.cli import main


def test_catalog_returns_resolvable_ids_for_duplicate_names(tmp_path, capsys):
    for name in ("first", "second"):
        (tmp_path / (name + ".py")).write_text("def run():\n    return 1\n", encoding="utf-8")
    assert main(["entries", str(tmp_path)]) == 0
    catalog = json.loads(capsys.readouterr().out)
    assert len(catalog) == 2
    assert len({entry["id"] for entry in catalog}) == 2
    assert all(entry["line"] == 1 for entry in catalog)
    assert not (tmp_path / ".calltrace").exists()
    assert main(["sequence", str(tmp_path), "--entry", catalog[0]["id"]]) == 0


def test_filter_preserves_selectable_ids_and_treats_patterns_literally(tmp_path, capsys):
    for name in ("first", "second"):
        (tmp_path / (name + ".py")).write_text("def Straße():\n    return 1\n", encoding="utf-8")

    def entries(fragment):
        assert main(["entries", str(tmp_path), "--match", fragment]) == 0
        return json.loads(capsys.readouterr().out)

    assert len(entries("STRASSE")) == 2
    assert entries(".*") == []
    selected = entries("FIRST.py")
    assert len(selected) == 1
    assert main(["trace", str(tmp_path), "--entry", selected[0]["id"]]) == 0
