# -*- coding: utf-8 -*-
"""未改段「自己动手」修改建议（标准库实现，无第三方依赖）。

用途：扫描命中但技能按最小改动原则未改的段落，给用户一份可自行决定的建议，
而不是替用户改稿。这是技能的交付物之一——技能负责定位与建议，改不改由用户定。

输入：
  --before  scan_risk_segments.py 改写前输出的 --json 文件
  --after   scan_risk_segments.py 改写后输出的 --json 文件（可选，用于确认哪些段已被改）
  --map     apply_rewrite_docx.py 用的改写映射 json（文本→文本，可选）
  --out     输出 Markdown 报告

判定"未改"：改写前高风险段中，改写后仍为高风险 且 其原文未出现在改写映射的键里。
对所有未改高风险段，按命中信号给通用、保守的自改建议；不承诺改后降任何检测率。
"""
import argparse
import json

# 各信号对应的"自己动手"建议（保守：优先建议不改，改则给最小动作）
ADVICE = {
    'R 拔高尾巴': '先看尾巴是否含新事实／政策名／术语。若只是"为……提供……支撑/基础/依据"这类自指套话，可直接删掉尾巴、把前半句句号收尾；删后检查逗号是否残留、政策名是否仍全。若尾巴承载着后文衔接或理论贡献，属实质内容，建议保留。',
    '箭头链': '学位论文技术路线、研究框架中"步骤一→步骤二→……"是合法表述，通常不必改。若确要改，用"先……再……最后……"分句叙述，步骤数量与顺序一个不能少，改完逐条核对；忌把箭头链压成一句长排比。',
    'W 统计分组对称': '"核心区/一般区/风险区""一级/二级/三级"多为正式分区或分级术语，属扫描误报，建议保留。只有确认是自造标签、且无对外口径时，才考虑改成自然段表述。',
    'J 理论排比': '若"XX理论揭示/强调/主张"是逐条介绍不同理论，属实质内容，保留；只有连续多个理论共用同一套空洞动词时才考虑换动词，且不改理论名。',
    'K 年表平铺': '历史脉络、政策演进按年份平铺是学术常规写法，年份与事件均为事实，建议保留。',
    'M 机制词堆砌': '若"机制/路径/体系/闭环"确有不同所指，属实质内容；只有同义堆叠时才删去重复项，须保留每个机制的实际内涵。',
    'N 四字标语': '"构建/打造/形成……格局/体系"若带具体宾语与政策依据，是实质表述；纯口号式、无具体所指的才考虑改为直白做法。',
    'O 判断动词': '"表现为/呈现出/体现出"重复出现时，若两次描述不同维度，保留；同一维度重复才换一个动词。',
    'Q 摘要八股': '摘要八股是万方敏感信号，但改摘要须与正文逐字对齐。可拆"构建……体系，以……为基础"的固定框架，先写结论再写做法，事实与数据不动。',
    'S 并…并…排比': '政策建议段"并……并……"若并列不同措施，属实质内容；只有同义叠加时才拆成两句并补主语。',
    'B 一是二是三是': '"一是……二是……三是"逐条列不同问题时属实质结构，可保留；若是同义拆成三条充数，才改为自然叙述，条目内容不得丢。',
    '四字并列（非专名）': '先看是不是事实性专名列举（如"水利/稻作/制度/民俗基因"）——是则属分类事实，不动；若是空泛四字堆砌，可减为两三项并补具体所指。',
    '分号长排比': '三个分号分别讲三类不同对象（如三类研究现状），属实质综述内容，保留；若只是同一件事的同义堆叠，才把其中一个分号改为句号。',
    '连接词密集': '"此外/与此同时/首先/其次"若确实标示不同层次，保留；只有连续堆砌时才删去一个，且不得改变句子先后逻辑。',
}
DEFAULT = '先判断这段是否为事实／术语／结构性内容；是则保留。只有确认是空洞套话且删后不损失事实时，才做最小改动。'

# 具体判读：按段落特征给针对性结论（先于通用规则命中）
def specific_tip(r):
    t = r['text']
    sigs = r['strong'] + r['medium']
    if t.rstrip().endswith('：') and any(s.startswith('R') for s in sigs):
        return '【建议不改】这是冒号结尾的引领句，"为……提供支撑"是承上启下的过渡，删掉后下文失去引入。若嫌"完整支撑"过满，可只把"完整"改为"政策"，但属措辞微调、非必要不必动。'
    if '→' in t and t.count('→') >= 3:
        return '【通常不改】技术路线／研究框架的箭头链是学位论文合法表述。若确要改，用"先……再……最后……"分句叙述，步骤数与顺序一个不能少；改完逐条核对，忌压成一句长排比。'
    if any(s.startswith('W') for s in sigs) and ('核心' in t and '一般' in t):
        return '【扫描误报·建议不改】"核心区/一般区/风险区"是正式分区术语，不是统计分组排比。改了反而丢失分级口径。'
    if any(s.startswith('R') for s in sigs) and ('未能' in t or '无法' in t or '未引入' in t or '缺少' in t or '不足' in t):
        return '【建议不改】这是研究不足／局限的否定陈述，"无法/未能为……提供"是实质内容，不是拔高尾巴。'
    if any(s.startswith('R') for s in sigs) and ('展望' in t or '拟' in t[:4] or '将' in t[:6]):
        return '【建议不改】研究展望段的"为……提供支撑"是预期贡献，属实质内容，删掉会丢掉研究价值陈述。'
    if any(s.startswith('R') for s in sigs) and ('理论' in t[:12]):
        return '【辨析】若尾巴陈述该理论对本研究的支撑作用，属理论贡献说明，建议保留；只有纯自指套话（"为本研究提供支撑"）才删，删后确认理论名与学术价值表述仍在。'
    if any(s.startswith('R') for s in sigs):
        return '【可考虑删尾巴】这是"为……提供……支撑/基础"自指套话：删掉尾巴、前半句句号收尾即可；删后检查逗号是否残留、数字/政策名/术语是否仍在。若尾巴占全段超四成，删改率过大，建议整段保留。'
    return None

SELF_CHECK = [
    ('一问', '删掉这句，事实少了吗？少了就不改——降 AI 率是概率收益，改坏是确定损失。'),
    ('二问', '换个检测器，这句还会命中吗？各家口径差数倍，不确定的改动别做。'),
    ('三问', '改动会碰术语／标签／括号／标点吗？会碰就不改——这三项是本技能对用户承诺的绝对禁区。'),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--before', required=True)
    ap.add_argument('--after')
    ap.add_argument('--map')
    ap.add_argument('--out', required=True)
    args = ap.parse_args()

    before = json.load(open(args.before, encoding='utf-8'))
    after = json.load(open(args.after, encoding='utf-8')) if args.after else before
    rewritten = set(json.load(open(args.map, encoding='utf-8')).keys()) if args.map else set()
    high_after = {r['para'] for r in after if r['grade'] == '高'}

    unrevised = [r for r in before
                 if r['grade'] == '高' and r['para'] in high_after and r['text'] not in rewritten]
    mid = [r for r in before if r['grade'] == '中']

    lines = [
        '# 未改段「自己动手」修改建议',
        '',
        '> 以下是扫描命中、但按最小改动原则未替您修改的段落。技能只负责定位与建议，**改不改由您决定**。',
        '> 所有建议都不承诺降低任何平台检测率——各家口径不同，非必要不改动。',
        '',
        '## 一、未改高风险段逐段建议（%d 段）' % len(unrevised),
        '',
        '| 段号 | 命中信号 | 文字摘录 | 自己动手的建议 |',
        '|---|---|---|---|',
    ]
    for r in unrevised:
        sigs = r['strong'] + r['medium']
        tip = specific_tip(r)
        if not tip:
            tips = []
            for s in sigs:
                for k, v in ADVICE.items():
                    if s.startswith(k) or k in s:
                        if v not in tips:
                            tips.append(v)
                        break
                else:
                    if DEFAULT not in tips:
                        tips.append(DEFAULT)
            tip = ' '.join(tips)
        lines.append('| %d | %s | %s | %s |' % (
            r['para'], '、'.join(sigs),
            r['text'][:50].replace('|', '／'), tip))

    from collections import Counter
    sig_count = Counter(s for r in mid for s in r['medium'] + r['strong'])
    lines += ['', '## 二、中风险段通用自查法（%d 段）' % len(mid), '',
              '中风险段不逐段给建议——逐段列 99 条反而淹没重点。按命中信号分类自查：', '']
    for s, cnt in sig_count.most_common():
        lines.append('- **%s（%d 段）**：%s' % (s, cnt, ADVICE.get(s, DEFAULT)))

    lines += ['', '## 三、动手前的三问（最小改动原则）', '']
    for k, v in SELF_CHECK:
        lines.append('- **%s**：%s' % (k, v))
    lines += ['', '## 四、绝对禁区（任何段都不能碰）', '',
              '- 数字、年份、地名、政策文号、机构名：零改。',
              '- 术语、标签、括号表述：零改（如"制度保障"不能变"制度上"，"（根基）"不能删）。',
              '- 非高风险段标点：零改；只改命中段，且单段改动率≤15%。',
              '- 编号列表：逐项改写，不合并塞段。', '']

    open(args.out, 'w', encoding='utf-8').write('\n'.join(lines))
    print('自改建议已写入：%s | 未改高风险 %d 段 | 中风险 %d 段' % (args.out, len(unrevised), len(mid)))


if __name__ == '__main__':
    main()
