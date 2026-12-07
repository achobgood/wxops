"""Generated `## Contents` section map for big reference docs.

A reference doc over 32 KB is thousands of tokens. An agent that needs one
section should read the map at the top of the doc, then `Read` with
`offset`/`limit` straight to that line range, not read the doc in 150-line
chunks. The map is one row per `##` plus `###` rows under sections over 150
lines, so it runs from a few dozen rows to about 110 (the flowir map). This
script writes that map and keeps it true:

    python tools/section_map.py --write FILE...    # insert or refresh
    python tools/section_map.py --check FILE...    # exit 1 if any is missing/stale
    python tools/section_map.py --all --check      # every doc >= 32,768 bytes

The map lists every `##` heading, plus each `###` under a `##` section longer
than 150 lines (the project's read limit), with the line range of each. The
heading parse is `drift_check.heading_entries`, the same one the gated
dead-anchor rule uses, so every generated `](#anchor)` is a live heading.
The line numbers include the map's own length: the block is laid out, the
headings re-measured, and the block re-rendered until the numbers stop moving.
"""

import argparse
import re
import sys
from pathlib import Path

if not __package__:
    # `python tools/section_map.py`: Python put tools/ on sys.path, not the repo
    # root, so `from tools import drift_check` needs the root added.
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tools import drift_check  # noqa: E402

LARGE_DOC_BYTES = 32768
H3_MIN_LINES = 150  # a `##` section longer than this lists its `###`s

MAP_START = "<!-- section-map:"
MAP_END = "<!-- /section-map -->"
_BLOCK_HEAD = [
    "## Contents",
    "",
    # No repo-only path here: docs/reference/ ships to customers, and the
    # bundle's link audit rejects a residual `tools/` in a shipped doc.
    "<!-- section-map: generated; do not edit by hand. "
    "Maintainers refresh it with the repo's section-map script. -->",
    "",
    "| Lines | Section |",
    "|---|---|",
]
_TOC_TITLES = {"contents", "table of contents"}


def _label(display: str) -> str:
    """Heading text safe inside `[...]` in a table cell."""
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", display)
    return text.replace("[", "\\[").replace("]", "\\]").replace("|", "\\|")


def _split(text: str) -> tuple[list[str], bool]:
    lines = text.split("\n")
    trailing = lines[-1] == ""
    if trailing:
        lines.pop()
    return lines, trailing


def _stripped(lines: list[str]) -> list[str]:
    return drift_check.strip_fences("\n".join(lines)).split("\n")


def _is_contents(level: int, text: str) -> bool:
    return level == 2 and text.strip().lower() == "contents"


def _find_region(lines: list[str]):
    """`(start, end)` of what the block replaces, or None for a doc with no `##`.

    A generated block (`## Contents` through its end marker), else a hand-written
    `## Contents` / `## Table of Contents` heading plus its contiguous list (see
    `_toc_list_end`; prose, quotes and tables after it stay), else an empty
    region before the first `## `.
    """
    stripped = _stripped(lines)
    marker = next((i for i, ln in enumerate(stripped)
                   if ln.startswith(MAP_START)), None)
    if marker is not None:
        start = next((i for i in range(marker, -1, -1)
                      if (m := drift_check._HEADING.match(stripped[i]))
                      and _is_contents(len(m.group(1)), m.group(2))), None)
        end = next((i for i in range(marker, len(stripped))
                    if stripped[i].strip() == MAP_END), None)
        if start is None or end is None:
            raise ValueError("malformed section-map block: need a `## Contents` "
                             f"heading above the marker and a closing {MAP_END}")
        return start, end + 1
    h2 = [(i, m.group(2).strip().lower()) for i, ln in enumerate(stripped)
          if (m := drift_check._HEADING.match(ln)) and len(m.group(1)) == 2]
    if not h2:
        return None
    for i, title in h2:
        if title in _TOC_TITLES:
            return i, _toc_list_end(lines, i)
    return h2[0][0], h2[0][0]


_LIST_ITEM = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+")


def _toc_list_end(lines: list[str], heading: int) -> int:
    """Index just past a hand-written TOC's list: the heading's following list
    items, their indented continuation lines, and blank lines between items.
    It ends at the first line that is none of those (prose, a quote, a table, a
    fence, another heading), so that line and everything after it is kept."""
    end, in_list = heading + 1, False
    for i in range(heading + 1, len(lines)):
        line = lines[i]
        if not line.strip():
            continue  # a blank line only counts if another list line follows
        if _LIST_ITEM.match(line):
            in_list = True
        elif not (in_list and line[0] in " \t"):
            break
        end = i + 1
    return end


def _compose(head: list[str], block: list[str], tail: list[str]) -> list[str]:
    head = list(head)
    while head and not head[-1].strip():
        head.pop()
    return head + ([""] if head else []) + block + ([""] + tail if tail else [])


def _rows(lines: list[str]) -> list[tuple[int, int, bool, str, str]]:
    """`(start, end, is_h3, label, slug)` for each map row, from the real lines."""
    entries = drift_check.heading_entries(drift_check.strip_fences("\n".join(lines)))
    total = len(lines)

    def end_of(i: int) -> int:
        level = entries[i][1]
        return next((e[0] - 1 for e in entries[i + 1:] if e[1] <= level), total)

    rows, parent = [], None  # parent: line count of the current `##` section
    for i, (start, level, text, slug) in enumerate(entries):
        if level == 1:
            parent = None
        elif level == 2:
            parent = None if _is_contents(level, text) else end_of(i) - start + 1
            if parent is not None:
                rows.append((start, end_of(i), False, _label(text), slug))
        elif level == 3 and parent is not None and parent > H3_MIN_LINES:
            rows.append((start, end_of(i), True, _label(text), slug))
    return rows


def _render(rows) -> list[str]:
    body = [f"| {s}–{e} | {'↳ ' if h3 else ''}[{label}](#{slug}) |"
            for s, e, h3, label, slug in rows]
    return _BLOCK_HEAD + body + ["", MAP_END]


def _build(text: str):
    """`(final_lines, block_lines, trailing_newline)`, or None with no `##`."""
    lines, trailing = _split(text)
    region = _find_region(lines)
    if region is None:
        return None
    head, tail = lines[:region[0]], lines[region[1]:]
    while tail and not tail[0].strip():
        tail.pop(0)
    rows = _rows(_compose(head, [], tail))
    for _ in range(6):
        final = _compose(head, _render(rows), tail)
        measured = _rows(final)
        if measured == rows:
            return final, _render(rows), trailing
        rows = measured
    raise RuntimeError("section map line numbers did not settle")


def build_block(text: str) -> str:
    """The map block for `text`, with line numbers true in the final document."""
    built = _build(text)
    return "" if built is None else "\n".join(built[1])


def apply(text: str) -> str:
    """`text` with the map inserted or replaced. Idempotent."""
    built = _build(text)
    if built is None:
        return text
    final, _block, trailing = built
    return "\n".join(final) + ("\n" if trailing else "")


def is_current(text: str) -> bool:
    return apply(text) == text


def targets(reference_dir: Path, min_bytes: int = LARGE_DOC_BYTES) -> list[Path]:
    """Reference docs big enough to carry a map, in name order."""
    return [p for p in sorted(Path(reference_dir).glob("*.md"))
            if p.name not in drift_check.NON_REFERENCE_DOCS
            and len(p.read_bytes()) >= min_bytes]


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(
        prog="section_map.py",
        description="Write or check the generated `## Contents` section map.")
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true", help="insert or refresh the map")
    mode.add_argument("--check", action="store_true",
                      help="exit 1 if a map is missing or stale; writes nothing")
    ap.add_argument("--all", action="store_true",
                    help=f"every docs/reference doc of {LARGE_DOC_BYTES:,} bytes or more")
    ap.add_argument("files", nargs="*", type=Path)
    args = ap.parse_args(argv)
    files = list(args.files)
    if args.all:
        files += targets(drift_check.REFERENCE_DIR)
    if not files:
        ap.error("name at least one FILE, or pass --all")

    stale = 0
    for path in files:
        text = path.read_text()
        new = apply(text)
        if args.check:
            if new != text:
                stale += 1
                kind = "stale" if MAP_START in text else "no section map"
                print(f"{path}: {kind}")
        elif new != text:
            path.write_text(new)
            print(f"wrote {path}")
        else:
            print(f"unchanged {path}")
    return 1 if stale else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
