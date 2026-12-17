# -*- coding: utf-8 -*-
"""生成「智能体运行流程图」：证据采集 → 结构化 → 规划 → 检索 → 生成 → 校验 → 输出。"""
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei"]
plt.rcParams["axes.unicode_minus"] = False

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "results", "figures")
os.makedirs(OUT, exist_ok=True)

BOXES = [
    ("① 证据采集\ncollect_evidence.py", "17 份公开来源\n正文快照 + 元数据"),
    ("② 结构化\nFacts + ROE", "3 张指标表 CSV\n16 项可复算指标"),
    ("③ 规划\nA* 启发式搜索", "12 个子问题\n估计开销 19.0"),
    ("④ 检索\nBM25 + 同义词", "证据块打分\n来源级去重"),
    ("⑤ 生成\n大模型证据约束", "PEST/五力/SWOT\n追问回答 + 引用"),
    ("⑥ 校验\n规则 + CF + 数字守卫", "6 条规则\nCF 融合 + 回溯"),
    ("⑦ 输出\n报告 + 图表 + 记忆", "report.md\nfig1–fig5 + 追问"),
]

W, H = 0.128, 0.20
GAP = 0.008
X0 = 0.012
ROW1_Y = 0.68
ROW2_Y = 0.30
N1 = 4

fig, ax = plt.subplots(figsize=(15.5, 6.0))
ax.set_xlim(0, 1); ax.set_ylim(0, 1); ax.axis("off")

positions = []
for i, (title, sub) in enumerate(BOXES):
    if i < N1:
        x = X0 + i * (W + GAP); y = ROW1_Y
    else:
        j = 6 - i  # 7,6,5 → 0,1,2
        x = X0 + j * (W + GAP); y = ROW2_Y
    positions.append((x, y))
    fc = "#dbe9f7" if i < N1 else "#dcefdc"
    ec = "#1f4e79" if i < N1 else "#236b23"
    ax.add_patch(FancyBboxPatch((x, y), W, H, boxstyle="round,pad=0.004,rounding_size=0.012",
                                facecolor=fc, edgecolor=ec, linewidth=1.2))
    ax.text(x + W / 2, y + H * 0.66, title, ha="center", va="center", fontsize=9.4,
            fontweight="bold", color="#10202f")
    ax.text(x + W / 2, y + H * 0.30, sub, ha="center", va="center", fontsize=8.2, color="#333333")

# 箭头：第一行左→右
for i in range(N1 - 1):
    x1 = positions[i][0] + W; y1 = positions[i][1] + H / 2
    x2 = positions[i + 1][0]; y2 = positions[i + 1][1] + H / 2
    ax.add_patch(FancyArrowPatch((x1 + 0.004, y1), (x2 - 0.004, y2),
                                 arrowstyle="-|>", mutation_scale=12, color="#5a6b7a"))
# 折向下行（④→⑤ 经右端）
ax.add_patch(FancyArrowPatch((positions[3][0] + W / 2, ROW1_Y - 0.006),
                             (positions[3][0] + W / 2, ROW2_Y + H + 0.010),
                             arrowstyle="-|>", mutation_scale=13, color="#5a6b7a",
                             connectionstyle="arc3,rad=0"))
# 第二行右→左
for i in range(N1, 6):
    x1 = positions[i][0]; y1 = positions[i][1] + H / 2
    x2 = positions[i + 1][0] + W; y2 = positions[i + 1][1] + H / 2
    ax.add_patch(FancyArrowPatch((x1 - 0.004, y1), (x2 + 0.004, y2),
                                 arrowstyle="-|>", mutation_scale=12, color="#5a6b7a"))

ax.text(0.5, 0.955, "商业分析智能体运行流程（知识单元驱动的证据约束流水线）",
        ha="center", va="center", fontsize=14, fontweight="bold", color="#1f4e79")
ax.text(0.5, 0.06, "说明：③ 对应第2章搜索；⑥ 对应第3章命题逻辑 + 第4章 CF + 第5章统计校验；⑤ 对应第6章生成式模型；⑦ 对应第7章交互记忆。",
        ha="center", va="center", fontsize=9.2, color="#333333")

p = os.path.join(OUT, "fig_flow.png")
fig.savefig(p, dpi=200, bbox_inches="tight", facecolor="white")
plt.close(fig)
print("saved:", p)
