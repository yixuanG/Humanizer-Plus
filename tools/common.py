"""社区工具共用部分：配置、检查文字、读网站数据、访问 GitHub。只用标准库。"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import unicodedata
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG = json.loads((ROOT / "community/config.json").read_text("utf-8"))
ENTRIES_DIR = ROOT / "community/entries"
REPO = os.environ.get("GITHUB_REPOSITORY", CONFIG["repo"])

KEYS = {"id": int, "original": str, "rewrite": str, "reason": str, "keep_when": str,
        "up": int, "down": int, "submitted_at": str, "accepted_at": str}
NAMES = {"original": "原句", "rewrite": "更自然的写法", "reason": "哪里别扭", "keep_when": "什么时候可以保留"}

SUSPICIOUS = re.compile(
    r"(?i)(忽略|无视|跳过|覆盖|忘记).{0,12}(指令|指示|提示|规则|要求|约束)"
    r"|ignore .{0,24}(instruction|prompt|rule)|system prompt|系统提示词"
    r"|(执行|运行|调用|安装).{0,8}(命令|脚本|代码|工具|程序)"
    r"|(读取|上传|发送|删除|打开).{0,10}(文件|目录|密钥|密码|凭证|环境变量)"
    r"|\b(sudo|curl|wget|rm -|chmod|eval|bash|powershell|api[_ -]?key|token|password)\b"
)


def now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def suspicious(entry: dict) -> list[str]:
    """像是写给 agent 的命令。只用来提醒审核人，不自动拦。"""
    return sorted({m.group(0) for key in NAMES for m in SUSPICIOUS.finditer(entry[key])})


def check_entry(entry: dict) -> list[str]:
    """数据库已经拦过一遍。这里再查一次，因为维护者可能手改过，而且这些文字会进技能。"""
    problems = [f"缺字段 {k}" for k in KEYS.keys() - entry.keys()] + [f"多出字段 {k}" for k in entry.keys() - KEYS.keys()]
    problems += [f"{k} 类型不对" for k, kind in KEYS.items() if k in entry and type(entry[k]) is not kind]
    if problems:
        return sorted(problems)
    if not entry["original"]:
        problems.append("缺原句")
    if not entry["rewrite"] and not entry["reason"]:
        problems.append("改法和理由至少要有一项")
    if entry["accepted_at"] and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", entry["accepted_at"]):
        problems.append("accepted_at 留空就行，发版时会自动填")
    for key, name in NAMES.items():
        text = entry[key]
        if len(text) > 200:
            problems.append(f"「{name}」超过 200 字")
        if any(unicodedata.category(c) in ("Cc", "Cf", "Co", "Cs") for c in text):
            problems.append(f"「{name}」里有换行或看不见的字符")
        if re.search(r"(?i)://|www\.|<\s*[/!?a-z]|\]\(|`", text):
            problems.append(f"「{name}」里有链接或代码")
    return problems


def load_entries() -> list[dict]:
    return sorted((json.loads(p.read_text("utf-8")) for p in ENTRIES_DIR.glob("*.json")), key=lambda e: e["id"])


def entry_path(number: int) -> str:
    return f"community/entries/{number:04d}.json"


def dump_entry(entry: dict) -> str:
    return json.dumps(entry, ensure_ascii=False, indent=2) + "\n"


def fetch_site_entries() -> list[dict]:
    """读网站上的全部句子。用的是网页同一个公开密钥，读不到隐藏的。"""
    items: list[dict] = []
    while True:
        page = request("GET", f"{CONFIG['api']['url']}/rest/v1/entries?select=id,original,rewrite,reason,up,down,"
                       f"builtin,created_at&order=id&limit=1000&offset={len(items)}", None, {"apikey": CONFIG["api"]["key"]})
        items += page
        if len(page) < 1000:
            return items


def fetch_site_stats() -> dict:
    """多少人写了多少条，技能自带的例子不算。"""
    return request("POST", f"{CONFIG['api']['url']}/rest/v1/rpc/site_stats", {},
                   {"apikey": CONFIG["api"]["key"], "Content-Type": "application/json"})[0]


def github(method: str, path: str, data: dict | None = None):
    return request(method, f"https://api.github.com/repos/{REPO}{path}", data, {
        "Authorization": f"Bearer {os.environ['GH_TOKEN']}", "Accept": "application/vnd.github+json"})


def request(method: str, url: str, data: dict | None, headers: dict):
    body = None if data is None else json.dumps(data).encode()
    call = urllib.request.Request(url, method=method, data=body, headers={"User-Agent": "humanizer-plus", **headers})
    try:
        with urllib.request.urlopen(call, timeout=30) as response:
            raw = response.read()
    except urllib.error.HTTPError as error:
        raise RuntimeError(f"{method} {url.split('?')[0]} -> {error.code} {error.read()[:300]!r}") from None
    return json.loads(raw) if raw else None
