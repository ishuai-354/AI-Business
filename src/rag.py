# -*- coding: utf-8 -*-
"""证据检索模块：中文二元组切片 + BM25，带来源元数据与可信度。

课程映射：第2章 状态空间搜索（检索空间）+ 第6章 机器学习（文本检索量）/ 第5章 模型评估。
"""
import json
import math
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EV_DIR = os.path.join(ROOT, "data", "evidence")

STOP_CHARS = set("的了是在和与及或对从到为中把被就都而并等这那有也个之其以于""、，。；：？！“”‘’（）《》—…·%,.;:()[]{}<>/\\\n\t ")

# 常见繁体 → 简体（E12 人民网为繁体页面），保证检索词一致
_TRAD2SIMP = {
    "車": "车", "銷": "销", "產": "产", "業": "业", "電": "电", "動": "动", "報": "报",
    "數": "数", "據": "据", "與": "与", "為": "为", "個": "个", "國": "国", "際": "际",
    "億": "亿", "萬": "万", "額": "额", "潤": "润", "營": "营", "長": "长", "發": "发",
    "實": "实", "現": "现", "對": "对", "於": "于", "這": "这", "們": "们", "來": "来",
    "時": "时", "間": "间", "價": "价", "總": "总", "計": "计", "減": "减", "較": "较",
    "達": "达", "標": "标", "準": "准", "貿": "贸", "雙": "双", "進": "进", "領": "领",
    "導": "导", "續": "续", "擴": "扩", "張": "张", "場": "场", "關": "关", "線": "线",
    "機": "机", "構": "构", "設": "设", "備": "备", "質": "质", "費": "费", "環": "环",
    "應": "应", "開": "开", "題": "题", "導": "导", "體": "体", "驗": "验", "務": "务",
    "廣": "广", "東": "东", "會": "会", "眾": "众", "網": "网", "號": "号", "車": "车",
    "區": "区", "產": "产", "書": "书", "書": "书", "臺": "台", "灣": "湾", "劃": "划",
    "歸": "归", "屬": "属", "續": "续", "約": "约", "給": "给", "經": "经", "濟": "济",
    "義": "义", "習": "习", "覽": "览", "築": "筑", "紅": "红", "綠": "绿", "藍": "蓝",
    "熱": "热", "點": "点", "測": "测", "評": "评", "認": "认", "識": "识", "論": "论",
    "訓": "训", "練": "练", "覆": "覆", "製": "制", "導": "导", "藝": "艺", "內": "内",
}
_TRAD2SIMP = {k: v for k, v in _TRAD2SIMP.items() if k != v}

_ALIAS = [
    (r"营收(?!入)", "营业收入"),
    (r"净利(?!润)", "净利润"),
    (r"毛利(?!率)", "毛利率"),
    (r"研发(?!投入)", "研发投入"),
    (r"插混(?!动)", "插电混动"),
    (r"新能源车(?!企)", "新能源汽车"),
]


def normalize(text: str) -> str:
    for a, b in _TRAD2SIMP.items():
        text = text.replace(a, b)
    for pat, rep in _ALIAS:
        text = re.sub(pat, rep, text)
    return text


# 查询侧同义词扩展（仅用于检索，不进入证据文本）
_SYN = {
    "价格战": ["竞争", "白热化", "淘汰赛"],
    "格局": ["份额", "集中度"],
    "增收不增利": ["净利润", "营业收入", "下降"],
    "国际化": ["海外", "出口"],
    "高端化": ["方程豹", "腾势", "仰望"],
    "渗透率": ["占比", "新能源汽车"],
}


def expand_query(query: str) -> str:
    extra = []
    for k, vs in _SYN.items():
        if k in query:
            extra.extend(vs)
    return (query + " " + " ".join(extra)) if extra else query


def tokenize(text: str) -> list:
    """中文二元组 + 英文/数字 token，轻量且不依赖分词库。"""
    text = normalize(text).lower()
    toks = []
    for m in re.findall(r"[a-z0-9]+(?:\.[0-9]+)?", text):
        toks.append(m)
    zh = re.sub(r"[^\u4e00-\u9fff]+", " ", text)
    for seg in zh.split():
        if len(seg) == 1:
            toks.append(seg)
        else:
            for i in range(len(seg) - 1):
                toks.append(seg[i:i + 2])
    return [t for t in toks if t and t not in STOP_CHARS]


def split_chunks(text: str, size: int = 420, overlap: int = 60) -> list:
    """按段落聚合 + 字符切分，保留段落语义。"""
    paras = [p.strip() for p in re.split(r"\n+", text) if p.strip() and not p.strip().startswith("#")]
    chunks, cur = [], ""
    for p in paras:
        if len(cur) + len(p) <= size:
            cur = (cur + "\n" + p) if cur else p
        else:
            if cur:
                chunks.append(cur)
            if len(p) <= size:
                cur = p
            else:
                for i in range(0, len(p), size - overlap):
                    chunks.append(p[i:i + size])
                cur = ""
    if cur:
        chunks.append(cur)
    return chunks


class EvidenceRAG:
    def __init__(self, ev_dir: str = EV_DIR):
        self.ev_dir = ev_dir
        self.meta = {}
        self.docs = []          # {id, chunk_idx, text, tokens}
        self.df = {}
        self.N = 0
        self._load()

    def _load(self):
        with open(os.path.join(self.ev_dir, "index.json"), encoding="utf-8") as f:
            idx = json.load(f)
        for r in idx:
            self.meta[r["id"]] = r
        for r in idx:
            snap = r.get("snapshot")
            if not r.get("fetched") or not snap:
                continue
            path = os.path.join(ROOT, snap)
            if not os.path.exists(path):
                continue
            text = open(path, encoding="utf-8").read()
            for i, ch in enumerate(split_chunks(text)):
                toks = tokenize(ch)
                if not toks:
                    continue
                self.docs.append({"id": r["id"], "chunk": i, "text": ch, "tokens": toks})
        self.N = len(self.docs)
        for d in self.docs:
            seen = set(d["tokens"])
            for t in seen:
                self.df[t] = self.df.get(t, 0) + 1
        self.avgdl = sum(len(d["tokens"]) for d in self.docs) / max(1, self.N)
        # 预计算文档 token 频次
        for d in self.docs:
            tf = {}
            for t in d["tokens"]:
                tf[t] = tf.get(t, 0) + 1
            d["tf"] = tf

    def _idf(self, t):
        n = self.df.get(t, 0)
        return math.log(1 + (self.N - n + 0.5) / (n + 0.5))

    def search(self, query: str, k: int = 5, per_source: int = 2):
        q_orig = set(tokenize(query))
        q = tokenize(expand_query(query))
        if not q:
            return []
        q_set = set(q)
        q_years = set(re.findall(r"(?:19|20)\d{2}", query))
        scores = []
        k1, b = 1.5, 0.75
        for d in self.docs:
            s = 0.0
            dl = len(d["tokens"])
            matched = 0
            for t in q_set:
                f = d["tf"].get(t, 0)
                if not f:
                    continue
                matched += 1
                s += self._idf(t) * (f * (k1 + 1)) / (f + k1 * (1 - b + b * dl / self.avgdl))
            if s > 0:
                title = self.meta[d["id"]].get("title", "")
                title_years = set(re.findall(r"(?:19|20)\d{2}", title))
                if q_years:
                    if q_years & title_years:
                        s += 3.0 * len(q_years & title_years)
                    elif title_years:
                        s -= 1.5
                doc_tokens = set(d["tokens"])
                cov_orig = len(q_orig & doc_tokens) / max(1, len(q_orig))
                d["_cov"] = cov_orig
                scores.append((s, d))
        scores.sort(key=lambda x: -x[0])
        out, cnt = [], {}
        for s, d in scores:
            c = cnt.get(d["id"], 0)
            if c >= per_source:
                continue
            cnt[d["id"]] = c + 1
            m = self.meta[d["id"]]
            out.append({
                "score": round(s, 3), "id": d["id"], "text": d["text"],
                "coverage": round(d.get("_cov", 0), 3),
                "title": m.get("title", ""), "publisher": m.get("publisher", ""),
                "publish_date": m.get("publish_date", ""), "url": m.get("url", ""),
                "credibility": m.get("credibility", ""), "kind": m.get("kind", ""),
                "quality": m.get("quality", ""),
            })
            if len(out) >= k:
                break
        return out

    def evidence_card(self, eid: str) -> dict:
        m = self.meta.get(eid, {})
        return {"id": eid, "title": m.get("title", ""), "publisher": m.get("publisher", ""),
                "publish_date": m.get("publish_date", ""), "url": m.get("url", ""),
                "credibility": m.get("credibility", ""), "kind": m.get("kind", ""),
                "quality": m.get("quality", "")}

    def cite(self, eid: str) -> str:
        m = self.meta.get(eid, {})
        return f"[{eid}] {m.get('publisher', '')}《{m.get('title', '')}》{m.get('publish_date', '')} {m.get('url', '')}"


if __name__ == "__main__":
    import sys
    rag = EvidenceRAG()
    print("docs:", rag.N, "sources:", len(rag.meta))
    for q in sys.argv[1:]:
        print("=" * 30, q)
        for h in rag.search(q, k=4):
            print(h["id"], h["score"], h["title"][:40], "|", h["text"].replace("\n", " ")[:90])
