#!/usr/bin/env python3
"""技能包有变化才发新版：定版本号、写更新说明、打 zip，并在投稿里告诉大家收录了。

  python3 tools/release.py prepare   需要发版时改好 SKILL.md 的版本号，写出 dist/notes.md
  python3 tools/release.py pack      打包 dist/humanizer-plus.zip（要先提交）
  python3 tools/release.py notify    给还没通知过的已收录投稿留言、换标签、关闭
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import urllib.parse

from build import select, skill_version
from common import LABELS, REPO, ROOT, api, api_pages, load_entries, set_state_label

PACK = ["SKILL.md", "README.md", "LICENSE", "NOTICE", "requirements.txt", "agents", "references", "scripts"]
# README 改动不值得让所有人更新一次。
TRIGGERS = [p for p in PACK if p != "README.md"] + ["community/entries"]
DIST = ROOT / "dist"
ACCEPTED_MARK = "<!-- hp:accepted -->"


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True, text=True).stdout.strip()


def last_tag() -> str:
    tags = git("tag", "--list", "v*", "--sort=-v:refname").split("\n")
    return tags[0]


def new_entries(tag: str) -> list[dict]:
    if not tag:
        return load_entries()
    old = set(git("ls-tree", "-r", "--name-only", tag, "community/entries").split("\n"))
    return [e for e in load_entries() if f"community/entries/{e['id']:04d}.json" not in old]


def bump(version: str) -> str:
    major, minor, patch = map(int, version.split("."))
    return f"{major}.{minor}.{patch + 1}"


def notes(entries: list[dict], first: bool) -> str:
    lines = []
    if entries:
        lines.append("新收录：\n")
        lines += [f"- 「{e['original'].replace(chr(10), ' / ')}」（#{e['id']}，@{e['author']} 发现）" for e in entries]
        lines.append("")
    else:
        lines.append("第一个公开版本。\n" if first else "技能内容有更新，这一版没有新收录的条目。\n")
    lines.append("更新方法：`npx skills update humanizer-plus`，或下载下面的 zip 覆盖原来的目录。")
    return "\n".join(lines) + "\n"


def output(**values: str) -> None:
    line = "".join(f"{k}={v}\n" for k, v in values.items())
    if path := os.environ.get("GITHUB_OUTPUT"):
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(line)
    print(line, end="")


def prepare() -> None:
    tag, version = last_tag(), skill_version()
    if tag and not git("status", "--porcelain", "--", *TRIGGERS) \
            and not git("diff", "--name-only", tag, "HEAD", "--", *TRIGGERS):
        output(release="false")
        return
    if tag == f"v{version}":
        version = bump(version)
        path = ROOT / "SKILL.md"
        text = re.sub(r'^  version: "[\d.]+"$', f'  version: "{version}"', path.read_text("utf-8"), count=1, flags=re.M)
        path.write_text(text, "utf-8")
    DIST.mkdir(exist_ok=True)
    (DIST / "notes.md").write_text(notes(new_entries(tag), first=not tag), "utf-8")
    output(release="true", version=version)


def pack() -> None:
    DIST.mkdir(exist_ok=True)
    git("archive", "--format=zip", "--prefix=humanizer-plus/", "-o", str(DIST / "humanizer-plus.zip"), "HEAD", "--", *PACK)


def notify() -> None:
    """按标签对账：已经在库里、标签却还停在投票阶段的，就是没通知到的。中途失败下次会补上。"""
    entries = load_entries()
    known, in_skill = {e["id"] for e in entries}, {e["id"] for e in select(entries)}
    link = f"[v{skill_version()}](https://github.com/{REPO}/releases/tag/v{skill_version()})"
    pending = {}
    for state in ("voting", "eligible", "disputed"):
        label = urllib.parse.quote(LABELS[state])
        pending |= {i["number"]: i for i in api_pages(f"/repos/{REPO}/issues?state=all&labels={label}")
                    if i["number"] in known}
    for number, issue in pending.items():
        where = f"已经写进技能 {link}" if number in in_skill else f"已经进了网站的案例库（技能 {link} 篇幅有限，这一版没排上）"
        comments = api_pages(f"/repos/{REPO}/issues/{number}/comments")
        if not any(c["user"]["type"] == "Bot" and c["body"].startswith(ACCEPTED_MARK) for c in comments):
            api("POST", f"/repos/{REPO}/issues/{number}/comments",
                {"body": f"{ACCEPTED_MARK}\n收录了，{where}。谢谢投稿和投票的各位。"})
        if issue["state"] == "open":
            api("PATCH", f"/repos/{REPO}/issues/{number}", {"state": "closed", "state_reason": "completed"})
        set_state_label(number, {label["name"] for label in issue["labels"]}, "accepted")


if __name__ == "__main__":
    commands = {"prepare": prepare, "pack": pack, "notify": notify}
    if len(sys.argv) != 2 or sys.argv[1] not in commands:
        sys.exit(__doc__)
    commands[sys.argv[1]]()
