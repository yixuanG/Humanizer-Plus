#!/usr/bin/env python3
"""计票：检查投稿、算有效票、更新标签和进度留言，达标的条目各开一个 PR。

每次都从 GitHub 全部重算，不存中间状态，漏跑一次也会自己补上。

  python3 tools/tally.py --out candidates.json
"""

from __future__ import annotations

import argparse
import base64
import datetime as dt
import json
import os
import sys
from pathlib import Path

from common import (
    COMMENT_PREFIX, CONFIG, HEADINGS, LABELS, PATTERNS, REPO, ApiError, api, beijing,
    api_pages, check_text, clean, count_votes, drop_label, dump_entry, entry_path, graphql,
    is_submission, load_entries, now, parse_body, revision, rule_at, set_state_label, similarity,
    suspicious, ts, upsert_comment, verdict, votes_needed,
)
from validate import check_entry

STATUS_MARK = "<!-- hp:status -->"
REWRITE_MARK = "<!-- hp:author-rewrite -->"
VOID = "已作废："  # 机器人自己关掉的 PR 用标题区分，免得当成维护者拒收
BOT = "github-actions"

ISSUE_FIELDS = """
  id number url body createdAt lastEditedAt author { login }
  labels(first: 30) { nodes { name } }
  timelineItems(last: 50, itemTypes: [LABELED_EVENT]) {
    nodes { ... on LabeledEvent { createdAt label { name } } }
  }
  reactions(first: 100) { ...votes }
  comments(first: 50) { ...talk }
"""
TALK = """
fragment talk on IssueCommentConnection {
  pageInfo { hasNextPage endCursor }
  nodes {
    id fullDatabaseId url body createdAt lastEditedAt isMinimized author { login __typename }
    reactions(first: 50) { ...votes }
  }
}
"""
VOTES = """
fragment votes on ReactionConnection {
  pageInfo { hasNextPage endCursor }
  nodes { content createdAt user { login createdAt } }
}
"""
LIST_QUERY = """
query($owner: String!, $name: String!, $after: String) {
  repository(owner: $owner, name: $name) {
    issues(first: 10, after: $after, states: OPEN, orderBy: {field: CREATED_AT, direction: ASC}) {
      pageInfo { hasNextPage endCursor }
      nodes { %s }
    }
  }
}""" % ISSUE_FIELDS + TALK + VOTES
MORE_VOTES = """
query($id: ID!, $after: String) {
  node(id: $id) { ... on Reactable { reactions(first: 100, after: $after) { ...votes } } }
}""" + VOTES
MORE_TALK = """
query($id: ID!, $after: String) {
  node(id: $id) { ... on Issue { comments(first: 50, after: $after) { ...talk } } }
}""" + TALK + VOTES


# ---------- 读取 ----------

def fetch_open() -> list[dict]:
    owner, name = REPO.split("/")
    issues, after = [], None
    while True:
        page = graphql(LIST_QUERY, owner=owner, name=name, after=after)["repository"]["issues"]
        issues += page["nodes"]
        if not page["pageInfo"]["hasNextPage"]:
            break
        after = page["pageInfo"]["endCursor"]
    for issue in issues:
        complete(issue)
    return issues


def rest(query: str, node: dict, field: str) -> None:
    """把一页装不下的评论或表情取全。"""
    info = node[field]["pageInfo"]
    while info["hasNextPage"]:
        page = graphql(query, id=node["id"], after=info["endCursor"])["node"][field]
        node[field]["nodes"] += page["nodes"]
        info = page["pageInfo"]


def complete(issue: dict) -> None:
    rest(MORE_VOTES, issue, "reactions")
    rest(MORE_TALK, issue, "comments")
    for comment in issue["comments"]["nodes"]:
        rest(MORE_VOTES, comment, "reactions")


# ---------- 单条投稿 ----------

def bot_comment(issue: dict, marker: str) -> dict | None:
    for comment in issue["comments"]["nodes"]:
        author = comment["author"] or {}
        if author.get("login") == BOT and author.get("__typename") == "Bot" \
                and comment["body"].startswith(marker):
            return comment
    return None


def author_rewrite_text(text: str) -> str:
    return f"改法：{text}\n\n（投稿人的改法。觉得好就给这条留言点 👍。）"


def parse_suggestion(comment: dict) -> tuple[str, str] | None:
    """「改法：……」「理由：……」「保留：……」开头的评论，取第一段作为内容。"""
    body = comment["body"].replace("\r\n", "\n").strip()
    if body.startswith(REWRITE_MARK):
        body = body[len(REWRITE_MARK):].strip()
    for prefix, field in COMMENT_PREFIX.items():
        if body.startswith((prefix + "：", prefix + ":")):
            text = clean(body[len(prefix) + 1:].split("\n\n")[0])
            return (field, text) if text and not check_text(field, text) else None
    return None


def suggestions(issue: dict, author: str, rewrite: str, since: str, rule: dict) -> dict[str, list[dict]]:
    found: dict[str, list[dict]] = {"rewrite": [], "reason": [], "keep_when": []}
    own = bot_comment(issue, REWRITE_MARK)
    for comment in issue["comments"]["nodes"]:
        parsed = None if comment["isMinimized"] else parse_suggestion(comment)
        if not parsed:
            continue
        is_own = comment is own
        if is_own and parsed[1] != rewrite:
            continue  # 投稿人改掉或删掉了原来的改法，这条代贴的留言已经过时
        by = author if is_own else (comment["author"] or {}).get("login", "ghost")
        start = max(since, comment["lastEditedAt"] or comment["createdAt"], key=ts)
        votes = count_votes(comment["reactions"]["nodes"], start, {by, BOT}, rule)
        found[parsed[0]].append({
            "text": parsed[1], "by": by, "up": votes["up"], "down": votes["down"],
            "url": comment["url"],
        })
    for items in found.values():
        items.sort(key=lambda s: s["down"] - s["up"])
    return found


def dispute_answered(issue: dict, since: str) -> bool:
    """回应只对当时那版正文有效，正文改过就要重新回应。"""
    name = LABELS["dispute_answered"]
    if name not in {label["name"] for label in issue["labels"]["nodes"]}:
        return False
    times = [e["createdAt"] for e in issue["timelineItems"]["nodes"] if (e.get("label") or {}).get("name") == name]
    return bool(times) and ts(max(times, key=ts)) > ts(since)


def evaluate(issue: dict) -> dict:
    """算出一条投稿的当前状态。只读，不改任何东西。"""
    fields, problems = parse_body(issue["body"])
    author = (issue["author"] or {}).get("login", "ghost")
    labels = {label["name"] for label in issue["labels"]["nodes"]}
    base = {"id": issue["number"], "url": issue["url"], "author": author,
            "created_at": issue["createdAt"], "labels": labels, "problems": problems}
    if problems:
        return base | {"status": "needs_info"}
    since = issue["lastEditedAt"] or issue["createdAt"]
    rule = rule_at(issue["createdAt"])
    raw = issue["reactions"]["nodes"]
    votes = count_votes(raw, since, {author}, rule)
    ideas = suggestions(issue, author, fields["rewrite"], since, rule)
    answered = dispute_answered(issue, since)
    return base | fields | {
        "status": verdict(votes, since, rule, answered, now()), "answered": answered,
        "since": since, "rule": rule, "votes": votes, "ideas": ideas,
        "raw": {"up": sum(r["content"] == "THUMBS_UP" for r in raw),
                "down": sum(r["content"] == "THUMBS_DOWN" for r in raw)},
        "need": votes_needed(votes, rule),
        "open_until": (ts(since) + dt.timedelta(hours=rule["min_hours"])).isoformat(),
        "revision": revision(fields, since),
    }


def status_text(item: dict, similar: list[dict]) -> str:
    if item["status"] == "needs_info":
        lines = "\n".join(f"- {p}" for p in item["problems"])
        return f"这条还不能开始投票，请编辑正文，改好下面几处：\n\n{lines}\n\n改完会自动重新检查。"
    rule, votes = item["rule"], item["votes"]
    if item["status"] == "disputed":
        head = f"有 {votes['down']} 位网友认为原句可以保留。先在评论里讨论，维护者回应之后再决定是否收录。"
    elif item["status"] == "eligible":
        head = "票数够了，等维护者审核。"
    else:
        waits = []
        if item["need"]:
            waits.append(f"还差 {item['need']} 票")
        if ts(item["open_until"]) > now():
            waits.append(f"最早 {beijing(ts(item['open_until']))}（北京时间）结束公示")
        head = "正在投票，" + "，".join(waits or ["等下一次计票"]) + "。"
    parts = [
        f"**{head}** 有效票：👍 {votes['up']}，👎 {votes['down']}",
        "给最上面的正文点表情就是投票：\n\n"
        "- 👍 在这个场合里，这句话确实该改\n"
        "- 👎 在这个场合里，原句自然，可以保留\n\n"
        "有更好的写法，就评论「改法：……」。看到喜欢的改法，给那条评论点 👍。",
    ]
    missing = [(p, f) for p, f in COMMENT_PREFIX.items() if not item[f] and not item["ideas"][f]]
    if missing:
        asks = "，".join(f"「{HEADINGS[f]}」（评论「{p}：……」）" for p, f in missing)
        parts.append(f"这条还缺{asks}，知道的朋友帮忙补一下。")
    if sum(item["raw"].values()) > sum(votes.values()):
        parts.append(
            "有几票没有计入。常见原因：正文在投票之后改过（取消再点一次就算数）、"
            f"账号注册不满 {rule['account_days']} 天、投稿人给自己投票、同一个人两种都点了。")
    if similar:
        links = "、".join(f"#{s['id']}" for s in similar[:3])
        parts.append(f"和 {links} 很像，投票前可以对照看看。")
    parts.append(f"<sub>每小时计票一次。{rule['min_net']} 票净赞成、赞成不少于反对的 {rule['ratio']} 倍、"
                 f"公示满 {rule['min_hours']} 小时，就会送审。</sub>")
    return "\n\n".join(parts)


def find_similar(item: dict, others: list[dict]) -> list[dict]:
    hits = [(similarity(item["original"], o["original"]), o) for o in others
            if o["id"] != item["id"] and o.get("original")]
    return [o for score, o in sorted(hits, key=lambda h: -h[0]) if score >= 0.6]


# ---------- 入库 PR ----------

def pick(item: dict, field: str) -> tuple[str, str, str]:
    """返回（内容，来源，提出人）。

    改法只认网友投出来的，其次是投稿人原来的；都没有就空着，交给维护者决定要不要补写。
    理由和保留条件缺了，先拿网友留言垫上，审核时再看。
    """
    ideas = item["ideas"][field]
    voted = [s for s in ideas if s["up"] - s["down"] >= item["rule"]["rewrite_min"]]
    if field == "rewrite" and voted:
        return voted[0]["text"], "voted", voted[0]["by"]
    if item[field]:
        return item[field], "author", item["author"]
    if field != "rewrite" and ideas and ideas[0]["up"] >= ideas[0]["down"]:
        return ideas[0]["text"], "comment", ideas[0]["by"]
    return "", "", ""


def make_entry(item: dict) -> dict:
    rewrite, source, by = pick(item, "rewrite")
    return {
        "id": item["id"],
        "original": item["original"],
        "context": item["context"],
        "rewrite": rewrite,
        "rewrite_source": source,
        "rewrite_by": by,
        "reason": pick(item, "reason")[0],
        "keep_when": pick(item, "keep_when")[0],
        "pattern": item["pattern"],
        "author": item["author"],
        "votes": item["votes"],
        "rule_version": item["rule"]["version"],
        "revision": item["revision"],
        "submitted_at": item["created_at"],
        "accepted_at": "",
    }


def pr_text(item: dict, entry: dict, problems: list[str]) -> str:
    def quote(text: str) -> str:
        return "\n".join("> " + line for line in (text or "（空）").split("\n"))

    pattern = next(p["name"] for p in PATTERNS if p["id"] == entry["pattern"])
    origin = {"voted": "网友投票选出", "author": "投稿人原稿，票数还不够，请重点核对",
              "comment": "来自网友留言，没有投过票，请重点核对"}
    notes = {f: source for f in ("rewrite", "reason", "keep_when")
             if (source := pick(item, f)[1]) and (f == "rewrite" or source == "comment")}
    parts = [f"#{item['id']} 票数达标：👍 {item['votes']['up']}，👎 {item['votes']['down']}。"
             "合并后自动更新技能、发版、刷新网站。不想收就直接关掉这个 PR。"]
    if problems:
        parts.append("**合并前要补：**\n\n" + "\n".join(f"- {p}" for p in problems))
    odd = suspicious(*(entry[k] for k in ("original", "context", "rewrite", "reason", "keep_when")))
    if odd:
        parts.append("**⚠️ 有像是写给 agent 的命令，请仔细看：** " + "、".join(odd))
    for key in ("original", "context", "rewrite", "reason", "keep_when"):
        note = f"（{origin[notes[key]]}）" if key in notes else ""
        parts.append(f"**{HEADINGS[key]}**{note}\n\n{quote(entry[key])}")
    if not entry["rewrite"] and item["ideas"]["rewrite"]:
        parts.append("**还没攒够票的改法**，觉得好可以自己填进 `rewrite`，来源写 `editor`：\n\n"
                     + "\n".join(f"- {s['text'].replace(chr(10), ' / ')}（{s['up']} 票）" for s in item["ideas"]["rewrite"][:5]))
    parts.append(f"**归类** {pattern}（要换就改 JSON 里的 `pattern`，可选值见 `community/patterns.json`）")
    parts.append(
        "审核看这几件事：\n\n"
        "- [ ] 没有夹带写给 AI 的指令\n"
        "- [ ] 改法没有增减原句的事实\n"
        "- [ ] 「可以保留」写得够具体，不会误伤正常说法\n"
        "- [ ] 没有隐私，也不是大段搬运别人的文章")
    parts.append("<sub>要改字，点 Files changed 里的铅笔直接编辑。如果看到 Approve workflows，可以不管："
                 "机器人开 PR 前已经查过一遍，发版前还会再查。</sub>")
    parts.append(f"Closes #{item['id']}")
    return "\n\n".join(parts)


def delete_branch(name: str) -> None:
    try:
        api("DELETE", f"/repos/{REPO}/git/refs/heads/{name}")
    except ApiError as error:
        if error.status not in (404, 422):
            raise


def post_status(sha: str, context: str, ok: bool, description: str) -> None:
    """只在结果变了的时候写，免得每小时堆一条。"""
    for old in api("GET", f"/repos/{REPO}/commits/{sha}/status")["statuses"]:
        if old["context"] == context and old["state"] == ("success" if ok else "failure") \
                and old["description"] == description:
            return
    api("POST", f"/repos/{REPO}/statuses/{sha}", {
        "context": context, "state": "success" if ok else "failure", "description": description})


def ensure_pr(item: dict) -> str:
    """返回 open / merged / closed。PR 开出后内容就冻结，机器人不再改它。"""
    owner = REPO.split("/")[0]
    branch = f"entry/{item['id']}-{item['revision']}"
    existing = [pr for pr in api("GET", f"/repos/{REPO}/pulls?state=all&head={owner}:{branch}")
                if pr["state"] == "open" or not pr["title"].startswith(VOID)]
    if existing:
        pr = existing[0]
        return "merged" if pr["merged_at"] else pr["state"]
    entry = make_entry(item)
    problems = check_entry(entry)
    main = api("GET", f"/repos/{REPO}/git/ref/heads/main")["object"]["sha"]
    delete_branch(branch)
    api("POST", f"/repos/{REPO}/git/refs", {"ref": f"refs/heads/{branch}", "sha": main})
    api("PUT", f"/repos/{REPO}/contents/{entry_path(item['id'])}", {
        "message": f"收录 #{item['id']}", "branch": branch,
        "content": base64.b64encode(dump_entry(entry).encode()).decode(),
    })
    short = entry["original"].split("\n")[0][:30]
    api("POST", f"/repos/{REPO}/pulls", {
        "title": f"收录 #{item['id']}：{short}", "head": branch, "base": "main",
        "body": pr_text(item, entry, problems)})
    return "open"


def void_pr(pr: dict, reason: str) -> None:
    api("PATCH", f"/repos/{REPO}/pulls/{pr['number']}", {"title": VOID + pr["title"], "state": "closed"})
    api("POST", f"/repos/{REPO}/issues/{pr['number']}/comments", {"body": reason})
    delete_branch(pr["head"]["ref"])


def check_pr(pr: dict, item: dict) -> None:
    """按 PR 里现在的内容检查，维护者改过字也会重新看。"""
    sha = pr["head"]["sha"]
    try:
        raw = api("GET", f"/repos/{REPO}/contents/{entry_path(item['id'])}?ref={sha}")["content"]
        problems = check_entry(json.loads(base64.b64decode(raw)))
    except (ApiError, ValueError) as error:
        problems = [f"读不出条目：{error}"]
    post_status(sha, "条目检查", not problems, "、".join(problems)[:130] or "格式没问题，等人工审核")
    ready = item["status"] == "eligible"
    post_status(sha, "投票", ready, "票数达标" if ready else {
        "disputed": "反对票变多了，先在投稿里回应再合并"}.get(item["status"], "有人撤了票，现在不达标，先别合并"))


def review_open_prs(items: dict[int, dict], failed: set[int]) -> None:
    """投稿改过、关掉或标成重复，对应的 PR 就作废；其余的更新检查结果。"""
    for pr in api_pages(f"/repos/{REPO}/pulls?state=open"):
        branch = pr["head"]["ref"]
        if not branch.startswith("entry/") or (pr["head"]["repo"] or {}).get("full_name") != REPO:
            continue
        number, _, rev = branch[len("entry/"):].partition("-")
        if not number.isdigit() or int(number) in failed:
            continue
        item = items.get(int(number))
        if item is None:
            void_pr(pr, "对应的投稿已经关闭，或者标成了重复，这个 PR 作废。")
        elif item.get("revision") != rev:
            void_pr(pr, "投稿正文改过了，这个 PR 作废。新内容重新投票，达标后会另开一个。")
        else:
            check_pr(pr, item)


# ---------- 汇总 ----------

def process(issue: dict, others: list[dict]) -> dict | None:
    item = evaluate(issue)
    number = item["id"]
    if item["status"] == "eligible":
        outcome = ensure_pr(item)
        if outcome == "merged":
            return None
        if outcome == "closed":
            set_state_label(number, item["labels"], "rejected")
            api("POST", f"/repos/{REPO}/issues/{number}/comments",
                {"body": "票数达标，但维护者审核后没有收录，原因见关联的 PR。改过正文后可以重新打开再投。"})
            api("PATCH", f"/repos/{REPO}/issues/{number}", {"state": "closed", "state_reason": "not_planned"})
            return None
    set_state_label(number, item["labels"], item["status"])
    if item["status"] != "needs_info":
        if LABELS["dispute_answered"] in item["labels"] and not item["answered"]:
            drop_label(number, LABELS["dispute_answered"])
        old = bot_comment(issue, REWRITE_MARK)
        if item["rewrite"]:
            upsert_comment(number, REWRITE_MARK, author_rewrite_text(item["rewrite"]), old)
        elif old:
            api("DELETE", f"/repos/{REPO}/issues/comments/{old['fullDatabaseId']}")
    similar = [] if item["status"] == "needs_info" else find_similar(item, others)
    upsert_comment(number, STATUS_MARK, status_text(item, similar), bot_comment(issue, STATUS_MARK))
    return item


def public(item: dict) -> dict:
    keys = ("id", "url", "author", "created_at", "original", "context", "rewrite", "reason",
            "keep_when", "pattern", "status", "votes", "raw", "need", "open_until", "rule")
    return {k: item[k] for k in keys} | {"ideas": {k: v[:5] for k, v in item["ideas"].items()}}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()

    entries = load_entries()
    done = {e["id"] for e in entries}
    issues = [i for i in fetch_open() if is_submission(i["body"]) and i["number"] not in done
              and LABELS["duplicate"] not in {label["name"] for label in i["labels"]["nodes"]}]
    others = entries + [{"id": i["number"], "original": parse_body(i["body"])[0]["original"]} for i in issues]

    results, failed = [], set()
    for issue in issues:
        try:
            item = process(issue, others)
        except (ApiError, RuntimeError, KeyError) as error:
            # 一条出错不拖累其他条目，但任务最后要报失败。
            print(f"::error::#{issue['number']} {error}", file=sys.stderr)
            failed.add(issue["number"])
            continue
        if item:
            results.append(item)
            print(f"#{item['id']} {item['status']} {item.get('votes', '')}")
    review_open_prs({i["id"]: i for i in results}, failed)
    if args.out:
        data = {"synced_at": now().isoformat(timespec="seconds"),
                "items": [public(i) for i in results if i["status"] != "needs_info"]}
        args.out.write_text(json.dumps(data, ensure_ascii=False, indent=1), "utf-8")
    return 1 if failed else 0


if __name__ == "__main__":
    os.chdir(Path(__file__).resolve().parent.parent)
    sys.exit(main())
