# 正式文稿与工具

## 按用途取舍

- **月报、公文。** 先核对发文主体、时间范围、指标单位和承诺。保留公文格式、制度术语、标题编号和引述原文。把“以……为抓手”“全面赋能”换成有依据的动作。原文没写负责人或完成时间时，不要补造。
- **论文。** 保留术语、样本、分类、显著性、引文标号与限制。相关性不能写成因果。按论证关系组织材料，避免每个理论都用“指出”开头，或把文献串成年表。每组统计数据都要对应正确的人群和基期。不要为了句长或对称程度更改科学分类。
- **方案、宣传和汇报。** 区分已经交付的功能、正在试验的功能与计划。去掉万能赞誉。“领先”“首创”和媒体背书缺少证据时，提醒作者核实，不要直接删掉。名词或成绩堆砌时，只合并重复信息，保留可核实的区别。核对“会、拟、可、已”的区别。
- **版式敏感文件。** 用户要求保持格式时，术语、编号、标题、段落、表格、样式和标点按原约束处理。区分文稿内容与程序符号，全角标点规则不适用于代码、网址或原始数据。不要静默修改脚注、批注、修订记录或隐藏元数据。

## 可选本地工具

以下命令在技能目录执行，输入和输出路径按实际情况替换，选择未占用的输出文件。普通中文改稿无需运行脚本。这些工具沿用 humanizer-zh-pro 的正式文稿规则，日常用语和 35 项审校由模型结合上下文判断。没有实际运行的检查不要报成功。

### 正式稿的结构提示

```sh
python3 scripts/scan_risk_segments.py --src before.txt --out review.md --json review.json
python3 scripts/suggest_self_edit.py --before review.json --out tips.md
```

可用 UTF-8 纯文本或 DOCX。编号沿用上游体系，跟中文审校清单的 A1–E4 各自独立。扫描器会标记长句、泛化结尾等特征。它也会标出排比，那只是沿用上游的分类，排比不用改。其平台分组是启发式规则，不能用来断言作者身份或预测实际检测结果。[上游校准记录](detector-calibration.md)只供理解旧分类和局限，文中 SKILL.md 指上游版本。仅在需要了解历史数据时查阅。

### 改前改后核对

```sh
python3 scripts/verify_fact_preservation.py check --before before.txt --after after.txt --out facts.md
```

原文中部分可识别的数字、年份、地名、机构和政策名称若缺失，命令会返回非零状态。结论词只作提示。即使输出 PASS，也要复查数字归属、新增信息、否定、语气和引用。脚本不能核验出处或语义。读取 DOCX 时需在当前 Python 环境安装 python-docx，脚本读到的范围不代表整份文档。

### 需要保留 Word 格式时

先备份。用 UTF-8 JSON 文件把原段落完整文字映射到修改后的文字，例如 `{"会议将于周五召开。":"会议定于周五召开。"}`。仅在段落可唯一匹配时使用。遇到重名段落、复杂域或修订标记时优先用能区分位置的编辑器。不要原地覆盖输入文件。

```sh
python3 scripts/apply_rewrite_docx.py apply --src before.docx --dst after.docx --map changes.json
python3 scripts/apply_rewrite_docx.py verify --src before.docx --dst after.docx
python3 scripts/apply_rewrite_docx.py audit --src before.docx --dst after.docx
```

verify 比较文件结构和格式特征。audit 另查编号、段落、标签、标点与改动幅度等，默认非高风险段改动率上限 15%，净增上限 5%。若需按原扫描结果区分段落，可在 audit 后加 `--risk review.json`，须与同一份原稿对应。遇到失败先定位到具体段落，不能以跳过检查冒充通过。重要文件另行检查表格、页眉页脚、换页和视觉排版。
