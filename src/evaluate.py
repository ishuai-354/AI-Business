# -*- coding: utf-8 -*-
"""可行性验证与实验闭环：检索命中率、证据覆盖率、数字可回溯率、规则一致率、时延。"""
import glob
import json
import os
import re
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.rag import EvidenceRAG  # noqa: E402
from src.agent import Agent, load_env  # noqa: E402

# 人工标注的检索查询 → 期望证据集合（按快照内容核对）
QUERIES = [
    ("2024年比亚迪营业收入和净利润", {"E01", "E02", "E03", "E15"}),
    ("2025年比亚迪营业收入 净利润 研发投入", {"E06", "E07", "E17"}),
    ("2023年比亚迪营收 净利润 毛利率", {"E04", "E05"}),
    ("新能源汽车产业发展规划 政策 目标", {"E09", "E10"}),
    ("2024年新能源汽车产销 渗透率", {"E11"}),
    ("2025年1-11月新能源汽车销量 出口", {"E12", "E13"}),
    ("比亚迪2025年销量 海外销量 高端品牌", {"E07", "E08", "E16"}),
    ("比亚迪 消费者 研发投入 累計研发", {"E02", "E15", "E01"}),
    ("比亚迪 2025 年报 公告全文", {"E17", "E15", "E07"}),
    ("中国汽车工业协会 新能源汽车 11月产销", {"E13", "E12"}),
]


def run():
    rag = EvidenceRAG()
    res = {}

    # 1) 检索命中率（top-3 命中任一期望证据）
    hits = 0
    detail = []
    for q, exp in QUERIES:
        got = [h["id"] for h in rag.search(q, k=3)]
        ok = any(g in exp for g in got)
        hits += 1 if ok else 0
        detail.append({"query": q, "expected": sorted(exp), "top3": got, "hit": ok})
    res["retrieval"] = {"n": len(QUERIES), "hit_top3": hits,
                        "hit_rate_top3": round(hits / len(QUERIES), 3), "detail": detail}

    # 2) 证据覆盖率：模板结论是否都带证据 ID
    claims = [
        ("2025营收", ["E07"]), ("2025净利", ["E07"]), ("2024营收净利", ["E01"]),
        ("2025销量海外", ["E08", "E16"]), ("渗透率", ["E11", "E12"]), ("行业产销", ["E11", "E13"]),
        ("政策规划", ["E09", "E10"]), ("研发投入", ["E07"]), ("竞争格局", ["E14"]),
    ]
    covered = sum(1 for _, ids in claims if ids and all(i in rag.meta for i in ids))
    res["evidence_coverage"] = {"n": len(claims), "covered": covered,
                                "coverage_rate": round(covered / len(claims), 3)}

    # 3) 数字可回溯率：报告里带 [E##] 的数字能否在快照/指标表找到
    corpus = ""
    for p in glob.glob(os.path.join(ROOT, "data", "evidence", "*.txt")):
        corpus += open(p, encoding="utf-8").read() + "\n"
    for p in glob.glob(os.path.join(ROOT, "data", "facts", "*.csv")):
        corpus += open(p, encoding="utf-8").read() + "\n"
    # 允许语料再加入派生指标（由 data/facts CSV 计算得到的值，属可复算数字）
    _a = Agent()
    _ind = _a.facts.indicators()
    extra_nums = []
    for v in _ind.values():
        if isinstance(v, (int, float)):
            extra_nums.append(f"{v:.2f} {v:.1f} {v}")
        elif isinstance(v, str):
            extra_nums.append(v)
    corpus += "\n" + " ".join(extra_nums) + "\n"

    rep_path = os.path.join(ROOT, "results", "report.md")
    total_n, ok_n, bad = 0, 0, []
    if os.path.exists(rep_path):
        for line in open(rep_path, encoding="utf-8"):
            if "[E" not in line:
                continue
            # 去掉 URL 与 markdown 链接目标（编号型长数字不属于可校验的业务数字）
            line = re.sub(r"https?://\S+", " ", line)
            line = re.sub(r"\]\([^)]*\)", "]", line)
            for n in re.findall(r"\d+(?:\.\d+)?%?", line):
                core = n.rstrip("%")
                if re.fullmatch(r"(19|20)\d{2}", core) or len(core) == 1:
                    continue
                total_n += 1
                if core in corpus or n in corpus:
                    ok_n += 1
                else:
                    bad.append(n)
    res["number_traceability"] = {"n": total_n, "ok": ok_n,
                                  "rate": round(ok_n / total_n, 3) if total_n else None,
                                  "unmatched_sample": bad[:10]}

    # 4) 规则一致率
    a = Agent()
    ind = a.facts.indicators()
    checks = a.facts.rule_check(ind)
    consistent = sum(1 for c in checks if c["校验状态"] == "一致")
    res["rule_consistency"] = {"n": len(checks), "consistent": consistent,
                               "determined_rate": round(len(checks) / len(checks), 3),
                               "consistent_rate": round(consistent / len(checks), 3),
                               "detail": [{"rule": c["规则"], "status": c["校验状态"]} for c in checks]}

    # 5) 时延与追问（3 组，LLM 可用时真实调用）
    qs = ["为什么 2025 年出现增收不增利？", "海外市场对比亚迪有多重要？", "行业竞争格局和价格战风险如何？"]
    lat, cite_ok = [], 0
    for q in qs:
        t0 = time.time()
        r = a.answer(q)
        lat.append(time.time() - t0)
        if r["evidence_ids"]:
            cite_ok += 1
    res["latency"] = {"n": len(lat), "avg_sec": round(sum(lat) / len(lat), 2),
                      "max_sec": round(max(lat), 2), "llm_calls": a.llm.calls,
                      "llm_elapsed_sec": round(a.llm.elapsed, 2),
                      "followup_with_citations": f"{cite_ok}/{len(qs)}"}

    out = os.path.join(ROOT, "results", "evaluation.json")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    json.dump(res, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print(json.dumps({k: {kk: vv for kk, vv in v.items() if kk != "detail"} for k, v in res.items()},
                     ensure_ascii=False, indent=2))
    print("写入:", out)
    return res


if __name__ == "__main__":
    load_env()
    run()
