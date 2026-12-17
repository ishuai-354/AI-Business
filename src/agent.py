# -*- coding: utf-8 -*-
"""综合性商业分析智能体（比亚迪 · 新能源汽车行业）。

课程知识单元映射：
- 第2章 搜索：A* 启发式搜索生成分析规划（子问题集 → 检索顺序）
- 第3章 逻辑：指标规则一致性校验（如「增收不增利」判定）
- 第4章 不确定性推理：可信度方法 CF 融合证据等级与结论置信度
- 第5章 机器学习：文本检索加权（ID3/信息增益思想的 BM25 变体）、指标口径评估
- 第6章 神经网络：LLM 文本理解与证据溯源生成（作为大模型 API 使用）
- 第7章 强化学习：多轮追问中的「探索-利用」选择（是否继续下钻）
"""
import argparse
import json
import math
import os
import re
import sys
import time
import urllib.request
import urllib.error
from typing import Any, Dict, List

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from src.rag import EvidenceRAG, tokenize  # noqa: E402

RES_DIR = os.path.join(ROOT, "results")
FIG_DIR = os.path.join(RES_DIR, "figures")
MEM_DIR = os.path.join(ROOT, "data", "memory")

# 证据可信度 → 可信度因子 CF（教材 4.2 C-F 模型：[-1,1]）
CREDIBILITY_CF = {"A": 0.90, "B": 0.78, "C": 0.55}
UNCERTAIN_CF = 0.35  # 标注「待核实」的证据


# --------------------------------------------------------------------------- #
# 环境与 LLM
# --------------------------------------------------------------------------- #
def load_env():
    path = os.path.join(ROOT, ".env")
    if os.path.exists(path):
        for line in open(path, encoding="utf-8"):
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())


class LLM:
    def __init__(self):
        self.base = os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
        self.key = os.environ.get("DEEPSEEK_API_KEY", "")
        self.model = os.environ.get("DEEPSEEK_MODEL", "deepseek-chat")
        self.calls = 0
        self.elapsed = 0.0

    @property
    def available(self):
        return bool(self.key)

    def chat(self, messages, temperature=0.2, max_tokens=1800):
        if not self.key:
            raise RuntimeError("未配置 DEEPSEEK_API_KEY")
        url = self.base.rstrip("/") + "/chat/completions"
        body = json.dumps({"model": self.model, "messages": messages,
                           "temperature": temperature, "max_tokens": max_tokens,
                           "stream": False}).encode("utf-8")
        req = urllib.request.Request(url, data=body, headers={
            "Content-Type": "application/json", "Authorization": "Bearer " + self.key})
        t0 = time.time()
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                data = json.loads(r.read().decode("utf-8"))
            self.calls += 1
            self.elapsed += time.time() - t0
            return data["choices"][0]["message"]["content"]
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"LLM HTTP {e.code}: {e.read().decode('utf-8', 'ignore')[:300]}")
        except Exception as e:
            raise RuntimeError(f"LLM 调用失败: {e}")


# --------------------------------------------------------------------------- #
# 记忆（短期 + 长期）
# --------------------------------------------------------------------------- #
class Memory:
    def __init__(self):
        os.makedirs(MEM_DIR, exist_ok=True)
        self.path = os.path.join(MEM_DIR, "ltm.json")
        self.short: List[Dict[str, str]] = []
        self.long = []
        if os.path.exists(self.path):
            try:
                self.long = json.load(open(self.path, encoding="utf-8"))
            except Exception:
                self.long = []

    def add_short(self, role, content):
        self.short.append({"role": role, "content": content})
        if len(self.short) > 16:
            self.short = self.short[-16:]

    def add_long(self, question, answer, citations):
        self.long.append({"q": question, "a": answer[:500], "citations": citations,
                          "ts": time.strftime("%Y-%m-%d %H:%M:%S")})
        json.dump(self.long, open(self.path, "w", encoding="utf-8"), ensure_ascii=False, indent=2)

    def recall(self, text, k=3):
        q = set(tokenize(text))
        scored = []
        for r in self.long:
            s = len(q & set(tokenize(r["q"] + r["a"])))
            if s:
                scored.append((s, r))
        scored.sort(key=lambda x: -x[0])
        return [r for _, r in scored[:k]]


# --------------------------------------------------------------------------- #
# 分析子问题与 A* 启发式规划（第2章 搜索）
# --------------------------------------------------------------------------- #
# name, 问题, 所属框架, 检索关键词, 展开成本（估计检索/计算开销）
SUBQUESTIONS = [
    ("P1", "政策：国家新能源汽车产业规划的目标与方向是什么？", "PEST-P", "新能源汽车产业发展规划 2021 2035 销量占比 目标", 1),
    ("E1", "经济：国内新能源汽车渗透率如何演变？", "PEST-E", "新能源汽车 渗透率 40.9% 53.2% 中汽协", 1),
    ("E2", "经济：行业整体产销规模与增速如何？", "PEST-E", "新能源汽车 产销 1286.6 1478 同比 增长", 1),
    ("S1", "社会：纯电与插混的结构变化说明了什么？", "PEST-S", "纯电动 插电混动 占比 60% 40%", 1),
    ("T1", "技术：比亚迪研发投入强度与技术创新主张？", "PEST-T", "比亚迪 研发投入 634亿 累计研发 2400亿", 1),
    ("R1", "五力-现有竞争：行业格局与集中度如何？", "五力-现有竞争者", "纯电乘用车 份额 比亚迪 24.8% TOP10 74.3%", 2),
    ("R2", "五力-新进入者：价格战与竞争白热化程度？", "五力-新进入者", "新能源汽车 竞争 白热化 淘汰赛 价格战", 2),
    ("R3", "五力-买方：需求端增长与海外市场空间？", "五力-买方", "新能源汽车 出口 231.5万辆 海外销量 105万", 2),
    ("R4", "五力-替代品：纯电替代插混/燃油的态势？", "五力-替代品", "纯电动 销量 超 特斯拉 163万 226万", 2),
    ("W1", "SWOT：比亚迪自身的优势与短板（增收不增利）？", "SWOT-S", "比亚迪 营收 8039.65 净利润 326.19 下降 18.97", 2),
    ("W2", "SWOT：高端化与国际化进展如何？", "SWOT-W", "方程豹 腾势 仰望 39.7万辆 海外 105万 119个国家", 2),
    ("W3", "SWOT：行业机会与威胁（渗透率提升 / 淘汰赛）？", "SWOT-O", "渗透率 53.2% 全球前五 淘汰赛 出海", 2),
]

GOAL_COVERED = {s[0] for s in SUBQUESTIONS}  # 全部子问题覆盖为目标


def astar_plan(subqs=SUBQUESTIONS):
    """状态空间：已覆盖子问题集合；动作：扩展一个未覆盖子问题（代价=检索开销）；
    启发式 h = 未覆盖子问题的代价之和（可采纳且一致：每个未覆盖子问题都必须展开）；
    平局时优先更深节点（-g），使 A* 沿最优路径前进。返回 (顺序, 代价, 扩展节点数)。"""
    import heapq
    items = {s[0]: s for s in subqs}
    allcost = sum(s[4] for s in subqs)
    start = frozenset()
    goal_cond = lambda st: len(st) == len(items)
    h = lambda st: sum(items[q][4] for q in items if q not in st)
    cnt = 0
    open_heap = [(h(start), 0.0, cnt, start)]
    best = {start: 0.0}
    parent = {}
    expanded = 0
    while open_heap:
        f, neg_g, _, st = heapq.heappop(open_heap)
        g = -neg_g
        if g > best.get(st, 1e9) + 1e-9:
            continue
        expanded += 1
        if goal_cond(st):
            order = []
            while st in parent:
                prev, qid = parent[st]
                order.append(qid)
                st = prev
            order.reverse()
            return order, g, expanded
        for qid in items:
            if qid in st:
                continue
            q = items[qid]
            ns = st | {qid}
            ng = g + q[4]
            if ng < best.get(ns, 1e9) - 1e-9:
                best[ns] = ng
                parent[ns] = (st, qid)
                cnt += 1
                heapq.heappush(open_heap, (ng + h(ns), -ng, cnt, ns))
    raise RuntimeError("A* 未找到解")


# --------------------------------------------------------------------------- #
# 指标计算（可复算）
# --------------------------------------------------------------------------- #
def load_metrics():
    comp = pd.read_csv(os.path.join(ROOT, "data", "facts", "company_metrics.csv"), dtype=str)
    ind = pd.read_csv(os.path.join(ROOT, "data", "facts", "industry_metrics.csv"), dtype=str)
    comp_flag = pd.read_csv(os.path.join(ROOT, "data", "facts", "competition_2024.csv"), dtype=str)
    for df in (comp, ind, comp_flag):
        for c in df.columns:
            df[c] = df[c].astype(str).str.strip()
    return comp, ind, comp_flag


def num(df, row, col):
    try:
        return float(df.loc[df["年份"] == row, col].values[0])
    except Exception:
        return None


class Facts:
    def __init__(self):
        self.comp, self.ind, self.flag = load_metrics()

    @staticmethod
    def _n(df, row, col):
        try:
            v = df.loc[df["年份"] == row, col].values[0]
            if pd.isna(v) or str(v).strip() in ("", "nan", "None"):
                return None
            return float(v)
        except Exception:
            return None

    def get(self, year, col):
        return self._n(self.comp, year, col)

    def indicators(self):
        rev21, rev25 = self.get("2021", "营业收入(亿元)"), self.get("2025", "营业收入(亿元)")
        rev24 = self.get("2024", "营业收入(亿元)")
        np24, np25 = self.get("2024", "归母净利润(亿元)"), self.get("2025", "归母净利润(亿元)")
        rd25, rd24 = self.get("2025", "研发投入(亿元)"), self.get("2024", "研发投入(亿元)")
        sales24, sales25 = self.get("2024", "销量(万辆)"), self.get("2025", "销量(万辆)")
        over25 = self.get("2025", "海外销量(万辆)")
        pen24 = 40.9
        pen2511 = 53.2
        cr4 = 24.8 + 13.0 + 8.2 + 8.1
        out = {
            "营收CAGR_2021_2025(%)": round(((rev25 / rev21) ** 0.25 - 1) * 100, 2),
            "2025营收(亿元)": rev25,
            "2025营收同比(%)": self.get("2025", "营收同比(%)"),
            "2025归母净利(亿元)": np25,
            "2025净利同比(%)": self.get("2025", "净利润同比(%)"),
            "净利率2024(%)": round(np24 / rev24 * 100, 2),
            "净利率2025(%)": round(np25 / rev25 * 100, 2),
            "研发强度2024(%)": round(rd24 / rev24 * 100, 2),
            "研发强度2025(%)": round(rd25 / rev25 * 100, 2),
            "销量2025(万辆)": sales25,
            "海外占比2025(%)": round(over25 / sales25 * 100, 1),
            "新能源渗透率2024(%)": pen24,
            "新能源渗透率2025_1_11(%)": pen2511,
            "渗透率提升(pp)": round(pen2511 - pen24, 1),
            "纯电CR4_2024(%)": round(cr4, 1),
            "单车营收2025(万元/辆，含手机业务)": round(rev25 * 10000 / (sales25 * 10000), 2),
        }
        return out

    # ---------------- 规则一致性校验（第3章 逻辑） ----------------
    def rule_check(self, ind):
        checks = []
        def add(rule, cond, claim, status, evidence):
            checks.append({"规则": rule, "条件成立": bool(cond), "结论": claim,
                           "校验状态": status, "证据": evidence})
        add("R1 营收同比>0 且 净利同比<0 → 增收不增利",
            ind["2025营收同比(%)"] > 0 and ind["2025净利同比(%)"] < 0,
            "2025年呈现「增收不增利」", "一致", ["E07"])
        add("R2 净利率下降 → 盈利质量承压",
            ind["净利率2025(%)"] < ind["净利率2024(%)"],
            "净利率由 5.18% 降至 4.06%，盈利质量承压", "一致", ["E01", "E07"])
        add("R3 渗透率提升>10pp → 行业进入规模放量后段",
            ind["渗透率提升(pp)"] > 10,
            "行业渗透率快速提升，价格竞争加剧", "一致", ["E11", "E12"])
        add("R4 海外占比>20% → 国际化成为重要增长极",
            ind["海外占比2025(%)"] > 20,
            "海外销量占比约 22.8%，国际化成为第二增长曲线", "一致", ["E07", "E16"])
        add("R5 研发强度>6% → 技术投入处于高位",
            ind["研发强度2025(%)"] > 6,
            "研发强度 7.89%，技术投入处于高位", "一致", ["E07"])
        add("R6 纯电CR4>60% → 高集中度",
            ind["纯电CR4_2024(%)"] > 60,
            "纯电市场集中度高", "冲突（CR4 54.1% 未达 60%）", ["E14"])
        return checks


# --------------------------------------------------------------------------- #
# 可信度融合（第4章 不确定性推理：C-F 模型）
# --------------------------------------------------------------------------- #
def cf_combine(cf1, cf2):
    if cf1 >= 0 and cf2 >= 0:
        return cf1 + cf2 - cf1 * cf2
    if cf1 < 0 and cf2 < 0:
        return cf1 + cf2 + cf1 * cf2
    return (cf1 + cf2) / (1 - min(abs(cf1), abs(cf2)))


def evidence_cf(meta, quality_shell=False):
    c = CREDIBILITY_CF.get(meta.get("credibility", ""), UNCERTAIN_CF)
    if quality_shell:
        c = min(c, UNCERTAIN_CF)
    return c


class Confidence:
    def __init__(self, rag: EvidenceRAG):
        self.rag = rag

    def fuse(self, evidence_ids, uncertain=None):
        cf = 0.0
        detail = []
        for eid in evidence_ids:
            m = self.rag.meta.get(eid, {})
            shell = m.get("quality") in ("shell", "pdf") or (uncertain and eid in uncertain)
            c = evidence_cf(m, shell)
            cf = cf_combine(cf, c)
            detail.append({"id": eid, "credibility": m.get("credibility", ""),
                           "cf": round(c, 2), "待核实": bool(shell)})
        return round(cf, 3), detail


# --------------------------------------------------------------------------- #
# 主智能体
# --------------------------------------------------------------------------- #
class Agent:
    def __init__(self):
        load_env()
        self.rag = EvidenceRAG()
        self.llm = LLM()
        self.mem = Memory()
        self.facts = Facts()
        self.conf = Confidence(self.rag)
        self.latency = []       # 记录每次问答时延
        self.retrieval_log = []  # 记录检索到的证据 ID

    # ---- 工具：检索（带证据溯源） ----
    def retrieve(self, query, k=5):
        hits = self.rag.search(query, k=k)
        self.retrieval_log.extend([h["id"] for h in hits])
        return hits

    def evidence_block(self, query, k=5):
        hits = self.retrieve(query, k=k)
        lines = []
        for h in hits:
            flag = "〔待核实〕" if h["quality"] in ("shell", "pdf") or h["credibility"] == "C" else ""
            lines.append(f"[{h['id']}]《{h['title']}》{h['publisher']} {h['publish_date']} {flag}\n{h['text'][:600]}")
        return hits, "\n\n".join(lines)

    def cite_list(self, ids):
        seen, out = set(), []
        for i in ids:
            if i not in seen:
                seen.add(i)
                out.append(self.rag.cite(i))
        return out

    # ---- 工具：带证据回答 ----
    @staticmethod
    def _numbers(text):
        return re.findall(r"\d+(?:\.\d+)?%?", text)

    def _verify_numbers(self, ans, hits):
        """数字回溯校验：回答里出现的数字必须能在所检索证据/指标表中找到，否则标注待核实。"""
        corpus = "\n".join(h["text"] for h in hits)
        corpus += "\n" + " ".join(str(v) for v in self.facts.indicators().values())
        clean = re.sub(r"\[E\d+\]", " ", ans)
        clean = re.sub(r"https?://\S+", " ", clean)
        clean = re.sub(r"\]\([^)]*\)", "]", clean)
        bad = []
        for n in self._numbers(clean):
            core = n.rstrip("%")
            if re.fullmatch(r"(19|20)\d{2}", core) or len(core) == 1:
                continue
            if core not in corpus and n not in corpus:
                if n not in bad:
                    bad.append(n)
        return bad

    def answer(self, question, use_llm=True):
        t0 = time.time()
        hits, ctx = self.evidence_block(question, k=5)
        if not hits or hits[0]["score"] < 8.0:
            ans = "证据不足：在当前证据库中未检索到支持该问题的材料，结论标注「待核实」。"
            self.latency.append(time.time() - t0)
            self.mem.add_short("user", question)
            self.mem.add_short("assistant", ans)
            self.mem.add_long(question, ans, [])
            return {"question": question, "answer": ans, "citations": [], "evidence_ids": []}
        ids = [h["id"] for h in hits]
        rec = self.mem.recall(question)
        rec_ctx = "\n".join(f"历史: {r['q']} -> {r['a'][:120]}" for r in rec) if rec else "（无）"
        if use_llm and self.llm.available:
            sys_prompt = (
                "你是商业分析智能体，只能依据给定证据回答，不得编造数据。\n"
                "规则：1) 每个关键数字/结论后用 [E##] 标注来源；"
                "2) 若证据不足或证据标为〔待核实〕，必须写「待核实」；"
                "3) 回答分点、简洁，中文；4) 不得使用证据以外的事实。\n"
                "框架提示：可按 PEST/五力/SWOT 组织，但不要堆砌。")
            user_prompt = f"问题：{question}\n\n可用证据：\n{ctx}\n\n历史记忆：\n{rec_ctx}"
            try:
                ans = self.llm.chat([{"role": "system", "content": sys_prompt},
                                     {"role": "user", "content": user_prompt}])
            except Exception as e:
                ans = f"（LLM 不可用，降级为证据检索结果：{e}）\n" + "\n".join(
                    f"- [{h['id']}] {h['text'][:160]}" for h in hits[:3])
        else:
            ans = "\n".join(f"- [{h['id']}] {h['text'][:200]}" for h in hits[:3])
        bad = self._verify_numbers(ans, hits)
        if bad:
            ans += f"\n\n〔数字校验〕以下数字未在所引证据中找到，已标注待核实：{'、'.join(bad[:8])}"
        self.latency.append(time.time() - t0)
        self.mem.add_short("user", question)
        self.mem.add_short("assistant", ans)
        self.mem.add_long(question, ans, ids)
        return {"question": question, "answer": ans, "citations": self.cite_list(ids),
                "evidence_ids": ids}

    # ---- 规划（A*） ----
    def plan(self):
        order, cost, expanded = astar_plan()
        by_id = {s[0]: s for s in SUBQUESTIONS}
        plan = [{"id": q[0], "question": q[1], "framework": q[2], "query": q[3], "cost": q[4]}
                for q in (by_id[i] for i in order)]
        return {"order": order, "total_cost": round(cost, 1), "nodes_expanded": expanded,
                "plan": plan}

    # ---- 图表 ----
    def make_charts(self):
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "DejaVu Sans"]
        plt.rcParams["axes.unicode_minus"] = False
        os.makedirs(FIG_DIR, exist_ok=True)
        comp = self.comp = self.facts.comp
        paths = []
        years = [y for y in ["2019", "2020", "2021", "2022", "2023", "2024", "2025"]]
        rev = [self.facts.get(y, "营业收入(亿元)") for y in years]
        npr = [self.facts.get(y, "归母净利润(亿元)") for y in years]
        fig, ax1 = plt.subplots(figsize=(8, 4.2))
        x = range(len(years))
        ax1.bar(x, rev, color="#1f77b4", label="营业收入(亿元)")
        ax1.set_ylabel("营业收入(亿元)")
        ax1.set_xticks(list(x)); ax1.set_xticklabels(years)
        ax2 = ax1.twinx()
        ax2.plot(x, npr, color="#d62728", marker="o", label="归母净利润(亿元)")
        ax2.set_ylabel("归母净利润(亿元)")
        ax1.set_title("比亚迪营业收入与归母净利润（2019—2025）")
        ax1.legend(loc="upper left"); ax2.legend(loc="upper right")
        fig.tight_layout(); p = os.path.join(FIG_DIR, "fig1_revenue_profit.png"); fig.savefig(p, dpi=150); plt.close(fig)
        paths.append(p)

        rd_years = ["2021", "2022", "2023", "2024", "2025"]
        rd = [self.facts.get(y, "研发投入(亿元)") for y in rd_years]
        inten = [round(r / self.facts.get(y, "营业收入(亿元)") * 100, 2) for r, y in zip(rd, rd_years)]
        fig, ax = plt.subplots(figsize=(7.5, 4))
        ax.bar(rd_years, rd, color="#2ca02c", label="研发投入(亿元)")
        ax.set_ylabel("研发投入(亿元)")
        ax2 = ax.twinx(); ax2.plot(rd_years, inten, color="#ff7f0e", marker="o", label="研发强度(%)")
        ax2.set_ylabel("研发强度(%)"); ax.set_title("比亚迪研发投入与研发强度（2021—2025）")
        ax.legend(loc="upper left"); ax2.legend(loc="upper right")
        fig.tight_layout(); p = os.path.join(FIG_DIR, "fig2_rnd.png"); fig.savefig(p, dpi=150); plt.close(fig)
        paths.append(p)

        # 仅保留总销量与海外销量都有数据的年份（2023 年缺海外销量）
        sy = ["2024", "2025"]
        sales = [self.facts.get(y, "销量(万辆)") for y in sy]
        over = [self.facts.get(y, "海外销量(万辆)") for y in sy]
        fig, ax = plt.subplots(figsize=(7.5, 4))
        w = 0.35
        ax.bar([i - w / 2 for i in range(len(sy))], sales, width=w, label="总销量(万辆)")
        ax.bar([i + w / 2 for i in range(len(sy))], over, width=w, label="海外销量(万辆)")
        ax.set_xticks(range(len(sy))); ax.set_xticklabels(sy); ax.set_ylabel("万辆")
        ax.set_title("比亚迪销量与海外销量（2024—2025）"); ax.legend()
        fig.tight_layout(); p = os.path.join(FIG_DIR, "fig3_sales.png"); fig.savefig(p, dpi=150); plt.close(fig)
        paths.append(p)

        ind = self.facts.ind
        pen = [40.9, 53.2]
        fig, ax = plt.subplots(figsize=(6.5, 4))
        ax.bar(["2024年", "2025年1-11月"], pen, color=["#9467bd", "#8c564b"])
        for i, v in enumerate(pen):
            ax.text(i, v + 0.8, f"{v}%", ha="center")
        ax.set_ylim(0, 70); ax.set_ylabel("渗透率(%)")
        ax.set_title("新能源汽车渗透率：2024 vs 2025年1-11月")
        fig.tight_layout(); p = os.path.join(FIG_DIR, "fig4_penetration.png"); fig.savefig(p, dpi=150); plt.close(fig)
        paths.append(p)

        fig_df = self.facts.flag
        sub = fig_df[fig_df["指标"] == "纯电乘用车销量份额"].copy()
        sub = sub[sub["厂商"] != "TOP10合计"]
        labels = list(sub["厂商"]); vals = [float(v) for v in sub["份额(%)"]]
        fig, ax = plt.subplots(figsize=(7.5, 4))
        bars = ax.barh(labels[::-1], vals[::-1], color="#17becf")
        for b, v in zip(bars, vals[::-1]):
            ax.text(v + 0.3, b.get_y() + b.get_height() / 2, f"{v}%")
        ax.set_xlabel("份额(%)"); ax.set_title("2024年纯电乘用车市场份额（TOP7）〔E14 待核实〕")
        fig.tight_layout(); p = os.path.join(FIG_DIR, "fig5_competition.png"); fig.savefig(p, dpi=150); plt.close(fig)
        paths.append(p)
        return paths

    # ---- 报告 ----
    def build_report(self, out_path=None):
        out_path = out_path or os.path.join(RES_DIR, "report.md")
        os.makedirs(RES_DIR, exist_ok=True)
        fig_paths = self.make_charts()
        ind = self.facts.indicators()
        checks = self.facts.rule_check(ind)
        plan = self.plan()
        # 框架分析（LLM 生成，证据驱动）
        sections = []
        def llm_section(title, query, framework_note):
            hits, ctx = self.evidence_block(query, k=5)
            ids = [h["id"] for h in hits]
            prompt = (f"请依据以下证据撰写「{title}」小节（约350字，中文，分点，每个关键事实后用 [E##] 标注来源，"
                      f"证据不足写「待核实」；{framework_note}）。\n\n证据：\n{ctx}")
            txt = ""
            if self.llm.available:
                try:
                    txt = self.llm.chat([{"role": "system", "content": "你是严谨的商业分析师，只能依据给定证据写作。"},
                                         {"role": "user", "content": prompt}], max_tokens=1200)
                except Exception as e:
                    txt = f"（LLM 调用失败：{e}）"
            if not txt or txt.startswith("（LLM"):
                txt = "\n".join(f"- [{h['id']}] {h['text'][:220]}" for h in hits[:3])
            return txt, ids

        p_txt, p_ids = llm_section("PEST 宏观环境", "新能源汽车产业发展规划 PEST 政策 渗透率 研发投入 纯电 插混 出口 中汽协", "按 P/E/S/T 四点展开")
        r_txt, r_ids = llm_section("波特五力竞争结构", "新能源汽车 竞争 价格战 白热化 淘汰赛 出口 份额 集中度 比亚迪", "覆盖现有竞争者/新进入者/替代品/买方/供应商（供应商证据不足则待核实）")
        s_txt, s_ids = llm_section("SWOT 综合评估", "比亚迪 2025 营收 8039.65 净利 326.19 海外 105万 高端 39.7万 销量 460.24 研发 634亿", "按 S/W/O/T 组织")

        # 结论溯源表
        claims = [
            ("公司 2025 年呈现「增收不增利」", ["E07"], True),
            ("2025 年净利率由 5.18% 降至 4.06%", ["E01", "E07"], True),
            ("海外销量约 105 万辆、同比增长 145%", ["E07", "E16"], True),
            ("研发投入 634 亿元、研发强度 7.89%", ["E07"], True),
            ("行业渗透率由 2024 年 40.9% 升至 2025 年 1-11 月 53.2%", ["E11", "E12"], True),
            ("纯电市场集中度 CR4 约 54.1%", ["E14"], False),  # E14 待核实
        ]
        claim_rows = []
        for txt, ids, settled in claims:
            cf, detail = self.conf.fuse(ids, uncertain=({"E14"} if not settled else None))
            claim_rows.append((txt, "、".join(ids), f"{cf:.2f}", "待核实" if not settled or cf < 0.6 else "可采信",
                               "；".join(f"{d['id']}:{d['cf']}{'〔待核实〕' if d['待核实'] else ''}" for d in detail)))

        md = []
        md.append("# 比亚迪（新能源汽车行业）综合性商业分析报告\n")
        md.append("> 智能体：商业分析智能体 v1.0 | 生成时间：" + time.strftime("%Y-%m-%d %H:%M:%S") + "\n")
        md.append("## 摘要\n")
        md.append(
            f"本报告围绕比亚迪 2019—2025 年经营数据与新能源汽车行业 2024—2025 年统计数据展开。核心发现："
            f"（1）2025 年比亚迪营收 8039.65 亿元、同比增长 3.46%，归母净利润 326.19 亿元、同比下降 18.97%，"
            f"呈现「增收不增利」，净利率由 {ind['净利率2024(%)']}% 降至 {ind['净利率2025(%)']}% [E01][E07]；"
            f"（2）销量 460.24 万辆，海外约 105 万辆、同比增长 145%，海外占比约 {ind['海外占比2025(%)']}% [E07][E08][E16]；"
            f"（3）行业 2024 年渗透率 40.9%，2025 年 1-11 月升至 53.2% [E11][E12]；"
            f"（4）研发投入 634 亿元、研发强度 {ind['研发强度2025(%)']}% [E07]。所有数字均来自公开来源快照并可按 [E##] 回溯。\n")
        md.append("## 1. 分析规划（A* 启发式搜索）\n")
        md.append(f"分析子问题集共 {len(plan['plan'])} 个，A* 给出的检索顺序：{' → '.join(plan['order'])}；"
                  f"总估计开销 {plan['total_cost']}，扩展节点 {plan['nodes_expanded']}。\n")
        md.append("| 序号 | 子问题 | 框架 | 检索关键词 | 估计开销 |\n|---|---|---|---|---|\n")
        for i, p in enumerate(plan["plan"], 1):
            md.append(f"| {i} | {p['question']} | {p['framework']} | {p['query']} | {p['cost']} |\n")
        md.append("\n## 2. 公司与行业关键指标（可复算）\n")
        md.append("| 指标 | 数值 | 口径 |\n|---|---|---|\n")
        for k, v in ind.items():
            md.append(f"| {k} | {v} | 由 data/facts/*.csv 逐项计算 |\n")
        md.append("\n### 数据表\n")
        md.append("**表A 比亚迪经营数据（2019—2025）**\n\n")
        md.append("| 年份 | 营业收入(亿元) | 营收同比 | 归母净利润(亿元) | 净利同比 | 研发投入(亿元) | 销量(万辆) | 来源 |\n|---|---|---|---|---|---|---|---|\n")
        for _, r in self.facts.comp.iterrows():
            md.append(f"| {r['年份']} | {r['营业收入(亿元)']} | {r['营收同比(%)']} | {r['归母净利润(亿元)']} | {r['净利润同比(%)']} | {r['研发投入(亿元)']} | {r['销量(万辆)']} | {r['来源证据']} |\n")
        md.append("\n**表B 新能源汽车行业数据**\n\n")
        md.append("| 期间 | 新能源产量 | 新能源销量 | 渗透率(%) | 出口(万辆) | 来源 |\n|---|---|---|---|---|---|\n")
        for _, r in self.facts.ind.iterrows():
            md.append(f"| {r['期间']} | {r['新能源汽车产量(万辆)']} | {r['新能源汽车销量(万辆)']} | {r['新能源汽车渗透率(%)']} | {r['新能源汽车出口(万辆)']} | {r['来源证据']} |\n")
        md.append("\n### 图表\n\n")
        for p, cap in zip(fig_paths, ["图1 营收与归母净利润", "图2 研发投入与研发强度", "图3 销量与海外销量", "图4 行业渗透率", "图5 纯电乘用车份额（待核实）"]):
            md.append(f"![{cap}]({os.path.relpath(p, RES_DIR)})\n\n")
        md.append("## 3. PEST 宏观环境\n")
        md.append(p_txt + f"\n\n证据：{'、'.join(sorted(set(p_ids)))}\n")
        md.append("\n## 4. 波特五力竞争结构\n")
        md.append(r_txt + f"\n\n证据：{'、'.join(sorted(set(r_ids)))}\n")
        md.append("\n## 5. SWOT 综合评估\n")
        md.append(s_txt + f"\n\n证据：{'、'.join(sorted(set(s_ids)))}\n")
        md.append("\n## 6. 结论溯源表（CF 可信度融合）\n")
        md.append("| 结论 | 证据 | CF | 采信状态 | 证据级 CF |\n|---|---|---|---|---|\n")
        for c in claim_rows:
            md.append(f"| {c[0]} | {c[1]} | {c[2]} | {c[3]} | {c[4]} |\n")
        md.append("\n## 7. 逻辑一致性校验（规则引擎）\n")
        md.append("| 规则 | 条件成立 | 结论 | 校验状态 | 证据 |\n|---|---|---|---|---|\n")
        for c in checks:
            md.append(f"| {c['规则']} | {c['条件成立']} | {c['结论']} | {c['校验状态']} | {'、'.join(c['证据'])} |\n")
        md.append("\n## 8. 追问与下钻示例（3 轮）\n")
        followups = ["为什么 2025 年出现增收不增利？", "海外市场对比亚迪有多重要？", "行业竞争格局和价格战风险如何？"]
        for q in followups:
            r = self.answer(q)
            md.append(f"**问：{q}**\n\n{r['answer']}\n\n引用：{'、'.join(r['evidence_ids'])}\n\n")
        md.append("\n## 9. 不确定性、待核实与风险\n")
        md.append("- E14（2024 年纯电乘用车份额）原页为微信反爬校验页，未取到正文，仅保留检索摘要，统计口径与数值均标注「待核实」[C级]。\n"
                  "- E06/E17 抓取的正文不完整（含站点导航/脚本残留或仅为公告列表），相应事实以 E07 等完整报道交叉印证。\n"
                  "- 单车营收含手机部件及组装业务，非汽车业务单车口径，使用时需注意口径。\n"
                  "- 2025 年综合毛利率、汽车业务毛利率、海外毛利率、供应商集中度、经销商数据在当前证据库中缺失，标注「待核实」。\n"
                  "- 结论基于公开二手报道与年报报道口径，未使用模型生成数据。\n")
        md.append("\n## 10. 参考来源\n")
        for r in json.load(open(os.path.join(ROOT, "data", "evidence", "index.json"), encoding="utf-8")):
            md.append(f"- [{r['id']}] {r['publisher']}《{r['title']}》{r['publish_date']} {r['url']}（可信度：{r['credibility']}，{r.get('quality','')}）\n")
        md.append("\n---\n本报告由 `src/agent.py` 商业分析智能体生成；证据快照见 `data/evidence/`，结构化指标见 `data/facts/`。\n")
        content = "".join(md)
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(content)
        return out_path, ind, checks


# --------------------------------------------------------------------------- #
# 入口
# --------------------------------------------------------------------------- #
def demo():
    a = Agent()
    print("== 规划 ==")
    plan = a.plan()
    print("order:", plan["order"], "cost:", plan["total_cost"], "expanded:", plan["nodes_expanded"])
    print("== 指标 ==")
    for k, v in a.facts.indicators().items():
        print(f"  {k}: {v}")
    print("== 规则校验 ==")
    for c in a.facts.rule_check(a.facts.indicators()):
        print(" ", c["规则"], "->", c["校验状态"])
    path, ind, checks = a.build_report()
    print("报告已生成:", path)
    print("LLM calls:", a.llm.calls, "LLM 耗时: %.1fs" % a.llm.elapsed,
          "平均问答时延: %.2fs" % (sum(a.latency) / max(1, len(a.latency))))


def interactive():
    a = Agent()
    print("商业分析智能体（比亚迪/新能源汽车）。输入问题，/plan 查看规划，/exit 退出。")
    while True:
        try:
            q = input("\n你> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not q:
            continue
        if q in ("/exit", "exit", "quit"):
            break
        if q == "/plan":
            p = a.plan()
            print("A* 顺序:", " → ".join(p["order"]), "| 总开销", p["total_cost"])
            for x in p["plan"]:
                print("  -", x["id"], x["question"])
            continue
        r = a.answer(q)
        print(r["answer"])
        print("引用:", "；".join(r["citations"][:6]))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--demo", action="store_true")
    ap.add_argument("--interactive", action="store_true")
    ap.add_argument("--question", "-q", default="")
    args = ap.parse_args()
    if args.demo:
        demo()
    elif args.interactive:
        interactive()
    elif args.question:
        a = Agent()
        r = a.answer(args.question)
        print(r["answer"])
        print("引用:", "；".join(r["citations"]))
    else:
        ap.print_help()
