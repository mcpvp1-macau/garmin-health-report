# Garmin Health Report 技术架构文档

本文档旨在帮助后续开发者快速理解 `Garmin Health Report` 项目的技术架构、运行机制、模块划分以及核心 API 接口设计。

---

## 1. 项目定位与核心机制

**项目定位**：
本项目是一个为 Garmin 运动手表用户设计的智能健康数据分析应用。它通过拉取 Garmin Connect 的原始健康数据，结合多模型 AI（DeepSeek / Claude / GPT-4o / Gemini），自动生成结构化的每日健康日报、晨间早安问候以及每周/月度趋势报告，并支持推送到飞书、保存到本地。

**核心机制**：
- **数据驱动**：通过 `garth` 库无头（Headless）登录佳明服务器获取原始 JSON 数据。
- **模板驱动分析**：报告的结构和 Prompt 统一定义在 `yaml` 模板中，AI 只负责按模板要求进行文本生成，保证输出格式的高度稳定。
- **双线程架构与常驻状态栏**：主线程运行 `rumps` 提供 macOS 原生状态栏（Menu Bar）UI 交互；后台守护线程运行 `Flask` 提供 Web 面板和 API 服务，并利用 `apscheduler` 执行定时自动化推送任务。
- **商业级数据隔离**：所有用户配置文件（`config.yaml`）、数据库（`health.db`）和运行日志，均严格存储在系统标准数据目录（如 macOS 的 `~/Library/Application Support/GarminHealthReport/`）下，确保代码本身是无状态、可随时打包分发的。

---

## 2. 项目目录结构与模块说明

```text
garmin-health-report/
├── main.py                # 应用程序主入口（初始化环境、启动 Flask 线程、启动 Rumps 状态栏）
├── config.yaml            # 用户配置模板（仅供首次安装复制使用，真实配置存在用户目录下）
├── templates/             # AI Prompt 与报告结构模板 (YAML)
│   ├── daily_default.yaml # 每日日报模板
│   ├── morning_greeting.yaml # 晨间早安问候模板
│   └── trend_weekly.yaml  # 趋势报告模板
├── core/                  # 核心业务逻辑
│   ├── db.py              # SQLite 数据库管理（历史数据与报告持久化）
│   ├── garmin.py          # 封装佳明数据抓取（心率、睡眠、电量、运动等）
│   ├── llm.py             # 多家 AI 大模型 API 调用统一封装
│   ├── report.py          # 生成日报、趋势报告的逻辑编排
│   └── greeting.py        # 生成轻量级早安问候的逻辑
├── sync/                  # 推送与存储逻辑
│   ├── feishu.py          # 飞书 Webhook 机器人消息推送，支持卡片与长文本智能拆分
│   └── local.py           # 本地 Markdown / HTML 报告渲染与保存
└── web/                   # 控制面板服务
    ├── app.py             # Flask 后端路由、API 接口定义
    └── templates/
        └── index.html     # SPA 单页应用，包含所有的前端交互、配置管理、报告预览和数据清理UI
```

---

## 3. 核心运行流程 (Lifecycle)

1. **环境初始化**：
   `main.py` 启动，检测当前系统环境。如果是 macOS，定位到 `~/Library/Application Support/GarminHealthReport/`。如果未发现配置文件，则从包内拷贝默认 `config.yaml` 过去。
2. **服务启动**：
   - 初始化 SQLite 数据库连接。
   - 解析 `config.yaml` 中的定时配置，将早安问候、每日日报、每周报告加入 `apscheduler` 任务队列。
   - 开启独立的 `Flask` 后台线程（监听 `8080` 端口）。
   - 主线程启动 `rumps.App`，在 Mac 状态栏展示 `📈 Garmin` 图标，提供“打开控制面板”和“退出”选项。
3. **安全退出**：
   当用户点击状态栏的“退出”时，通过 `os.kill(os.getpid(), signal.SIGTERM)` 发送终止信号，瞬间销毁包括 Flask 和定时器在内的所有进程，避免端口残留。

---

## 4. 后端 API 接口文档 (`web/app.py`)

前端面板通过 AJAX (fetch) 与后端 Flask 服务通信。以下为核心接口梳理，供二次开发参考。

### 4.1 数据分析与生成接口

- **`GET /api/reports`**
  - **用途**：获取已生成的历史报告列表。
  - **返回**：`[{"id": 1, "date": "2026-04-06", "type": "daily", "preview": "...", "model": "deepseek"}, ...]`
- **`GET /api/report/<id>`**
  - **用途**：获取单篇报告的详细 Markdown 内容。
- **`GET /api/trend?days=N`**
  - **用途**：聚合查询近 N 天的睡眠、身体电量、静息心率等结构化数据，用于前端 ECharts 绘制图表。
- **`POST /api/generate`**
  - **用途**：手动触发生成一篇指定日期的健康日报，并可选择是否同时推送飞书。
  - **参数**：`{"date": "2026-04-06", "model": "deepseek", "push_feishu": true, "template": "daily_default"}`
- **`POST /api/generate_trend`**
  - **用途**：手动触发生成趋势分析报告。
- **`POST /api/greeting/morning`**
  - **用途**：手动触发生成轻量级的早安问候。

### 4.2 配置与测试接口

- **`GET /api/settings`**
  - **用途**：读取当前生效的系统配置（敏感 Token 可以在前端隐藏处理）。
- **`PUT /api/settings`**
  - **用途**：保存前端修改后的配置，后端会自动将更改覆写到用户目录的 `config.yaml` 中。
- **`POST /api/garmin/test`**
  - **用途**：前端填入账号密码后，点击“测试连接”，后端调用 `garth` 进行一次无头登录验证。
- **`POST /api/test_push`**
  - **用途**：测试飞书 Webhook 连通性，发送一条默认或最新报告的测试卡片。支持指定推送类型（如 `morning` 或 `feishu`）。

### 4.3 数据管理与清理接口 (新增)

- **`GET /api/data/stats`**
  - **用途**：扫描用户应用数据目录，计算并返回 SQLite 数据库、本地报告文件夹和日志文件夹的体积（MB）。
  - **返回**：`{"ok": true, "db_size": "2.50", "reports_size": "0.15", "logs_size": "1.20", "path": "..."}`
- **`POST /api/data/cleanup`**
  - **用途**：执行数据清理策略。
  - **参数**：`{"type": "reports" | "logs" | "db"}`
  - **逻辑**：
    - `reports`：删除 30 天前的 `.md` 和 `.html` 报告文件。
    - `logs`：清空 `app.log` 内容。
    - `db`：危险操作，直接删除 `health.db` 并重建表结构，实现硬重置。

---

## 5. 开发者修改指南

如果你想为该项目添加新功能，请参考以下修改路径：

1. **我想修改报告的排版和 AI 分析语气？**
   👉 **不需要改代码！** 直接修改 `templates/*.yaml` 文件即可，里面的 `system_role` 和 `prompt` 决定了最终的输出。
2. **我想增加一个新的佳明数据指标（例如：血氧）？**
   👉 1. 在 `core/garmin.py` 中新增抓取方法；2. 在 `core/db.py` 的建表语句和插入语句中增加该字段；3. 在 `core/report.py` 或 `core/greeting.py` 中把该字段注入到模板变量 (variables) 中。
3. **我想更换/新增大模型？**
   👉 修改 `core/llm.py`，参考已有的 OpenAI / DeepSeek 调用逻辑，添加新厂商的 API 接入代码，同时记得在前端 `index.html` 的配置面板中加上新模型的输入框。
4. **我想优化桌面端的图表展示？**
   👉 这个项目前端没有使用庞大的构建工具（如 Vue/React），是一个极简的单 HTML 文件。所有的 JS、CSS、ECharts 逻辑都集中在 `web/templates/index.html` 中，直接搜索对应的 DOM id 或 JS 函数修改即可。

---
*文档更新日期: 2026-04-06*
