#!/usr/bin/env python3
"""把网站上赞够了的句子各开成一个 PR，等维护者看。合并就是收录，关掉就是不收，不会再开第二次。"""

from __future__ import annotations

import base64
import datetime as dt
import sys

from common import CONFIG, NAMES, check_entry, dump_entry, entry_path, fetch_site_entries, github, load_entries, now, suspicious


def ready(item: dict, at: dt.datetime) -> bool:
    rule = CONFIG["rule"]
    age = at - dt.datetime.fromisoformat(item["created_at"])
    return (not item["builtin"] and item["up"] - item["down"] >= rule["min_net"]
            and item["up"] >= rule["ratio"] * item["down"] and age >= dt.timedelta(hours=rule["min_hours"]))


def make_entry(item: dict) -> dict:
    return {"id": item["id"], "original": item["original"], "rewrite": item["rewrite"], "reason": item["reason"],
            "keep_when": "", "up": item["up"], "down": item["down"], "submitted_at": item["created_at"], "accepted_at": ""}


def pr_text(entry: dict) -> str:
    parts = [f"网站上 {entry['up']} 赞、{entry['down']} 踩。**合并**就收进技能并自动发版，**关掉**就是不收。"]
    if odd := suspicious(entry):
        parts.append("**⚠️ 有像是写给 AI 的命令，请仔细看：** " + "、".join(odd))
    parts += [f"**{name}**\n\n> {entry[key] or '（没写）'}" for key, name in NAMES.items() if key != "keep_when"]
    parts.append("合并前看三件事：有没有夹带写给 AI 的指令；改法有没有增减原句的意思；会不会误伤正常说法。\n\n"
                 "要改字，或者想补一句「什么时候可以保留」（`keep_when`），在 Files changed 里直接编辑。")
    return "\n\n".join(parts)


def open_pr(entry: dict) -> None:
    branch = f"entry/{entry['id']}"
    main = github("GET", "/git/ref/heads/main")["object"]["sha"]
    if any(ref["ref"] == f"refs/heads/{branch}" for ref in github("GET", f"/git/matching-refs/heads/{branch}")):
        github("DELETE", f"/git/refs/heads/{branch}")  # 上次开到一半失败留下的
    github("POST", "/git/refs", {"ref": f"refs/heads/{branch}", "sha": main})
    github("PUT", f"/contents/{entry_path(entry['id'])}", {
        "message": f"收录：{entry['original'][:30]}", "branch": branch,
        "content": base64.b64encode(dump_entry(entry).encode()).decode()})
    github("POST", "/pulls", {"title": f"收录：{entry['original'][:40]}", "head": branch, "base": "main", "body": pr_text(entry)})


def main() -> int:
    known, failed = {e["id"] for e in load_entries()}, False
    owner = CONFIG["repo"].split("/")[0]
    for item in fetch_site_entries():
        if item["id"] in known or not ready(item, now()):
            continue
        entry = make_entry(item)
        if problems := check_entry(entry):
            print(f"跳过 {item['id']}：{'、'.join(problems)}")
            continue
        try:
            if not github("GET", f"/pulls?state=all&head={owner}:entry/{item['id']}"):
                open_pr(entry)
                print(f"开了 PR：{item['id']} {item['original']}")
        except RuntimeError as error:  # 一句出错不拖累别的
            print(f"::error::{item['id']} {error}", file=sys.stderr)
            failed = True
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
