"""Render the stored Kachi scenario evidence as a single offline HTML report."""

from html import escape
import json
from pathlib import Path
import re
import sys

NAMES = {
    1: "首页刷新与搜索",
    2: "动态互动与发布",
    3: "语音房入口与顶部标签",
    4: "聊天发送与个人主页",
    5: "上麦、送礼、换麦与公屏发言",
}

STYLE = """
:root{color-scheme:light;font-family:system-ui,-apple-system,sans-serif;color:#1c2f39;background:#f5f8f8}
body{max-width:1180px;margin:0 auto;padding:28px 20px 56px}
h1,h2,h3{line-height:1.25}a{color:#075e6d}h1{font-size:clamp(27px,5vw,42px);margin:0 0 8px}
header,section{background:white;border:1px solid #cfdddd;border-radius:12px;padding:22px;margin:0 0 20px}
p{line-height:1.6}h3{margin-top:26px}table{width:100%;border-collapse:collapse}
td,th{text-align:left;border-bottom:1px solid #dce6e7;vertical-align:top;padding:9px 12px}
th{background:#ebf3f4;white-space:nowrap}img{width:84px;height:auto;border:1px solid #cfdddd;border-radius:5px}
.shot{display:block;width:max-content;margin-bottom:5px}.status{white-space:nowrap;font-weight:650}
.pass{color:#146b44}.fail{color:#972521}.pending{color:#6f5117}
code{background:#edf4f5;padding:.15em .3em}pre{overflow:auto;background:#edf4f5;padding:12px}
.frame{overflow-x:auto}caption{text-align:left;font-weight:700;padding:.7rem 0}
"""

def load_rows(folder):
    log = folder / "steps.jsonl"
    return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []


def result(rows):
    states = set({row["action"]: row["status"] for row in rows}.values())
    for state in ("失败", "阻塞", "待复核", "执行中"):
        if state in states:
            return state
    return "通过" if states else "待执行"


def tone(status):
    return "pass" if status == "通过" else "fail" if status in ("失败", "阻塞") else "pending"


def run_label(folder):
    stamp = re.search(r"(\d{4})(\d{2})(\d{2})-(\d{2})(\d{2})(\d{2})", folder.name)
    if not stamp:
        return folder.name
    year, month, day, hour, minute, second = stamp.groups()
    return f"{year}-{month}-{day} {hour}:{minute}:{second}"


def write_report(path, runs, *, archive=False, case_only=None):
    parent = path.parent
    entries = []
    for run in runs:
        for index in ([case_only] if case_only is not None else NAMES):
            folder = run / str(index)
            rows = load_rows(folder)
            if rows:
                entries.append((run, index, folder, rows))
    latest = {}
    sections = []
    images = 0
    for run, index, folder, rows in entries:
        status = result(rows)
        latest[index] = (run, status)
        anchor = f"{run.name}-{index}"
        details = []
        grouped = {}
        for record in rows:
            grouped.setdefault(record["action"], []).append(record)
        ordered = [(idx, records, record) for records in grouped.values()
                   for idx, record in enumerate(records)]
        for idx, records, row in ordered:
            action_cell = (f'<td rowspan="{len(records)}">{escape(row["action"])}</td>' if idx == 0 else "")
            shots = ([row["file"]] if row.get("file") else []) + row.get("extra", [])
            links = []
            for name in shots:
                image = folder / name
                if not image.is_file():
                    raise FileNotFoundError(image)
                href = escape(image.relative_to(parent).as_posix())
                links.append(f'<a class="shot" href="{href}"><img loading="lazy" src="{href}"'
                             f' alt="{escape(row["action"])}截图"><br>{escape(name)}</a>')
            images += len(links)
            details.append(f'<tr><td>{row["step"]:02d}</td>{action_cell}'
                           f'<td>{escape(row["expected"])}</td>'
                           f'<td class="status {tone(row["status"])}">{escape(row["status"])}</td>'
                           f'<td>{escape(row["actual"])}</td><td>{"".join(links) or "—"}</td></tr>')
        original = folder / "报告.html"
        link = (f' · <a href="{escape(original.relative_to(parent).as_posix())}">原始报告</a>'
                if original.is_file() and original != path else "")
        sections.append(f'<section id="{escape(anchor)}"><h2>场景 {index} · {NAMES[index]}</h2>'
                        f'<p>{escape(run_label(run))}（北京时间） · <strong class="{tone(status)}">{status}</strong>{link}</p>'
                        '<div class="frame"><table><thead><tr><th>步骤</th><th>操作</th><th>预期</th>'
                        '<th>结果</th><th>实际</th><th>截图</th></tr></thead>'
                        f'<tbody>{"".join(details)}</tbody></table></div></section>')
    summary = []
    for index, (run, status) in latest.items():
        previous = [f'<a href="#{escape(other.name)}-{index}">{escape(run_label(other))} {result(rows)}</a>'
                    for other, case, _, rows in entries if case == index and other != run]
        summary.append(f'<tr><td><a href="#{escape(run.name)}-{index}">{index} · {NAMES[index]}</a></td>'
                       f'<td class="status {tone(status)}">{status}</td><td>{escape(run_label(run))}</td>'
                       f'<td>{"<br>".join(previous) or "—"}</td></tr>')
    versions = []
    for run in runs:
        info = run / "run.json"
        if info.exists():
            versions.append(json.loads(info.read_text()).get("version", ""))
    version = "、".join(dict.fromkeys(filter(None, versions))) or "5.0.1"
    intro = " · ".join(f"场景 {i} {state}" for i, (_, state) in sorted(latest.items())) + "。重复步骤按最后一次核验汇总，首次结果和截图保留在明细中。"
    info = runs[-1] / "run.json" if runs else None
    port = json.loads(info.read_text()).get("port",5039) if info and info.exists() else 5039
    command = (
        '<p><a href="run-scenarios.py">查看 Python 入口</a>。保持真机竖屏 1080 × 2400，'
        '将 ADB 加入 PATH，并安装 Python 3.9 或以上版本和 Pillow。登录页启动时选择第二个 Google 账号。'
        '确认当前登录账号为测试账号后，可加 <code>--already-logged-in</code> 从主界面开始。</p>'
        f'<p>在报告所在目录运行以下命令。</p><pre>python3 run-scenarios.py --device $ANDROID_SERIAL --port {port}</pre>'
        '<p>可加 <code>--scenario 1 3</code> 指定场景。场景二、四、五会实际互动、发消息或消耗金币。'
        '重跑结果生成到独立目录，场景四默认沿用 GH8580 的现有会话。'
        '自动检查无法确认的画面会标为「待复核」。报告中的记录和截图来自本次真机执行。</p>'
        if archive else "")
    path.write_text('<!doctype html><html lang="zh-CN"><meta charset="utf-8">'
                    '<meta name="viewport" content="width=device-width, initial-scale=1">'
                    '<title>Kachi 场景 1–5 真机测试</title>'
                    f'<style>{STYLE}</style><body><header><h1>Kachi 场景 1–5 真机测试</h1>'
                    f'<p>OPPO Reno4 5G · Kachi Dev {escape(version)} · {images} 张截图</p><p>{intro}</p>'
                    '<div class="frame"><table><thead><tr><th>场景</th><th>最近结果</th><th>运行时间</th>'
                    f'<th>历史记录</th></tr></thead><tbody>{"".join(summary)}</tbody></table></div>'
                    f'{command}</header>{"".join(sections)}</body></html>', encoding="utf-8")


if __name__ == "__main__":
    root = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parent
    runs = sorted((root / "records").iterdir(), key=run_label)
    write_report(root / "测试汇总.html", runs, archive=True)
