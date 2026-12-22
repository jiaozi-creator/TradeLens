# TradeLens 2.0 ｜ 海外市场证据工作台

![TradeLens](../docs/workspace.png)

**第一次使用建议先打开 [三分钟矛盾引文实验](v2.md)**。无需模型密钥。新版支持跨任务全文检索、历史档案补查、冲突证据复核、版本差异和 Markdown 简报。

**旧版用户**　关闭原服务，将新版解压至新目录，双击 start.cmd。若需保留旧资料，先关闭旧服务，备份完整 data 文件夹，首次运行前把副本放到新版根目录。不要让两个版本同时写入同一数据库。新版自动补建全文索引。

用可追溯的公开资料回答一个问题——如果今天只够跟进三条线索，应该先核实哪些事实？

本地运行的 FastAPI 服务、SQLite 持久化任务队列、规则引擎、可选的检索和大模型工具、原生浏览器工作台。无需注册就能演示。首屏使用固定的德国工业机器人案例。原始样本在 examples/germany.json，逐条附链接。未接入 CRM，不会自动发信。

## 先用 90 秒看懂

1. 双击 docs/demo.html，在浏览器打开只读报告。离线可筛选、看原文片段、查看草稿，访问外部来源需要网络。
2. 看 Schaeffler 的协议证据和已有合作关系，再点 Mercedes-Benz 的试验资料。对比两者的核查问题。公开协议并不能说明目前有新订单。
3. 打开 docs/TradeLens.xlsx，按依据 ID 在证据台账中定位出处。表格含调研优先级、证据、英文草稿、复核历史、任务信息和核查清单。

## 启动可编辑工作台

推荐 Python 3.12，最低 3.11。先将整个 ZIP 解压到可写的目录。端口 8765 需空闲。首次安装需要能访问 Python 软件源。

- Windows 双击 start.cmd。若脚本未自动打开浏览器，访问 http://127.0.0.1:8765/ 。关闭终端即停止服务。
- macOS 或 Linux 在项目目录运行 sh start.sh 。
- 也可以使用已有虚拟环境运行下列命令。

```sh
python -m pip install -r requirements.txt
python main.py --open
```

首页选中一条记录，写下复核理由，选择已保留或已排除并保存。刷新后记录仍在。已排除对象不进入 Excel 英文草稿。导出的离线报告包含全部证据和复核历史，包括已排除项。外发前请检查内容。

新建调研 → 导入公开资料 → 选择 web/import.json。三个模拟输入中一条带跟踪参数的重复引文会被合并。也可试用 web/import.csv。导入文件为 UTF-8 CSV 或 JSON 数组，最多 1000 行，界面限制 5 MB。每行必填 url 与 quote，可选 name、date、site、topic。仅 HTTPS，日期可留空或使用 YYYY-MM、YYYY-MM-DD。格式不合法的字段类型会拒绝整个请求，内容层面无效的日期、链接、引文逐条标记，全部无效则失败。

## 实时检索和模型

环境变量在启动前设置。默认全部关闭。查询会传给搜索提供商，启用模型后会把主题和最多 20 条主证据的 ID、引文发送至模型提供商。只导入获准使用的公开资料。第三方接口可能计费。切勿把密钥写入仓库、浏览器代码或 n8n 工作流。

Windows PowerShell 在项目目录执行所需行，替换占位值，不使用的配置请省略。

```powershell
$env:BRAVE_API_KEY = "替换为搜索密钥"
$env:LLM_API_KEY = "替换为百炼密钥"
$env:LLM_MODEL = "qwen-plus"
$env:LLM_BASE = "https://dashscope.aliyuncs.com/compatible-mode/v1"
$env:ALLOWED_HOSTS = "www.schaeffler.com,group.mercedes-benz.com"
.\start.cmd
```

- 有 BRAVE_API_KEY 才能选实时检索。无 ALLOWED_HOSTS 时仅保留搜索摘要。仅为有权访问的站点配置精确主机名。支持静态 HTML，不执行脚本，不解析 PDF，不跟随重定向。样本中 Audi 的 PDF 摘录为人工整理。
- 有 LLM_API_KEY 才能在实时、档案或导入模式勾选模型。兼容支持 tools 的 Chat Completions。模型负责扩展查询和提出核查问题。逐字比对只能证明引用存在，仍需判断语义和主体是否正确。
- 内置五组产品词表与五个市场映射，见 tradelens/intelligence.py。其他产品建议直接输入英文，按原词匹配，英文草稿亦沿用原词。搜索地域仅通过查询词约束，跨国公司全球项目不等于当地采购。
- 默认仅绑定本机。可选设置 TL_API_KEY，浏览器首次使用时提示输入，API 使用 X-TradeLens-Key 头。TL_DB 可改数据库位置，默认 data/tradelens.db。无需 .env 文件。不要直接开放公网。
- 接口页 http://127.0.0.1:8765/docs 。批量脚本示例、恢复语义和 n8n 用法见 guides/engineering.md 。

## 验证

```sh
python -m pip install -r requirements-dev.txt
python -m unittest discover -s tests -v
python -m tools.demo
node --check web/app.js
```

tools.demo 会重新生成 examples 下的两份样本产物，并运行本地合成数据基准。浏览器回归另需安装 Playwright。

```sh
python -m pip install playwright
python -m playwright install chromium
python tools/browser_check.py
```

本次在 Linux、Python 3.12、Chromium 158 下验证了实际本地服务、浏览器交互、两种下载、导入与重启后的数据库读取。30 项自动化测试见 guides/checks.txt。另验证了 Windows 64 位 Python 3.12 的主要依赖包可下载，未在 Windows 实机运行。第三方搜索和模型使用模拟响应测试，未使用真实密钥。n8n 为可导入的工作流模板，未在 n8n 实例执行。机器人样本覆盖 6 家企业，AI 数据中心及云基础设施样本另含 4 家企业，不能用来估算市场份额或转化率。

## 项目导航

| 文件 | 职责 |
| --- | --- |
| tradelens/api.py | 参数校验、任务与复核 API、导出、工作流入口 |
| tradelens/service.py | 队列、租约、检查点、重试、检索反馈和审计 |
| tradelens/connectors.py | 搜索、模型工具协议、受限的静态网页读取 |
| tradelens/research.py | 原文索引、档案扩展、矛盾提示及版本对比 |
| tradelens/intelligence.py | 网址规范化、实体聚合、信号分类和评分 |
| tradelens/exports.py | 只读 HTML 快照及 Excel |
| web/ | 浏览器操作台和导入示例 |

参考接口文档：[Brave Search](https://api-dashboard.search.brave.com/app/documentation/web-search/get-started) · [百炼 Function Calling](https://help.aliyun.com/zh/model-studio/qwen-function-calling) · [n8n HTTP Request](https://docs.n8n.io/integrations/builtin/core-nodes/n8n-nodes-base.httprequest/)
