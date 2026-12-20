"""Command line orchestration; analysis and rendering remain separate."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

from .core.analyzer import analyze
from .core.resolution import EntryError, select_entry
from .core.sequence import build_sequence
from .core.render import render_mermaid


def report(graph, sequence, unresolved):
    edges = graph["edges"]
    status = "incomplete" if graph["diagnostics"] else "complete (within documented static model)"
    counts = {kind: sum(e["resolution"] == kind for e in edges) for kind in ("exact", "heuristic", "unresolved")}
    lines = ["# CallTrace report", "", f"Entry: `{graph['entry']}`", "", f"Status: {status}", "",
             f"Depth: {sequence['depth']} (entry = 0)", "", "## Unique call sites", "",
             *(f"- {kind}: {count}" for kind, count in counts.items()), "", "## Unresolved calls", ""]
    for call in unresolved["calls"]:
        expression = call["expression"].replace("`", "'").replace("\n", " ")
        lines.append(f"- `{call['file']}:{call['line']}:{call['column']}` `{expression}` — {call['reason']}")
    if not unresolved["calls"]:
        lines.append("None.")
    lines += ["", "## Expansion boundaries", ""]
    def boundaries(steps):
        for step in steps:
            if step.get("recursive") or step.get("truncated"):
                lines.append(f"- `{step['call_id']}`: {'recursion' if step.get('recursive') else 'depth limit'}")
            for key in ("steps", "else_steps"):
                boundaries(step.get(key, []))
    boundaries(sequence["steps"])
    if sequence["depth"] == 0:
        lines.append("- Entry body not expanded (depth 0).")
    lines += ["", "## Project-wide diagnostics", ""]
    lines += [f"- {d['file']}:{d['line']}: {d['message']}" for d in graph["diagnostics"]] or ["None."]
    lines += ["", "This is a structural static diagram, not a recorded runtime trace.",
              "exact means unique binding under supported static rules; runtime mutation is not modeled.",
              "CallTrace does not use an LLM to decide whether function A calls function B.", ""]
    return "\n".join(lines)


def caller_impact(project, entry, depth):
    """Walk exact reverse edges breadth-first, keeping shortest distances."""
    incoming = {}
    for call in project.calls.values():
        if call.resolution == "exact" and call.callee and call.caller:
            incoming.setdefault(call.callee, set()).add(call.caller)
    frontier = {entry.symbol_id}
    visited = set(frontier)
    result = []
    for distance in range(1, depth + 1):
        following = {caller for callee in frontier for caller in incoming.get(callee, ())} - visited
        if not following:
            break
        result.extend({"caller": caller, "distance": distance} for caller in sorted(following))
        visited.update(following)
        frontier = following
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(prog="calltrace", description="Evidence-backed static sequence diagrams")
    parser.add_argument("command", choices=["sequence", "trace", "entries", "callers", "impact"])
    parser.add_argument("project", type=Path)
    parser.add_argument("--entry")
    parser.add_argument("--match", help="literal, case-insensitive symbol ID fragment for entries")
    parser.add_argument("--depth", type=int, default=3)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--fail-on-unresolved", action="store_true",
                        help="exit with status 1 if the selected trace contains unresolved calls")
    args = parser.parse_args(argv)
    if args.command == "entries" and (args.entry is not None or args.output is not None):
        parser.error("entries lists symbols on stdout. Omit --entry and --output.")
    if args.match is not None and (args.command != "entries" or not args.match.strip()):
        parser.error("--match requires entries and a nonblank fragment")
    if args.command != "entries" and not args.entry:
        parser.error("--entry is required for sequence, trace, callers and impact")
    if args.command in ("callers", "impact") and args.output is not None:
        parser.error("Caller reports use stdout. Omit --output.")
    if args.depth < 0:
        parser.error("--depth must be nonnegative")
    root = args.project.resolve()
    if not root.is_dir():
        parser.error("project must be an existing directory")
    try:
        project = analyze(root, args.output)
        if args.command == "entries":
            fragment = (args.match or "").casefold()
            matches = (symbol for symbol in project.symbols.values()
                       if fragment in symbol.symbol_id.casefold())
            symbols = sorted(matches, key=lambda symbol: symbol.symbol_id)
            print(json.dumps([{"id": symbol.symbol_id, "language": symbol.language, "line": symbol.line}
                              for symbol in symbols], ensure_ascii=False, indent=2))
            return 0
        entry = select_entry(project, args.entry)
        if args.command == "impact":
            rows = caller_impact(project, entry, args.depth)
            print(json.dumps(rows, ensure_ascii=False, indent=2))
            return 0
        if args.command == "callers":
            incoming = (call for call in project.calls.values()
                        if call.callee == entry.symbol_id and call.resolution == "exact")
            sites = sorted(incoming, key=lambda c: (c.file, c.line, c.column, c.order, c.call_id))
            print(json.dumps([{"caller": c.caller, "file": c.file, "line": c.line,
                               "column": c.column, "call_id": c.call_id}
                              for c in sites], ensure_ascii=False, indent=2))
            return 0
        graph, sequence, unresolved = build_sequence(project, entry, args.depth)
        mermaid = render_mermaid(sequence)
        if args.output:
            output = args.output.resolve()
        else:
            safe = re.sub(r"[^\w.-]", "_", entry.qualified_name).strip(".") or "entry"
            collision = sum(s.qualified_name == entry.qualified_name for s in project.symbols.values()) > 1
            if collision:
                safe += "-" + hashlib.sha256(entry.symbol_id.encode()).hexdigest()[:8]
            output = root / ".calltrace" / safe
        output.mkdir(parents=True, exist_ok=True)
        for name, content in [("callgraph.json", graph), ("sequence.json", sequence), ("unresolved.json", unresolved)]:
            (output / name).write_text(json.dumps(content, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
        (output / "sequence.mmd").write_text(mermaid, encoding="utf-8", newline="\n")
        (output / "report.md").write_text(report(graph, sequence, unresolved), encoding="utf-8", newline="\n")
        print(f"Entry: {entry.qualified_name}")
        def tree(steps, level=1):
            for step in steps:
                if step["type"] == "call":
                    print("  " * level + f"{step['expression']} [{step['resolution']}]")
                tree(step.get("steps", []), level + (step["type"] == "call"))
                tree(step.get("else_steps", []), level)
        tree(sequence["steps"])
        for state in ("exact", "heuristic", "unresolved"):
            print(f"{state}: {sum(e['resolution'] == state for e in graph['edges'])}")
        print(f"Mermaid: {output / 'sequence.mmd'}")
        return 1 if graph["diagnostics"] or (args.fail_on_unresolved and unresolved["calls"]) else 0
    except EntryError as error:
        print(str(error), file=sys.stderr)
        return 2
    except OSError as error:
        print(f"I/O error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
