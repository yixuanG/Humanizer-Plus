#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
humanizer-zh 事实零损失核验器 verify_fact_preservation.py

一句话：改写后查"数据、年份、地名、政策名、结论有没有丢"，
这是去机器腔技能可自证的产出质量——AI 率来自外部检测器，本脚本不预估、不承诺。

方法原则（与技能群"能出稿≠算得对"铁律一致）：
  - 事实锚点从【改写前原文】独立抽取，改写后文本只作为"待验证的产物"，
    绝不参与生成期望值，避免"改完再按改后的样子核对"自证循环。
  - 抽取维度：数字（含单位）、年份、地名（省/市/县/乡镇）、政策文件名称、
    机构名称、结论性判断词。逐项比对，缺项即 FAIL 并可倒查原文位置。

三段用法：
  python verify_fact_preservation.py check --before 原文.txt --after 改写后.txt [--out 报告.md]
  python verify_fact_preservation.py check --before 原文.docx --after 改写后.docx [--out 报告.md]
  python verify_fact_preservation.py selftest

退出码：0 = 事实零损失；1 = 有缺漏；2 = 参数/文件错误。
"""

import argparse
import re
import sys
from pathlib import Path

# ---------- 文本读取 ----------

def read_text(path):
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(path)
    if p.suffix.lower() == ".docx":
        try:
            from docx import Document
        except ImportError:
            raise RuntimeError("读取 docx 需要 python-docx：pip install python-docx")
        doc = Document(str(p))
        parts = [para.text for para in doc.paragraphs]
        for table in doc.tables:
            for row in table.rows:
                parts.append("\t".join(cell.text for cell in row.cells))
        return "\n".join(parts)
    return p.read_text(encoding="utf-8", errors="replace")


# ---------- 事实抽取（只从原文抽，产物不参与） ----------

# 数字+单位 / 纯数字（含小数、百分号、千分位）
NUM_RE = re.compile(r"\d+(?:[.,]\d+)*(?:\s*(?:%|‰|万亩|公顷|亩|平方米|平方公里|km|km²|米|万元|亿元|元|人|户|个|处|宗|条|年|月|日|时))?")
YEAR_RE = re.compile(r"(?:19|20)\d{2}\s*年?")
PLACE_SUFFIX_RE = re.compile(r"[\u4e00-\u9fa5]{1,6}(?:省|自治区|市|州|县|区|乡|镇|街道|村|流域|水系|保护区|园区)")
PLACE_SUFFIX_TAIL = re.compile(r"(?:省|自治区|市|州|县|区|乡|镇|街道|村|流域|水系|保护区|园区)$")
# 虚词字符：从匹配串头部逐字剥掉，直到露出专名首字（"依次为石峰区"→"石峰区"）
PLACE_LEAD_CHARS = set("涉及覆盖包括在至从年的等及与和对为而则以把被或但并且即亦均都也还又其此该本某这那数据来自依次分别主要包含融合提出建立实行显示分析影响按照根据用同中下上位个多各先后最更高低新的之乎者也于给是有名整个两三四五六七八九十零前后首位类分尤应该当相文研照按特表结例低超规定究依靠")
PLACE_NOISE = re.compile(r"地区|区域|片区|中心|分布|防控|风险|防范|密度|分区|全省|全市|全县|全区|省级|县级|所在|该县|本市|本区|同一|等地|某区|丘陵|山区|平原|盆地|乡村|水乡|城乡|农村")
# 动词/虚词结尾 + 行政后缀 = 伪地名（"搭建省级平台""依靠乡土认同"），不能当事实锚点
PLACE_VERB_TAIL = re.compile(r"(?:搭建|打造|修订|依靠|依托|基于|确立|设立|重塑|承载|覆盖|涉及|建立|包含|融合|提出|显示|分析|影响|按照|根据|实行|统一|塑造|强化|完善|构建)$")

def _place_name(matched):
    """从正则匹配串取真地名：保留后缀，头部逐字剥虚词；失败返回None。"""
    sm = PLACE_SUFFIX_TAIL.search(matched)
    if not sm:
        return None
    stem = matched[:sm.start()]
    while stem and stem[0] in PLACE_LEAD_CHARS:
        stem = stem[1:]
    # 真行政地名专名一般 ≤4 字（麻阳苗族自治/石峰/湖南）；更长的是虚词串
    if len(stem) > 4 or PLACE_VERB_TAIL.search(stem):
        return None
    name = stem + sm.group(0)
    if len(name) < 2 or PLACE_NOISE.search(name):
        return None
    return name
POLICY_RE = re.compile(r"《[^》]{2,60}》")
# 公文文号：如 湘土资发〔2023〕15号 / 国发〔2024〕3号
DOCNO_RE = re.compile(r"[\u4e00-\u9fa5]{2,12}(?:发|号|函|办)?〔\d{4}〕\d{1,4}号")
ORG_SUFFIX_RE = re.compile(r"[\u4e00-\u9fa5]{2,12}(?:局|厅|部|委|办|所|院|中心|领导小组|办公室|管委会)")
ORG_SUFFIX_TAIL = re.compile(r"(?:局|厅|部|委|办|所|院|中心|领导小组|办公室|管委会)$")
ORG_LEAD_CHARS = set("的是和为与及在从到由向经按把被或但并且以于其此该本某这那给对各项个新之后就都也很更再又仅只照全省地理照")
# 机构信号词：真机构专名多含行政/领域字样
ORG_KEEP_HINT = re.compile(r"自然|资源|农业|环境|国土|测绘|规划|教育|卫生|科技|财政|发改|住建|交通|水利|林业|统计|监督|检察|法院|公安|民政|人社|文旅|应急|审计|税务|市场|党委|政府|人大|政协|纪委|省|市|县|区|乡|镇|国家|中国|集团|公司|协会|学会|委员会|研究所|科学院|大学|学院|医院|设计|勘察|调查|事务")

def _org_name(matched):
    """取真机构名：保留后缀，头部逐字剥虚词；须含机构信号词，否则判为虚词串。"""
    sm = ORG_SUFFIX_TAIL.search(matched)
    if not sm:
        return None
    stem = matched[:sm.start()]
    while stem and stem[0] in ORG_LEAD_CHARS:
        stem = stem[1:]
    # 真机构专名 ≤6 字（自然资源/水利/农业和农村）；更长的是"所占比例/地理布局"虚词串
    if len(stem) > 6:
        return None
    name = stem + sm.group(0)
    if len(name) < 2 or not ORG_KEEP_HINT.search(name):
        return None
    # "资源所/布局/中心"等：所/部/局作语法而非机构后缀时，前面是普通名词
    if re.search(r"(?:土地|资源|质量|比例|利用|地理|地区|平原|分布|发展|部分|部门|全局|格局)所$", name):
        return None
    # "地理布局/地区大部"等：含描述性词根且非真机构
    if re.search(r"(?:地理|地区|布局|大部|全区|全市|全省|所示|所属|所占|部分|部门)$", name):
        return None
    return name

def _split_joined_orgs(names):
    """拆开"自然资源部和水利部"这类连写机构为单个，避免合体/分体造成假缺漏。"""
    out = set()
    joiner = re.compile(r"[和与、及]")
    for n in names:
        parts = [p for p in joiner.split(n) if p]
        if len(parts) > 1 and all(ORG_SUFFIX_TAIL.search(p) for p in parts):
            out.update(parts)
        else:
            out.add(n)
    return out
DOCNO_LEAD_STRIP = re.compile(r"^(?:根据|依据|按照|遵照|关于|印发|转发|发布|的|了|和|与|及|等)+")
# 结论判断词：只作人工复核提示，不参与 PASS/FAIL（同义改写会换词，硬判必误报）
CONCLUSION_WORDS = ["因此", "综上", "表明", "说明", "结论", "建议", "应当", "必须", "不得", "确保", "实现", "达到"]


def _strip_lead(s, pattern):
    prev = None
    while prev != s:
        prev = s
        s = pattern.sub("", s)
    return s


def extract_facts(text):
    places = set()
    for m in PLACE_SUFFIX_RE.finditer(text):
        name = _place_name(m.group(0))
        if name:
            places.add(name)
    orgs = set()
    for m in ORG_SUFFIX_RE.finditer(text):
        name = _org_name(m.group(0))
        if name:
            orgs.add(name)
    docnos = set()
    for m in DOCNO_RE.finditer(text):
        name = _strip_lead(m.group(0), DOCNO_LEAD_STRIP)
        if len(name) >= 2:
            docnos.add(name)
    facts = {
        "数字": sorted(set(m.group(0).strip() for m in NUM_RE.finditer(text))),
        "年份": sorted(set(m.group(0).strip() for m in YEAR_RE.finditer(text))),
        "地名": sorted(places),
        "政策名": sorted(set(m.group(0).strip() for m in POLICY_RE.finditer(text)) | docnos),
        "机构名": sorted(_split_joined_orgs(orgs)),
        "结论词（仅提示）": sorted(set(w for w in CONCLUSION_WORDS if w in text)),
    }
    return facts


def normalize(s):
    """归一化：去空白，统一全半角数字标点，避免排版差异误报。"""
    s = re.sub(r"\s+", "", s)
    table = str.maketrans("，。；：（）％．", ",.;:()%.")
    return s.translate(table)


# ---------- 核验 ----------

def check(before_text, after_text):
    before = extract_facts(before_text)
    after_set = {k: set(normalize(x) for x in v) for k, v in extract_facts(after_text).items()}
    after_norm = normalize(after_text)
    lost = {}
    for dim, items in before.items():
        if "仅提示" in dim:
            continue  # 结论词同义改写会换词，只作人工复核提示，不作缺漏判定
        # 双通道判定：抽取集合命中，或锚点字符串在改写后文本中直接出现，均视为保留。
        # 后者兜住非重叠正则在"X和Y县"这类连写中的切词边界漂移（真地名确实还在原文里）。
        miss = [x for x in items
                if normalize(x) not in after_set[dim] and normalize(x) not in after_norm]
        if miss:
            lost[dim] = miss
    passed = not lost
    return passed, before, lost


def render_report(before_path, after_path, passed, before, lost):
    lines = [
        "# 事实零损失核对表",
        "",
        f"- 改写前：`{before_path}`",
        f"- 改写后：`{after_path}`",
        f"- 结论：**{'PASS 事实零损失' if passed else 'FAIL 存在事实缺漏'}**",
        "",
        "核对依据：事实锚点仅从改写前原文独立抽取，改写后文本仅作待验证产物，不参与生成期望值。",
        "本表不预估、不承诺任何 AIGC 检测结果；检测率以目标机构同款检测器、同一口径复测为准。",
        "",
        "## 抽取明细（改写前原文）",
        "",
    ]
    for dim, items in before.items():
        lines.append(f"- **{dim}**（{len(items)}）：{'、'.join(items) if items else '无'}")
    lines += ["", "## 缺漏项（需回改）", ""]
    if passed:
        lines.append("无。全部事实项在改写后文本中保留。")
    else:
        for dim, miss in lost.items():
            lines.append(f"- **{dim}** 缺 {len(miss)} 项：{'、'.join(miss)}")
    return "\n".join(lines)


# ---------- 自测 ----------

def selftest():
    before = (
        "根据湘土资发〔2023〕15号文件，邵东市在2024年完成高标准农田建设3.5万亩，"
        "涉及宋家塘街道等6个乡镇，投资1.2亿元。省自然资源厅表示，该项目达到预期目标，"
        "建议后续加强管护。"
    )
    # 场景一：事实全保留（仅改句式）
    after_ok = (
        "湘土资发〔2023〕15号文件提出，2024年邵东市建成高标准农田3.5万亩，"
        "覆盖宋家塘街道等6个乡镇，投入1.2亿元。省自然资源厅认为项目达到了预期目标，"
        "后续还应把管护抓起来。"
    )
    # 场景二：丢数字、丢政策名、丢结论
    after_bad = "邵东市完成了高标准农田建设，覆盖了部分乡镇，投入不少资金。"

    p1, b1, l1 = check(before, after_ok)
    p2, b2, l2 = check(before, after_bad)
    # 回归：长句里真地名/机构不能被"后缀锚定+虚词过滤"误杀，虚词串不能当锚点
    long_before = "排名前五位依次为石峰区、雁峰区；优质及以上土地所占比例高，自然资源部和水利部发布通知。"
    long_after = "前五位是石峰区、雁峰区；优质及以上土地占比高，自然资源部、水利部发文。"
    fl = extract_facts(long_before)
    place_ok = all(any(n in x for x in fl["地名"]) for n in ["石峰区", "雁峰区"])
    no_noise = not any("所占" in x or "土地所" in x for x in fl["机构名"])
    p3, b3, l3 = check(long_before, long_after)
    cases = {
        "事实全保留判定 PASS": p1 is True and not l1,
        "事实缺漏判定 FAIL": p2 is False and bool(l2),
        "缺漏能定位到数字维度": "数字" in l2,
        "缺漏能定位到政策名维度": "政策名" in l2,
        "长句中真地名不被误杀": place_ok,
        "虚词串不当机构锚点": no_noise,
        "长句改写事实零损失 PASS": p3 is True and not l3,
    }
    for name, ok in cases.items():
        print(("PASS" if ok else "FAIL") + "  " + name)
    return 0 if all(cases.values()) else 1


def main():
    ap = argparse.ArgumentParser(description="humanizer-zh 事实零损失核验器")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="核对改写前后事实是否零损失")
    c.add_argument("--before", required=True, help="改写前原文（txt/docx）")
    c.add_argument("--after", required=True, help="改写后文本（txt/docx）")
    c.add_argument("--out", help="核对表输出路径（md）")
    sub.add_parser("selftest", help="内置自测")
    args = ap.parse_args()

    if args.cmd == "selftest":
        return selftest()
    try:
        before_text = read_text(args.before)
        after_text = read_text(args.after)
    except Exception as e:
        print("文件错误：%s" % e, file=sys.stderr)
        return 2
    passed, before, lost = check(before_text, after_text)
    report = render_report(args.before, args.after, passed, before, lost)
    if args.out:
        Path(args.out).write_text(report, encoding="utf-8")
        print("核对表已写入：" + args.out)
    print("PASS 事实零损失" if passed else "FAIL 存在事实缺漏：" + str(lost))
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
