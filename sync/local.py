"""本地文件保存"""
import os
from pathlib import Path
from datetime import datetime

# 获取用户主目录下的应用数据文件夹 (macOS 商业级规范路径)
import platform
if platform.system() == "Darwin":
    USER_DATA_DIR = Path(os.path.expanduser("~")) / "Library" / "Application Support" / "GarminHealthReport"
else:
    USER_DATA_DIR = Path(os.path.expanduser("~")) / ".garmin-health-report"

USER_DATA_DIR.mkdir(exist_ok=True, parents=True)
REPORTS_DIR = USER_DATA_DIR / "reports"


def save(content: str, filename: str, fmt: str = "markdown"):
    REPORTS_DIR.mkdir(exist_ok=True)
    ext = "md" if fmt in ("markdown", "both") else "html"
    path = REPORTS_DIR / f"{filename}.{ext}"
    path.write_text(content, encoding="utf-8")
    print(f"  - 已保存到本地: {path.name}")

    if fmt == "both":
        html = _md_to_html(content, filename)
        html_path = REPORTS_DIR / f"{filename}.html"
        html_path.write_text(html, encoding="utf-8")
        print(f"  - HTML 版本: {html_path.name}")

    return str(path)


def _md_to_html(md: str, title: str) -> str:
    try:
        import markdown
        body = markdown.markdown(md, extensions=["tables", "fenced_code"])
    except ImportError:
        body = f"<pre>{md}</pre>"

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<title>{title}</title>
<style>
  body {{ font-family: -apple-system, BlinkMacSystemFont, 'PingFang SC', sans-serif;
         max-width: 800px; margin: 40px auto; padding: 0 20px; color: #333; line-height: 1.7; }}
  h1 {{ color: #1a5276; border-bottom: 2px solid #2e75b6; padding-bottom: 10px; }}
  h2 {{ color: #2e75b6; margin-top: 30px; }}
  h3 {{ color: #555; }}
  blockquote {{ border-left: 4px solid #2e75b6; margin: 0; padding: 10px 20px;
               background: #ebf5fb; border-radius: 0 8px 8px 0; }}
  table {{ border-collapse: collapse; width: 100%; }}
  th, td {{ border: 1px solid #ddd; padding: 8px 12px; }}
  th {{ background: #2e75b6; color: white; }}
  tr:nth-child(even) {{ background: #f2f7fb; }}
  code {{ background: #f4f4f4; padding: 2px 6px; border-radius: 4px; }}
  hr {{ border: none; border-top: 1px solid #eee; margin: 30px 0; }}
</style>
</head>
<body>{body}</body>
</html>"""
