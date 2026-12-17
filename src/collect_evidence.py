# -*- coding: utf-8 -*-
"""证据库采集脚本：抓取公开可核查来源，保存文本快照与元数据。

运行：python src/collect_evidence.py
输出：data/evidence/E*.txt（快照）、data/evidence/index.json（元数据）
"""
import json
import os
import re
import sys
import time
import urllib.request
from datetime import datetime, timezone, timedelta
from html import unescape

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EV_DIR = os.path.join(ROOT, "data", "evidence")
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")

# 可信度分级：A=官方/统计部门/公司法定披露；B=行业协会/主流财经媒体；C=一般媒体/自媒体转述
SOURCES = [
    dict(id="E01", title="比亚迪2024年年度报告业绩报道：营收首破7000亿元",
         publisher="证券日报（李昱丞）", publish_date="2025-03-25",
         url="https://stcn.com/article/detail/1606383.html", credibility="B",
         kind="年报报道", note="营收7771.02亿、归母净利402.54亿、毛利率19.44%、研发投入541.60亿、销量427.21万"),
    dict(id="E02", title="证券时报：比亚迪去年实现净利逾400亿 拟派现超120亿",
         publisher="证券时报网（梅双）", publish_date="2025-03-25",
         url="https://www.stcn.com/article/detail/1606253.html", credibility="B",
         kind="年报报道", note="营收7771.02亿、研发投入约542亿、累计研发投入超1800亿"),
    dict(id="E03", title="新浪财经：比亚迪2024年实现净利润402.5亿元",
         publisher="新浪财经/中国证券报（黄灵灵）", publish_date="2025-03-25",
         url="https://finance.sina.com.cn/jjxw/2025-03-25/doc-ineqvkva0119716.shtml", credibility="B",
         kind="年报报道", note="销量427万、市占率33.2%、汽车业务毛利率22.31%、手机业务8.34%"),
    dict(id="E04", title="比亚迪2023年业绩：日赚8000万，毛利率超特斯拉",
         publisher="界面新闻/华夏能源网", publish_date="2024-03-29",
         url="https://www.jiemian.com/article/10980512.html", credibility="C",
         kind="年报报道", note="2019-2023营收与净利润序列：2023营收6023.15亿、净利300.41亿"),
    dict(id="E05", title="比亚迪2023年年度报告摘要数据（21世纪经济报道转引）",
         publisher="新浪财经/21世纪经济报道", publish_date="2024-03-27",
         url="https://finance.sina.com.cn/tech/roll/2024-03-27/doc-inaptkkt9789616.shtml", credibility="B",
         kind="年报报道", note="2021-2023营收（2161.42/4240.61/6023.15亿）与归母净利润（30.45/166.22/300.41亿）"),
    dict(id="E06", title="比亚迪2025年营收突破8000亿元 全年销量首进全球前五",
         publisher="上海证券报（刘逸鹏）", publish_date="2026-03-28",
         url="https://www.cnstock.com/commonDetail/658760", credibility="B",
         kind="年报报道", note="2025营收8040亿、净利326亿、研发634亿、销量460万、海外105万"),
    dict(id="E07", title="比亚迪2025年实现营收8039.65亿元 同比增长3.46%",
         publisher="中证金牛座/中国证券报（黄灵灵）", publish_date="2026-03-27",
         url="https://jnzstatic.cs.com.cn/zzb/htmlInfo/118094.html", credibility="B",
         kind="年报报道", note="2025营收8039.65亿(+3.46%)、净利润326.19亿(-18.97%)、研发634亿"),
    dict(id="E08", title="比亚迪2025年新能源汽车累计销量超460万辆（产销快报）",
         publisher="中国证券报/搜狐号", publish_date="2026-01-04",
         url="https://www.sohu.com/a/972393912_120988533", credibility="B",
         kind="产销快报", note="2025销量460.24万(+7.73%)、海外出口13.32万/月、纯电225.67万、插混228.87万"),
    dict(id="E09", title="国务院办公厅《新能源汽车产业发展规划（2021—2035年）》",
         publisher="中国政府网（国办发〔2020〕39号）", publish_date="2020-11-02",
         url="https://app.www.gov.cn/govdata/gov/202011/02/464401/article.html", credibility="A",
         kind="政策文件", note="国家产业规划：电动化、网联化、智能化发展方向与目标"),
    dict(id="E10", title="《新能源汽车产业发展规划（2021—2035年）》全文（发改委转载）",
         publisher="国家发展改革委规划司", publish_date="2021-11-01",
         url="https://www.ndrc.gov.cn/fggz/fzzlgh/gjjzxgh/202111/t20211101_1302487_ext.html", credibility="A",
         kind="政策文件", note="同上规划全文：2025年新能源汽车销量占比目标等"),
    dict(id="E11", title="中国新能源汽车连续十年全球领跑（中汽协2024年数据）",
         publisher="中国经济周刊", publish_date="2025-01-14",
         url="https://www.ceweekly.cn/company/2025/0114/465599.html", credibility="B",
         kind="行业统计报道", note="2024产销1288.8/1286.6万、渗透率40.9%、纯电占比60%、插混40%"),
    dict(id="E12", title="前11个月我国新能源汽车新车销量达汽车新车总销量53.2%",
         publisher="人民网（转引中汽协）", publish_date="2025-12-19",
         url="http://finance.people.com.cn/BIG5/n1/2025/1219/c1004-40628115.html", credibility="B",
         kind="行业统计报道", note="2025年1-11月新能源产销1478万、新能源新车销量占比53.2%"),
    dict(id="E13", title="2025年11月新能源汽车产销情况简析",
         publisher="中国汽车工业协会统计信息网", publish_date="2025-12-19",
         url="http://219.234.95.5/ReadArticle.asp?NewsID=11368", credibility="B",
         kind="行业统计", note="2025年1-11月新能源产销1490.7/1478万、出口231.5万(+1倍)"),
    dict(id="E14", title="2025《年鉴》精彩看点（八）——2024年中国纯电动汽车产业发展概况",
         publisher="中国汽车工业年鉴（微信公众号）", publish_date="2025-12-08",
         url="http://mp.weixin.qq.com/s?__biz=MzkxMTIzMzc2MQ==&mid=2247494048&idx=1&sn=08351675b429b3909174e489e6cb5908",
         credibility="B", kind="行业年鉴", note="2024纯电乘用车份额：比亚迪24.8%、特斯拉13.0%、吉利8.2%、五菱8.1%"),
    dict(id="E15", title="比亚迪投资者关系活动记录表（2025-3-25）",
         publisher="巨潮资讯网/比亚迪股份", publish_date="2025-03-27",
         url="http://static.cninfo.com.cn/finalpage/2025-03-27/1222924504.PDF", credibility="A",
         kind="公司公告", note="2024销量427万(+40%)、市占率33.2%、研发542亿、累计研发超1800亿"),
    dict(id="E16", title="新华社：比亚迪全年纯电动汽车销量首次超过特斯拉成为全球第一",
         publisher="新华社（网易转载）", publish_date="2026-01-03",
         url="https://www.163.com/dy/article/KIC6JJ7305346RC6.html", credibility="B",
         kind="新闻报道", note="2025销售约460万辆，纯电约226万辆，特斯拉约163万辆；海外超104万辆"),
    dict(id="E17", title="比亚迪：2025年年度报告（公告全文）",
         publisher="深圳证券交易所/比亚迪股份（cnfin转载）", publish_date="2026-03-28",
         url="https://cnfin.com/announ/detail/index.html?announ=lc&code=002594&dannoun=lcdetail&id=827977203777",
         credibility="A", kind="公司公告", note="2025年报全文：连续四年全球新能源销量第一、出口破百万、全球第五"),
]


def fetch(url: str) -> bytes:
    headers = {"User-Agent": UA, "Accept-Language": "zh-CN,zh;q=0.9"}
    if "mp.weixin.qq.com" in url:
        headers["Referer"] = "https://mp.weixin.qq.com/"
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            return r.read()
    except Exception as e:
        # 部分站点证书链不全（如 ceweekly.cn），回退到不校验证书
        if "CERTIFICATE_VERIFY_FAILED" in str(e):
            import ssl
            ctx = ssl._create_unverified_context()
            with urllib.request.urlopen(req, timeout=40, context=ctx) as r:
                return r.read()
        raise


def decode(raw: bytes) -> str:
    for enc in ("utf-8", "gb18030", "gbk", "big5"):
        try:
            return raw.decode(enc)
        except Exception:
            continue
    return raw.decode("utf-8", errors="ignore")


def html_to_text(html: str) -> str:
    html = re.sub(r"(?is)<script.*?</script>", " ", html)
    html = re.sub(r"(?is)<style.*?</style>", " ", html)
    html = re.sub(r"(?is)<!--.*?-->", " ", html)
    html = re.sub(r"(?i)<br\s*/?>", "\n", html)
    html = re.sub(r"(?i)</(p|div|h\d|li|tr|section|article)>", "\n", html)
    text = re.sub(r"(?s)<[^>]+>", " ", html)
    text = unescape(text)
    text = text.replace("\xa0", " ")
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n", text)
    return text.strip()


def main():
    os.makedirs(EV_DIR, exist_ok=True)
    tz = timezone(timedelta(hours=8))
    now = datetime.now(tz).strftime("%Y-%m-%d %H:%M:%S")
    index = []
    ok = 0
    for s in SOURCES:
        sid = s["id"]
        txt_path = os.path.join(EV_DIR, f"{sid}.txt")
        fetched = False
        err = ""
        try:
            raw = fetch(s["url"])
            pdf_path = os.path.join(EV_DIR, f"{sid}.pdf")
            if raw[:4] == b"%PDF":
                with open(pdf_path, "wb") as f:
                    f.write(raw)
                text = ""
                try:
                    from pypdf import PdfReader
                    reader = PdfReader(pdf_path)
                    text = "\n".join((pg.extract_text() or "") for pg in reader.pages)
                except Exception:
                    text = ""
                if len(text) < 200:
                    text = (f"[PDF 原件已保存 {os.path.basename(pdf_path)}，{len(raw)} 字节；"
                            f"正文未提取，事实以同口径年报报道与公告原文为准]")
                fetched = True
                with open(txt_path, "w", encoding="utf-8") as f:
                    f.write(f"# {s['title']}\n# 来源：{s['publisher']} | {s['publish_date']} | {s['url']}\n\n{text}\n")
                ok += 1
            else:
                text = html_to_text(decode(raw))
                if "mmbizwap:secitptpage/verify" in raw.decode("utf-8", errors="ignore"):
                    err = "微信反爬校验页(verify)，未取到正文"
                elif len(text) < 200:
                    err = "正文过短(可能被反爬/动态渲染)"
                if not err:
                    with open(txt_path, "w", encoding="utf-8") as f:
                        f.write(f"# {s['title']}\n# 来源：{s['publisher']} | {s['publish_date']} | {s['url']}\n\n{text}\n")
                    fetched = True
                    ok += 1
        except Exception as e:
            err = f"{type(e).__name__}: {str(e)[:160]}"
        rec = dict(s, fetched_at=now, fetched=fetched, error=err,
                   snapshot=(os.path.relpath(txt_path, ROOT) if fetched else None))
        # 正文质量标注：壳页/动态页/PDF 与全文快照区分，避免"假全文"
        rec["quality"] = ("pdf" if sid == "E15" else
                          "shell" if sid in ("E06", "E17") else
                          "full" if fetched else "none")
        index.append(rec)
        print(f"{sid} {'OK ' if fetched else 'FAIL'} {s['title'][:34]} {err[:80]}")
        time.sleep(0.6)
    with open(os.path.join(EV_DIR, "index.json"), "w", encoding="utf-8") as f:
        json.dump(index, f, ensure_ascii=False, indent=2)
    print(f"\n完成：{ok}/{len(SOURCES)} 条抓取成功，索引写入 data/evidence/index.json")


if __name__ == "__main__":
    main()
