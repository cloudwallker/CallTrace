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


def test_callers_reports_distinct_direct_sites_only(tmp_path, capsys):
    (tmp_path / "app.py").write_text(
        "def leaf():\n    pass\n"
        "def branch():\n    leaf()\n    leaf()\n    other.leaf()\n"
        "def root():\n    branch()\n", encoding="utf-8")
    assert main(["entries", str(tmp_path)]) == 0
    ids = {row["line"]: row["id"] for row in json.loads(capsys.readouterr().out)}
    assert main(["callers", str(tmp_path), "--entry", ids[1]]) == 0
    sites = json.loads(capsys.readouterr().out)
    assert [(s["line"], s["caller"]) for s in sites] == [(4, ids[3]), (5, ids[3])]
    assert len({s["call_id"] for s in sites}) == 2
    assert main(["callers", str(tmp_path), "--entry", ids[7]]) == 0
    assert json.loads(capsys.readouterr().out) == []
    assert not (tmp_path / ".calltrace").exists()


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


def test_impact_groups_unique_transitive_callers_at_shortest_distance(tmp_path, capsys):
    (tmp_path / "app.py").write_text(
        "def leaf():\n    outer()\n"
        "def inner():\n    leaf()\n    leaf()\n"
        "def outer():\n    inner()\n"
        "def top():\n    outer()\n    leaf()\n"
        "def other():\n    obj.leaf()\n", encoding="utf-8")
    assert main(["entries", str(tmp_path)]) == 0
    ids = {row["line"]: row["id"] for row in json.loads(capsys.readouterr().out)}

    def impact(depth):
        assert main(["impact", str(tmp_path), "--entry", ids[1], "--depth", str(depth)]) == 0
        return json.loads(capsys.readouterr().out)

    direct = [{"caller": name, "distance": 1} for name in sorted((ids[3], ids[8]))]
    assert impact(0) == []
    assert impact(1) == direct
    assert impact(20) == direct + [{"caller": ids[6], "distance": 2}]
    assert not (tmp_path / ".calltrace").exists()
