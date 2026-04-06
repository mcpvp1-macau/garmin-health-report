"""
飞书同步模块
使用群机器人 Webhook（最简单，无需开放平台注册）
配置方法：飞书群 → 群设置 → 机器人 → 添加机器人 → 自定义机器人 → 复制 Webhook 地址
"""
import requests
import json
import re


def send(content: str, config: dict, summary_only: bool = True, report_kind: str = "daily"):
    """发送报告到飞书"""
    feishu_config = config.get("sync", {}).get("feishu", {})
    webhook_url = feishu_config.get("webhook_url", "")
    if not webhook_url:
        print("  [提示] 飞书 Webhook 未配置，跳过")
        return False

    if report_kind == "weekly":
        push_mode = feishu_config.get("weekly_push_mode")
    else:
        push_mode = feishu_config.get("daily_push_mode")
    if not push_mode:
        push_mode = feishu_config.get("push_mode")
    if not push_mode:
        push_mode = "summary" if summary_only else "both"

    messages = _build_message_for_mode(content, push_mode, report_kind)
    if isinstance(messages, str):
        messages = [messages]

    success = True
    for idx, text in enumerate(messages):
        formatted_text = _format_text(text)
        payload = {
            "text": formatted_text
        }

        try:
            print(f"  [调试] 飞书文本长度 (第 {idx+1}/{len(messages)} 条): {len(formatted_text)}")
            headers = {'Content-Type': 'application/json; charset=utf-8'}
            resp = requests.post(webhook_url, json=payload, headers=headers, timeout=10)
            result = resp.json()
            if result.get("code") == 0 or result.get("StatusCode") == 0:
                print(f"  - 已发送到飞书 (第 {idx+1}/{len(messages)} 条)")
            else:
                print(f"  [警告] 飞书发送失败: {result}")
                success = False
        except Exception as e:
            print(f"  [警告] 飞书请求异常: {e}")
            success = False
            
    return success


def _format_text(text: str) -> str:
    formatted_lines = []
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")

    for raw_line in lines:
        stripped = raw_line.strip()

        if not stripped:
            if formatted_lines and formatted_lines[-1] != "":
                formatted_lines.append("")
            continue

        if stripped in {"---", "***", "___"}:
            if formatted_lines and formatted_lines[-1] != "":
                formatted_lines.append("")
            formatted_lines.append("━━━━━━━━━━━━━━━━")
            formatted_lines.append("")
            continue

        if stripped.startswith("# "):
            title = _cleanup_inline(stripped[2:])
            if formatted_lines:
                formatted_lines.append("")
            formatted_lines.append(f"**{title}**")
            formatted_lines.append("━━━━━━━━━━━━━━━━")
            formatted_lines.append("")
            continue

        if stripped.startswith("## "):
            section = _cleanup_inline(stripped[3:])
            if formatted_lines and formatted_lines[-1] != "":
                formatted_lines.append("")
            formatted_lines.append(f"**{section}**")
            formatted_lines.append("")
            continue

        if stripped.startswith("### "):
            subsection = _cleanup_inline(stripped[4:])
            if formatted_lines and formatted_lines[-1] != "":
                formatted_lines.append("")
            formatted_lines.append(f"**{subsection}**")
            continue

        if stripped.startswith("> "):
            formatted_lines.append(_cleanup_inline(stripped[2:]))
            continue

        bullet_match = re.match(r"^([*-])\s+(.*)$", stripped)
        if bullet_match:
            formatted_lines.append(f"• {_cleanup_inline(bullet_match.group(2))}")
            continue

        number_match = re.match(r"^(\d+)\.\s+(.*)$", stripped)
        if number_match:
            index = number_match.group(1)
            content = _cleanup_inline(number_match.group(2))
            if formatted_lines and formatted_lines[-1] != "":
                formatted_lines.append("")
            formatted_lines.append(f"{index}. {content}")
            continue

        formatted_lines.append(_cleanup_inline(stripped))

    while formatted_lines and formatted_lines[-1] == "":
        formatted_lines.pop()

    return "\n".join(formatted_lines)


def _build_message_for_mode(markdown_content: str, push_mode: str, report_kind: str):
    if report_kind == "morning":
        return markdown_content.strip()

    normalized_mode = push_mode if push_mode in {"summary", "detail", "both"} else "summary"
    if report_kind == "weekly":
        return _build_weekly_message_for_mode(markdown_content, normalized_mode)

    summary_text = _build_card_text(markdown_content)
    detail_group = _extract_group(markdown_content, "详细分析")
    detail_text = _build_detail_text(markdown_content, detail_group)

    if normalized_mode == "summary":
        return summary_text
    if normalized_mode == "detail":
        return detail_text
    if detail_text:
        combined_detail = "\n".join(["## 详细分析", "", detail_group.strip() or detail_text]).strip()
        return [summary_text, combined_detail]
    return summary_text


def _build_weekly_message_for_mode(markdown_content: str, push_mode: str):
    summary_text = _build_weekly_summary_text(markdown_content)
    detail_text = _build_weekly_detail_text(markdown_content)

    if push_mode == "detail":
        return detail_text
    if push_mode == "both":
        return [summary_text, detail_text]
    return summary_text


def _build_weekly_summary_text(markdown_content: str) -> str:
    title = _extract_title(markdown_content) or "周趋势报告"
    meta = _extract_meta(markdown_content)
    overview = _extract_section_points(markdown_content, "本周总览", 3)
    findings = _extract_section_points(markdown_content, "关键发现", 3)
    next_week = _extract_section_points(markdown_content, "下周建议", 2)

    lines = [f"# {title}", "", "## 每周趋势摘要"]
    if meta:
        lines.append(f"- **报告信息**：{meta}")
    if overview:
        lines.extend(["", "## 本周总览"])
        lines.extend([f"- {item}" for item in overview])
    if findings:
        lines.extend(["", "## 关键发现"])
        lines.extend([f"- {item}" for item in findings])
    if next_week:
        lines.extend(["", "## 下周建议"])
        lines.extend([f"- {item}" for item in next_week])
    return "\n".join(lines).strip()


def _build_weekly_detail_text(markdown_content: str) -> str:
    title = _extract_title(markdown_content) or "周趋势报告"
    meta = _extract_meta(markdown_content)
    lines = [f"# {title}", "", "## 趋势详细分析"]
    if meta:
        lines.extend(["", f"> {meta}"])
    lines.extend(["", markdown_content[:3200].strip()])
    return "\n".join(lines).strip()


def _build_card_text(markdown_content: str) -> str:
    title = _extract_title(markdown_content) or "健康报告"
    meta = _extract_meta(markdown_content)
    summary_items = _extract_summary_items(markdown_content)
    overview = _extract_overview_bullets(markdown_content)
    training_lines = _extract_training_lines(markdown_content)
    status = _extract_labeled_value(summary_items, "训练状态") or _derive_training_status(markdown_content, overview, training_lines)
    recovery = _extract_labeled_value(summary_items, "恢复重点") or _derive_recovery_status(markdown_content, overview)
    weight_change = _extract_labeled_value(summary_items, "体重变化")
    quote = _extract_labeled_value(summary_items, "今日寄语")
    general = _extract_labeled_value(summary_items, "今日总评")
    risk = general or _extract_primary_risk(overview)

    card_lines = [
        f"# {title}",
        "",
        "## 训练状态卡",
        f"- **训练状态**：{status}",
        f"- **恢复状态**：{recovery}",
    ]

    if meta:
        card_lines.append(f"- **报告信息**：{meta}")
    if risk:
        card_lines.append(f"- **当前重点**：{risk}")
    if weight_change:
        card_lines.append(f"- **体重变化**：{weight_change}")

    key_points = summary_items[:3] if summary_items else overview[:3]
    if key_points:
        card_lines.extend(["", "## 每日总结"])
        for item in key_points:
            card_lines.append(f"- {item}")

    if training_lines:
        card_lines.extend(["", "## 今日行动建议"])
        for item in training_lines[:3]:
            card_lines.append(f"1. {item}" if len(training_lines[:3]) == 1 else f"- {item}")

    if quote:
        card_lines.extend(["", "## 今日寄语", f"- {quote}"])

    return "\n".join(card_lines)


def _build_detail_text(markdown_content: str, detail_group: str) -> str:
    title = _extract_title(markdown_content) or "健康报告"
    meta = _extract_meta(markdown_content)
    detail_body = detail_group.strip() if detail_group.strip() else markdown_content[:2600].strip()
    lines = [
        f"# {title}",
        "",
        "## 详细分析",
    ]
    if meta:
        lines.extend(["", f"> {meta}"])
    lines.extend(["", detail_body])
    return "\n".join(lines).strip()


def _cleanup_inline(text: str) -> str:
    text = text.replace("　", " ")
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"\*\*\s*(.*?)\s*\*\*", r"**\1**", text)
    text = re.sub(r"__\s*(.*?)\s*__", r"**\1**", text)
    text = re.sub(r"\[\s*([^\]]+?)\s*\]\(([^)]+)\)", r"\1: \2", text)
    return text


def _extract_title(markdown_content: str) -> str:
    match = re.search(r"^#\s+(.+)$", markdown_content, flags=re.MULTILINE)
    return _cleanup_inline(match.group(1)) if match else ""


def _extract_meta(markdown_content: str) -> str:
    match = re.search(r"^>\s+(.+)$", markdown_content, flags=re.MULTILINE)
    return _cleanup_inline(match.group(1)) if match else ""


def _extract_summary_items(markdown_content: str) -> list:
    summary_group = _extract_group(markdown_content, "每日总结")
    if not summary_group:
        return []
    items = []
    for raw_line in summary_group.splitlines():
        stripped = raw_line.strip()
        match = re.match(r"^\d+\.\s*(.+)$", stripped)
        if match:
            items.append(_cleanup_inline(match.group(1)))
    return items[:5]


def _extract_section_points(markdown_content: str, heading_keyword: str, limit: int) -> list:
    section = _extract_section(markdown_content, heading_keyword)
    if not section:
        return []
    points = []
    for raw_line in section.splitlines():
        stripped = raw_line.strip()
        if not stripped:
            continue
        bullet_match = re.match(r"^[-*]\s+(.*)$", stripped)
        number_match = re.match(r"^\d+\.\s+(.*)$", stripped)
        if bullet_match:
            points.append(_cleanup_inline(bullet_match.group(1)))
        elif number_match:
            points.append(_cleanup_inline(number_match.group(1)))
        elif len(points) < limit:
            points.append(_cleanup_inline(stripped))
        if len(points) >= limit:
            break
    return points[:limit]


def _extract_labeled_value(items: list, label: str) -> str:
    for item in items:
        if item.startswith(f"{label}："):
            return item.split("：", 1)[1].strip()
        if item.startswith(f"{label}:"):
            return item.split(":", 1)[1].strip()
    return ""


def _extract_overview_bullets(markdown_content: str) -> list:
    match = re.search(r"#+\s*今日速览\s*(.*?)(?:\n#+\s+|\Z)", markdown_content, flags=re.S)
    if not match:
        return []
    block = match.group(1)
    bullets = []
    for line in block.splitlines():
        stripped = line.strip()
        bullet_match = re.match(r"^[*-]\s+(.*)$", stripped)
        if bullet_match:
            bullets.append(_cleanup_inline(bullet_match.group(1)))
    return bullets[:5]


def _extract_training_lines(markdown_content: str) -> list:
    extracted = []
    sections = [
        _extract_section(markdown_content, "基于现有数据的训练阈值与行动建议"),
        _extract_section(markdown_content, "综合结论与可操作建议"),
        _extract_section(markdown_content, "高阶执行策略"),
    ]

    for section in sections:
        if not section:
            continue
        for raw_line in section.splitlines():
            stripped = raw_line.strip()
            if not stripped:
                continue
            normalized = _cleanup_inline(re.sub(r"^[*-]\s+", "", stripped))
            if any(key in normalized for key in ["训练强度上限", "训练时长上限", "训练类型", "简短训练建议", "后续训练规划"]):
                if normalized not in extracted:
                    extracted.append(normalized)
                continue
            if stripped.startswith("*") and any(key in normalized for key in ["低强度", "Zone 2", "主动恢复", "心率控制", "高强度", "休息", "恢复日"]):
                if normalized not in extracted:
                    extracted.append(normalized)

    if extracted:
        return extracted[:5]

    fallback_patterns = [
        r"建议将今日训练严格控制在(.+?)[。；]",
        r"单次训练时长建议不超过(.+?)[。；]",
        r"优先选择(.+?)[。；]",
        r"避免(.+?)[。；]",
    ]
    for pattern in fallback_patterns:
        match = re.search(pattern, markdown_content, flags=re.S)
        if match:
            extracted.append(_cleanup_inline(match.group(0)))
    return extracted[:4]


def _extract_section(markdown_content: str, heading_keyword: str) -> str:
    lines = markdown_content.splitlines()
    start = None
    collected = []

    for index, raw_line in enumerate(lines):
        if heading_keyword in raw_line:
            start = index + 1
            break

    if start is None:
        return ""

    for raw_line in lines[start:]:
        if raw_line.strip().startswith("## "):
            break
        collected.append(raw_line)

    return "\n".join(collected)


def _extract_group(markdown_content: str, heading_keyword: str) -> str:
    lines = markdown_content.splitlines()
    start = None
    collected = []

    for index, raw_line in enumerate(lines):
        if raw_line.strip() == f"## {heading_keyword}":
            start = index + 1
            break

    if start is None:
        return ""

    for raw_line in lines[start:]:
        if raw_line.strip().startswith("## ") and raw_line.strip() != f"## {heading_keyword}":
            break
        collected.append(raw_line)

    return "\n".join(collected).strip()


def _extract_primary_risk(overview: list) -> str:
    if not overview:
        return ""
    for item in overview:
        if "综合评级" in item or "主要限制因素" in item:
            return item
    return overview[0]


def _derive_training_status(markdown_content: str, overview: list, training_lines: list) -> str:
    text = " ".join(overview + training_lines + [markdown_content[:1000]])
    if any(keyword in text for keyword in ["避免任何形式", "极度谨慎", "恢复优先", "睡眠严重不足", "不适合高强度"]):
        return "恢复优先，暂停高强度"
    if any(keyword in text for keyword in ["严格控制在", "Zone 2", "低冲击性", "低强度", "保守策略"]):
        return "可低强度训练"
    if any(keyword in text for keyword in ["适合高强度", "可以进阶训练", "训练准备度高"]):
        return "可进阶训练"
    return "以稳态训练为主"


def _derive_recovery_status(markdown_content: str, overview: list) -> str:
    text = " ".join(overview + [markdown_content[:1200]])
    if any(keyword in text for keyword in ["睡眠质量显著不足", "REM睡眠缺口", "睡眠债", "严重不足"]):
        return "恢复不足"
    if any(keyword in text for keyword in ["压力水平控制良好", "低压力范围", "恢复良好"]):
        return "恢复中等"
    if any(keyword in text for keyword in ["状态良好", "恢复充分", "精力充沛"]):
        return "恢复良好"
    return "仍需观察"


def _make_summary(markdown_content: str) -> str:
    """从完整报告提取精简摘要（适合飞书消息长度）"""
    lines = markdown_content.split("\n")
    summary_lines = []
    in_overview = False

    for line in lines:
        # 抓取标题
        if line.startswith("# "):
            summary_lines.append(line.replace("# ", "").strip())
            summary_lines.append("")
        # 抓取速览部分
        elif "今日健康速览" in line or "📊" in line:
            in_overview = True
            summary_lines.append(line.strip())
        elif in_overview and line.startswith("##"):
            in_overview = False
        elif in_overview and line.strip():
            summary_lines.append(line.strip())
        # 抓取综合评分
        elif "综合评分" in line or "⭐" in line:
            summary_lines.append("")
            summary_lines.append(line.strip())
            in_overview = True

    result = "\n".join(summary_lines[:30])  # 限制行数
    if len(result) > 2000:
        result = result[:2000] + "\n...\n（完整报告请在应用中查看）"
    return result
