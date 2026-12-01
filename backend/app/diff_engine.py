"""
Config drift / diffing.

Kept deliberately simple: difflib's HtmlDiff / unified_diff over the raw
`show running-config` text is far more trustworthy for network configs
than a semantic parser would be to build from scratch — CLI output varies
enough between OS-S and OS-CX (and between firmware versions) that a
hand-rolled parser is a bigger maintenance burden than it's worth for a
first version. Line-based diff is also exactly what a network engineer
reviewing a change expects to see.
"""
import difflib
from dataclasses import dataclass
from typing import List


@dataclass
class DiffLine:
    tag: str        # 'equal' | 'add' | 'remove' | 'replace'
    baseline_line: str
    current_line: str
    baseline_no: int
    current_no: int


def unified_diff_text(baseline: str, current: str, baseline_label="baseline", current_label="current") -> str:
    baseline_lines = baseline.splitlines(keepends=False)
    current_lines = current.splitlines(keepends=False)
    diff = difflib.unified_diff(
        baseline_lines, current_lines,
        fromfile=baseline_label, tofile=current_label, lineterm=""
    )
    return "\n".join(diff)


def side_by_side_diff(baseline: str, current: str) -> List[DiffLine]:
    """Row-aligned diff for a two-column UI table. Unchanged lines are
    included with tag='equal' so the frontend can render full context,
    not just the hunks."""
    baseline_lines = baseline.splitlines(keepends=False)
    current_lines = current.splitlines(keepends=False)
    matcher = difflib.SequenceMatcher(a=baseline_lines, b=current_lines, autojunk=False)

    rows: List[DiffLine] = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            for offset in range(i2 - i1):
                rows.append(DiffLine(
                    tag="equal",
                    baseline_line=baseline_lines[i1 + offset],
                    current_line=current_lines[j1 + offset],
                    baseline_no=i1 + offset + 1,
                    current_no=j1 + offset + 1,
                ))
        elif tag == "replace":
            span = max(i2 - i1, j2 - j1)
            for offset in range(span):
                b_line = baseline_lines[i1 + offset] if i1 + offset < i2 else ""
                c_line = current_lines[j1 + offset] if j1 + offset < j2 else ""
                rows.append(DiffLine(
                    tag="replace",
                    baseline_line=b_line,
                    current_line=c_line,
                    baseline_no=(i1 + offset + 1) if b_line else 0,
                    current_no=(j1 + offset + 1) if c_line else 0,
                ))
        elif tag == "delete":
            for offset in range(i2 - i1):
                rows.append(DiffLine(
                    tag="remove",
                    baseline_line=baseline_lines[i1 + offset],
                    current_line="",
                    baseline_no=i1 + offset + 1,
                    current_no=0,
                ))
        elif tag == "insert":
            for offset in range(j2 - j1):
                rows.append(DiffLine(
                    tag="add",
                    baseline_line="",
                    current_line=current_lines[j1 + offset],
                    baseline_no=0,
                    current_no=j1 + offset + 1,
                ))
    return rows


def diff_summary_counts(rows: List[DiffLine]) -> dict:
    counts = {"equal": 0, "add": 0, "remove": 0, "replace": 0}
    for r in rows:
        counts[r.tag] += 1
    return counts