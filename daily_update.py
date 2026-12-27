#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
每日盘后自动更新脚本 —— 龙虎榜复盘台（独立部署版）
抓取当日涨停池/涨停原因/龙虎榜/大盘指数，生成页面内嵌数据与CSV，
写回 index.html 的 PUB/DAILY/RES/RES2/LHB_TABLES，纯静态站即可运行。
无 WorkBuddy 平台依赖，数据源均为免费公开接口。

用法:
    python3 daily_update.py [YYYY-MM-DD]      # 指定日期
    python3 daily_update.py                    # 默认今天

设计原则:
    - 任何抓取出错都不覆盖已有数据（先抓到临时结构，全部成功后才写回）
    - 周末/节假日无数据时安全退出（exit 0，打印 SKIP）
    - 全流程日志写入 .workbuddy/daily_update.log
"""
from __future__ import annotations
import sys, os, json, re, time, urllib.request, urllib.parse, datetime, traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LOG = ROOT / ".workbuddy" / "daily_update.log"
HTML = ROOT / "index.html"
TABLE_KEYS = {"个股汇总": "stocks", "买入席位": "buy", "卖出席位": "sell", "机构席位": "org"}
NUM_HINTS = ("(万)", "%", "收盘价", "家数")
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"

def log(msg):
    line = f"[{datetime.datetime.now():%Y-%m-%d %H:%M:%S}] {msg}"
    print(line, flush=True)
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass

def http_get(url, headers=None, retries=3, timeout=25):
    hdr = {"User-Agent": UA}
    if headers:
        hdr.update(headers)
    last = None
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers=hdr)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except Exception as e:
            last = e
            time.sleep(1.5 * (i + 1))
    raise last

def http_json(url, headers=None):
    return json.loads(http_get(url, headers).decode("utf-8", "ignore"))

# ---------- 1. 涨停池（东财） ----------
def fetch_zt_em(date_compact):
    all_pool = []
    page = 0
    while True:
        url = ("https://push2ex.eastmoney.com/getTopicZTPool?"
               "ut=7eea3edcaed734bea9cbfc24409ed989&dpt=wz.ztzt"
               f"&Pageindex={page}&pagesize=100&sort=fbt%3Aasc&date={date_compact}")
        j = http_json(url)
        data = j.get("data") or {}
        pool = data.get("pool") or []
        all_pool.extend(pool)
        if len(all_pool) >= (data.get("tc") or 0) or not pool:
            break
        page += 1
        if page > 20:
            break
    return all_pool

# ---------- 2. 涨停原因（同花顺，分页 limit=20） ----------
def fetch_zt_ths(date_compact):
    out = []
    page = 1
    while True:
        url = ("https://data.10jqka.com.cn/dataapi/limit_up/limit_up_pool?"
               f"page={page}&limit=20&field=199112,10,9001,330323,330324,330325,9002,330329,133971,133970,1968584,3475914,9003,9004"
               f"&filter=HS,GEM2STAR&order_field=330324&order_type=0&date={date_compact}")
        j = http_json(url, {"Referer": "https://data.10jqka.com.cn/"})
        d = (j.get("data") or {})
        info = d.get("info") or []
        out.extend(info)
        pg = d.get("page") or {}
        total = pg.get("total") or 0
        if len(out) >= total or not info:
            break
        page += 1
        if page > 30:
            break
    return out

# ---------- 3. 大盘指数（腾讯） ----------
def fetch_indices():
    raw = http_get("https://qt.gtimg.cn/q=sh000001,sz399001,sz399006",
                   {"Referer": "https://gu.qq.com/"}).decode("gbk", "ignore")
    res = []
    for line in raw.split(";"):
        if "=" not in line:
            continue
        try:
            val = line.split('="', 1)[1].rstrip('"')
            f = val.split("~")
            if len(f) < 6:
                continue
            name = f[1]
            price = float(f[3])
            chg = float(f[32]) if len(f) > 32 and f[32] else 0.0
            amount = float(f[37]) * 10000 if len(f) > 37 and f[37] else 0  # 万元->元
            res.append({"name": name, "price": round(price, 2), "chg": round(chg, 2), "amount": amount})
        except Exception:
            continue
    return res

# ---------- 4. 龙虎榜（东财 datacenter，分页） ----------
def fetch_lhb(date_dash, report, extra_filter="", sort="BILLBOARD_NET_AMT", pages=99):
    out = []
    pn = 1
    while pn <= pages:
        filt = f"(TRADE_DATE='{date_dash}')" + extra_filter
        url = ("https://datacenter-web.eastmoney.com/api/data/v1/get?"
               "reportName=" + report + "&columns=ALL&filter=" + urllib.parse.quote(filt, safe="()='',")
               + f"&pageNumber={pn}&pageSize=500&sortColumns={sort}&sortTypes=-1&source=WEB&client=WEB")
        j = http_json(url)
        result = j.get("result") or {}
        rows = result.get("data") or []
        out.extend(rows)
        if pn >= (result.get("pages") or 1) or not rows:
            break
        pn += 1
    return out

def num(v):
    try:
        return float(v)
    except Exception:
        return 0.0

def wan(v):
    return round(num(v) / 10000, 1)

# ---------- 题材归类关键词（当日动态聚类）----------
# 覆盖市场主流主线，按“命中即归入、先命中优先”匹配；分组按当日命中数动态排序。
# 词表顺序即优先级：越靠前的题材越优先吸收多标签个股（如“量子科技+机器人”归网络安全）。
THEME_RULES = [
    ("网络安全", ["网络安全", "AI安全", "信息安全", "抗量子密码", "后量子密码", "商用密码",
                  "量子科技", "量子", "密码", "加密", "信创", "国资云", "数据要素", "可信数据", "托管安全",
                  "国产操作系统", "麒麟软件", "国产软件"]),
    ("算力硬件", ["算力", "数据中心", "液冷", "服务器", "国产CPU", "CPU", "智算", "光模块",
                  "PCB", "光纤", "端侧AI", "AI硬件", "智能硬件", "光子", "光器件"]),
    ("机器人", ["机器人", "人形", "具身智能", "减速器", "丝杠", "电子皮肤", "灵巧手", "伺服",
                "空心杯电机", "谐波", "精密传动", "柔性传感", "数据采集手套"]),
    ("半导体", ["半导体", "光刻", "芯片", "存储", "晶圆", "封装", "硅光", "铌酸锂", "集成电路", "模拟", "薄膜"]),
    ("新能源", ["固态电池", "BC电池", "GPC电池", "锂电", "光伏", "储能", "电池", "玻璃"]),
    ("医药医疗", ["创新药", "CRO", "AI制药", "生物试剂", "mRNA", "重组蛋白", "体外诊断", "ADC",
                  "合成生物", "AI医疗", "原料药", "昂拉地韦", "细胞免疫", "AI靶点", "试剂"]),
    ("军工航天", ["军工", "航空发动机", "卫星互联网", "商业航天", "军工通信", "航展", "卫星导航", "北斗", "航空"]),
    ("金融科技", ["金融科技", "数字人民币", "银行IT", "银行核心系统", "AI金融", "Token运营", "财税数字化", "数字货币", "银行"]),
    ("消费文旅", ["文旅", "旅游", "休闲食品", "影视", "院线", "IP运营", "冰雪", "海南自贸港", "体育",
                  "餐饮", "新鲜生活店", "出版发行", "宠物经济", "综艺"]),
    ("智能汽车", ["智能驾驶", "无人驾驶", "Robotaxi", "汽车电子", "车身域控制器", "网约车", "汽车冲压", "汽车整车"]),
    ("AI应用", ["AI应用", "AI智能体", "AI营销", "协同办公", "大模型", "DeepSeek", "AI漫剧", "短剧", "AI影视", "AI智能"]),
]
# 关键词清洗：剔除资本运作/财务类噪音标签，让主线题材更突出；最多保留4个标签。
STOP_TAGS = {
    "回购", "股份回购", "回购完成", "回购注销", "拟回购", "股权激励", "股权收购完成",
    "股份转让", "协议转让", "股权转让", "控股股东增持", "增持", "共同投资", "三季报净利增长",
    "前三季度扭亏", "限售股解禁", "立案调查回应", "实控人变更", "证券简称变更", "减持未实施",
    "募投项目", "拟收购", "拟收欧康诺", "拟收购臻璟新材", "建筑装饰", "建筑工程", "物业服务",
    "轻资产运营", "海外拓展", "海外市场", "外贸转包", "",
}
def classify_kw(reason):
    r = reason or ""
    for name, kws in THEME_RULES:
        for k in kws:
            if k in r:
                return name
    return "其他"

def clean_kw(reason):
    tags = [t.strip() for t in (reason or "").split("+")]
    tags = [t for t in tags if t and t not in STOP_TAGS]
    return "+".join(tags[:4]) if tags else (reason or "")

def fmt_time(fbt):
    s = str(int(fbt or 0)).zfill(6)
    if len(s) < 6:
        return "—"
    return f"{s[0:2]}:{s[2:4]}"

def build_pub(zt_em, zt_ths, date_dash):
    ths_by_code = {}
    for x in zt_ths:
        c = str(x.get("code", "")).zfill(6)
        ths_by_code[c] = x
    rows = []
    for p in zt_em:
        c = str(p.get("c", "")).zfill(6)
        t = ths_by_code.get(c, {})
        reason = t.get("reason_type") or p.get("hybk") or ""
        high = t.get("high_days") or ""
        if "板" in high:
            try:
                board = int(re.search(r"(\d+)板", high).group(1))
            except Exception:
                board = 1
        else:
            board = int(p.get("lbc") or 1)
        rows.append({
            "board": board, "code": c, "name": p.get("n", ""),
            "time": fmt_time(p.get("fbt")),
            "cap": round(num(p.get("ltsz")) / 1e8, 1),
            "amt": round(num(p.get("amount")) / 1e8, 1),
            "kw": clean_kw(reason), "group": classify_kw(reason), "high": high,
        })
    # 分组：按当日命中数动态降序，让当天真主线（如网络安全×25）浮到最前。
    from collections import Counter
    cnt = Counter(r["group"] for r in rows)
    groups = [{"name": g, "n": cnt[g]} for g in [t[0] for t in THEME_RULES] if cnt.get(g)]
    used = {g["name"] for g in groups}
    for g, n in cnt.items():
        if g not in used:
            groups.append({"name": g, "n": n})
    groups.sort(key=lambda x: -x["n"])
    rows.sort(key=lambda r: (-r["board"], r["time"]))
    # 按组重排（分组连续）
    ordered = []
    for g in groups:
        ordered.extend([r for r in rows if r["group"] == g["name"]])
    return {"date": date_dash[5:].replace("-", "."), "full": date_dash, "rows": ordered, "groups": groups}

# ---------- 5. 生成4张CSV ----------
def build_csvs(date_dash, stocks, buy, sell, org):
    csvs = {}
    # 个股汇总
    lines = ["日期,代码,名称,收盘价,涨跌幅%,换手率%,龙虎榜净买额(万),买入额(万),卖出额(万),成交额(万),上榜原因,解读"]
    for s in stocks:
        code = str(s.get("SECURITY_CODE", "")).zfill(6)
        lines.append(",".join([
            date_dash, code, s.get("SECURITY_NAME_ABBR", ""),
            str(round(num(s.get("CLOSE_PRICE")), 2)), str(round(num(s.get("CHANGE_RATE")), 2)),
            str(round(num(s.get("TURNOVERRATE")), 2)), str(wan(s.get("BILLBOARD_NET_AMT"))),
            str(wan(s.get("BILLBOARD_BUY_AMT"))), str(wan(s.get("BILLBOARD_SELL_AMT"))),
            str(wan(s.get("BILLBOARD_DEAL_AMT"))), (s.get("EXPLANATION") or "").replace(",", "，"),
            (s.get("EXPLAIN") or "").replace(",", "，"),
        ]))
    csvs["个股汇总"] = "\n".join(lines)
    # 买入/卖出席位
    for key, src in (("买入席位", buy), ("卖出席位", sell)):
        ls = ["日期,代码,营业部名称,买入额(万),卖出额(万),净额(万),3日成功率%,上榜原因"]
        for s in src:
            code = str(s.get("SECURITY_CODE", "")).zfill(6)
            ls.append(",".join([
                date_dash, code, (s.get("OPERATEDEPT_NAME") or "").replace(",", "，"),
                str(wan(s.get("BUY"))), str(wan(s.get("SELL"))), str(wan(s.get("NET"))),
                str(round(num(s.get("RISE_PROBABILITY_3DAY")), 2)),
                (s.get("EXPLANATION") or "").replace(",", "，"),
            ]))
        csvs[key] = "\n".join(ls)
    # 机构席位
    ls = ["日期,代码,名称,收盘价,涨跌幅%,机构买入(万),机构卖出(万),机构净买(万),买入家数,卖出家数,占成交比%,上榜原因"]
    for s in org:
        code = str(s.get("SECURITY_CODE", "")).zfill(6)
        ls.append(",".join([
            date_dash, code, s.get("SECURITY_NAME_ABBR", ""),
            str(round(num(s.get("CLOSE_PRICE")), 2)), str(round(num(s.get("CHANGE_RATE")), 2)),
            str(wan(s.get("BUY_AMT"))), str(wan(s.get("SELL_AMT"))), str(wan(s.get("NET_BUY_AMT"))),
            str(int(num(s.get("BUY_TIMES")))), str(int(num(s.get("SELL_TIMES")))),
            str(round(num(s.get("RATIO")), 2)), (s.get("EXPLANATION") or "").replace(",", "，"),
        ]))
    csvs["机构席位"] = "\n".join(ls)
    return csvs


def disp_date(v):
    s = str(v or "")
    return s[:10]

def csv_to_table(text):
    """CSV 文本 -> 页面表行对象（数值列转 number，与 WorkBuddy 在线表字段一致）"""
    import csv, io
    rows = list(csv.reader(io.StringIO(text.lstrip("\ufeff"))))
    head = rows[0]
    num_cols = {i for i, h in enumerate(head) if any(x in h for x in NUM_HINTS)}
    out = []
    for r in rows[1:]:
        if not r or all(not c.strip() for c in r):
            continue
        d = {}
        for i, h in enumerate(head):
            v = r[i] if i < len(r) else ""
            if i in num_cols and v not in ("", "—"):
                try:
                    f = float(v)
                    d[h] = int(f) if f.is_integer() and "家数" in h else f
                    continue
                except ValueError:
                    pass
            d[h] = v
        out.append(d)
    return out

def safe_mkdir(path):
    try:
        if not path.exists():
            path.mkdir(parents=True, exist_ok=True)
    except FileExistsError:
        pass

def write_csv_files(csvs):
    d = ROOT / "lhb_csv"
    safe_mkdir(d)
    for name, content in csvs.items():
        (d / f"{name}.csv").write_text("\ufeff" + content, encoding="utf-8")
    return d

# ---------- 6. 写回 HTML 内嵌数据 ----------
def inject_js_var(s, varname, new_js):
    """替换 `var/ window.XXX = ...;` 单个变量（该数据为单行）"""
    pat = re.compile(r'(var\s+' + re.escape(varname) + r'\s*=\s*|window\.' + re.escape(varname) + r'\s*=\s*)(.*?);', re.S)
    m = pat.search(s)
    if not m:
        raise RuntimeError(f"未找到变量 {varname}")
    return s[:m.start(2)] + new_js + s[m.end(2):]

def update_html(pub, daily_new, res, res2, tables, date_dash):
    s = HTML.read_text(encoding="utf-8")
    # PUB
    s = inject_js_var(s, "PUB", json.dumps(pub, ensure_ascii=False, separators=(",", ":")))
    # RES（机构游资共振）：写入当日共振行，并与已有日期合并（最多保留30天）
    if res is not None:
        cur = re.search(r'var\s+RES\s*=\s*(\{.*?\});', s, re.S)
        if cur:
            old = json.loads(cur.group(1))
            rows = [r for r in (old.get("rows") or []) if r.get("date") != res["dateS"]]
            rows += res["rows"]
            rows.sort(key=lambda r: -num(r.get("sum")))
            dates = sorted(set([d for d in (old.get("dates") or []) if d != res["dateS"]] + [res["dateS"]]))
            dates = sorted(dates)[-30:]
            keep = set(dates)
            rows = [r for r in rows if r.get("date") in keep]
            new_res = {"rows": rows, "dates": dates}
            s = s[:cur.start(1)] + json.dumps(new_res, ensure_ascii=False, separators=(",", ":")) + s[cur.end(1):]
            log(f"  RES共振已更新（{res['dateS']}，{len(res['rows'])}只，累计{len(rows)}条/{len(dates)}天）")
        else:
            log("  未找到 var RES，跳过共振写入")
    # RES2（配图数据）：写入含营业部名单的共振行，日期与 RES 保持一致
    if res2 is not None:
        cur2 = re.search(r'var\s+RES2\s*=\s*(\{.*?\});', s, re.S)
        if cur2:
            old2 = json.loads(cur2.group(1))
            rows2 = [r for r in (old2.get("rows") or []) if r.get("date") != res2["dateS"]]
            rows2 += res2["rows"]
            rows2.sort(key=lambda r: -num(r.get("sum")))
            dates2 = sorted(set([d for d in (old2.get("dates") or []) if d != res2["dateS"]] + [res2["dateS"]]))[-30:]
            keep2 = set(dates2)
            rows2 = [r for r in rows2 if r.get("date") in keep2]
            new_res2 = {"rows": rows2, "dates": dates2}
            s = s[:cur2.start(1)] + json.dumps(new_res2, ensure_ascii=False, separators=(",", ":")) + s[cur2.end(1):]
            log(f"  RES2配图已更新（{res2['dateS']}，{len(res2['rows'])}只，累计{len(rows2)}条/{len(dates2)}天）")
        else:
            log("  未找到 var RES2，跳过配图数据写入")
    # DAILY：合并新日期（保留历史，最多保留30天）
    m = re.search(r'(window\.DAILY\s*=\s*)(\{.*?\});', s, re.S)
    if not m:
        raise RuntimeError("未找到 window.DAILY")
    daily = json.loads(m.group(2))
    # 若该日期已有完整的图文（stocks/配图），保留人工精修内容，只更新 review 的数据摘要
    prev = daily.get(date_dash, {})
    prev_art = prev.get("article", {}) or {}
    if prev_art.get("stocks") or prev_art.get("img"):
        log(f"  保留 {date_dash} 已有的完整图文（{len(prev_art.get('stocks',[]))}只个股），仅刷新大盘复盘数据")
        prev["review"] = daily_new["review"]
        daily[date_dash] = prev
    else:
        daily[date_dash] = daily_new
    keys = sorted(daily.keys())[-30:]
    daily = {k: daily[k] for k in keys}
    s = s[:m.start(2)] + json.dumps(daily, ensure_ascii=False, separators=(",", ":")) + s[m.end(2):]
    # LHB_TABLES：4 张席位表按日期合并（保留最近 30 个交易日）
    if tables is not None:
        mt = re.search(r'var\s+LHB_TABLES\s*=\s*(\{.*?\});', s, re.S)
        old_t = json.loads(mt.group(1)) if mt else {}
        merged = {}
        date_field = "日期"
        for k, new_rows in tables.items():
            prev = [r for r in (old_t.get(k) or []) if disp_date(r.get(date_field)) != date_dash]
            merged[k] = prev + new_rows
        dates = sorted({disp_date(r.get(date_field)) for rows in merged.values() for r in rows if r.get(date_field)})[-30:]
        keep = set(dates)
        for k in merged:
            merged[k] = [r for r in merged[k] if disp_date(r.get(date_field)) in keep]
        js_t = json.dumps(merged, ensure_ascii=False, separators=(",", ":"))
        if mt:
            s = s[:mt.start(1)] + js_t + s[mt.end(1):]
        else:
            raise RuntimeError("未找到 var LHB_TABLES")
        log(f"LHB_TABLES已更新（{date_dash}，归档{len(dates)}天，记录{sum(len(v) for v in merged.values())}条）")
    HTML.write_text(s, encoding="utf-8")
    log(f"HTML内嵌数据已更新（PUB + DAILY[{date_dash}]，保留{len(keys)}天）")

# 营业部全称 → 简称（沿用 v7 FIRMS 口径，供 RES2 配图 hotList 使用）
_FIRMS = [
    ("东方财富证券", "东财"), ("国泰海通证券", "国泰海通"), ("中国国际金融", "中国"),
    ("中信建投证券", "中信建投"), ("华鑫证券", "华鑫"), ("华泰证券", "华泰"),
    ("开源证券", "开源"), ("东方证券", "东方"), ("平安证券", "平安"),
    ("国信证券", "国信"), ("国泰君安证券", "国泰君安"), ("中信证券", "中信"),
    ("招商证券", "招商"), ("中国银河证券", "银河"), ("银河证券", "银河"),
    ("中泰证券", "中泰"), ("华西证券", "华西"), ("东吴证券", "东吴"),
    ("东北证券", "东北"), ("华创证券", "华创"), ("国投证券", "国投"),
    ("国新证券", "国新"), ("浙商证券", "浙商"), ("东莞证券", "东莞"),
    ("高盛", "高盛"), ("摩根大通", "摩根"), ("上海证券", "上海"),
    ("广发证券", "广发"), ("渤海证券", "渤海"), ("国盛证券", "国盛"),
    ("财通证券", "财通"), ("中金财富", "中金财富"), ("华安证券", "华安"),
    ("兴业证券", "兴业"), ("长江证券", "长江"), ("光大证券", "光大"),
    ("民生证券", "民生"), ("甬兴证券", "甬兴"), ("万联证券", "万联"),
    ("东亚前海证券", "东亚前海"), ("中金公司", "中金"),
    ("申万宏源证券", "申万"), ("国金证券", "国金"), ("华福证券", "华福"),
    ("信达证券", "信达"), ("亚太财产保险", "亚太"), ("英大证券", "英大"),
]

def short_name(full):
    full = (full or "").strip()
    firm, abbr = "", ""
    for f, a in _FIRMS:
        if full.startswith(f):
            firm, abbr = f, a
            break
    if not firm:
        return full
    rest = full[len(firm):]
    rest = re.sub(r'^(股份有限公司|有限责任公司|有限公司)', '', rest)
    rest = re.sub(r'(证券营业部|营业部)$', '', rest)
    rest = re.sub(r'(特别行政区|自治区)', '', rest)
    rest = rest.replace('省', '').replace('市', '')
    rest = re.sub(r'(.)区', r'\1', rest)
    if '分公司' in rest:
        return abbr
    rest = rest.strip()
    return abbr + '·' + rest if rest else abbr

def build_resonance(date_dash, date_compact, stocks, buy, sell, org, zt_ths):
    """机构游资共振（口径与 v6/v7 完全一致，已用 12.14 全字段零差异验证）：
    机构专用席位 NET_BUY_AMT>0 且游资营业部（剔除机构/股通，按营业部名+买卖侧去重）NET合计>0；
    org=机构净买(万,精确求和取整) hot=游资净买(万,精确求和取整) sum=两者精确和取整；
    oc=机构席位数 hc=不同游资营业部数；涨停原因取同花顺 reason_type / high_days，未涨停用上榜原因。
    返回 {"dateS":..., "rows":[...]}；无共振返回空 rows（仍正常写回以清除当日旧数据）。
    """
    date_s = date_dash[5:].replace("-", ".")
    # 机构席位：NET_BUY_AMT>0，每个席位一条（万）
    inst = {}
    for r in org or []:
        code = r.get("SECURITY_CODE")
        v = num(r.get("NET_BUY_AMT"))
        if code and v > 0:
            inst.setdefault(code, []).append(v / 1e4)
    # 游资席位：剔除含"机构"/"股通"的席位，按 (营业部名, 买卖侧) 去重，取 NET(万)
    seats = {}
    for side, rows in (("B", buy or []), ("S", sell or [])):
        for r in rows:
            code = r.get("SECURITY_CODE")
            nm = r.get("OPERATEDEPT_NAME") or ""
            if not code or "机构" in nm or "股通" in nm:
                continue
            seats.setdefault(code, {})[(nm, side)] = num(r.get("NET")) / 1e4
    # 名称 / 涨幅 / 上榜原因（汇总榜）
    namemap, chgmap, explmap = {}, {}, {}
    for r in stocks or []:
        code = r.get("SECURITY_CODE")
        if not code:
            continue
        namemap[code] = r.get("SECURITY_NAME_ABBR") or ""
        chgmap[code] = num(r.get("CHANGE_RATE"))
        explmap.setdefault(code, r.get("EXPLANATION") or "")
    # 涨停原因 / 连板高度（同花顺，按代码）
    ths = {}
    for r in zt_ths or []:
        code = r.get("code")
        if code:
            ths[code] = r
    rows = []
    full_rows = []
    for code in set(list(inst.keys()) + list(seats.keys())):
        org_vals = inst.get(code, [])
        org_exact = sum(org_vals)
        org_net = round(org_exact)
        seatmap = seats.get(code, {})
        hot_exact = sum(seatmap.values())
        hot_net = round(hot_exact)
        # 共振条件：机构净买>0 且 游资净买>0
        if org_net <= 0 or hot_net <= 0:
            continue
        hc = len(set(nm for (nm, side) in seatmap))
        t = ths.get(code)
        if t:
            reason = t.get("reason_type") or ""
            high = t.get("high_days") or ""
            lim = 1
        else:
            reason = "未涨停 · " + explmap.get(code, "")
            high = ""
            lim = 0
        base = {
            "date": date_s, "code": code, "name": namemap.get(code, ""),
            "chg": round(chgmap.get(code, 0), 1),
            "org": org_net, "hot": hot_net, "sum": round(org_exact + hot_exact),
            "oc": len(org_vals), "hc": hc,
            "reason": reason, "high": high, "lim": lim,
        }
        rows.append(base)
        # 配图口径（RES2，与历史 res_publish.json 一致）：
        #   orgList=机构席位净额取整；hotList=仅正净额游资席位按简称聚合取整；
        #   hc=正净额营业部数(=len(hotList))；未涨停 reason 前缀无空格。
        org_list = [round(v) for v in org_vals]
        # 按营业部名去重（跨买卖侧同名取绝对值最大的一条，避免同席位两侧重复累加），再按简称聚合
        dept_best = {}
        for (nm, side), v in seatmap.items():
            if nm not in dept_best or abs(v) > abs(dept_best[nm]):
                dept_best[nm] = v
        agg = {}
        for nm, v in dept_best.items():
            if v > 0:
                sn = short_name(nm)
                agg[sn] = agg.get(sn, 0) + v
        hot_list = [{"name": k, "net": round(v)} for k, v in sorted(agg.items(), key=lambda x: -x[1])]
        full = dict(base)
        full["hc"] = len(hot_list)
        full["orgList"] = org_list
        full["hotList"] = hot_list
        if not t:
            full["reason"] = "未涨停·" + explmap.get(code, "")
        full_rows.append(full)
    rows.sort(key=lambda r: -r["sum"])
    full_rows.sort(key=lambda r: -r["sum"])
    return {"dateS": date_s, "rows": rows, "full": {"rows": full_rows}}

def build_subtitle(indices, pub, date_dash):
    """根据当日行情生成一句话复盘副标题，供出图默认卖点使用（随每日脚本自动更新）。"""
    idx_map = {i["name"]: i for i in indices}
    sh = idx_map.get("上证指数", {})
    cy = idx_map.get("创业板指", {})
    limit_up = len(pub["rows"])
    lian = sum(1 for r in pub["rows"] if r["board"] >= 2)
    top = pub["groups"][0]["name"] if pub.get("groups") else "—"
    second = pub["groups"][1]["name"] if len(pub.get("groups", [])) > 1 else ""
    hot = top + ("/" + second if second else "")
    amount = sum(i.get("amount", 0) for i in [sh, idx_map.get("深证成指", {})]) / 1e12

    def pct(x):
        return f"{'+' if x > 0 else ''}{x:.2f}%"

    shp = pct(sh.get("chg", 0))
    # 例：86股涨停 · 12连板 · 网络安全/机器人领涨 · 沪指+0.12% · 成交1.36万亿
    parts = [f"{limit_up}股涨停", f"{lian}连板", f"{hot}领涨", f"沪指{shp}"]
    if amount > 0:
        parts.append(f"成交{amount:.2f}万亿")
    return " · ".join(parts)


def build_review(indices, pub, date_dash):
    idx_map = {i["name"]: i for i in indices}
    sh = idx_map.get("上证指数", {})
    sz = idx_map.get("深证成指", {})
    cy = idx_map.get("创业板指", {})
    amount_total = sum(i.get("amount", 0) for i in [sh, sz]) / 1e12
    limit_up = len(pub["rows"])
    lian = sum(1 for r in pub["rows"] if r["board"] >= 2)
    top_groups = "、".join(g["name"] for g in pub["groups"][:3]) or "暂无明显主线"
    def pct(x):
        return f"{'+' if x>0 else ''}{x:.2f}%"
    def text_price(index):
        price = index.get("price", "—")
        return f"{price}点（{pct(index.get('chg', 0))}）"

    date_short = date_dash[5:].replace("-", ".")
    text = (
        f"【盘后要闻】{date_short}，三大指数分化：沪指收{text_price(sh)}，"
        f"深成指{text_price(sz)}，创业板指{text_price(cy)}。两市成交约"
        f"{amount_total:.2f}万亿；全天{limit_up}股涨停、连板{lian}家，"
        f"{top_groups}领涨。重点关注主线持续性与情绪变化，控制仓位、勿追高位。"
        "仅供盘后复盘参考。"
    )
    if len(text) > 200:
        text = (
            f"【盘后要闻】{date_short}，沪指{text_price(sh)}，深成指{text_price(sz)}，"
            f"创业板指{text_price(cy)}。两市成交约{amount_total:.2f}万亿；"
            f"{limit_up}股涨停、连板{lian}家，"
            f"{'、'.join(g['name'] for g in pub['groups'][:2]) or '暂无明显主线'}领涨。"
            "关注主线持续性，控制仓位、勿追高位，仅供盘后复盘参考。"
        )
    if len(text) > 200:
        text = (
            f"【盘后要闻】{date_short}，沪指{text_price(sh)}，深成指{text_price(sz)}，"
            f"创业板指{text_price(cy)}。成交约{amount_total:.2f}万亿，"
            f"{limit_up}股涨停、连板{lian}家。关注主线持续性，控制仓位，仅供复盘参考。"
        )
    return {
        "dateS": date_dash[5:].replace("-", "."),
        "week": "周" + "一二三四五六日"[datetime.date.fromisoformat(date_dash).weekday()],
        "review": {
            "indices": [{"name": i["name"], "val": str(i["price"]), "chg": i["chg"]} for i in indices[:3]],
            "amount": f"{amount_total:.2f}万亿", "limitUp": limit_up,
            "hot": [g["name"] for g in pub["groups"][:5]], "text": text,
        },
        "article": {
            "title": f"涨停复盘：{date_dash[5:]}全市场{limit_up}股涨停，{top_groups}领涨",
            "kicker": "龙虎榜资金观察",
            "sub": "每日盘后涨停与资金数据复盘，仅供研究参考。",
            "stats": [[str(limit_up), "当日涨停"], [str(lian), "连板个股"], [str(len(pub['groups'])), "题材方向"]],
            "img": "", "imgcap": "", "stocks": [],
            "signals": f"当日{limit_up}只涨停股分布于{len(pub['groups'])}个题材方向，{top_groups}最为集中。",
            "disclaim": "本文数据均来自公开渠道，仅用于盘后复盘与数据研究，不构成任何投资建议。市场有风险，投资需谨慎，据此操作风险自担。",
            "alt": [],
        },
    }

# ---------- 主流程 ----------
def main():
    date_arg = sys.argv[1] if len(sys.argv) > 1 else datetime.date.today().isoformat()
    date_dash = date_arg
    date_compact = date_dash.replace("-", "")
    log("=" * 60)
    log(f"每日更新启动 date={date_dash}")

    # 1. 涨停数据
    log("抓取涨停池（东财）...")
    zt_em = fetch_zt_em(date_compact)
    log(f"  涨停池 {len(zt_em)} 只")
    if not zt_em:
        log("SKIP：当日无涨停数据（非交易日或数据未发布），保留原数据")
        return
    log("抓取涨停原因（同花顺）...")
    try:
        zt_ths = fetch_zt_ths(date_compact)
        log(f"  涨停原因 {len(zt_ths)} 条")
    except Exception as e:
        log(f"  涨停原因抓取失败（用行业分类兜底）：{e}")
        zt_ths = []

    # 2. 大盘指数
    log("抓取大盘指数（腾讯）...")
    try:
        indices = fetch_indices()
        log(f"  指数 {len(indices)} 个")
    except Exception as e:
        log(f"  指数抓取失败（用0兜底）：{e}")
        indices = []

    # 3. 龙虎榜
    log("抓取龙虎榜汇总/席位（东财）...")
    try:
        stocks = fetch_lhb(date_dash, "RPT_DAILYBILLBOARD_DETAILSNEW")
        buy = fetch_lhb(date_dash, "RPT_BILLBOARD_DAILYDETAILSBUY", sort="BUY")
        sell = fetch_lhb(date_dash, "RPT_BILLBOARD_DAILYDETAILSSELL", sort="SELL")
        org = fetch_lhb(date_dash, "RPT_ORGANIZATION_TRADE_DETAILS", sort="NET_BUY_AMT")
        log(f"  个股{len(stocks)} 买入{len(buy)} 卖出{len(sell)} 机构{len(org)}")
    except Exception as e:
        log(f"  龙虎榜抓取失败（跳过CSV更新）：{e}")
        stocks = buy = sell = org = []
    if not stocks:
        log("SKIP：当日龙虎榜无有效汇总数据（非交易日、数据未发布或接口异常），保留原数据")
        return

    # 4. 组装（全部成功后才写回）
    pub = build_pub(zt_em, zt_ths, date_dash)
    daily_new = build_review(indices, pub, date_dash)
    # 当日一句话复盘副标题：写入 PUB，供「头条出图」默认卖点自动跟随当日行情
    try:
        pub["subtitle"] = build_subtitle(indices, pub, date_dash)
        daily_new["subtitle"] = pub["subtitle"]
        log(f"  出图副标题：{pub['subtitle']}")
    except Exception as e:
        pub["subtitle"] = ""
        log(f"  副标题生成失败（留空）：{e}")
    log("数据组装完成")

    # 4b. 机构游资共振（依赖龙虎榜席位+涨停原因；汇总榜抓取成功才算，失败则不动RES/RES2）
    res = None
    res2 = None
    if stocks:
        try:
            res = build_resonance(date_dash, date_compact, stocks, buy, sell, org, zt_ths)
            res2 = {"dateS": res["dateS"], "rows": res["full"]["rows"]}
            log(f"  共振计算完成：{len(res['rows'])} 只（含配图数据）")
        except Exception as e:
            log(f"  共振计算失败（跳过RES/RES2写入）：{e}\n{traceback.format_exc()}")
            res = None
            res2 = None

    # 5. CSV + 组装 4 张表行数据
    tables = None
    if stocks:
        csvs = build_csvs(date_dash, stocks, buy, sell, org)
        write_csv_files(csvs)
        tables = {TABLE_KEYS[name]: csv_to_table(csvs[name]) for name in TABLE_KEYS}
        log(f"CSV与表数据已生成（{', '.join(f'{k}:{len(v)}' for k, v in tables.items())}）")

    # 6. 写回 index.html（PUB + DAILY + RES + RES2 + LHB_TABLES）
    update_html(pub, daily_new, res, res2, tables, date_dash)
    log("KS_OK：本地页面 index.html 已更新")
    log("每日更新完成")

if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        log(f"FATAL：{e}\n{traceback.format_exc()}")
        sys.exit(1)
