# -*- coding: utf-8 -*-
"""逐段 AI 痕迹风险扫描 · 分段三平台预估（标准库实现，无第三方依赖）。

用途：把「全文一个 AI 率区间」升级为「逐段风险档 + 高风险段占比」。
检测器的数值不可自证、各家口径不同；本脚本只给「段级风险档 + 命中信号」，
让用户知道改哪段、别碰哪段，而不是报一个假精确的百分比。

用法：
  python scan_risk_segments.py --src 稿件.docx --out 风险扫描.md
  python scan_risk_segments.py --src 稿件.txt  --out 风险扫描.md --json risk.json

风险档：高 / 中 / 低 —— 仅表示"按本技能规则命中的机器腔信号强度"，
不是检测器的 AI 率、不是通过/不通过判定。
"""
import argparse
import json
import re
import sys
import xml.etree.ElementTree as ET
import zipfile

W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'


def read_docx(path):
    with zipfile.ZipFile(path) as z:
        root = ET.fromstring(z.read('word/document.xml'))
    out = []
    for p in root.iter(W + 'p'):
        t = ''.join(x.text or '' for x in p.iter(W + 't'))
        if t.strip():
            out.append(t.strip())
    return out


def read_txt(path):
    return [l.strip() for l in open(path, encoding='utf-8') if l.strip()]


# ---------------- 信号规则（对应 SKILL.md A–W） ----------------
# 强信号（=高风险候选）
STRONG = [
    ('B 一是二是三是', re.compile(r'一是.{2,60}二是.{2,60}三是')),
    ('Q 摘要八股', re.compile(r'^(摘要[：:]?)?.{0,12}(构建|形成).{0,30}(体系|格局).{0,120}但')),
    ('R 拔高尾巴', re.compile(r'(为.{0,20}(提供|奠定).{0,12}(支撑|基础)|具有重要意义|开启新篇章|迈上新台阶)')),
    ('S 并…并…排比', re.compile(r'并.{0,25}并.{0,25}')),
    ('W 统计分组对称', re.compile(r'(优|高|重点|核心|一级)[^。；]{0,20}(中|一般|关注|二级)[^。；]{0,20}(低|普通|三级)')),
    ('J 理论排比', re.compile(r'[\u4e00-\u9fa5]{2,12}理论(揭示|强调|主张|指出|认为)[^。]{0,60}(理论|揭示|强调|主张|指出)')),
    ('箭头链', re.compile(r'→.{2,40}→.{2,40}→')),
]
# 中信号
MEDIUM = [
    ('K 年表平铺', re.compile(r'(19|20)\d{2}年.{0,40}(19|20)\d{2}年.{0,40}(19|20)\d{2}年')),
    ('M 机制词堆砌', re.compile(r'(机制|路径|体系|格局|闭环)[^。；]{0,15}(机制|路径|体系|格局|闭环)[^。；]{0,15}(机制|路径|体系|格局|闭环)')),
    ('N 四字标语', re.compile(r'(构建|打造|形成|推动).{0,16}(格局|体系|新篇|高地|样板)')),
    ('O 判断动词', re.compile(r'(表现为|呈现出|体现出|构成了)[^。]{0,40}(表现为|呈现出|体现出|构成了)')),
    ('分号长排比', lambda t: t.count('；') >= 2 and len(t) > 80),
    ('连接词密集', lambda t: sum(t.count(w) for w in ('此外', '与此同时', '首先', '其次', '再次', '最后')) >= 2),
]
# 四字并列：带统一后缀的专有名词列举（X基因/X文化/X区等）属事实性分类，不计强信号
PROPER_LIST = re.compile(r'([\u4e00-\u9fa5]{2,6})(基因|文化|景观|类型|区域|产区|体系|维度|模式)(、[\u4e00-\u9fa5]{2,6}\2){2,}')
SKIP_PREFIX = ('关键词', '作者', '基金', '中图', '文献标识', '收稿')


def hit_rules(t):
    strong, medium = [], []
    if any(t.startswith(p) for p in SKIP_PREFIX):
        return strong, medium
    for name, pat in STRONG:
        if (pat.search(t) if hasattr(pat, 'search') else pat(t)):
            strong.append(name)
    for name, pat in MEDIUM:
        if (pat.search(t) if hasattr(pat, 'search') else pat(t)):
            medium.append(name)
    # 四字并列：只有不带统一后缀时才计中信号
    if re.search(r'[\u4e00-\u9fa5]{4}(、[\u4e00-\u9fa5]{4}){2,}', t) and not PROPER_LIST.search(t):
        medium.append('四字并列（非专名）')
    return strong, medium


def grade(strong, medium):
    if strong or len(medium) >= 3:
        return '高'
    if medium:
        return '中'
    return '低'


# 平台敏感维度分组（规则 X/Y/Z 校准档案）：三平台命中信号不同，占比必须分别算，
# 不能把同一个通用 grade 填进三行——那是假精确，与各平台口径不同的事实自相矛盾。
PLATFORM_SIGNALS = {
    '知网': {'语义规整/太规范章节': ['J 理论排比', 'K 年表平铺', 'M 机制词堆砌', 'O 判断动词']},
    '万方': {'模板化/定义类/摘要八股/标准用语': ['Q 摘要八股', 'R 拔高尾巴', 'N 四字标语', 'S 并…并…排比']},
    '维普': {'句式工整/连接词/段落对称': ['箭头链', 'B 一是二是三是', 'W 统计分组对称', '分号长排比', '连接词密集']},
}
# 各平台"高风险"判定：命中该平台任一强信号，或命中该平台≥2个中信号。
STRONG_NAMES = set(x[0] for x in STRONG)


def platform_hits(strong, medium):
    hits = {}
    for plat, dims in PLATFORM_SIGNALS.items():
        names = [n for sigs in dims.values() for n in sigs]
        matched = [n for n in strong + medium if n in names]
        strong_hit = any(n in STRONG_NAMES for n in matched)
        hits[plat] = bool(strong_hit or len(matched) >= 2)
    return hits


def scan(paras):
    rows = []
    for i, t in enumerate(paras, 1):
        s, m = hit_rules(t)
        rows.append({'para': i, 'text': t, 'strong': s, 'medium': m,
                     'grade': grade(s, m), 'platform_hits': platform_hits(s, m)})
    return rows


def report(rows, src):
    n = len(rows)
    hi = [r for r in rows if r['grade'] == '高']
    md = [
        '# 逐段 AI 痕迹风险扫描（分段预估）',
        '',
        '来源：`%s`' % src,
        '',
        '> 风险档仅表示按本技能规则命中的机器腔信号强度，**不是检测器 AI 率、不是通过/不通过判定**。'
        '同一文本在不同检测器口径下可相差数倍；本技能不送检、不承诺达标。',
        '',
        '## 汇总',
        '',
        '| 指标 | 数值 |',
        '|---|---|',
        '| 全文非空段 | %d |' % n,
        '| 高风险段 | %d（%.1f%%） |' % (len(hi), len(hi) / n * 100 if n else 0),
        '| 中风险段 | %d |' % sum(1 for r in rows if r['grade'] == '中'),
        '| 低风险段 | %d |' % sum(1 for r in rows if r['grade'] == '低'),
        '',
        '## 高风险段明细（优先处理；其余段落非必要不改动）',
        '',
        '| 段号 | 命中信号 | 文字摘录 |',
        '|---|---|---|',
    ]
    for r in hi:
        sig = '、'.join(r['strong'] + r['medium'])
        md.append('| %d | %s | %s |' % (r['para'], sig, r['text'][:60].replace('|', '／')))
    md += ['', '## 三平台分段参考预估（各平台敏感维度分别统计）', '',
           '| 平台 | 敏感维度 | 命中段数/占比 | 该平台敏感区间（校准档案） |',
           '|---|---|---|---|']
    dim_desc = {
        '知网': '语义规整 / 太规范章节（J/K/M/O）',
        '万方': '摘要八股 / 定义类 / 拔高尾巴 / 标语（Q/R/N/S）',
        '维普': '句式工整 / 连接词 / 段落对称 / 箭头链（箭头链/B/W/分号/连接词）',
    }
    interval = {'知网': '30–47%', '万方': '45–69%', '维普': '47–72%'}
    for plat in ('知网', '万方', '维普'):
        cnt = sum(1 for r in rows if r['platform_hits'][plat])
        md.append('| %s | %s | %d（%.1f%%） | %s |' %
                  (plat, dim_desc[plat], cnt, cnt / n * 100 if n else 0, interval[plat]))
    md += [
        '',
        '> 三平台占比**按各自敏感维度的命中信号分别统计，数值不同是正常的**：'
        '知网看语义规整、万方看模板八股、维普看句式工整，同一段在不同平台口径下命中情况不同。'
        '各平台区间来自规则 X/Y/Z 校准档案，仅为参考，**非送检实测、非达标承诺**；'
        '检测器结论不可混用。判定规则：命中该平台任一强信号，或命中≥2个该平台信号，即为该平台命中段；'
        '**命中 0 段表示该平台敏感信号未命中，不等于该平台检测出的 AI 率为 0**。',
        '',
    ]
    return '\n'.join(md)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--src', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--json', dest='json_out')
    args = ap.parse_args()
    paras = read_docx(args.src) if args.src.lower().endswith('.docx') else read_txt(args.src)
    rows = scan(paras)
    open(args.out, 'w', encoding='utf-8').write(report(rows, args.src))
    if args.json_out:
        json.dump(rows, open(args.json_out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    hi = sum(1 for r in rows if r['grade'] == '高')
    print('扫描完成：%d 段，高风险 %d 段（%.1f%%），报告：%s'
          % (len(rows), hi, hi / len(rows) * 100 if rows else 0, args.out))


if __name__ == '__main__':
    main()
