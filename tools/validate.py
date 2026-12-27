#!/usr/bin/env python3
"""检查 community/entries/ 下的已收录条目。有问题就返回非零，发版会停下。"""

from __future__ import annotations

import json
import re
import sys

from common import ENTRIES_DIR, HEADINGS, PATTERNS, TEXT_FIELDS, check_fields, clean

KEYS = {
    "id": int, "original": str, "context": str, "rewrite": str, "rewrite_source": str,
    "rewrite_by": str, "reason": str, "keep_when": str, "pattern": str, "author": str,
    "votes": dict, "rule_version": int, "revision": str, "submitted_at": str, "accepted_at": str,
}
SOURCES = {"voted", "author", "editor", ""}


def check_entry(entry: dict) -> list[str]:
    problems = [f"缺字段 {k}" for k in KEYS.keys() - entry.keys()]
    problems += [f"多出字段 {k}" for k in entry.keys() - KEYS.keys()]
    problems += [f"{k} 类型不对" for k, t in KEYS.items() if k in entry and type(entry[k]) is not t]
    if problems:
        return sorted(problems)
    if entry["pattern"] not in {p["id"] for p in PATTERNS}:
        problems.append(f"pattern 不存在：{entry['pattern']}")
    if entry["rewrite_source"] not in SOURCES:
        problems.append("rewrite_source 只能是 voted、author、editor")
    if bool(entry["rewrite"]) != bool(entry["rewrite_source"]):
        problems.append("rewrite 和 rewrite_source 要么都填，要么都空")
    votes = entry["votes"]
    if set(votes) != {"up", "down"} or any(type(v) is not int or v < 0 for v in votes.values()):
        problems.append("votes 要有 up 和 down，都是不小于 0 的整数")
    if entry["id"] < 1:
        problems.append("id 要和投稿编号一致")
    if not re.fullmatch(r"(\d{4}-\d{2}-\d{2})?", entry["accepted_at"]):
        problems.append("accepted_at 留空就行，发版时会自动填")
    if any(entry[k] != clean(entry[k]) for k in TEXT_FIELDS):
        problems.append("文字前后或中间有多余的空白")
    if not entry["keep_when"]:
        problems.append(f"缺「{HEADINGS['keep_when']}」")
    return problems + check_fields({k: entry[k] for k in TEXT_FIELDS})


def main() -> int:
    failed = False
    for path in sorted(ENTRIES_DIR.glob("*.json")):
        try:
            entry = json.loads(path.read_text("utf-8"))
            problems = check_entry(entry)
            if not problems and path.name != f"{entry['id']:04d}.json":
                problems = ["文件名要和 id 一致"]
        except json.JSONDecodeError as error:
            problems = [f"JSON 写错了：{error}"]
        for problem in problems:
            failed = True
            print(f"{path.name}: {problem}", file=sys.stderr)
    if not failed:
        print("条目检查通过")
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
