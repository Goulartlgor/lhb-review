#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成 12.15 头条图文：① 共振配图长图 ② 全新样式的正文HTML（内嵌配图）③ 成品长图截图。
用法: python3 build_toutiao.py [YYYY-MM-DD]
"""
import sys, json, base64, re, subprocess, datetime
from pathlib import Path
from PIL import Image

ROOT = Path(__file__).resolve().parent
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"

def esc(s):
    return (str(s).replace('&','&amp;').replace('<','&lt;').replace('>','&gt;')
            .replace('"','&quot;'))

def wan(v):
    """万元 → 人类可读：>=10000 显示 x.xx亿"""
    try: v = float(v)
    except: return str(v)
    if abs(v) >= 10000:
        return f"{v/10000:.2f}亿"
    return f"{int(round(v))}万"

def cls_chg(v):
    return 'up' if v > 0 else ('down' if v < 0 else 'flat')

def sign(v):
    return ('+' if v > 0 else '') + str(v)

def build_chart_html(data, title, date_s):
    rows = data['rows']
    cards = []
    for i, r in enumerate(rows, 1):
        hot_list = ' / '.join(f"{esc(h['name'])} +{wan(h['net'])}" for h in r.get('hotList', []))
        if not hot_list:
            hot_list = '—'
        reason = esc(r['reason'])
        high = f"<span class='hi'>{esc(r['high'])}</span>" if r.get('high') else ''
        ccls = cls_chg(r['chg'])
        cards.append(f"""
    <div class="card">
      <div class="bar {ccls}"></div>
      <div class="cbody">
        <div class="row1">
          <span class="code">{esc(r['code'])}</span>
          <span class="name">{esc(r['name'])}</span>
          <span class="chg {ccls}">{sign(r['chg'])}%</span>
          <span class="spacer"></span>
          <span class="sumbadge"><span class="lbl">机构+游资 共振净买</span><span class="val">+{wan(r['sum'])}</span></span>
        </div>
        <div class="row2"><span class="rlabel">题材/原因</span><span class="reason">{reason}</span>{high}</div>
        <div class="flowbar">
          <span class="fk">机构净买</span><span class="orgv">+{wan(r['org'])}</span>
          <span class="op">+</span>
          <span class="fk">游资净买</span><span class="hotv">+{wan(r['hot'])}</span>
        </div>
        <div class="seats"><span class="rlabel">买入席位</span><span class="names">{hot_list}</span></div>
      </div>
    </div>""")
    n_lim = sum(1 for r in rows if r.get('lim'))
    return f"""<!DOCTYPE html><html lang="zh-CN"><head><meta charset="UTF-8">
<style>
  *{{box-sizing:border-box;margin:0;padding:0}}
  body{{width:1080px;background:#eef1f6;font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Hiragino Sans GB","Microsoft YaHei","Noto Sans CJK SC",sans-serif;
       font-style:normal;-webkit-font-smoothing:antialiased;color:#1f2733}}
  *{{font-style:normal}}
  .head{{height:132px;background:
        linear-gradient(rgba(45,230,255,.10) 1px,transparent 1px),
        linear-gradient(90deg,rgba(45,230,255,.10) 1px,transparent 1px),
        linear-gradient(120deg,#07182f 0%,#12365f 58%,#0a8299 100%);
        background-size:28px 28px,28px 28px,100% 100%;
        color:#fff;padding:30px 40px;position:relative;overflow:hidden}}
  .head:after{{content:"";position:absolute;right:-40px;top:-60px;width:260px;height:260px;
        background:radial-gradient(circle,rgba(255,255,255,.16),transparent 70%)}}
  .head h1{{font-size:40px;font-weight:800;letter-spacing:1px;line-height:1.2}}
  .head .sub{{margin-top:12px;font-size:19px;color:#ffe08a;font-weight:600}}
  .head .badge{{position:absolute;right:40px;bottom:24px;background:rgba(255,255,255,.16);
        border:1px solid rgba(255,255,255,.3);border-radius:22px;padding:8px 18px;font-size:16px}}
  .wrap{{padding:22px 26px}}
  .card{{display:flex;background:#fff;border:1px solid #dfe5ef;border-radius:12px;
        margin-bottom:6px;overflow:hidden;box-shadow:0 2px 10px rgba(20,40,80,.05)}}
  .bar{{width:7px;flex-shrink:0}}
  .bar.up{{background:#d32f2f}} .bar.down{{background:#2e9e5b}} .bar.flat{{background:#8a94a6}}
  .cbody{{flex:1;padding:10px 20px}}
  .row1{{display:flex;align-items:baseline;gap:12px}}
  .code{{font-family:Arial,sans-serif;font-size:16px;color:#8893a6;font-weight:600;letter-spacing:.5px}}
  .name{{font-size:25px;font-weight:800;color:#16202e}}
  .chg{{font-size:18px;font-weight:800}}
  .chg.up{{color:#d32f2f}} .chg.down{{color:#2e9e5b}} .chg.flat{{color:#8a94a6}}
  .spacer{{flex:1}}
  /* 醒目徽章：机构+游资共振净买 */
  .sumbadge{{background:linear-gradient(135deg,#fff1f0,#ffe1de);border:1.5px solid #f3b5b0;
        border-radius:10px;padding:5px 16px;text-align:center;min-width:168px;flex-shrink:0}}
  .sumbadge .lbl{{display:block;font-size:12px;font-weight:600;color:#b64a42;line-height:1.3}}
  .sumbadge .val{{display:block;font-size:27px;font-weight:800;color:#c62828;line-height:1.2}}
  .row2{{display:flex;align-items:baseline;gap:12px;margin-top:5px;font-size:18px}}
  .rlabel{{color:#94a0b3;font-size:16px;flex-shrink:0;width:78px;text-align:right}}
  .reason{{color:#c62828;font-weight:600;flex:1}}
  .hi{{background:#fff2e8;color:#e07b1a;border:1px solid #ffd9b0;border-radius:5px;
       padding:1px 9px;font-size:14px;font-weight:700;white-space:nowrap}}
  /* 资金分解条 */
  .flowbar{{display:flex;align-items:baseline;gap:12px;flex-wrap:wrap;background:#f7f9fc;
       border-radius:7px;padding:7px 14px;margin-top:5px;font-size:18px}}
  .flowbar .fk{{color:#33415c;font-weight:600;font-size:17px}}
  .flowbar .orgv{{color:#1565c0;font-weight:800}} .flowbar .hotv{{color:#c62828;font-weight:800}}
  .flowbar .op{{color:#9aa5b5}}
  .seats{{display:flex;align-items:baseline;gap:12px;margin-top:4px;font-size:15px}}
  .seats .names{{color:#374151;flex:1;line-height:1.5}}
  .foot{{background:#e2e8f2;padding:18px 40px;text-align:center;color:#5a6472;font-size:15px;line-height:1.7}}
  .foot .t{{color:#8893a6;font-size:13px}}
</style></head><body>
  <div class="head">
    <h1>{esc(title)}</h1>
    <div class="sub">机构 + 游资 同时净买入 · 共 {len(rows)} 只（其中涨停 {n_lim} 只）</div>
    <div class="badge">{esc(date_s)} 龙虎榜复盘</div>
  </div>
  <div class="wrap">{''.join(cards)}</div>
  <div class="foot">
    机构净买=机构专用席位净额合计（同股多席位已合并）；游资净买=活跃营业部净额合计（买入减卖出，已剔除机构专用与沪深股通）<br>
    游资净买含卖出榜净流出，故与上方"买入席位"金额之和可能不同 · 单位：万元/亿元<br>
    <span class="t">数据来源：东方财富龙虎榜 · 涨停原因：同花顺 · 仅供复盘研究，不构成投资建议</span>
  </div>
</body></html>"""

def build_article_html(data, date_full, date_cn, chart_b64, title, sub, stats, signal_paras, alt_titles):
    rows = data['rows']
    # 逐股点评正文
    stocks = []
    for i, r in enumerate(rows, 1):
        ccls = cls_chg(r['chg'])
        high = f"<span class='tag'>{esc(r['high'])}</span>" if r.get('high') else (f"<span class='tag gray'>{esc('北交所') if r['code'].startswith('92') else '未涨停'}</span>" if not r.get('lim') else '')
        theme_label = '涨停题材' if r.get('lim') else '上榜原因'
        org_txt = f"机构专用 <b>{r['oc']}家</b>净买 <b>+{wan(r['org'])}</b>"
        hot_top = r['hotList'][0] if r['hotList'] else None
        hot_txt = f"游资 <b>{len(r['hotList'])}席</b>净买 <b>+{wan(r['hot'])}</b>"
        top_txt = f"，其中{esc(hot_top['name'])}净买 +{wan(hot_top['net'])}" if hot_top else ''
        desc = (f"{org_txt}，{hot_txt}{top_txt}，合计净买入 <b>+{wan(r['sum'])}</b>。"
                + (f"{r['high']}高位，" if r.get('high') and '板' in str(r.get('high')) else '')
                + "机构与游资形成资金合力，值得跟踪其题材持续性。")
        stocks.append(f"""
    <div class="stock">
      <div class="stock-hd">
        <span class="idx">{i}</span>
        <span class="nm">{esc(r['name'])}<small>{esc(r['code'])}</small></span>
        <span class="chg {ccls}">{sign(r['chg'])}%</span>
        {high}
      </div>
      <div class="theme"><span class="tlabel">{theme_label}</span>{esc(r['reason'])}</div>
      <p>{desc}</p>
    </div>""")
    stat_html = ''.join(f"<div class='stat'><div class='num'>{v}<small>{u}</small></div><div class='lbl'>{esc(l)}</div></div>" for v,u,l in stats)
    sig_html = ''.join(f"<p class='body'>{p}</p>" for p in signal_paras)
    alt_html = '<br>'.join(f"{i+1}. {esc(t)}" for i,t in enumerate(alt_titles))
    return f"""<!DOCTYPE html><html lang="zh-CN"><head><meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>机构游资共振 · 头条图文 {date_cn}</title>
<style>
  *{{box-sizing:border-box;margin:0;padding:0}}
  body{{background:#eceef2;font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Hiragino Sans GB","Microsoft YaHei","Noto Sans CJK SC",sans-serif;
       color:#1a1a1a;font-style:normal;-webkit-font-smoothing:antialiased}}
  *{{font-style:normal}}
  .toolbar{{position:sticky;top:0;z-index:20;background:rgba(255,255,255,.96);backdrop-filter:blur(8px);
       border-bottom:1px solid #e5e5e5;padding:10px 16px;display:flex;gap:10px;align-items:center;justify-content:center;
       box-shadow:0 2px 12px rgba(0,0,0,.04)}}
  .toolbar button{{border:none;border-radius:20px;padding:9px 20px;font-size:14px;font-weight:600;cursor:pointer;transition:.2s}}
  .btn-primary{{background:#d9342b;color:#fff}} .btn-primary:hover{{background:#bf2a22}}
  .btn-ghost{{background:#f2f2f2;color:#333}} .btn-ghost:hover{{background:#e6e6e6}}
  .tip{{font-size:12px;color:#999}}
  .paper{{width:1080px;max-width:100%;margin:24px auto;background:#fff;box-shadow:0 6px 30px rgba(0,0,0,.08)}}
  .hero{{background:
       linear-gradient(rgba(45,230,255,.08) 1px,transparent 1px),
       linear-gradient(90deg,rgba(45,230,255,.08) 1px,transparent 1px),
       linear-gradient(120deg,#07182f,#12365f 72%,#08758a);
       background-size:32px 32px,32px 32px,100% 100%;
       padding:44px 64px 38px;color:#fff}}
  .kicker{{display:inline-block;font-size:13px;letter-spacing:2px;color:#ffe08a;font-weight:700;
       border-left:3px solid #ffe08a;padding-left:10px;margin-bottom:16px}}
  h1{{font-size:40px;line-height:1.42;font-weight:800;letter-spacing:.3px;color:#fff;margin-bottom:18px}}
  .sub{{font-size:19px;color:#d9e4f7;line-height:1.75}}
  .meta{{font-size:13px;color:#fff;opacity:.8;margin-top:18px;padding-top:14px;border-top:1px solid rgba(255,255,255,.2);
       display:flex;gap:18px;flex-wrap:wrap}}
  .article{{padding:48px 64px 44px}}
  .lead{{background:linear-gradient(135deg,#fdf4f3,#fff);border-left:4px solid #d9342b;padding:18px 20px;
       font-size:16px;line-height:1.9;color:#444;margin-bottom:24px;border-radius:0 8px 8px 0}}
  .lead b{{color:#d9342b}}
  .stats{{display:flex;gap:12px;margin-bottom:26px}}
  .stat{{flex:1;background:linear-gradient(160deg,#fff,#fafbfd);border:1px solid #eef1f6;border-radius:12px;
       padding:18px 8px;text-align:center;box-shadow:0 3px 12px rgba(20,40,80,.04)}}
  .stat .num{{font-size:30px;font-weight:800;color:#d9342b;line-height:1.1}}
  .stat .num small{{font-size:14px}}
  .stat .lbl{{font-size:12px;color:#94a0b3;margin-top:8px}}
  h2{{font-size:21px;font-weight:800;color:#141414;margin:34px 0 16px;padding-left:13px;
       border-left:5px solid #d9342b;line-height:1.4}}
  p.body{{font-size:19px;line-height:1.95;color:#333;margin-bottom:16px;text-align:justify}}
  p.body b{{color:#d9342b}}
  .figure{{margin:22px 0;text-align:center}}
  .figure img{{width:100%;border-radius:10px;box-shadow:0 4px 18px rgba(0,0,0,.1);display:block}}
  .figcap{{font-size:12px;color:#aaa;margin-top:10px}}
  .stock{{border:1px solid #eef1f6;border-radius:12px;padding:16px 18px;margin-bottom:14px;
       background:linear-gradient(180deg,#fff,#fcfdff);box-shadow:0 2px 10px rgba(20,40,80,.04)}}
  .stock-hd{{display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:10px}}
  .idx{{font-size:14px;font-weight:800;color:#fff;background:linear-gradient(135deg,#e0453c,#c62828);
       width:28px;height:28px;border-radius:50%;display:inline-flex;align-items:center;justify-content:center;flex-shrink:0}}
  .nm{{font-size:19px;font-weight:800;color:#141414}}
  .nm small{{font-size:13px;color:#99a3b3;font-weight:500;margin-left:6px;font-family:Arial,sans-serif}}
  .chg{{font-size:14px;font-weight:800;padding:3px 10px;border-radius:6px}}
  .chg.up{{color:#d9342b;background:#fdf0ef}} .chg.down{{color:#1a9c63;background:#eaf7f0}}
  .chg.flat{{color:#6b7684;background:#f2f4f7}}
  .tag{{font-size:12px;color:#c8861a;border:1px solid #f0dfb8;background:#fff9ec;padding:2px 9px;border-radius:5px;font-weight:600}}
  .tag.gray{{color:#8893a6;border-color:#e2e6ec;background:#f7f8fa}}
  .theme{{font-size:14px;color:#555;margin-bottom:8px;line-height:1.6}}
  .tlabel{{display:inline-block;font-size:12px;color:#2f62c0;background:#eef3ff;border-radius:4px;
       padding:1px 7px;margin-right:8px;font-weight:600}}
  .stock p{{font-size:15px;line-height:1.9;color:#3a3a3a}}
  .stock p b{{color:#d9342b}}
  .note{{background:#f6f8fc;border:1px solid #e9eef6;border-radius:10px;padding:18px 20px;margin:22px 0}}
  .note h3{{font-size:16px;color:#2f62c0;margin-bottom:10px}}
  .note p{{font-size:14px;line-height:1.85;color:#666}}
  .disclaim{{margin-top:28px;padding:16px 18px;background:#fafafa;border-left:3px solid #ccd2dc;
       border-radius:6px;font-size:12px;line-height:1.8;color:#9aa2ae}}
  .alttitle{{margin-top:20px;padding:14px 16px;background:#fffdf5;border:1px dashed #e7d9b6;
       border-radius:8px;font-size:13px;line-height:2;color:#8a7440}}
  textarea{{display:none}}
  @media(max-width:640px){{
    body{{background:#fff}}
    .toolbar{{padding:8px 12px calc(8px + env(safe-area-inset-bottom));gap:8px}}
    .toolbar button{{flex:1;max-width:none;padding:10px 8px;border-radius:12px;font-size:13px}}
    .tip{{display:none}}
    .paper{{width:100%;max-width:100%;margin:0;box-shadow:none}}
    .hero{{padding:28px 20px 24px;background-size:24px 24px,24px 24px,100% 100%}}
    .kicker{{font-size:12px;margin-bottom:12px}}
    h1{{font-size:28px;line-height:1.38;margin-bottom:12px}}
    .sub{{font-size:16px;line-height:1.75}}
    .meta{{font-size:12px;gap:6px 14px;margin-top:14px;padding-top:12px}}
    .article{{padding:24px 18px 32px}}
    .lead{{padding:15px 14px;font-size:15px;line-height:1.85;margin-bottom:20px}}
    .stats{{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px;margin-bottom:22px}}
    .stat{{padding:14px 4px}}
    .stat .num{{font-size:23px}}
    .stat .num small{{font-size:12px}}
    .stat .lbl{{font-size:11px;line-height:1.35}}
    h2{{font-size:20px;margin:28px 0 14px}}
    p.body{{font-size:17px;line-height:1.9;margin-bottom:14px;text-align:left;overflow-wrap:anywhere}}
    .figure{{margin:18px -18px;text-align:center}}
    .figure img{{border-radius:0;box-shadow:none}}
    .figcap{{padding:0 18px;font-size:11px}}
    .stock{{padding:14px 12px;border-radius:10px}}
    .stock-hd{{gap:7px}}
    .nm{{font-size:17px}}
    .nm small{{display:block;margin:3px 0 0;font-size:12px}}
    .theme{{font-size:13px}}
    .stock p{{font-size:16px;line-height:1.85}}
    .note{{padding:15px 14px}}
    .note p{{font-size:13px}}
    .disclaim{{font-size:12px}}
  }}
  @media(max-width:380px){{
    .toolbar button{{font-size:12px}}
    h1{{font-size:25px}}
    .article{{padding-left:16px;padding-right:16px}}
    .stats{{grid-template-columns:1fr}}
    .stat{{display:flex;align-items:center;justify-content:space-between;padding:12px 14px;text-align:left}}
    .stat .lbl{{margin-top:0}}
  }}
</style></head><body>
<div class="toolbar">
  <button class="btn-primary" onclick="copyText()">复制正文</button>
  <button class="btn-ghost" onclick="window.print()">打印 / 存为长图</button>
  <span class="tip">复制后可直接粘贴到今日头条编辑器</span>
</div>
<div class="paper">
  <div class="hero">
    <div class="kicker">龙虎榜资金观察</div>
    <h1>{esc(title)}</h1>
    <div class="sub">{esc(sub)}</div>
    <div class="meta"><span>栏目：龙虎榜复盘</span><span>日期：{esc(date_full)}</span><span>数据来源：东方财富 / 同花顺</span></div>
  </div>
  <article class="article" id="article">
    <div class="lead">
      龙虎榜是观察主力资金动向最直接的窗口。<b>机构专用席位</b>代表中长线配置资金，<b>活跃游资营业部</b>代表短线情绪资金。当两者在同一只股票上<b>同时净买入</b>，说明该股同时获得"基本面资金"与"情绪资金"认可——这就是"机构游资共振"。{date_cn}，全市场共 <b>{len(rows)}只</b>个股出现共振，其中 <b>{sum(1 for r in rows if r.get('lim'))}只</b>当日涨停。
    </div>
    <div class="stats">{stat_html}</div>
    <div class="figure">
      <img src="data:image/png;base64,{chart_b64}" alt="机构游资共振复盘图">
      <div class="figcap">↑ {date_cn}机构+游资共振股全景（净买单位：万元/亿元）</div>
    </div>
    <h2>一、什么是"机构游资共振"？</h2>
    <p class="body">统计口径并不复杂：当日龙虎榜中，<b>机构专用席位净买入为正</b>，同时<b>活跃游资营业部合计净买入也为正</b>，两个条件同时满足即纳入统计。机构净买为同股多个机构专用席位的净额合计；游资口径已剔除"机构专用"和"沪深股通"席位，并按营业部去重，其净买为买入减卖出（含卖出榜净流出），因此与图中"买入席位"金额之和可能不同。合计数越大，代表资金合力越强。</p>
    <p class="body">需要强调的是，共振只说明"当天有资金合力买入"，并不等同于股价必涨。它更适合作为观察资金偏好的线索，而非买卖依据。</p>
    <h2>二、{date_cn}共振股逐一点评</h2>
    {''.join(stocks)}
    <h2>三、资金合力透露了哪些信号？</h2>
    {sig_html}
    <div class="note">
      <h3>数据口径说明</h3>
      <p>机构净买 = 当日龙虎榜"机构专用"席位净买入合计（同股多席位已合并为一条）；游资净买 = 活跃营业部净额合计（买入减卖出，已剔除机构专用、沪深股通席位并按营业部去重，含卖出榜净流出），故与图中"买入席位"金额之和可能不同；合计净买 = 两者之和。涨停原因来自同花顺涨停池，未涨停个股标注其上榜原因。</p>
    </div>
    <div class="disclaim"><b>风险提示：</b>本文所有数据均来自公开渠道，仅用于盘后复盘与数据研究，不构成任何投资建议。龙虎榜资金数据存在滞后性与统计口径差异，机构或游资净买入不代表后续股价表现。市场有风险，投资需谨慎，据此操作风险自担。</div>
    <div class="alttitle"><b>备选标题（可替换使用）：</b><br>{alt_html}</div>
  </article>
</div>
<textarea id="plain">{esc(title)}

（栏目：龙虎榜资金观察 | 数据来源：东方财富、同花顺）

{date_cn}，全市场共 {len(rows)} 只个股出现机构游资共振，其中 {sum(1 for r in rows if r.get('lim'))} 只当日涨停。

【配图：机构游资共振复盘图，见上方图片】

一、什么是"机构游资共振"？
当日龙虎榜中机构专用席位净买入为正、同时活跃游资营业部合计净买入也为正，两个条件同时满足即纳入统计。机构净买为同股多机构席位净额合计；游资口径已剔除机构专用与沪深股通席位并按营业部去重，净买为买入减卖出（含卖出榜净流出）。共振只说明当天有资金合力买入，并不等同于股价必涨。

二、{date_cn}共振股逐一点评
{chr(10).join(f"{i}. {r['name']}（{r['code']}）{sign(r['chg'])}%，题材：{r['reason']}。机构{r['oc']}家净买+{wan(r['org'])}，游资{len(r['hotList'])}席净买+{wan(r['hot'])}，合计+{wan(r['sum'])}。" for i,r in enumerate(rows,1))}

三、资金合力透露了哪些信号？
{esc(' '.join(re.sub('<[^>]+>','',p) for p in signal_paras))}

数据口径：机构净买=机构专用席位净买入合计（同股多席位合并）；游资净买=活跃营业部净额合计（买入减卖出，剔除机构专用、沪深股通并去重，含卖出榜净流出）；合计=两者之和。

风险提示：本文数据均来自公开渠道，仅用于盘后复盘研究，不构成投资建议。市场有风险，投资需谨慎。

备选标题：
{alt_html}</textarea>
<script>
function copyText(){{
  var t=document.getElementById('plain');t.style.display='block';t.select();
  try{{var ok=document.execCommand('copy');t.style.display='none';
    var b=document.querySelector('.btn-primary');var old=b.textContent;
    b.textContent=ok?'已复制正文 ✓':'请手动复制';setTimeout(function(){{b.textContent=old;}},1800);
  }}catch(e){{t.style.display='none';alert('复制失败，请手动选择文本复制');}}
}}
</script>
</body></html>"""

def chrome_shot(html_path, png_path, width=1080, height=8000, hide_scroll=True):
    # 今日头条常用兼容口径：1080px 宽、PNG。保持 1:1 像素输出，避免浏览器缩放造成模糊。
    cmd = [CHROME, "--headless", "--disable-gpu", "--no-sandbox", "--hide-scrollbars" if hide_scroll else "",
           f"--window-size={width},{height}", f"--screenshot={png_path}",
           f"file://{html_path}"]
    cmd = [c for c in cmd if c]
    subprocess.run(cmd, capture_output=True, timeout=120)

def trim_bottom(png_path, pad=24, bg_tol=18):
    """从底部向上找到最后一行非背景内容，裁掉空白（按四角采样背景色）"""
    im = Image.open(png_path).convert('RGB')
    w, h = im.size
    px = im.load()
    # 背景色取右下角
    bg = px[w-1, h-1]
    last = 0
    for y in range(h-1, -1, -1):
        found = False
        for x in range(0, w, 8):
            r, g, b = px[x, y]
            if abs(r-bg[0]) + abs(g-bg[1]) + abs(b-bg[2]) > bg_tol:
                found = True
                break
        if found:
            last = y
            break
    new_h = min(h, last + pad)
    if new_h < h:
        im.crop((0, 0, w, new_h)).save(png_path)
    return (w, new_h)

def load_res2(date_arg):
    """优先从页面 HTML 的 RES2 按 dateS 取当日共振数据（与页面“生成配图”完全一致）；
    取不到则回退旧的 res_1215_full.json。RES2 字段与配图口径一致（orgList/hotList）。"""
    date_s = date_arg[5:].replace('-', '.')
    try:
        html = (ROOT/'upgrade_frontend'/'龙虎榜复盘查询台.html').read_text(encoding='utf-8')
        i = html.find('var RES2=')
        a = html.find('{', i)
        d = 0; j = a
        while j < len(html):
            if html[j] == '{': d += 1
            elif html[j] == '}':
                d -= 1
                if d == 0: break
            j += 1
        res2 = json.loads(html[a:j+1])
        rows = [r for r in res2['rows'] if r.get('date') == date_s]
        if rows:
            rows.sort(key=lambda r: -r.get('sum', 0))
            return {'rows': rows, 'dates': res2.get('dates', [])}
    except Exception as e:
        print('读取RES2失败，回退JSON:', e)
    return json.load(open(ROOT/'res_1215_full.json', encoding='utf-8'))

def main():
    date_arg = sys.argv[1] if len(sys.argv) > 1 else '2026-12-15'
    data = load_res2(date_arg)
    rows = data['rows']
    date_cn = f"{int(date_arg[5:7])}月{int(date_arg[8:10])}日"
    date_full = date_arg
    date_s = date_arg[5:].replace('-', '.')
    n_lim = sum(1 for r in rows if r.get('lim'))
    top = rows[0]
    top_sum = wan(top['sum'])

    title = f"机构+游资罕见共振！{date_cn}这{len(rows)}只股被主力抢筹，最高净买{top_sum}"
    sub = "当机构专用席位与活跃游资营业部在同一只个股上同时净买入，往往意味着中长期资金与短线资金形成共振。本期复盘带你看清资金真实动向。"
    stats = [
        (len(rows), '只', f'{date_s}共振股'),
        (n_lim, '只', '其中当日涨停'),
        (top['sum']//10000, '亿+', '榜首合计净买'),
    ]
    # 信号分析（基于真实数据）
    signal_paras = [
        f"把{len(rows)}只共振股放在一条主线上看，"
        + '、'.join(f"<b>{esc(r['reason'].split('+')[0])}</b>" for r in rows[:2])
        + f"是当日较清晰的方向，机构与游资在这些个股上的买入额也最为可观。榜首 {esc(top['name'])} 合计净买 <b>+{wan(top['sum'])}</b>，资金合力最强。",
        f"从资金结构看，"
        + '、'.join(f"{esc(r['name'])}" for r in rows[:2])
        + f"合计净买居前，属于\"强共振\"；而"
        + '、'.join(f"{esc(r['name'])}" for r in rows if not r.get('lim'))
        + f"虽资金净流入但股价未涨停，共振更多体现在博弈层面。对投资者而言，<b>共振强度 + 题材持续性 + 股价位置</b>三者结合观察，比单看净买额更有参考价值。",
    ]
    alt_titles = [
        f"机构+游资同步抢筹！这{len(rows)}只股被主力集体盯上，龙头单日净买{top_sum}",
        f"龙虎榜复盘：机构与游资罕见\"握手\"，{esc(top['reason'].split('+')[0])}成主战场",
        f"谁在真金白银买入？{date_s}机构游资共振股全景，最高净买{wan(top['sum'])}",
    ]

    # ① 配图
    chart_html = ROOT/'_chart_tmp.html'
    chart_html.write_text(build_chart_html(data, f"{date_cn}机构+游资共振复盘", date_s), encoding='utf-8')
    chart_png = ROOT/'机构游资共振_{}.png'.format(date_arg[5:].replace('-',''))
    chrome_shot(chart_html, chart_png, width=1080, height=3000)
    csize = trim_bottom(chart_png, pad=18)
    b64 = base64.b64encode(chart_png.read_bytes()).decode('ascii')

    # ② 正文 HTML
    article_html = build_article_html(data, date_full, date_cn, b64, title, sub, stats, signal_paras, alt_titles)
    out_html = ROOT/f'头条图文_机构游资共振_{date_arg[5:].replace("-","")}.html'
    out_html.write_text(article_html, encoding='utf-8')

    # ③ 成品长图（隐藏工具栏）
    preview = article_html.replace('class="toolbar"', 'class="toolbar" style="display:none"')
    prev_html = ROOT/'_article_tmp.html'
    prev_html.write_text(preview, encoding='utf-8')
    final_png = ROOT/f'头条图文_机构游资共振_{date_arg[5:].replace("-","")}_成品长图.png'
    chrome_shot(prev_html, final_png, width=1080, height=9000)
    fsize = trim_bottom(final_png, pad=22)

    # 清理临时文件
    chart_html.unlink(missing_ok=True); prev_html.unlink(missing_ok=True)

    print('OK')
    print('配图:', chart_png, chart_png.stat().st_size, csize)
    print('正文HTML:', out_html, out_html.stat().st_size)
    print('成品长图:', final_png, final_png.stat().st_size, fsize)

if __name__ == '__main__':
    main()
