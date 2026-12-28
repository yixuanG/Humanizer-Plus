> 本 README 全部由 AI 撰写。

# Humanizer-Plus · 全面清除AI味

基于 `SKILL.md` 的中文改稿与审校技能，适合润色日常沟通、商业文章、汇报、公文与论文，也可在点名时按已知材料直接起草。

生成稿常爱端着说话：凭空树一个反面观点来反驳，把普通动作写成“抓手”“闭环”“赋能”，或是把词缩略到让人靠猜。这个技能用来清理这些毛病，同时留住原文的数字、时间、前提、分寸、直接引语、修辞和本来就顺畅的句子。

## 改稿示例

**项目群同步（改前）**
> 针对昨天暴露的导出超时问题，大家现在要做的不是担心影响面，而是先把节奏对齐。后端上午做了一个查询拆分的动作，预计 18:00 前把补丁给到测试环境，验证通过后明早发版，确保形成闭环。

**项目群同步（改后）**
> 昨天的导出超时问题，后端上午已经拆分了查询，预计 18:00 前把补丁发到测试环境，验证通过后明早发版。

**月报复盘（改前）**
> 值得注意的是，三季度续约率回落 4.2 个百分点，说白了大概率与售后响应慢有关。下月我们拟以工单分级为抓手，把 12 个报修入口压成 3 个常用入口，赋能坐席提效；同时算好人力账，评估晚班调整要加多少工时。

**月报复盘（改后）**
> 三季度续约率回落 4.2 个百分点，很可能与售后响应慢有关。下个月我们计划推行工单分级，把 12 个报修入口精简为 3 个常用入口，提高坐席处理效率；同时评估晚班调整要增加多少工时。

### 保留不改的例子

语境合理时保持原样，不一刀切：

- **比喻、排比等修辞**：“老店就是咱们吃饭的锅，锅砸了，谁都没饭吃。”
- **真在算账**：“财务算过这笔账，退租闲置库房每季度能省 4.8 万元。”
- **澄清误会**：“卡住不是前端没写完，而是短信签名还在等运营商审核。”
- **样本局限**：“样本仅覆盖 3 个社区（n=214），尚不能推论到全区。”
- **直接引语**：“客户原话是：‘周四先发不含定制开发的报价单。’”

## 一起改

打开[网站](https://yixuang.github.io/Humanizer-Plus/)，写下有 AI 味的原句，再写更自然的表达，或者说说哪里别扭。不用注册，看到同样受不了的句子就点“刷牙”。

有 3 个人刷过牙、放满 48 小时的句子，由维护者看过后写进 [references/community.md](references/community.md)，并自动发新版。维护方法见 [CONTRIBUTING.md](CONTRIBUTING.md)。

## 安装和更新

技能会不断收进新句子，用命令行装最省事：

```sh
npx skills add yixuanG/Humanizer-Plus -g      # 安装
npx skills update humanizer-plus -g           # 更新
```

不用命令行，就[下载最新的 zip](https://github.com/yixuanG/Humanizer-Plus/releases/latest/download/humanizer-plus.zip)，解压后放进工具的 skills 目录，更新时重新下载覆盖。命令行安装会把整个仓库拷过去，多出 `site/`、`db/` 等目录，不影响使用；zip 里只有技能本身。

### 从源码复制

仓库根目录就是技能包，安装目录名用小写 `humanizer-plus`。日常润色完全不用 Python，在已下载的仓库根目录复制即可：

```sh
# Codex: "$HOME/.agents/skills/humanizer-plus"
# Claude Code: "$HOME/.claude/skills/humanizer-plus"
TARGET="$HOME/.agents/skills/humanizer-plus"

if [ -e "$TARGET" ] || [ -L "$TARGET" ]; then
  echo "目标已存在（含软链接），跳过安装：$TARGET" >&2
elif mkdir -p "$TARGET" && cp -R SKILL.md README.md LICENSE NOTICE requirements.txt agents references scripts "$TARGET"/; then
  echo "已安装到：$TARGET"
else
  echo "复制失败，请检查权限：$TARGET" >&2
fi
```

## 实际用法

在支持 `SKILL.md` 的客户端里用 `$humanizer-plus`、`/humanizer-plus` 或直接点名调用（仅讨论 AI 技术时无需启用）：

- **直接润色（默认）**：说明读者与场合（可附平时写的段落作参照），直接拿成稿。
- **只做诊断**：挑出别扭或空泛的句子，说明原因并给改法，不动原稿。
- **修订清单**：逐条列出改动并编号，拿不准的单独列一组，回复“撤销 2、5”或“只留有把握的”就能恢复原文。
- **写平实点**：说“别吹”，会去掉“极致”“颠覆性”这类拔高的词。承诺、排名和效果数字保留，没有依据的会提醒核实。
- **按材料起草**：按已知信息成文，缺关键事实时标出待补处，不编造个人经历。
- **改写文件**：按指定范围修改，保留代码、命令、链接、表格数据、专名与 AI 披露；未要求覆盖时另存新文件。

日常改法与 35 项自查清单见 [references/usage.md](references/usage.md) 和 [references/checklist.md](references/checklist.md)。

## 可选脚本与核查边界

处理公文、论文、月报或需保持排版的 `.docx` 时，可按需在本地运行 `scripts/` 下的四个 Python 脚本（扫描句式特征、给出未改段提示、核对字面要素及写回 Word 段落）。仅 `verify_fact_preservation.py` 读 `.docx` 需按 [requirements.txt](requirements.txt) 安装 `python-docx`，其余只用标准库。用法见 [references/formal.md](references/formal.md)。

核查边界：

- **字面核对不等于事实核实**：改稿与脚本只核对数字、年份、机构等字面要素有无遗漏，不核实原稿真伪与出处；通过后仍需人工复查数字归属、否定、因果及“可能”“拟”等分寸。缺来源的数据、文件或可疑引语只提示核查，不代为编造。
- **不推断身份，不承诺检测率**：风险分档与 [references/detector-calibration.md](references/detector-calibration.md) 仅供了解各检测器的句式敏感差异，不推断作者身份，不生成或承诺检测分数。
- **Word 写回限制**：`apply_rewrite_docx.py` 仅在待改段落全文可唯一匹配时适用，运行前先备份；含重复段落、复杂域或批注修订时改用对应编辑器，并人工复查表格、页眉页脚与分页。

## 许可与致谢

本项目以 MIT 许可证发布（见 [LICENSE](LICENSE)），基于 `humanizer-zh-pro` 1.5.8（Copyright (c) 2026 杰平 Agent 工作室，MIT License）改编：保留了上游 `scripts/` 下的四个 Python 工具与 [references/detector-calibration.md](references/detector-calibration.md)，重写了中文审校内容与示例，补充日常职场表达与事实核查边界。改编说明见 [NOTICE](NOTICE)。

编辑思路参考了以下公开资料（示例均为本项目另写）：
- MrGeDiao：[说人话（shuorenhua）](https://github.com/MrGeDiao/shuorenhua)，MIT License
- Wikipedia: [Signs of AI writing](https://en.wikipedia.org/wiki/Wikipedia:Signs_of_AI_writing)
- 小雪，运营研究社：[《中文 AI 味清单词库（内含30种常见情况）》](https://articles.zsxq.com/id_0mcvwb6rkw7l.html)
