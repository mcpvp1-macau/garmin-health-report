# 🏃 Garmin Health Report

将佳明手表数据接入 AI 大模型，自动生成每日健康日报和长期趋势分析。

## 功能特点

- **多模型支持**：DeepSeek / Claude / GPT-4o / Gemini 自由切换
- **每日日报**：睡眠、心率、HRV、压力、运动、身体电量全面分析
- **趋势报告**：7天/30天健康趋势图表与 AI 深度解读
- **灵活同步**：本地文件 / 飞书机器人 / 邮件，按需开启
- **定时自动化**：设置后每天自动生成，无需手动操作
- **本地运行**：数据不上传第三方，完全在自己电脑上运行

## 快速开始

### 1. 安装依赖

```bash
pip install -r requirements.txt
```

### 2. 配置 config.yaml

打开 `config.yaml`，填写：

```yaml
garmin:
  email: "你的佳明邮箱"
  password: "你的佳明密码"
  is_cn: true   # 中国区填 true

llm:
  default: "deepseek"
  deepseek:
    api_key: "sk-xxxx"   # 填入你的 DeepSeek API Key
```

### 3. 启动应用

```bash
python main.py
```

浏览器会自动打开 `http://localhost:8080`

## 同步配置（可选）

### 飞书机器人（最简单）

1. 打开飞书群 → 群设置 → 机器人 → 添加机器人 → 自定义机器人
2. 复制 Webhook 地址
3. 填入 config.yaml：

```yaml
sync:
  feishu:
    enabled: true
    webhook_url: "https://open.feishu.cn/open-apis/bot/v2/hook/xxxx"
```

### 邮件发送

```yaml
sync:
  email:
    enabled: true
    smtp_host: "smtp.163.com"   # 163邮箱
    smtp_port: 465
    sender: "xxx@163.com"
    password: "邮箱授权码"       # 非登录密码，在邮箱设置中获取
    recipients:
      - "your@email.com"
```

### 定时自动生成

```yaml
schedule:
  enabled: true
  daily_report_time: "08:00"   # 每天早上8点
  weekly_report_day: 0         # 每周一（0=周一）
  monthly_report_day: 1        # 每月1日
```

## LLM API Key 获取

| 模型 | 获取地址 | 特点 |
|------|----------|------|
| DeepSeek | platform.deepseek.com | 性价比最高，推荐日常使用 |
| Claude | console.anthropic.com | 分析最深入 |
| GPT-4o | platform.openai.com | 平衡型 |
| Gemini | aistudio.google.com | Google 生态 |

## 项目结构

```
garmin-health-report/
├── config.yaml      ← 唯一需要编辑的文件
├── main.py          ← 启动入口
├── requirements.txt ← 依赖列表
├── core/
│   ├── garmin.py    ← 佳明数据拉取
│   ├── llm.py       ← LLM 多模型路由
│   ├── report.py    ← 报告生成逻辑
│   └── db.py        ← 本地数据库
├── sync/
│   ├── local.py     ← 本地文件保存
│   ├── feishu.py    ← 飞书同步
│   └── email_sync.py← 邮件发送
├── web/
│   ├── app.py       ← Flask 服务
│   └── templates/   ← 网页界面
├── data/            ← SQLite 数据库（自动生成）
└── reports/         ← 生成的报告文件（自动生成）
```

## 常见问题

**Q: 佳明登录失败？**
A: 先在浏览器确认 connect.garmin.cn 能正常登录，密码无误后重试。

**Q: 报告生成很慢？**
A: 主要时间花在拉取佳明数据（约10-20秒）和 AI 生成（约10-30秒）。

**Q: 如何更换 AI 模型？**
A: 在网页界面的下拉菜单直接切换，或修改 config.yaml 中的 `llm.default`。

**Q: 数据存在哪里？**
A: 所有数据存储在本地 `data/health.db`（SQLite），不上传任何服务器。
