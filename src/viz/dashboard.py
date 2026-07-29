"""第 7 層 — Visualizer：產生自包含互動儀表板（inline SVG + 原生 JS，無外部函式庫）。

只討論目前策略（不含傻買傻抱基準）。圖表：
 ① 股價+MA+買賣點 ② 資產曲線
 ③ 綜合圖（股價=左軸、持有成本+累積損益=右軸、損益0虛線、賺賠著色賣點）
輸出 body-only HTML（供 Artifact 發佈，也可本地開啟）。
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from src.io_utils import write_text_atomic


def _fmt_money(v) -> str:
    return "—" if v is None else f"{v:,.0f}"


def _fmt_pct(v) -> str:
    return "—" if v is None else f"{v * 100:.2f}%"


def build_dashboard(curves: pd.DataFrame, metrics: dict, config, out_path: Path) -> Path:
    s = metrics["strategy"]
    months = curves["month"].tolist()

    def col(name):
        return [None if pd.isna(x) else float(x) for x in curves[name]]

    def at(name, i):
        v = curves[name].iloc[i]
        return None if pd.isna(v) else float(v)

    buys = [{"i": i, "v": float(p)} for i, p in enumerate(curves["buy"]) if pd.notna(p)]
    sells = [{"i": i, "v": float(p), "pnl": (at("sell_pnl", i) or 0.0)}
             for i, p in enumerate(curves["sell"]) if pd.notna(p)]

    data = {
        "months": months,
        "price": {"close": col("adj_close"), "ma": col("indicator"), "buys": buys, "sells": sells},
        "equity": {"strat": col("strat_value"), "invested": col("strat_invested")},
        "combo": {"price": col("adj_close"), "cost": col("holding_cost"),
                  "pnl": col("cum_pnl"), "buys": buys, "sells": sells},
    }

    kpis = [
        ("累積淨利 (NT$)", _fmt_money(s["net_profit"]), "gain" if s["net_profit"] >= 0 else "loss"),
        ("總報酬率 ROI", _fmt_pct(s["roi"]), "gain" if s["roi"] >= 0 else "loss"),
        ("年化報酬 (IRR)", _fmt_pct(s["annualized_return_irr"]),
         "gain" if (s["annualized_return_irr"] or 0) >= 0 else "loss"),
        ("最大回撤", _fmt_pct(s["max_drawdown_ratio"]), "loss"),
        ("勝率", _fmt_pct(s["win_rate"]), "neutral"),
        ("Sharpe", "—" if s["sharpe"] is None else f"{s['sharpe']:.2f}", "neutral"),
        ("總投入 (NT$)", _fmt_money(s["total_invested"]), "neutral"),
        ("交易次數", str(s["trades"]), "neutral"),
    ]
    kpi_html = "".join(
        f'<div class="kpi"><div class="k">{k}</div><div class="v {c}">{v}</div></div>'
        for k, v, c in kpis)

    td = metrics.get("trades_detail", [])
    if td:
        parts = []
        for t in td:
            avg = "—" if t["avg_cost_price"] is None else f'{t["avg_cost_price"]:.2f}'
            ret = t.get("return_pct")
            ret_str = "—" if ret is None else f"{ret * 100:+.1f}%"
            cls = "gain" if t["pnl"] >= 0 else "loss"
            parts.append(
                f'<tr><td>{t["month"]}</td>'
                f'<td class="num">{t["lots"]:,}</td>'
                f'<td class="num">{t["sell_price"]:.2f}</td>'
                f'<td class="num">{avg}</td>'
                f'<td class="num {cls}">{t["pnl"]:+,.0f}</td>'
                f'<td class="num {cls}">{ret_str}</td></tr>')
        tr = "".join(parts)
        trade_table = ('<div class="tw"><table><thead><tr>'
                       '<th>賣出時間</th><th class="num">賣出張數</th><th class="num">賣出價(真實)</th>'
                       '<th class="num">持有成本均價</th><th class="num">賣出後損益(NT$)</th>'
                       '<th class="num">該次報酬率</th>'
                       f'</tr></thead><tbody>{tr}</tbody></table></div>')
    else:
        trade_table = '<div class="cap">此期間無賣出交易。</div>'

    metric_rows = "".join(
        f'<tr><td>{k}</td><td class="num strat">{v}</td></tr>' for k, v in [
            ("回測期間", f"{months[0]} ~ {months[-1]}（{s['years']} 年）"),
            ("總投入 (NT$)", _fmt_money(s["total_invested"])),
            ("期末市值 (NT$)", _fmt_money(s["final_portfolio_value"])),
            ("累積淨利 (NT$)", _fmt_money(s["net_profit"])),
            ("總報酬率 ROI", _fmt_pct(s["roi"])),
            ("年化報酬 (IRR)", _fmt_pct(s["annualized_return_irr"])),
            ("最大回撤", _fmt_pct(s["max_drawdown_ratio"])),
            ("交易次數 / 勝率", f"{s['trades']} 次 / {_fmt_pct(s['win_rate'])}"),
            ("Sharpe", "—" if s["sharpe"] is None else f"{s['sharpe']:.2f}"),
            ("期末持股 (還原張)", str(s["final_holdings_lots"])),
        ])

    html = _TEMPLATE.format(
        symbol=config.symbol, window=config.ma_window,
        span=f"{months[0]} ~ {months[-1]}", n=len(months),
        verdict=metrics["verdict"], kpis=kpi_html, metric_rows=metric_rows,
        trade_table=trade_table, data_json=json.dumps(data, ensure_ascii=False),
    )
    write_text_atomic(out_path, html)     # 原子發布：讀者不會看到半寫的 HTML
    return out_path


_TEMPLATE = r"""<title>00631L 均線策略回測 — 績效儀表板</title>
<style>
:root{{--ground:#fbfcfd;--surface:#f3f6f8;--surface-2:#eaeff2;--ink:#182029;--ink-soft:#4a5763;
--ink-faint:#7c8892;--border:#dde4e9;--accent:#0c7a70;--accent-ink:#0a5c54;--gain:#1a7f5a;
--loss:#bc4630;--bh:#c08a2e;--pnl:#6d5bd0;--grid:#e4eaee;--mono:ui-monospace,"SF Mono",Menlo,monospace;
--sans:-apple-system,BlinkMacSystemFont,"PingFang TC","Noto Sans TC",system-ui,sans-serif;
--shadow:0 1px 2px rgba(20,30,40,.05),0 6px 20px rgba(20,30,40,.05);}}
@media(prefers-color-scheme:dark){{:root{{--ground:#0d1317;--surface:#141d23;--surface-2:#1b262d;
--ink:#dce5ea;--ink-soft:#a3b0b9;--ink-faint:#6f7d86;--border:#253039;--accent:#35b3a5;
--accent-ink:#57c6b9;--gain:#38b483;--loss:#e0715a;--bh:#d9a441;--pnl:#9a8be6;--grid:#202b33;
--shadow:0 1px 2px rgba(0,0,0,.3),0 8px 26px rgba(0,0,0,.28);}}}}
:root[data-theme=light]{{--ground:#fbfcfd;--surface:#f3f6f8;--surface-2:#eaeff2;--ink:#182029;--ink-soft:#4a5763;--ink-faint:#7c8892;--border:#dde4e9;--accent:#0c7a70;--accent-ink:#0a5c54;--gain:#1a7f5a;--loss:#bc4630;--bh:#c08a2e;--pnl:#6d5bd0;--grid:#e4eaee;--shadow:0 1px 2px rgba(20,30,40,.05),0 6px 20px rgba(20,30,40,.05);}}
:root[data-theme=dark]{{--ground:#0d1317;--surface:#141d23;--surface-2:#1b262d;--ink:#dce5ea;--ink-soft:#a3b0b9;--ink-faint:#6f7d86;--border:#253039;--accent:#35b3a5;--accent-ink:#57c6b9;--gain:#38b483;--loss:#e0715a;--bh:#d9a441;--pnl:#9a8be6;--grid:#202b33;--shadow:0 1px 2px rgba(0,0,0,.3),0 8px 26px rgba(0,0,0,.28);}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--ground);color:var(--ink);font-family:var(--sans);line-height:1.6}}
.wrap{{max-width:1080px;margin:0 auto;padding:26px 22px 80px}}
.head{{display:flex;align-items:center;gap:14px;flex-wrap:wrap}}
.head .dot{{width:34px;height:34px;border-radius:9px;background:linear-gradient(150deg,var(--accent),color-mix(in srgb,var(--accent) 55%,#000));display:grid;place-items:center;color:#fff;font-weight:700;font-family:var(--mono);font-size:14px}}
h1{{font-size:24px;margin:0;letter-spacing:-.02em;font-weight:680}}
.sub{{color:var(--ink-faint);font-size:13px;margin-top:2px;font-family:var(--mono)}}
.spacer{{flex:1}}
.tbtn{{font:inherit;font-size:13px;color:var(--ink-soft);background:var(--surface);border:1px solid var(--border);border-radius:8px;padding:7px 12px;cursor:pointer}}
.verdict{{margin:20px 0 8px;padding:14px 16px;border:1px solid var(--border);border-left:3px solid var(--accent);background:color-mix(in srgb,var(--accent) 7%,transparent);border-radius:10px;font-size:15px}}
.verdict b{{color:var(--accent-ink)}}
.kpis{{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin:18px 0}}
.kpi{{background:var(--surface);border:1px solid var(--border);border-radius:11px;padding:14px 16px}}
.kpi .k{{font-size:12px;color:var(--ink-faint)}}
.kpi .v{{font-family:var(--mono);font-size:23px;font-weight:650;margin-top:4px;font-variant-numeric:tabular-nums;letter-spacing:-.02em}}
.v.gain{{color:var(--gain)}}.v.loss{{color:var(--loss)}}
.card{{background:var(--surface);border:1px solid var(--border);border-radius:13px;padding:16px 18px;margin:16px 0;box-shadow:var(--shadow)}}
.card h3{{margin:0 0 2px;font-size:15.5px;font-weight:640}}
.card .cap{{color:var(--ink-faint);font-size:12.5px;margin-bottom:10px}}
.legend{{display:flex;gap:16px;flex-wrap:wrap;font-size:12.5px;color:var(--ink-soft);margin-bottom:6px}}
.legend i{{display:inline-block;width:14px;height:3px;border-radius:2px;vertical-align:middle;margin-right:5px}}
.legend b{{font-size:13px}}
svg{{display:block;width:100%;height:auto;overflow:visible;font-family:var(--mono);touch-action:none}}
.gridline{{stroke:var(--grid);stroke-width:1}}
.axis{{fill:var(--ink-faint);font-size:10px}}
.axisR{{fill:var(--pnl);font-size:10px}}
.zero{{stroke:var(--ink-faint);stroke-width:1.3;stroke-dasharray:5 3;opacity:.7}}
.zerolab{{fill:var(--ink-faint);font-size:9.5px}}
.s-close{{stroke:var(--accent);stroke-width:2;fill:none}}
.s-ma{{stroke:var(--ink-faint);stroke-width:1.4;fill:none;stroke-dasharray:4 3}}
.s-strat{{stroke:var(--accent);stroke-width:2;fill:none}}
.s-inv{{stroke:var(--ink-faint);stroke-width:1.3;fill:none;stroke-dasharray:3 3}}
.s-cost{{stroke:var(--bh);stroke-width:1.5;fill:none;stroke-dasharray:4 3}}
.s-pnl{{stroke:var(--pnl);stroke-width:2.6;fill:none}}
.s-ddfill{{fill:color-mix(in srgb,var(--loss) 22%,transparent);stroke:none}}
.s-dd{{stroke:var(--loss);stroke-width:1.4;fill:none}}
.mbuy{{fill:var(--gain)}}.msell{{fill:var(--loss)}}.mwin{{fill:var(--gain)}}.mloss{{fill:var(--loss)}}
.cross{{stroke:var(--ink-faint);stroke-width:1;stroke-dasharray:3 3;opacity:0}}
.tip{{position:fixed;pointer-events:none;background:var(--ink);color:var(--ground);font-family:var(--mono);font-size:11.5px;padding:7px 9px;border-radius:7px;opacity:0;transform:translate(-50%,-115%);white-space:nowrap;z-index:9;box-shadow:var(--shadow)}}
.tw{{overflow-x:auto;border:1px solid var(--border);border-radius:10px}}
table{{border-collapse:collapse;width:100%;font-size:13.5px}}
th,td{{padding:9px 14px;border-bottom:1px solid var(--border);text-align:left;white-space:nowrap}}
thead th{{background:var(--surface-2);font-size:12px;color:var(--ink-soft)}}
td.num{{text-align:right;font-family:var(--mono);font-variant-numeric:tabular-nums}}
td.strat{{color:var(--accent-ink);font-weight:600}}
tbody tr:last-child td{{border-bottom:0}}
.foot{{color:var(--ink-faint);font-size:12px;margin-top:26px;border-top:1px solid var(--border);padding-top:16px}}
</style>
<div class="wrap">
  <div class="head">
    <div class="dot">2X</div>
    <div><h1>00631L 均線策略回測 · 績效儀表板</h1>
      <div class="sub">{symbol} · {window}月MA · {span} · {n} 個月 · 全還原基準 (NT$)</div></div>
    <div class="spacer"></div>
    <button class="tbtn" id="tbtn">◐ 主題</button>
  </div>

  <div class="verdict">結論：<b>{verdict}</b></div>
  <div class="kpis">{kpis}</div>

  <div class="card">
    <h3>① 股價 · 12月均線 · 買賣點</h3>
    <div class="cap">還原收盤 vs 均線；▲ 進場買入、▼ 出清賣出（均為隔月開盤成交，無 look-ahead）</div>
    <div class="legend"><span><i style="background:var(--accent)"></i>還原收盤</span><span><i style="background:var(--ink-faint)"></i>12月MA</span><span><i style="background:var(--gain)"></i>▲買</span><span><i style="background:var(--loss)"></i>▼賣</span></div>
    <svg id="c_price" viewBox="0 0 960 320"></svg>
  </div>

  <div class="card">
    <h3>每次賣出交易明細</h3>
    <div class="cap">以<b>真實歷史基準</b>呈現（未還原：賣出價未除 22、張數未乘 22）。含該次報酬率＝損益÷成本（<b style="color:var(--loss)">紅＝虧本</b>）。賣出成交於當月開盤。</div>
    {trade_table}
  </div>

  <div class="card">
    <h3>② 資產曲線（策略）</h3>
    <div class="cap">策略市值(NT$)與累積投入本金隨時間變化</div>
    <div class="legend"><span><i style="background:var(--accent)"></i>策略市值</span><span><i style="background:var(--ink-faint)"></i>累積投入本金</span></div>
    <svg id="c_equity" viewBox="0 0 960 300"></svg>
  </div>

  <div class="card">
    <h3>③ 綜合：股價 · 持有成本 · 累積損益</h3>
    <div class="cap"><b>左軸＝股價</b>，<b>右軸＝損益/成本 (NT$)</b>；<b style="color:var(--ink-faint)">灰色虛線＝損益 0 參考線</b>。賣點三角形：<b style="color:var(--gain)">綠＝該次獲利</b>、<b style="color:var(--loss)">紅＝該次虧本</b>——一眼看出何時賣出是虧本的。</div>
    <div class="legend"><span><i style="background:var(--accent)"></i>股價(左)</span><span><i style="background:var(--pnl)"></i>累積損益(右)</span><span><i style="background:var(--bh)"></i>持有成本(右)</span><span><b style="color:var(--gain)">▼綠賺</b> / <b style="color:var(--loss)">▼紅虧</b></span></div>
    <svg id="c_combo" viewBox="0 0 960 340"></svg>
  </div>

  <div class="card">
    <h3>策略績效指標</h3>
    <div class="tw"><table><tbody>{metric_rows}</tbody></table></div>
  </div>

  <div class="foot">回測為歷史模擬，不代表未來績效；金額以還原基準新台幣計，未計交易成本與稅費。訊號於當月收盤產生、隔月開盤成交（避免 Look-ahead Bias）。</div>
</div>
<div class="tip" id="tip"></div>
<script>
const DATA = {data_json};
const $ = id => document.getElementById(id);
const tip = $("tip");
function extent(arrs){{ let lo=Infinity,hi=-Infinity; arrs.forEach(a=>a.forEach(v=>{{if(v!=null){{if(v<lo)lo=v;if(v>hi)hi=v;}}}})); if(lo===Infinity){{lo=0;hi=1;}} if(lo===hi){{hi=lo+1;}} return [lo,hi]; }}
function fmt(v,pct){{ if(v==null)return"—"; return pct? (v*100).toFixed(2)+"%" : Math.round(v).toLocaleString(); }}
function pathOf(xs,ys){{ let d="",pen=false; for(let i=0;i<xs.length;i++){{ if(ys[i]==null){{pen=false;continue;}} d+=(pen?"L":"M")+xs[i].toFixed(1)+" "+ys[i].toFixed(1)+" "; pen=true; }} return d; }}

function chart(id, opts){{
  const svg=$(id), vb=svg.viewBox.baseVal, W=vb.width, H=vb.height;
  const PL=58, PR=14, PT=14, PB=26, x0=PL, x1=W-PR, y0=PT, y1=H-PB, N=DATA.months.length;
  const xs=[...Array(N)].map((_,i)=> N<2? x0 : x0+(i/(N-1))*(x1-x0));
  const [lo,hi]=opts.extent, Y=v=> v==null?null : y1-(v-lo)/(hi-lo||1)*(y1-y0);
  let g="", ticks=opts.ticks||4;
  for(let t=0;t<=ticks;t++){{ const val=lo+(hi-lo)*t/ticks, yy=Y(val);
    g+=`<line class="gridline" x1="${{x0}}" y1="${{yy.toFixed(1)}}" x2="${{x1}}" y2="${{yy.toFixed(1)}}"/>`;
    g+=`<text class="axis" x="${{x0-6}}" y="${{(yy+3).toFixed(1)}}" text-anchor="end">${{opts.yfmt(val)}}</text>`; }}
  const step=Math.max(1,Math.floor(N/6));
  for(let i=0;i<N;i+=step){{ g+=`<text class="axis" x="${{xs[i].toFixed(1)}}" y="${{H-8}}" text-anchor="middle">${{DATA.months[i]}}</text>`; }}
  (opts.series||[]).forEach(s=>{{ const ys=s.vals.map(Y);
    if(s.fillZero!=null){{ let d=pathOf(xs,ys); if(d){{ const zy=Y(s.fillZero),
        first=ys.findIndex(v=>v!=null), last=ys.length-1-[...ys].reverse().findIndex(v=>v!=null);
        d+=`L ${{xs[last].toFixed(1)}} ${{zy.toFixed(1)}} L ${{xs[first].toFixed(1)}} ${{zy.toFixed(1)}} Z`;
        g+=`<path class="${{s.fillCls}}" d="${{d}}"/>`; }} }}
    g+=`<path class="${{s.cls}}" d="${{pathOf(xs,ys)}}"/>`; }});
  (opts.markers||[]).forEach(m=>{{ m.pts.forEach(p=>{{ const cy=Y(p.v);
    if(cy!=null) g+=`<path class="${{m.cls}}" d="${{m.shape(xs[p.i],cy)}}"/>`; }}); }});
  g+=`<line class="cross" id="${{id}}_cx" y1="${{y0}}" y2="${{y1}}"/>`;
  svg.innerHTML=g;
  svg.addEventListener("pointermove", ev=>{{
    const r=svg.getBoundingClientRect(), px=(ev.clientX-r.left)/r.width*W;
    let i=Math.round((px-x0)/((x1-x0)/(N-1))); i=Math.max(0,Math.min(N-1,i));
    const cx=$(id+"_cx"); cx.setAttribute("x1",xs[i]); cx.setAttribute("x2",xs[i]); cx.style.opacity=1;
    tip.style.opacity=1; tip.style.left=ev.clientX+"px"; tip.style.top=(r.top+30)+"px";
    tip.innerHTML=`<b>${{DATA.months[i]}}</b><br>`+opts.tip(i);
  }});
  svg.addEventListener("pointerleave", ()=>{{ tip.style.opacity=0; const cx=$(id+"_cx"); if(cx)cx.style.opacity=0; }});
}}

function combo(id, o){{
  const svg=$(id), vb=svg.viewBox.baseVal, W=vb.width, H=vb.height;
  const PL=50, PR=64, PT=14, PB=26, x0=PL, x1=W-PR, y0=PT, y1=H-PB, N=DATA.months.length;
  const xs=[...Array(N)].map((_,i)=> N<2? x0 : x0+(i/(N-1))*(x1-x0));
  const le=extent([o.price]); const re=extent([o.cost,o.pnl]);
  const rlo=Math.min(0,re[0]), rhi=re[1];
  const YL=v=> v==null?null : y1-(v-le[0])/((le[1]-le[0])||1)*(y1-y0);
  const YR=v=> v==null?null : y1-(v-rlo)/((rhi-rlo)||1)*(y1-y0);
  let g="", ticks=4;
  for(let t=0;t<=ticks;t++){{ const yy=y0+(y1-y0)*t/ticks;
    g+=`<line class="gridline" x1="${{x0}}" y1="${{yy.toFixed(1)}}" x2="${{x1}}" y2="${{yy.toFixed(1)}}"/>`;
    const lv=le[1]-(le[1]-le[0])*t/ticks, rv=rhi-(rhi-rlo)*t/ticks;
    g+=`<text class="axis" x="${{x0-6}}" y="${{(yy+3).toFixed(1)}}" text-anchor="end">${{lv.toFixed(0)}}</text>`;
    g+=`<text class="axisR" x="${{x1+6}}" y="${{(yy+3).toFixed(1)}}" text-anchor="start">${{(rv/1e6).toFixed(1)}}M</text>`; }}
  const step=Math.max(1,Math.floor(N/6));
  for(let i=0;i<N;i+=step){{ g+=`<text class="axis" x="${{xs[i].toFixed(1)}}" y="${{H-8}}" text-anchor="middle">${{DATA.months[i]}}</text>`; }}
  if(rlo<0 && rhi>0){{ const zy=YR(0);
    g+=`<line class="zero" x1="${{x0}}" y1="${{zy.toFixed(1)}}" x2="${{x1}}" y2="${{zy.toFixed(1)}}"/>`;
    g+=`<text class="zerolab" x="${{x0+2}}" y="${{(zy-3).toFixed(1)}}">損益 0</text>`; }}
  g+=`<path class="s-cost" d="${{pathOf(xs,o.cost.map(YR))}}"/>`;
  g+=`<path class="s-pnl" d="${{pathOf(xs,o.pnl.map(YR))}}"/>`;
  g+=`<path class="s-close" d="${{pathOf(xs,o.price.map(YL))}}"/>`;
  o.buys.forEach(b=>{{ const y=YL(o.price[b.i]); if(y!=null) g+=`<circle class="mbuy" cx="${{xs[b.i].toFixed(1)}}" cy="${{y.toFixed(1)}}" r="2.3"/>`; }});
  o.sells.forEach(sp=>{{ const y=YR(o.pnl[sp.i]); if(y!=null){{ const cls=sp.pnl>=0?"mwin":"mloss";
    g+=`<path class="${{cls}}" d="M ${{xs[sp.i].toFixed(1)}} ${{(y+7).toFixed(1)}} L ${{(xs[sp.i]-5).toFixed(1)}} ${{(y-4).toFixed(1)}} L ${{(xs[sp.i]+5).toFixed(1)}} ${{(y-4).toFixed(1)}} Z"/>`; }} }});
  g+=`<line class="cross" id="${{id}}_cx" y1="${{y0}}" y2="${{y1}}"/>`;
  svg.innerHTML=g;
  svg.addEventListener("pointermove", ev=>{{
    const r=svg.getBoundingClientRect(), px=(ev.clientX-r.left)/r.width*W;
    let i=Math.round((px-x0)/((x1-x0)/(N-1))); i=Math.max(0,Math.min(N-1,i));
    const cx=$(id+"_cx"); cx.setAttribute("x1",xs[i]); cx.setAttribute("x2",xs[i]); cx.style.opacity=1;
    tip.style.opacity=1; tip.style.left=ev.clientX+"px"; tip.style.top=(r.top+30)+"px";
    tip.innerHTML=`<b>${{DATA.months[i]}}</b><br>股價 ${{fmt(o.price[i])}}　累積損益 ${{fmt(o.pnl[i])}}　持有成本 ${{fmt(o.cost[i])}}`;
  }});
  svg.addEventListener("pointerleave", ()=>{{ tip.style.opacity=0; const cx=$(id+"_cx"); if(cx)cx.style.opacity=0; }});
}}

// ① price + MA + markers
(()=>{{ const p=DATA.price; const [lo,hi]=extent([p.close,p.ma]);
  const up=(x,y)=>`M ${{x}} ${{(y-6)}} L ${{(x-5)}} ${{(y+4)}} L ${{(x+5)}} ${{(y+4)}} Z`;
  const dn=(x,y)=>`M ${{x}} ${{(y+6)}} L ${{(x-5)}} ${{(y-4)}} L ${{(x+5)}} ${{(y-4)}} Z`;
  chart("c_price",{{extent:[lo,hi],yfmt:v=>v.toFixed(0),
    series:[{{vals:p.close,cls:"s-close"}},{{vals:p.ma,cls:"s-ma"}}],
    markers:[{{pts:p.buys,cls:"mbuy",shape:up}},{{pts:p.sells,cls:"msell",shape:dn}}],
    tip:i=>`收盤 ${{fmt(p.close[i])}}　MA ${{fmt(p.ma[i])}}`}});
}})();
// ② equity（策略）
(()=>{{ const e=DATA.equity; const [lo,hi]=extent([e.strat,e.invested]);
  chart("c_equity",{{extent:[0,hi],yfmt:v=>(v/1e6).toFixed(1)+"M",
    series:[{{vals:e.invested,cls:"s-inv"}},{{vals:e.strat,cls:"s-strat"}}],
    tip:i=>`市值 ${{fmt(e.strat[i])}}　累積投入 ${{fmt(e.invested[i])}}`}});
}})();
// ③ 綜合 dual-axis
(()=>{{ combo("c_combo", DATA.combo); }})();

// theme
(()=>{{ const root=document.documentElement, btn=$("tbtn");
  const cur=()=> root.getAttribute("data-theme") || (matchMedia("(prefers-color-scheme:dark)").matches?"dark":"light");
  btn.onclick=()=>{{ root.setAttribute("data-theme", cur()==="dark"?"light":"dark"); }};
}})();
</script>"""
