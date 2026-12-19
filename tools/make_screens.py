# -*- coding: utf-8 -*-
"""生成“运行界面截图”：真实运行 CLI 命令，抓取原始输出，渲染为图片。
运行：<venv python> tools/make_screens.py
"""
import os
import subprocess
import sys
import textwrap
import unicodedata

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "DengXian"]
plt.rcParams["axes.unicode_minus"] = False

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIG = os.path.join(ROOT, "results", "figures")
os.makedirs(FIG, exist_ok=True)


def _units(s):
    """中文按 2 个宽度单位计，英文数字按 1 计。"""
    return sum(2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1 for ch in s)


def wrap_text(text, width_units=120):
    lines = []
    for raw in text.splitlines():
        if not raw.strip():
            lines.append("")
            continue
        cur, cur_u = "", 0
        for ch in raw:
            u = 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
            if cur_u + u > width_units and cur:
                lines.append(cur)
                cur, cur_u = "", 0
            cur += ch
            cur_u += u
        lines.append(cur)
    return lines


def run_cmd(cmd):
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    print("run:", " ".join(cmd), flush=True)
    r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env=env, timeout=900)
    out = (r.stdout or "") + (("\n[stderr]\n" + r.stderr) if r.stderr.strip() else "")
    return r.returncode, out


def render(out_path, title, body, footer=""):
    lines = wrap_text(body, 120)
    max_lines = 46
    if len(lines) > max_lines:
        lines = lines[:max_lines] + ["", f"…（输出共 {len(lines)} 行，此处截取前 {max_lines} 行）"]
    n = max(len(lines), 6)
    height = max(3.2, 0.30 * n + 1.1)
    fig = plt.figure(figsize=(12.5, min(height, 16)), dpi=130, facecolor="#10141a")
    fig.text(0.02, 0.965, title, color="#7fd4ff", fontsize=11.5, weight="bold", va="top")
    body_lines = "\n".join(lines)
    fig.text(0.02, 0.925, body_lines, color="#e6edf3", fontsize=8.6, va="top",
             linespacing=1.35, family="Microsoft YaHei")
    if footer:
        fig.text(0.02, 0.012, footer, color="#8b949e", fontsize=8, va="bottom")
    plt.axis("off")
    fig.savefig(out_path, facecolor=fig.get_facecolor())
    plt.close(fig)
    print("saved:", out_path)


def main():
    py = sys.executable
    jobs = [
        ("screen_tests.png", "PS> python tests/test_cases.py",
         [py, "tests/test_cases.py"], "tests/test_cases.py 运行输出（17 项）"),
        ("screen_demo.png", "PS> python src/agent.py --demo",
         [py, "src/agent.py", "--demo"], "python src/agent.py --demo 运行输出"),
        ("screen_question.png", "PS> python src/agent.py --question \"为什么 2025 年出现增收不增利？\"",
         [py, "src/agent.py", "--question", "为什么 2025 年出现增收不增利？"],
         "python src/agent.py --question ... 运行输出"),
    ]
    outputs = {}
    reuse = os.environ.get("REUSE_TXT") == "1"
    for fname, title, cmd, footer in jobs:
        txt_path = os.path.join(FIG, fname.replace(".png", ".txt"))
        if reuse and os.path.exists(txt_path):
            with open(txt_path, encoding="utf-8") as f:
                out, code = f.read(), 0
        else:
            code, out = run_cmd(cmd)
        outputs[fname] = out
        render(os.path.join(FIG, fname), title, out, footer + f"（exit={code}）")

    # 报告节选：直接读真实生成的 results/report.md
    rep = os.path.join(ROOT, "results", "report.md")
    body = ""
    if os.path.exists(rep):
        with open(rep, encoding="utf-8") as f:
            txt = f.read()
        body = "\n".join(txt.splitlines()[:40])
    render(os.path.join(FIG, "screen_report.png"), "PS> type results/report.md （前 40 行）",
           body, "results/report.md 节选（由 build_report() 生成）")

    # 另存原始输出，便于核对截图内容
    for fname, out in outputs.items():
        with open(os.path.join(FIG, fname.replace(".png", ".txt")), "w", encoding="utf-8") as f:
            f.write(out)


if __name__ == "__main__":
    main()
