# -*- coding: utf-8 -*-
"""生成「知识体系图谱」：7 个课程知识单元 → 智能体实现模块 → 验证产物。"""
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

ROWS = [
    ("第1章 概念与领域全景\n智能=知识+智力·五领域", "任务规划：先拆解再作答；\n检索/规则/CF/生成协同", "report.md §1 任务规划"),
    ("第2章 搜索\n状态空间·A*启发式", "A* 启发式分析规划\n（12 子问题，启发式=成本下界）", "src/agent.py astar_plan()"),
    ("第3章 逻辑与知识表示\n命题逻辑·图结构", "命题逻辑规则引擎（6 条规则）\n知识图谱式证据索引（E##）", "src/agent.py rule_check()"),
    ("第4章 不确定性推理\nCF 可信度·证据理论", "证据可信度 CF 融合：\n可信度分级 A/B/C + 冲突标注", "src/agent.py Confidence.fuse()"),
    ("第5章 统计机器学习\n朴素贝叶斯·决策树", "BM25 检索 + 朴素贝叶斯式\n可解释“证据优先”打分", "src/rag.py EvidenceRAG"),
    ("第6章 神经网络\nBP·CNN·GAN", "大语言模型生成式推理\n（本课未要求训练模型）", "src/agent.py LLM.chat()"),
    ("第7章 强化学习\nMDP·策略与回报", "多轮追问的状态化记忆\n（短期 + 长期记忆）", "src/agent.py Memory"),
]

CH_X, MOD_X, OUT_X = 0.015, 0.345, 0.675
CH_W, MOD_W, OUT_W = 0.30, 0.30, 0.31
TOP, BOT = 0.93, 0.05
ROWS_N = len(ROWS)
GAP = 0.012
H = (TOP - BOT - GAP * (ROWS_N - 1)) / ROWS_N

COLORS = [
    ("#dbe9f7", "#1f4e79"), ("#dcefdc", "#236b23"), ("#f6e8d2", "#8a5a00"),
    ("#f3dcf0", "#7a2a72"), ("#e2e6f7", "#333b8a"), ("#fde3df", "#a33a2a"),
    ("#e8f2d9", "#4a6a1a"),
]

fig, ax = plt.subplots(figsize=(13.5, 9.2))
ax.set_xlim(0, 1); ax.set_ylim(0, 1); ax.axis("off")

for i, (ch, mod, out) in enumerate(ROWS):
    y = TOP - (i + 1) * H - i * GAP
    yc = y + H / 2
    fc, ec = COLORS[i % len(COLORS)]
    for x0, w, txt, fs in [
        (CH_X, CH_W, ch, 9.6), (MOD_X, MOD_W, mod, 9.6), (OUT_X, OUT_W, out, 9.0),
    ]:
        box = FancyBboxPatch((x0, y), w, H, boxstyle="round,pad=0.004,rounding_size=0.012",
                             facecolor=fc, edgecolor=ec, linewidth=1.1)
        ax.add_patch(box)
        ax.text(x0 + w / 2, yc, txt, ha="center", va="center", fontsize=fs, color="#10202f")
    for xa, xb in [(CH_X + CH_W, MOD_X), (MOD_X + MOD_W, OUT_X)]:
        ax.add_patch(FancyArrowPatch((xa + 0.012, yc), (xb - 0.012, yc),
                                     arrowstyle="-|>", mutation_scale=11, color="#5a6b7a", linewidth=1.0))

ax.text(0.165, 0.985, "课程知识单元（第 1—7 章）", ha="center", va="center", fontsize=13, fontweight="bold", color="#1f4e79")
ax.text(0.495, 0.985, "智能体实现模块", ha="center", va="center", fontsize=13, fontweight="bold", color="#1f4e79")
ax.text(0.83, 0.985, "可验证产物（文件/函数）", ha="center", va="center", fontsize=13, fontweight="bold", color="#1f4e79")
ax.text(0.5, 0.012, "图 0  知识体系图谱：课程知识单元 → 智能体模块 → 可验证产物（本图由 tools/make_knowledge_map.py 直接生成）",
        ha="center", va="center", fontsize=9.5, color="#333333")

p = os.path.join(OUT, "fig0_knowledge_map.png")
fig.savefig(p, dpi=200, bbox_inches="tight", facecolor="white")
plt.close(fig)
print("saved:", p)
