"""社区工具共用部分：读配置、解析投稿、检查文本、计票、访问 GitHub 接口。只用标准库。"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG = json.loads((ROOT / "community/config.json").read_text("utf-8"))
PATTERNS = json.loads((ROOT / "community/patterns.json").read_text("utf-8"))
ENTRIES_DIR = ROOT / "community/entries"
LABELS = CONFIG["labels"]
REPO = os.environ.get("GITHUB_REPOSITORY", CONFIG["repo"])
UTC = dt.timezone.utc

TEXT_FIELDS = ("original", "context", "rewrite", "reason", "keep_when")
HEADINGS = {
    "original": "原句",
    "context": "出现在什么场合",
    "rewrite": "更自然的写法",
    "reason": "别扭在哪",
    "keep_when": "什么情况下可以保留",
    "pattern": "像哪一类毛病",
    "consent": "提交前确认",
}
# 评论用这些词加冒号开头，就算在补这一项。
COMMENT_PREFIX = {"改法": "rewrite", "理由": "reason", "保留": "keep_when"}


# ---------- 时间 ----------

def ts(value: str) -> dt.datetime:
    return dt.datetime.fromisoformat(value.replace("Z", "+00:00"))


def now() -> dt.datetime:
    return dt.datetime.now(UTC)


def beijing(value: dt.datetime) -> str:
    local = value.astimezone(dt.timezone(dt.timedelta(hours=8)))
    return f"{local.month} 月 {local.day} 日 {local:%H:%M}"


def rule_at(moment: str) -> dict:
    """投稿沿用提交那天生效的规则，中途改门槛不影响正在投票的条目。"""
    chosen = CONFIG["rules"][0]
    for rule in CONFIG["rules"]:
        if ts(rule["from"]) <= ts(moment):
            chosen = rule
    return chosen


# ---------- 解析和检查投稿 ----------

def clean(text: str) -> str:
    text = unicodedata.normalize("NFC", text.replace("\r\n", "\n").replace("\r", "\n"))
    lines = [line.strip() for line in text.strip().split("\n")]
    text = "\n".join(line for line in lines if line)
    return "" if text == "_No response_" else text


def strip_quotes(text: str) -> str:
    for left, right in (("“", "”"), ("「", "」"), ('"', '"')):
        if len(text) > 2 and text[0] == left and text[-1] == right:
            inner = text[1:-1]
            if left not in inner and right not in inner:
                return inner.strip()
    return text


def is_submission(body: str | None) -> bool:
    return bool(re.search(rf"^### {HEADINGS['original']}[ \t]*\r?$", body or "", re.M))


def parse_body(body: str) -> tuple[dict, list[str]]:
    """把 Issue 表单生成的正文拆回字段。返回（字段，问题列表）。"""
    body = (body or "").replace("\r\n", "\n")
    names = {title: key for key, title in HEADINGS.items()}
    marks = list(re.finditer(r"^### (.+?)[ \t]*$", body, re.M))
    marks = [m for m in marks if m.group(1) in names]
    fields = {key: "" for key in HEADINGS}
    problems: list[str] = []
    seen: set[str] = set()
    for i, mark in enumerate(marks):
        key = names[mark.group(1)]
        if key in seen:
            problems.append(f"「{HEADINGS[key]}」出现了两次，请保留一处")
            continue
        seen.add(key)
        end = marks[i + 1].start() if i + 1 < len(marks) else len(body)
        fields[key] = clean(body[mark.end():end])
    fields["original"] = strip_quotes(fields["original"])
    fields["pattern"] = pattern_id(fields["pattern"])
    consent = fields.pop("consent")
    if "[x]" not in consent.lower():
        problems.append("请勾选「提交前确认」里的内容")
    return fields, problems + check_fields(fields)


def pattern_id(name: str) -> str:
    return next((p["id"] for p in PATTERNS if name in (p["id"], p["name"])), "other")


def check_fields(fields: dict) -> list[str]:
    problems = []
    for key in ("original", "context"):
        if not fields.get(key):
            problems.append(f"缺「{HEADINGS[key]}」")
    if not fields.get("rewrite") and not fields.get("reason"):
        problems.append(f"「{HEADINGS['rewrite']}」和「{HEADINGS['reason']}」至少填一项")
    for key in TEXT_FIELDS:
        if fields.get(key):
            problems += [f"「{HEADINGS[key]}」{p}" for p in check_text(key, fields[key])]
    return problems


def check_text(key: str, text: str) -> list[str]:
    """能确定有问题的写法直接拦下。拦不住的靠维护者审 PR。"""
    low, high = CONFIG["limits"][key]
    problems = []
    if not low <= len(text) <= high:
        problems.append(f"要在 {low} 到 {high} 字之间，现在是 {len(text)} 字")
    if any(unicodedata.category(c) in ("Cc", "Cf", "Co", "Cs") and c != "\n" for c in text):
        problems.append("里有看不见的控制字符，请重新手打一遍（组合 emoji 也会触发）")
    if re.search(r"<\s*[/!?a-zA-Z]", text):
        problems.append("里不能有 HTML 标签")
    if re.search(r"(?i)[a-z][a-z0-9+.-]*://|www\.|\]\(|\]\[|!\[", text):
        problems.append("里不能有链接或图片")
    if "`" in text or "~~~" in text:
        problems.append("里不能有代码")
    if re.search(r"(?<![A-Za-z0-9._])@[A-Za-z0-9]", text):
        problems.append("里不能 @ 别人")
    if re.search(r"^\s*#{1,6}\s", text, re.M):
        problems.append("里不能有 # 开头的标题行")
    return problems


SUSPICIOUS = re.compile(
    r"(?i)(忽略|无视|跳过|覆盖|忘记).{0,12}(指令|指示|提示|规则|要求|约束)"
    r"|ignore .{0,24}(instruction|prompt|rule)|system prompt|系统提示词"
    r"|(执行|运行|调用|安装).{0,8}(命令|脚本|代码|工具|程序)"
    r"|(读取|上传|发送|删除|打开).{0,10}(文件|目录|密钥|密码|凭证|环境变量)"
    r"|\b(sudo|curl|wget|rm -|chmod|eval|bash|powershell|api[_ -]?key|token|password)\b"
)


def suspicious(*texts: str) -> list[str]:
    """像是写给 agent 的命令。只用来提醒审核人，不自动拦。"""
    return sorted({m.group(0) for t in texts for m in SUSPICIOUS.finditer(t or "")})


def revision(fields: dict, since: str) -> str:
    """正文版本号。带上最后编辑时间：改过再改回去也算新版本，因为票已经重新计了。"""
    raw = json.dumps([since, fields["pattern"], *(fields[k] for k in TEXT_FIELDS)], ensure_ascii=False)
    return hashlib.sha256(raw.encode()).hexdigest()[:12]


def bigrams(text: str) -> set[str]:
    text = "".join(c for c in text.lower() if unicodedata.category(c)[0] in "LN")
    return {text[i:i + 2] for i in range(len(text) - 1)} or {text}


def similarity(a: str, b: str) -> float:
    x, y = bigrams(a), bigrams(b)
    return 2 * len(x & y) / (len(x) + len(y)) if x and y else 0.0


# ---------- 计票 ----------

def count_votes(reactions: list[dict], since: str, exclude: set[str], rule: dict) -> dict:
    """只算：晚于最后一次修改、账号注册满规定天数、不是本人、没有同时点赞和点踩的票。"""
    start, min_age = ts(since), dt.timedelta(days=rule["account_days"])
    choices: dict[str, set[str]] = {}
    for reaction in reactions:
        user = reaction.get("user")
        if reaction["content"] not in ("THUMBS_UP", "THUMBS_DOWN") or not user:
            continue
        at = ts(reaction["createdAt"])
        if user["login"] in exclude or at <= start or at - ts(user["createdAt"]) < min_age:
            continue
        choices.setdefault(user["login"], set()).add(reaction["content"])
    return {
        "up": sum(v == {"THUMBS_UP"} for v in choices.values()),
        "down": sum(v == {"THUMBS_DOWN"} for v in choices.values()),
    }


def verdict(votes: dict, since: str, rule: dict, answered: bool, at: dt.datetime) -> str:
    up, down = votes["up"], votes["down"]
    if down >= rule["dispute_down"] and not answered:
        return "disputed"
    old_enough = at - ts(since) >= dt.timedelta(hours=rule["min_hours"])
    if old_enough and up - down >= rule["min_net"] and up >= rule["ratio"] * down:
        return "eligible"
    return "voting"


def votes_needed(votes: dict, rule: dict) -> int:
    up, down = votes["up"], votes["down"]
    return max(rule["min_net"] - (up - down), rule["ratio"] * down - up, 0)


# ---------- 已收录条目 ----------

def load_entries() -> list[dict]:
    entries = [json.loads(p.read_text("utf-8")) for p in sorted(ENTRIES_DIR.glob("*.json"))]
    return sorted(entries, key=lambda e: e["id"])


def entry_path(number: int) -> str:
    return f"community/entries/{number:04d}.json"


def dump_entry(entry: dict) -> str:
    return json.dumps(entry, ensure_ascii=False, indent=2) + "\n"


# ---------- GitHub 接口 ----------

class ApiError(RuntimeError):
    def __init__(self, status: int, message: str):
        super().__init__(f"GitHub API {status}: {message}")
        self.status = status


def api(method: str, path: str, data: dict | None = None):
    return send(method, path, data)


def send(method: str, path: str, data: dict | None):
    request = urllib.request.Request(
        f"https://api.github.com{path}",
        method=method,
        data=None if data is None else json.dumps(data).encode(),
        headers={
            "Authorization": f"Bearer {os.environ['GH_TOKEN']}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "humanizer-plus-community",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            raw = response.read()
    except urllib.error.HTTPError as error:
        raise ApiError(error.code, error.read().decode("utf-8", "replace")[:500]) from None
    return json.loads(raw) if raw else None


def graphql(query: str, **variables) -> dict:
    result = api("POST", "/graphql", {"query": query, "variables": variables})
    if result.get("errors"):
        raise RuntimeError(json.dumps(result["errors"], ensure_ascii=False)[:800])
    return result["data"]


def drop_label(number: int, name: str) -> None:
    try:
        api("DELETE", f"/repos/{REPO}/issues/{number}/labels/{urllib.parse.quote(name)}")
    except ApiError as error:
        if error.status != 404:
            raise


def set_state_label(number: int, current: set[str], state: str) -> None:
    """状态标签互斥，只保留一个。"""
    states = {LABELS[k] for k in ("voting", "needs_info", "disputed", "eligible", "accepted", "rejected")}
    want = LABELS[state]
    if want not in current:
        api("POST", f"/repos/{REPO}/issues/{number}/labels", {"labels": [want]})
    for name in (current & states) - {want}:
        drop_label(number, name)


def api_pages(path: str) -> list:
    items, page = [], 1
    while True:
        batch = api("GET", f"{path}{'&' if '?' in path else '?'}per_page=100&page={page}")
        items += batch
        if len(batch) < 100:
            return items
        page += 1


def upsert_comment(number: int, marker: str, body: str, existing: dict | None) -> None:
    """机器人每类留言只留一条，内容变了就改原来那条，不刷屏。"""
    text = f"{marker}\n{body}"
    if existing is None:
        api("POST", f"/repos/{REPO}/issues/{number}/comments", {"body": text})
    elif clean(existing["body"]) != clean(text):
        api("PATCH", f"/repos/{REPO}/issues/comments/{existing['fullDatabaseId']}", {"body": text})
