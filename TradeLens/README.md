<div align="center">

# TradeLens

**海外市场证据工作台 · Evidence-based market research**

从一条企业公告出发，补查同一来源的后续消息，保留每次判断的原文依据。

[**在线演示 ↗**](https://jiaozi-creator.github.io/TradeLens/)　·　[本地启动](#quick-start)　·　[三分钟实验](guides/v2.md)　·　[API 与工程设计](guides/engineering.md)　·　[Excel 样表](docs/TradeLens.xlsx)

[![CI](https://github.com/jiaozi-creator/TradeLens/actions/workflows/ci.yml/badge.svg)](https://github.com/jiaozi-creator/TradeLens/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.11%2B-356c92)
![FastAPI](https://img.shields.io/badge/API-FastAPI-008675)
![SQLite](https://img.shields.io/badge/SQLite-FTS5-44483f)

</div>

[![TradeLens 工作台。左侧切换档案，中间筛选研究对象，右侧逐条阅读原文与核查建议。](docs/workspace.png)](https://jiaozi-creator.github.io/TradeLens/#demo)

## 一条签约消息，能直接写进销售简报吗？

模拟企业 Atlas 在 2 月发布签约消息，4 月又否认存在采购协议。只搜 `signed` 会漏掉澄清。TradeLens 先找命中的原文，再调取同一市场、同一来源域的其他材料。发现正反表述后，阅读器并排提供两条引文的定位入口，暂时拦截联系草稿。复核者需要写下保留依据，原始冲突记录始终可查。

| 样本 | 可直接验证的问题 |
| --- | --- |
| [工业机器人](https://jiaozi-creator.github.io/TradeLens/demo.html#sample) | 6 家企业、8 条引文。采购协议、技术试验和历史产线改造有什么区别？ |
| [AI 数据中心](https://jiaozi-creator.github.io/TradeLens/demo.html#cloud) | 4 家企业、5 条引文。如何区分投运、扩容与一般云基础设施投资？ |
| [矛盾引文练习](https://jiaozi-creator.github.io/TradeLens/demo.html#import) | 3 行模拟输入，去重后保留 2 条相反表述。为什么草稿被拦截？ |

在线页是只读快照，可切换专题、筛选、查看原文和下载 Markdown。完整服务在本地运行，额外提供导入、跨任务检索、人工复核、版本比较及 Excel 导出。

<a id="quick-start"></a>
## 快速启动

需要 Python 3.11+（推荐 3.12）和启用 FTS5 的 SQLite。样本、档案检索与人工复核均无需 API 密钥。

```bash
git clone https://github.com/jiaozi-creator/TradeLens.git
cd TradeLens
```

**Windows** 双击 `start.cmd`。**macOS / Linux** 运行 `sh start.sh`。脚本创建虚拟环境、安装依赖并打开浏览器。也可在自己的虚拟环境运行以下命令。

```bash
python -m pip install -r requirements.txt
python main.py --open
```

打开 [工作台](http://127.0.0.1:8765/) 或 [本地 API 文档](http://127.0.0.1:8765/docs)。选择 **新建调研 → 矛盾引文练习**。随后新建 **历史档案** 任务，检索词填 `signed`，观察执行记录中初查与补查的差异。

## 处理流程

```mermaid
flowchart LR
  A[本地资料或公开检索] --> B[任务队列和检查点]
  B --> C[来源归并与补查]
  C --> D[原文核验和冲突提示]
  D --> E[人工复核与导出]
  C --> F[(SQLite FTS5)]
  F --> C
  D -.可选.-> G[模型核查问题]
  G --> E
```

| 设计问题 | 实现与验证 |
| --- | --- |
| 重试时会重复执行吗？ | [任务服务](tradelens/service.py) 使用幂等键、带代次的租约和阶段快照。已提交步骤可复用，崩溃前尚未落库的外部请求仍可能重发。 |
| 怎么定位一条资料？ | [检索模块](tradelens/research.py) 使用 FTS5 与 BM25，保留来源任务、URL、引文、日期和指纹。结果与索引在同一事务内提交。 |
| 怎么控制模型输出？ | [工具协议](tradelens/connectors.py) 限定可用工具和返回结构。模型给出的核查建议必须附已知证据 ID 与原文连续片段。模型不能改分或发信。 |
| 两个人同时修改怎么办？ | [复核接口](tradelens/api.py) 校验版本号，过期更新返回 HTTP 409。复核追加记录，不覆盖原始证据。 |
| 两次采集结果为何不同？ | 按规范化网址比较引文指纹，区分新增、文本变化和本次未见。未命中不等于原页面已删除。 |

## 集成与配置

| 环境变量 | 用途 |
| --- | --- |
| `BRAVE_API_KEY` | 启用 Brave Search 联网检索 |
| `LLM_API_KEY`、`LLM_BASE`、`LLM_MODEL` | 可选的工具调用与核查建议，默认适配百炼兼容接口 |
| `ALLOWED_HOSTS` | 允许抓取静态 HTML 的精确主机名，以逗号分隔。留空时仅使用搜索摘要 |
| `TL_DB`、`TL_API_KEY` | 本地数据库路径和可选访问密钥 |

详见 [配置指南](guides/setup.md) 和 [n8n 工作流模板](examples/n8n.json)。启用第三方服务会传输查询词或部分引文，可能产生费用。请勿提交密钥、本地数据库或包含私人复核记录的报告。

## 测试与复现

```bash
python -m pip install -r requirements-dev.txt
python -m unittest discover -s tests -v
node --check web/app.js
python -m tools.demo
```

最后一条命令会用内置资料重建 `docs/demo.html` 和 `docs/TradeLens.xlsx`，并执行包含 1,000 行模拟输入的去重实验。预期得到 400 条唯一证据和 200 个来源域。这个实验用于验证归并逻辑，不衡量线上吞吐量。

- [测试记录](guides/checks.txt) 覆盖重复提交、任务接管、限流恢复、索引回填、冲突拦截及导出安全。
- [浏览器回归脚本](tools/browser_check.py) 需要 Playwright 和 Chromium。执行前请释放 8765 端口。
- [GitHub Pages 说明](guides/pages.md) 介绍静态目录和部署方式。

## 适用边界

这是单机研究工具。来源域不总能代表企业主体，正反表达规则也可能误判项目范围或时间变化。分数只用于安排核查顺序。公开资料均附出处，Atlas 为虚构练习。第三方搜索与模型按模拟响应验证，尚未进行真实密钥联调，n8n 模板未在实例中运行。

界面图标来自 [Lucide](https://lucide.dev/)，见 [第三方许可](docs/Lucide-LICENSE.txt)。
