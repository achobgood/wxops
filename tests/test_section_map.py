"""tools/section_map.py: the generated `## Contents` line-range table for big
reference docs, and the shared heading parser it sits on.

The map is only worth having if it is TRUE: an agent jumps straight to a line
range, so a range that is off by the map's own length, or a row for a `# comment`
inside a bash block, sends it to the wrong place with no error. Each case below
is written so the generator can fail it.

`_legacy_heading_slugs` is a verbatim copy of `drift_check.heading_slugs` as it
was before it was split into `heading_entries`. The gated dead-anchor rule runs
that function over every reference doc, so the refactor must not move a single
slug; the live-tree equivalence test is what makes that checkable.
"""

import re
from pathlib import Path

import pytest

from tools import drift_check, section_map

REPO = Path(__file__).resolve().parent.parent


def _legacy_heading_slugs(body: str) -> set[str]:
    slugs, seen = set(), {}
    for line in body.split("\n"):
        m = drift_check._HEADING.match(line)
        if not m:
            continue
        text = m.group(2)
        text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)   # [label](url) -> label
        text = text.replace("`", "")
        text = re.sub(r"[*_~]", "", text)
        text = re.sub(r"[^\w\s-]", "", text, flags=re.UNICODE)
        base = re.sub(r"\s", "-", text.strip().lower())
        n = seen.get(base, 0)
        seen[base] = n + 1
        slugs.add(base if n == 0 else f"{base}-{n}")
        slugs.add(base)
    return slugs


def _filler(n: int, tag: str = "x") -> str:
    return "\n".join(f"{tag} line {i}." for i in range(n)) + "\n"


# A doc that satisfies the gated shape rules (See Also present, one trailing
# newline) so a gate failure on it can only come from the map.
SMALL = """# Probe Doc

Intro line.

## Sources

- Spec.

## 1. First Thing

Body.

### 1.1 Detail

More.

## Gotchas

1. **Something.** Detail.

## See Also

- [Other](other.md)
"""


def _big_doc() -> str:
    """One `##` section over 150 lines (its `###`s get rows), one under."""
    return (
        "# Big Doc\n\nIntro.\n\n"
        "## 1. Long Section\n\n"
        "### 1.1 Alpha\n\n" + _filler(60, "a") + "\n"
        "### 1.2 Beta\n\n" + _filler(60, "b") + "\n"
        "### 1.3 Gamma\n\n" + _filler(60, "g") + "\n"
        "## 2. Short Section\n\n"
        "### 2.1 Tiny\n\n" + _filler(20, "t") + "\n"
        "## See Also\n\n- [Other](other.md)\n"
    )


def _rows(block: str):
    """(start, end, prefixed, label, anchor) for every table row."""
    out = []
    for line in block.split("\n"):
        m = re.match(r"\| (\d+)–(\d+) \| (↳ )?\[(.+)\]\(#([^)]+)\) \|$", line)
        if m:
            out.append((int(m[1]), int(m[2]), bool(m[3]), m[4], m[5]))
    return out


# ------------------------------------------------------- shared heading parser

def test_heading_slugs_unchanged_on_live_docs():
    """The refactor guard. heading_slugs backs the gated dead-anchor rule for
    every reference doc, so the set must equal the pre-refactor set exactly."""
    docs = sorted((REPO / "docs" / "reference").glob("*.md"))
    assert len(docs) > 50,"reference docs not found; the guard would be vacuous"
    for path in docs:
        body = drift_check.strip_fences(path.read_text())
        assert drift_check.heading_slugs(body) == _legacy_heading_slugs(body), \
            path.name


def test_heading_entries_shape():
    body = "# T\n\ntext\n\n## A `code` [link](http://x)\n\n### B\n"
    assert drift_check.heading_entries(body) == [
        (1, 1, "T", "t"),
        (5, 2, "A `code` [link](http://x)", "a-code-link"),
        (7, 3, "B", "b"),
    ]


def test_duplicate_heading_gets_suffix():
    """GitHub mints `example`, `example-1`: a map link to the second one must
    use the suffixed form or it lands on the first."""
    body = "## S\n\n### Example\n\n### Example\n"
    slugs = [e[3] for e in drift_check.heading_entries(body)]
    assert slugs == ["s", "example", "example-1"]


# ------------------------------------------------------------------ the block

def test_block_format_matches_the_spec_verbatim():
    out = section_map.apply(SMALL)
    start = out.index("## Contents")
    end = out.index("<!-- /section-map -->") + len("<!-- /section-map -->")
    assert out[start:end].startswith(
        "## Contents\n\n"
        "<!-- section-map: generated; do not edit by hand. Maintainers refresh "
        "it with the repo's section-map script. -->\n\n"
        "| Lines | Section |\n|---|---|\n")


def test_block_names_no_repo_only_path():
    """docs/reference/ ships to customers; assemble.py's link audit rejects a
    residual `tools/` in a shipped doc, so the generated block must not carry
    one (not in the comment, not in a row)."""
    for text in (SMALL, _big_doc()):
        assert "tools/" not in section_map.build_block(text)
        assert "tools/" not in section_map.apply(text)


def test_old_format_block_is_rewritten_to_the_new_comment():
    """Pilot docs were written with the first comment text, which named
    tools/section_map.py. apply must find that block by its marker prefix and
    replace it, not add a second one."""
    old_comment = (
        "<!-- section-map: generated by tools/section_map.py; do not edit by "
        "hand. Refresh: python tools/section_map.py --write <this file> -->")
    new = section_map.apply(_big_doc())
    new_comment = new.split("\n")[new.split("\n").index("## Contents") + 2]
    assert new_comment.startswith("<!-- section-map:") and old_comment != new_comment
    old = new.replace(new_comment, old_comment)
    assert old != new and not section_map.is_current(old)
    fixed = section_map.apply(old)
    assert fixed == new
    assert "tools/" not in fixed
    assert fixed.count("## Contents") == 1 and fixed.count(section_map.MAP_END) == 1


def test_fenced_heading_ignored():
    """A `# comment` in a bash block is not a heading (review focus 1)."""
    text = SMALL.replace(
        "Body.", "```bash\n# Fake Heading\n## Fake Level Two\nwxc[l]i x y\n```")
    block = section_map.build_block(text)
    assert "Fake" not in block
    assert "fake" not in block


def test_fence_does_not_confuse_line_ranges():
    text = SMALL.replace("Body.", "```bash\n# Fake\n```\nBody.")
    out = section_map.apply(text)
    lines = out.split("\n")
    for start, _end, _p, label, _a in _rows(out):
        assert lines[start - 1].lstrip("# ").startswith(label.split(" ")[0])


def test_duplicate_headings_get_numbered_links():
    """Two `### Example` under a long section: second link is `#example-1`."""
    text = (
        "# T\n\n## Long\n\n### Example\n\n" + _filler(80)
        + "\n### Example\n\n" + _filler(80) + "\n## See Also\n\n- x\n")
    anchors = [r[4] for r in _rows(section_map.build_block(text))]
    assert "example" in anchors and "example-1" in anchors


def test_line_ranges_true_after_insert():
    """The map's own length shifts every heading down; each row must name the
    line the heading is on in the FINAL document, and end on the line before
    the next heading of the same or higher level."""
    out = section_map.apply(_big_doc())
    lines = out.rstrip("\n").split("\n")
    entries = drift_check.heading_entries(drift_check.strip_fences(out))
    by_line = {e[0]: e for e in entries}
    rows = _rows(out)
    assert len(rows) >= 6
    for start, end, prefixed, _label, anchor in rows:
        assert start in by_line, (start, anchor)
        _ln, level, _text, slug = by_line[start]
        assert slug == anchor and level == (3 if prefixed else 2)
        if end < len(lines):
            nxt = by_line.get(end + 1)
            assert nxt is not None and nxt[1] <= level, (start, end, nxt)
        for ln in range(start + 1, end + 1):
            assert not (ln in by_line and by_line[ln][1] <= level)


def test_idempotent():
    """apply(apply(t)) == apply(t) (review focus 2): the map's own length shifts
    line numbers, so a second pass must land on the same numbers."""
    for text in (SMALL, _big_doc()):
        once = section_map.apply(text)
        assert section_map.apply(once) == once
        assert section_map.is_current(once)


def test_write_twice_gives_no_diff(tmp_path):
    f = tmp_path / "doc.md"
    f.write_text(_big_doc())
    assert section_map.main(["--write", str(f)]) == 0
    first = f.read_text()
    assert section_map.main(["--write", str(f)]) == 0
    assert f.read_text() == first


def test_replaces_hand_toc():
    text = SMALL.replace(
        "## Sources",
        "## Table of Contents\n\n1. [First Thing](#1-first-thing)\n\n## Sources")
    out = section_map.apply(text)
    assert out.count("## Contents") == 1
    assert "Table of Contents" not in out
    assert "1. [First Thing](#1-first-thing)" not in out
    assert "## Sources" in out


def test_replaces_hand_written_contents_heading():
    text = SMALL.replace(
        "## Sources", "## Contents\n\n- a\n- b\n\n## Sources")
    out = section_map.apply(text)
    assert out.count("## Contents") == 1
    assert "- a\n- b" not in out


def test_inserts_before_first_h2_and_keeps_intro():
    out = section_map.apply(SMALL)
    assert out.index("Intro line.") < out.index("## Contents") \
        < out.index("## Sources")


def test_long_section_lists_h3():
    """Over 150 lines: its `###` rows appear, prefixed. Under: none."""
    rows = _rows(section_map.build_block(_big_doc()))
    labels = [(r[2], r[3]) for r in rows]
    assert (False, "1. Long Section") in labels
    for h3 in ("1.1 Alpha", "1.2 Beta", "1.3 Gamma"):
        assert (True, h3) in labels
    assert (False, "2. Short Section") in labels
    assert not any(label == "2.1 Tiny" for _p, label in labels)


def test_contents_heading_never_listed():
    out = section_map.apply(SMALL)
    assert "](#contents)" not in out


def test_generated_anchors_pass_gate(tmp_path):
    """Every `](#anchor)` the map writes must be a live heading to the gated
    dead-anchor rule, with a doc that otherwise conforms (See Also, one
    trailing newline)."""
    root = tmp_path / "reference"
    root.mkdir()
    dup = _big_doc().replace("### 1.3 Gamma", "### 1.1 Alpha")
    (root / "probe.md").write_text(section_map.apply(dup))
    (root / "small.md").write_text(section_map.apply(SMALL))
    failures, _ = drift_check.check_reference_doc_shape(reference_dir=root)
    assert failures == []


# ---------------------------------------------------------------- the CLI / gate

def test_check_flags_stale(tmp_path, capsys):
    f = tmp_path / "doc.md"
    f.write_text(section_map.apply(_big_doc()))
    assert section_map.main(["--check", str(f)]) == 0
    # One line inserted above every heading: every range is now off by one.
    f.write_text(f.read_text().replace("Intro.\n", "Intro.\n\nExtra.\n", 1))
    assert section_map.main(["--check", str(f)]) == 1
    assert str(f) in capsys.readouterr().out


def test_check_flags_missing_map(tmp_path):
    f = tmp_path / "doc.md"
    f.write_text(_big_doc())
    assert section_map.main(["--check", str(f)]) == 1


def test_check_does_not_write(tmp_path):
    f = tmp_path / "doc.md"
    f.write_text(_big_doc())
    section_map.main(["--check", str(f)])
    assert f.read_text() == _big_doc()


def test_targets_threshold_and_exemptions(tmp_path):
    (tmp_path / "big.md").write_text("# B\n\n## S\n\n" + _filler(5000))
    (tmp_path / "small.md").write_text("# S\n\n## S\n")
    (tmp_path / "CLAUDE.md").write_text("# C\n\n## S\n\n" + _filler(5000))
    assert [p.name for p in section_map.targets(tmp_path)] == ["big.md"]
    assert [p.name for p in section_map.targets(tmp_path, min_bytes=1)] \
        == ["big.md", "small.md"]


def test_all_uses_the_reference_dir(tmp_path, monkeypatch):
    root = tmp_path / "reference"
    root.mkdir()
    (root / "big.md").write_text("# B\n\n## S\n\n" + _filler(5000))
    monkeypatch.setattr(drift_check, "REFERENCE_DIR", root)
    assert section_map.main(["--check", "--all"]) == 1
    assert section_map.main(["--write", "--all"]) == 0
    assert section_map.main(["--check", "--all"]) == 0


def test_a_hand_edited_block_is_stale():
    out = section_map.apply(_big_doc())
    edited = out.replace("| Lines | Section |", "| Lines | Sections |")
    assert not section_map.is_current(edited)
    assert section_map.apply(edited) == out


# ------------------------------------- a hand-written TOC takes only its list

NOTE = ("> **Note:** Agent summaries (`cc-agent-summaries`) are documented in "
        "[other.md](other.md) alongside the related summary features.")


def test_prose_after_a_hand_toc_survives():
    """The cc-core regression: the Note under the TOC list was deleted."""
    text = SMALL.replace(
        "## Sources",
        "## Table of Contents\n\n- [A](#a)\n- [B](#b)\n\n" + NOTE + "\n\n## Sources")
    out = section_map.apply(text)
    assert NOTE in out
    assert out.count("## Contents") == 1 and "Table of Contents" not in out
    assert "- [A](#a)" not in out
    assert out.index(section_map.MAP_END) < out.index(NOTE) < out.index("## Sources")
    assert section_map.apply(out) == out


def test_hand_toc_with_nested_items_is_replaced_whole():
    toc = ("## Table of Contents\n\n1. [A](#a)\n   - [A1](#a1)\n   - [A2](#a2)\n"
           "\n2. [B](#b)\n   continued line\n\n")
    out = section_map.apply(SMALL.replace("## Sources", toc + "## Sources"))
    for gone in ("[A1]", "[A2]", "[B](#b)", "continued line", "1. [A]"):
        assert gone not in out
    assert out.count("## Contents") == 1


def test_hand_toc_followed_by_a_paragraph_keeps_it():
    text = SMALL.replace(
        "## Sources", "## Contents\nFollowing paragraph.\n\n## Sources")
    out = section_map.apply(text)
    assert "Following paragraph." in out
    assert out.count("## Contents") == 1


def test_hand_toc_stops_before_table_and_fence():
    for after in ("| a | b |\n|---|---|\n| 1 | 2 |", "```bash\nls\n```"):
        text = SMALL.replace(
            "## Sources", "## Contents\n\n- x\n\n" + after + "\n\n## Sources")
        out = section_map.apply(text)
        assert after in out and "- x" not in out
