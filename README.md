# Literature Review Check

用于 ChatGPT 的中英文学术文献审核技能，帮助研究者筛选论文、核对引用、撰写综述和评估研究选题。

## 运行模式

默认采用标准模式，逐篇审核并核对证据。轻量模式适用于快速查找，深度模式按需提供综合分析、研究空白与选题。模型先独立评阅，重排及历史偏好默认关闭。每次保留简短诊断。

## 核心功能

| 功能 | 审核内容 |
|---|---|
| 文献筛选 | 根据研究问题、方法、数据要求和引用目的判断相关性与时效性，说明纳入、排除或待核验的理由。 |
| 来源核验 | 核对题名、作者、发表时间、出处和 DOI，识别重复记录、撤稿与更正。 |
| 期刊分区 | 分别核查 JCR、中科院、SJR 和 CiteScore 分区，注明年度、学科与来源。 |
| 逐篇评述 | 单独列出每篇文献的研究内容、优点、局限、证据位置和引用建议。 |
| 方法学评价 | 按研究设计检查数据、方法和验证过程，说明关键缺陷会影响哪些结论。 |
| 引用核查 | 将正文论点与原文证据逐条对应，区分作者的主张与研究设计能够支持的结论。 |
| 横向比较 | 比较研究的样本、方法、指标和结果，梳理共识、分歧及适用边界，形成带出处的综述段落。 |
| 研究选题 | 补充检索并核实潜在研究空白，提炼候选创新点，评估数据需求、验证方案与可行性。 |

## 输出内容

每次执行后，回复末尾自动附上《算法与模型反馈》，记录运行情况、可复核的问题、修改建议与回归测试计划。零命中或部分失败也会说明原因和检查盲区。报告仅在当前对话展示，不自动上传、训练或修改偏好。

深度模式的《文献审核与选题报告》包含筛选说明、文献清单、引用证据表、逐篇评述、横向比较和选题建议，可按任务范围调整。无法核实的内容会标明缺失材料和待查事项。

[查看完整审核规则](SKILL.md)


## English overview

Literature Review Check is a bilingual academic research skill for screening papers, verifying citations and evaluating the strength of research evidence.

- Screen papers against explicit research requirements and verify bibliographic records, corrections and retractions.
- Check journal quartiles by ranking system, subject category and year.
- In standard mode, review every retrieved paper individually, with evidence locations, strengths, limitations and citation recommendations.
- Evaluate methodological quality separately from relevance and journal prestige.
- Compare comparable research findings, test candidate research gaps against additional literature, and propose feasible, falsifiable research topics.

The skill produces structured literature and evidence tables, individual paper assessments, comparative synthesis and research suggestions. It requires an agent with access to relevant research sources for online verification; unavailable full texts and ranking records are reported as unverified. It is not a substitute for expert peer review or independent systematic-review screening.


## 可选本地学习 / Optional local feedback

使用 Python 3.10+ 标准库和 SQLite 保存项目书目及明确反馈。仅调整当前候选中同档论文的展示顺序。默认关闭，支持空白模式和连续撤销。需有可持久化的用户主目录，数据未加密，不适合共享系统账号。

Run `python scripts/feedback.py` with one JSON request on stdin. Explicit project feedback only reorders equally eligible candidates. Local storage is unencrypted and requires a persistent private home directory.

[接口及隔离规则](TOOLS.md#可选的本地反馈学习) · 本地验证 `python scripts/test_feedback.py`


## 文献库连接 / Library integration

- OpenAlex 检索候选论文，Crossref 支持备用书目检索、期刊类型筛选及 DOI 元数据复核。OpenAlex 密钥通过环境变量 `OPENALEX_API_KEY` 配置。
- 通过 Zotero 桌面端本地 API 只读访问指定的个人合集，或使用 CSL JSON 文件交换书目。支持题名、作者、摘要、出版信息与来源链接，实际字段取决于来源。无需上传 PDF 或反馈记录。
- SQLite 按项目保存选定条目。默认不自动保存、不自动学习。已有数据库首次保存或导出时自动添加元数据表。
- [调用规则](TOOLS.md#可选文献库连接) · `python scripts/test_catalog.py` · `python scripts/test_feedback.py`

Search OpenAlex or Crossref, check DOI metadata via Crossref, read a specific local Zotero collection and exchange CSL JSON. Project storage is local. No automatic cloud sync or attachment transfer.


## 混合检索与排序 / Hybrid reranking

支持双语查询词扩展，按研究目标、场景、方法、数据与结局指标核对审核者提供的证据。明确违反硬条件的记录予以排除，缺少关键证据的记录保留待核验。程序不自行翻译或判断原文。

对当前已审核文献进行中英文 BM25 短语匹配、概念覆盖复核、RRF 排名融合和 MMR 多样性排序。保留审核分档和反向证据。默认使用 Python 3.10+ 标准库，不连接外部模型服务。

|模式|运行要求|
|---|---|
|lexical|无需第三方依赖|
|lsa|scikit-learn，使用当前批次的潜在语义分析|
|local|sentence-transformers 与可信的本地 safetensors 模型目录 LRC_MODEL_DIR|
|vectors|自行提供同一模型生成的查询和文献向量|

[输入字段与排序规则](TOOLS.md#可选的混合检索与多样性排序) · 运行 `python scripts/rerank.py`，从标准输入读取 JSON。执行 `python scripts/test_rerank.py` 检查排序行为。

Offline reranking preserves review tiers, reports missing concepts and supports optional local embeddings. Personal preference learning is opt-in and only breaks ties within a group. Scores describe retrieval order, not research quality.
