#!/usr/bin/env python3
"""检查 community/entries/ 下的已收录条目。有问题就返回非零，发版会停下。"""

import json
import sys

from common import ENTRIES_DIR, check_entry

failed = False
for path in sorted(ENTRIES_DIR.glob("*.json")):
    try:
        entry = json.loads(path.read_text("utf-8"))
        problems = check_entry(entry) or ([] if path.name == f"{entry['id']:04d}.json" else ["文件名要和 id 一致"])
    except json.JSONDecodeError as error:
        problems = [f"JSON 写错了：{error}"]
    for problem in problems:
        failed = True
        print(f"{path.name}: {problem}", file=sys.stderr)
print("条目有问题" if failed else "条目检查通过")
sys.exit(int(failed))
