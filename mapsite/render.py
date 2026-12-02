"""index.html for 파동 지도. One self-contained page: the data is embedded as JSON (the page also
opens from file://), the chart library is TradingView lightweight-charts (Apache-2.0) pinned to
an exact version on unpkg."""
from __future__ import annotations

import html
import json

from .levels import ZONE_NOTE

LWC = "https://unpkg.com/lightweight-charts@4.1.3/dist/lightweight-charts.standalone.production.js"


def _esc(s) -> str:
    return html.escape(str(s), quote=True)


CSS = r"""
:root{
  --bg:#f6f5f1;--panel:#ffffff;--text:#17181b;--muted:#5d6168;--line:#e3e1da;--grid:#eeece6;
  --up:#0f8a4b;--down:#d23a2f;--wave:#2357d9;--target:#0f8a4b;--inv:#d23a2f;--warnbg:#fff4e5;--warn:#8a4b00;
  --chip:#f0efe9;--accent:#2357d9;
  --liqL:#2c7bb6;--liqS:#e66101;--liqLh:#123f66;--liqSh:#8a3300;
}
@media (prefers-color-scheme: dark){
  :root:not([data-theme="light"]){
    --bg:#0e1013;--panel:#16191e;--text:#e9eaec;--muted:#9aa0a8;--line:#272b32;--grid:#1f2329;
    --up:#2fbf71;--down:#ff6159;--wave:#6c9bff;--target:#2fbf71;--inv:#ff6159;--warnbg:#2a2113;--warn:#f3c178;
    --chip:#20242b;--accent:#6c9bff;
    --liqL:#5aa9e6;--liqS:#fdb863;--liqLh:#cfe6fa;--liqSh:#ffe3b8;
  }
}
:root[data-theme="dark"]{
  --bg:#0e1013;--panel:#16191e;--text:#e9eaec;--muted:#9aa0a8;--line:#272b32;--grid:#1f2329;
  --up:#2fbf71;--down:#ff6159;--wave:#6c9bff;--target:#2fbf71;--inv:#ff6159;--warnbg:#2a2113;--warn:#f3c178;
  --chip:#20242b;--accent:#6c9bff;
  --liqL:#5aa9e6;--liqS:#fdb863;--liqLh:#cfe6fa;--liqSh:#ffe3b8;
}
*{box-sizing:border-box}
html,body{margin:0;padding:0}
body{background:var(--bg);color:var(--text);font:15px/1.55 -apple-system,BlinkMacSystemFont,"Apple SD Gothic Neo","Pretendard","Noto Sans KR","Malgun Gothic",sans-serif;
  -webkit-text-size-adjust:100%;overflow-x:hidden}
.wrap{max-width:1180px;margin:0 auto;padding:0 16px 48px}
header{padding:18px 0 8px}
.brand{display:flex;align-items:baseline;gap:8px;flex-wrap:wrap}
.brand h1{font-size:18px;margin:0;letter-spacing:-.01em}
.brand .sub{color:var(--muted);font-size:13px}
.price{font-size:34px;font-weight:700;letter-spacing:-.02em;font-variant-numeric:tabular-nums;margin:6px 0 0}
.asof{color:var(--muted);font-size:13px;font-variant-numeric:tabular-nums}
.disc{margin:12px 0 0;padding:10px 12px;border-radius:10px;background:var(--warnbg);color:var(--warn);font-weight:600;font-size:14px}
.summary{margin:12px 0 0;padding:12px 14px;border:1px solid var(--line);border-radius:12px;background:var(--panel);font-weight:600}
.summary .lbl{display:block;color:var(--muted);font-weight:500;font-size:12px;margin-bottom:2px}
.summary .conflict{color:var(--down)} .summary .agree{color:var(--up)}
.tabs{display:grid;grid-template-columns:repeat(4,1fr);gap:6px;margin:16px 0 10px;position:sticky;top:0;z-index:5;background:var(--bg);padding:8px 0}
.tab{appearance:none;border:1px solid var(--line);background:var(--panel);color:var(--text);border-radius:10px;padding:8px 4px;font:inherit;font-weight:600;cursor:pointer;min-width:0}
.tab small{display:block;font-weight:500;font-size:11px;color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.tab[aria-selected="true"]{border-color:var(--accent);box-shadow:inset 0 0 0 1px var(--accent)}
.tab .up{color:var(--up)} .tab .down{color:var(--down)}
.main{display:grid;grid-template-columns:minmax(0,1fr);gap:14px}
@media (min-width:980px){.main{grid-template-columns:minmax(0,1.55fr) minmax(0,1fr)}}
.panel{background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:12px;min-width:0}
#chart{width:100%;height:380px}
@media (min-width:980px){#chart{height:540px}}
.legend{display:flex;flex-wrap:wrap;gap:4px 14px;font-size:12px;color:var(--muted);margin-top:8px}
.legend i{display:inline-block;width:18px;height:0;border-top:2px solid;vertical-align:middle;margin-right:5px}
.alts{display:flex;flex-wrap:wrap;gap:6px;margin:0 0 10px}
.alt{appearance:none;border:1px solid var(--line);background:var(--chip);color:var(--text);border-radius:999px;padding:6px 11px;font:inherit;font-size:13px;cursor:pointer;max-width:100%;text-align:left}
.alt[aria-pressed="true"]{background:var(--accent);border-color:var(--accent);color:#fff}
.card h2{font-size:18px;margin:0;letter-spacing:-.01em}
.card .en{color:var(--muted);font-size:13px}
.chips{display:flex;flex-wrap:wrap;gap:6px;margin:8px 0 4px}
.chip{font-size:12px;padding:3px 8px;border-radius:999px;background:var(--chip);color:var(--muted)}
.chip.up{color:var(--up);font-weight:700}.chip.down{color:var(--down);font-weight:700}
.card h3{font-size:13px;color:var(--muted);margin:16px 0 6px;font-weight:600;letter-spacing:.02em}
table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums;font-size:14px}
th,td{text-align:left;padding:6px 6px;border-bottom:1px solid var(--line);vertical-align:top}
th{font-size:12px;color:var(--muted);font-weight:600}
td.num,th.num{text-align:right}
.tblwrap{overflow-x:auto;-webkit-overflow-scrolling:touch}
ul.plain{margin:0;padding-left:18px}
ul.plain li{margin:3px 0}
.big{font-size:20px;font-weight:700;font-variant-numeric:tabular-nums}
.tgt{color:var(--target)} .inv{color:var(--inv)}
.note{color:var(--muted);font-size:13px}
section.block{margin-top:22px}
section.block>h2{font-size:17px;margin:0 0 8px}
.bt li{margin:6px 0}
.bt b{font-weight:600}
footer{margin-top:28px;color:var(--muted);font-size:12px}
a{color:var(--accent)}
.empty{color:var(--muted);padding:16px 0}
.zones{margin:12px 0 0;padding:12px 14px;border:1px solid var(--line);border-radius:12px;background:var(--panel)}
.zones .lbl{display:block;color:var(--muted);font-weight:500;font-size:12px;margin-bottom:6px}
.zone{display:grid;grid-template-columns:auto minmax(0,1fr);gap:2px 10px;padding:8px 0;border-top:1px solid var(--line)}
.zone:first-of-type{border-top:0;padding-top:2px}
.zone .no{font-weight:700;color:var(--muted);grid-row:span 2}
.zone .rng{font-weight:700;font-size:17px;font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
.zone .rng .d{font-size:13px;font-weight:600;margin-left:6px}
.zone .src{font-size:13px;color:var(--muted);overflow-wrap:anywhere}
.zone .cnt{font-size:12px;color:var(--muted);font-weight:500;margin-left:6px}
.zinv{margin-top:8px;padding:8px 10px;border-radius:8px;background:var(--chip);font-size:14px;overflow-wrap:anywhere}
.znote{margin-top:6px;font-size:12px;color:var(--warn);font-weight:600}
details.more{margin-top:6px;font-size:13px} details.more summary{cursor:pointer;color:var(--accent)}
.tbtn{appearance:none;border:1px solid var(--line);background:var(--chip);color:var(--text);border-radius:999px;padding:4px 10px;font:inherit;font-size:12px;cursor:pointer}
.tbtn[aria-pressed="true"]{background:var(--accent);border-color:var(--accent);color:#fff}
.legend .tbtn{margin-left:auto}
td.pass{color:var(--muted);text-decoration:line-through;text-decoration-thickness:1px}
.tag{font-size:11px;padding:1px 6px;border-radius:999px;background:var(--chip);color:var(--muted);white-space:nowrap}
.tag.main{background:var(--target);color:#fff}
#fib h3{font-size:13px;color:var(--muted);margin:14px 0 4px;font-weight:600}
#fib table{font-size:13px} #fib td,#fib th{padding:5px 4px}
.chartbox{position:relative}
#liqcv{position:absolute;left:0;top:0;pointer-events:none;z-index:3}
.legend i.sq{width:10px;height:10px;border:0;border-radius:2px;vertical-align:-1px}
.legend .liqleg{display:none}
.legend.liqon .liqleg{display:inline}
.tbtn[disabled]{opacity:.45;cursor:not-allowed}
.tag.liq{background:var(--warnbg);color:var(--warn);font-weight:600;white-space:normal}
.liqgrid{display:grid;grid-template-columns:minmax(0,1fr);gap:12px}
@media (min-width:720px){.liqgrid{grid-template-columns:minmax(0,1fr) minmax(0,1fr)}}
.lc{display:grid;grid-template-columns:auto minmax(0,1fr) auto;gap:2px 10px;padding:7px 0;border-top:1px solid var(--line);font-variant-numeric:tabular-nums;align-items:baseline}
.lc:first-of-type{border-top:0}
.lc .no{font-weight:700;color:var(--muted)} .lc .r{font-weight:700;overflow-wrap:anywhere} .lc .u{font-weight:700;text-align:right}
.lc .d{grid-column:2 / 4;font-size:12px;color:var(--muted)}
.sideS{color:var(--liqS)} .sideL{color:var(--liqL)}
.liqlim{margin-top:10px;padding:10px 12px;border-radius:10px;background:var(--warnbg);color:var(--warn);font-size:13px;font-weight:600}
.srcs li{font-size:13px} .srcs .ok{color:var(--up);font-weight:700} .srcs .bad{color:var(--down);font-weight:700}
"""

JS = r"""
(function(){
const D = JSON.parse(document.getElementById('wave-data').textContent);
const TFS = ['w','d','4h','1h'];
const KST = 9*3600;
const fmt = v => v==null ? '-' : Math.round(v).toLocaleString('en-US');
const pct = v => { if (v==null) return ''; const x = (v/D.price-1)*100; return (x>0?'+':'')+x.toFixed(1)+'%'; };
const esc = s => String(s==null?'':s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
let tf = TFS.includes(location.hash.slice(1)) ? location.hash.slice(1) : 'd';
let sel = 0;
const css = v => getComputedStyle(document.documentElement).getPropertyValue(v).trim();

// ---------------- tabs
const tabs = document.getElementById('tabs');
tabs.innerHTML = TFS.map(k => {
  const it = (D.timeframes[k].interpretations||[])[0];
  const v = it ? `<small class="${it.next_dir>0?'up':'down'}">${esc(it.view)}</small>` : '<small>해석 없음</small>';
  return `<button class="tab" role="tab" id="tab-${k}" aria-controls="tfpanel" data-tf="${k}">${esc(D.timeframes[k].name)}${v}</button>`;
}).join('');
tabs.addEventListener('click', e => { const b = e.target.closest('.tab'); if (b) { tf = b.dataset.tf; sel = 0; history.replaceState(null,'','#'+tf); draw(); }});

// ---------------- chart
let chart=null, candle=null, line=null, plines=[], fibOn=true;
const el = document.getElementById('chart');
function theme(){
  return {layout:{background:{type:'solid',color:css('--panel')},textColor:css('--muted'),
          fontFamily:'-apple-system,BlinkMacSystemFont,"Apple SD Gothic Neo","Noto Sans KR",sans-serif'},
          grid:{vertLines:{color:css('--grid')},horzLines:{color:css('--grid')}},
          rightPriceScale:{borderColor:css('--line')}, timeScale:{borderColor:css('--line')}};
}
function initChart(){
  if (!window.LightweightCharts){ el.innerHTML = '<div class="empty">차트 라이브러리를 불러오지 못했습니다. 아래 PNG 스냅숏을 보세요.</div>'; return; }
  chart = LightweightCharts.createChart(el, Object.assign(theme(), {width:el.clientWidth, height:el.clientHeight,
    crosshair:{mode:0}, localization:{locale:'ko-KR', priceFormatter:p => Math.round(p).toLocaleString('en-US')},
    timeScale:{borderColor:css('--line'), rightOffset:6, minBarSpacing:0.05}}));
  candle = chart.addCandlestickSeries({upColor:css('--up'),downColor:css('--down'),wickUpColor:css('--up'),
    wickDownColor:css('--down'),borderVisible:false,priceLineVisible:false});
  line = chart.addLineSeries({color:css('--wave'),lineWidth:2,priceLineVisible:false,lastValueVisible:false,
    crosshairMarkerVisible:false});
  new ResizeObserver(() => chart.resize(el.clientWidth, el.clientHeight)).observe(el);
  const mq = matchMedia('(prefers-color-scheme: dark)');
  (mq.addEventListener ? mq.addEventListener.bind(mq,'change') : mq.addListener.bind(mq))(() => {
    chart.applyOptions(theme());
    candle.applyOptions({upColor:css('--up'),downColor:css('--down'),wickUpColor:css('--up'),wickDownColor:css('--down')});
    line.applyOptions({color:css('--wave')}); drawInterp();
  });
}
function drawCandles(){
  if (!chart) return;
  const T = D.timeframes[tf];
  candle.setData(T.candles.map(b => ({time:b.t+KST, open:b.o, high:b.h, low:b.l, close:b.c})));
  chart.priceScale('right').applyOptions({mode: T.log_scale ? 1 : 0});
  chart.applyOptions({timeScale:{timeVisible: tf==='4h'||tf==='1h', secondsVisible:false}});
}
function drawInterp(){
  if (!chart) return;
  const T = D.timeframes[tf], it = (T.interpretations||[])[sel];
  plines.forEach(p => candle.removePriceLine(p)); plines = [];
  if (!it){ line.setData([]); line.setMarkers([]); chart.timeScale().fitContent(); return; }
  const pts = it.points;
  line.setData(pts.map(p => ({time:p.t+KST, value:p.price})));
  const col = css('--wave');
  line.setMarkers(pts.map((p,i) => {
    const ref = i>0 ? pts[i-1].price : pts[i+1].price;
    const high = i>0 ? p.price > ref : p.price > ref;
    return {time:p.t+KST, position: high ? 'aboveBar':'belowBar', color:col, shape:'circle', text:p.label};
  }));
  plines.push(candle.createPriceLine({price:it.invalidation.price, color:css('--inv'), lineWidth:1, lineStyle:2,
    axisLabelVisible:true, title:'무효화'}));
  const tg = it.target;
  if (tg) plines.push(candle.createPriceLine({price:tg.price, color:css('--target'), lineWidth:2, lineStyle:1,
    axisLabelVisible:true, title:'목표'}));
  (it.targets||[]).filter(t => (!tg || t.price !== tg.price) && !t.unrealistic).forEach(t =>
    plines.push(candle.createPriceLine({price:t.price, color:css('--target'), lineWidth:1, lineStyle:1,
      axisLabelVisible:false, title:t.name})));
  const F = T.fib;
  if (fibOn && F){
    const sc = T.log_scale ? 'log' : 'lin';
    F.rows.filter(r => r.kind==='ext' || [0.382,0.5,0.618].includes(r.ratio)).forEach(r => { if (r[sc]!=null)
      plines.push(candle.createPriceLine({price:r[sc], color:css('--muted'), lineWidth:1, lineStyle:4,
        axisLabelVisible:false, title:'피보 '+r.label.replace(' 되돌림','')+(T.log_scale?'(로그)':'(선형)')})); });
  }
  const c = T.candles, last = c[c.length-1].t + KST;
  const from = Math.min(pts[0].t + KST, c[Math.max(0, c.length-120)].t + KST);
  const span = last - from;
  try { chart.timeScale().setVisibleRange({from: from - span*0.04, to: last}); }
  catch(e){ chart.timeScale().fitContent(); }
}

// ---------------- interpretation switcher + card
function dirChip(it){ return `<span class="chip ${it.next_dir>0?'up':'down'}">${esc(it.view)} · 다음 ${it.next_dir>0?'상승':'하락'}</span>`; }
function card(it){
  if (!it) return '<div class="empty">이 시간 관점에서는 규칙을 통과한 카운트가 없습니다.</div>';
  const rows = it.points.map(p => `<tr><td><b>${esc(p.label)}</b></td><td>${esc(p.time_kst)}</td><td class="num">${fmt(p.price)}</td></tr>`).join('');
  const tg = it.target;
  const tgHtml = tg ? `<div class="big tgt">${fmt(tg.price)} <span class="note">${pct(tg.price)}</span></div><div>${esc(tg.method)} <span class="note">(${esc(tg.name)})</span></div>`
     : ((it.targets||[]).some(t => t.unrealistic) ? '<div class="note">계산된 목표가 현재가에서 70% 넘게 떨어져 있어 비현실적 목표로 보고 참고에서 뺐습니다 (요약·알림·채점 제외).</div>'
       : '<div class="note">현재가 기준 다음 방향 쪽에 남은 목표가 없습니다 (이미 지나감).</div>');
  const trows = (it.targets||[]).map(t => {
    const ahead = it.next_dir*(t.price - D.price) > 0;
    const tag = t.unrealistic ? '<span class="tag">비현실적·참고 제외</span>' : (tg && t.price===tg.price ? '<span class="tag main">주 목표</span>' : (ahead ? '' : '<span class="tag">지남</span>'));
    return `<tr${t.unrealistic?' style="opacity:.55"':''}><td class="num"><b>${fmt(t.price)}</b></td><td class="num">${pct(t.price)}</td><td>${esc(t.method)} ${tag}<div class="note">${esc(t.name)}</div></td></tr>`;}).join('');
  const others = trows ? `<div class="tblwrap" style="margin-top:8px"><table><thead><tr><th class="num">목표가</th><th class="num">현재가 대비</th><th>계산법</th></tr></thead><tbody>${trows}</tbody></table></div>` : '';
  const pen = (it.penalties||[]).length ? '<ul class="plain">'+it.penalties.map(p => `<li>${esc(p.ko)} <span class="note">[${esc(p.raw)}]</span></li>`).join('')+'</ul>'
     : '<div class="note">표시된 감점 사유 없음.</div>';
  const alts = (it.alt_starts||[]).length ? `<h3>같은 꼭짓점, 다른 시작점 (${it.alt_starts.length}개 묶음)</h3><ul class="plain">`+
     it.alt_starts.map(a => `<li>0 = ${esc(a.time_kst)} · ${fmt(a.price)} (점수 ${a.score})</li>`).join('')+'</ul>' : '';
  return `<div class="card">
    <h2>${esc(it.name_ko)}</h2><div class="en">${esc(it.name_en)}</div>
    <div class="chips">${dirChip(it)}<span class="chip">${it.complete?'완성된 패턴':'진행 중'}</span><span class="chip">점수 ${it.score}</span><span class="chip">카운트 ${it.n_counts}개 묶음</span></div>
    <h3>꼭짓점 (KST)</h3><div class="tblwrap"><table><thead><tr><th>라벨</th><th>날짜</th><th class="num">가격</th></tr></thead><tbody>${rows}</tbody></table></div>
    ${it.ratios?`<div class="note" style="margin-top:6px">파동 길이 비율: ${esc(it.ratios)}</div>`:''}
    <h3>근거 — 통과한 NEoWave 규칙</h3><ul class="plain">${it.rules.map(r => `<li>${esc(r)}</li>`).join('')}</ul>
    <h3>목표가와 계산법 (전체 ${(it.targets||[]).length}개)</h3>${tgHtml}${others}
    <h3>무효화 가격</h3><div class="big inv">${fmt(it.invalidation.price)} <span class="note">${pct(it.invalidation.price)}</span></div><div>${esc(it.invalidation.meaning)}</div>
    <h3>감점 이유</h3>${pen}
    <div class="note" style="margin-top:6px">점수 = 100 − 규칙 감점 − 하위 구조 감점 + 피보나치 비율 가점 + 파동 수 가점 (진행 중이면 −6). 작은 감점은 사유가 따로 표시되지 않을 수 있습니다.</div>
    ${alts}
  </div>`;
}
function drawSide(){
  const T = D.timeframes[tf], its = T.interpretations||[];
  document.getElementById('alts').innerHTML = its.map((it,i) =>
    `<button class="alt" aria-pressed="${i===sel}" data-i="${i}">해석 ${i+1} · ${esc(it.name_ko)} · ${it.next_dir>0?'상승':'하락'} · ${Math.round(it.score)}점</button>`).join('');
  document.getElementById('card').innerHTML = card(its[sel]);
  document.getElementById('png').href = T.img;
  document.getElementById('png').textContent = `${T.name} PNG 스냅숏`;
}
document.getElementById('alts').addEventListener('click', e => { const b = e.target.closest('.alt'); if (b){ sel = +b.dataset.i; drawSide(); drawInterp(); }});

function drawFib(){
  const T = D.timeframes[tf], F = T.fib, box = document.getElementById('fib');
  if (!F){ box.innerHTML = '<h3>피보나치 표</h3><div class="note">1위 해석에서 기준 스윙을 찾지 못했습니다.</div>'; return; }
  const cell = (v, passed) => v==null ? '<td class="num">-</td>' : `<td class="num${passed?' pass':''}">${fmt(v)}<div class="note">${pct(v)}${passed?' · 지남':''}</div></td>`;
  const row = r => `<tr><td>${esc(r.label)}</td>${cell(r.log, r.log_passed)}${cell(r.lin, r.lin_passed)}</tr>`;
  const retr = F.rows.filter(r => r.kind==='retr'), ext = F.rows.filter(r => r.kind==='ext');
  const head = '<thead><tr><th>레벨</th><th class="num">로그 가격</th><th class="num">선형 가격</th></tr></thead>';
  box.innerHTML = `<h3>피보나치 표 · ${esc(T.name)} 1위 해석 기준</h3><div class="note">${esc(F.basis)} 로그 = 등락률(%) 기준, 선형 = 가격 차 기준. 취소선 = 이미 지나간 레벨.${T.log_scale?' 차트(로그 축)에는 로그 값을 그림.':' 차트에는 선형 값을 그림.'}</div>
    <div class="tblwrap"><table>${head}<tbody>${retr.map(row).join('')}</tbody></table></div>
    ${ext.length?`<h3>현재 ${F.swing_dir>0?'하락':'상승'} 구간 확장 (첫 파동 × k, 반등 꼭짓점에서)</h3><div class="tblwrap"><table>${head}<tbody>${ext.map(row).join('')}</tbody></table></div>`:''}
    ${F.secondary?`<h3>직전 반등 되돌림</h3><div class="note">${esc(F.secondary.basis)}</div><div class="tblwrap"><table>${head}<tbody>${F.secondary.rows.map(row).join('')}</tbody></table></div>`:''}`;
}
function zoneHtml(z, i){
  const rng = z.low===z.high ? fmt(z.low) : `${fmt(z.low)} ~ ${fmt(z.high)}`;
  const src = z.sources.slice(0,6).map(x => `${esc(x.text)} ${fmt(x.price)}`).join(' · ') + (z.sources.length>6 ? ` 외 ${z.sources.length-6}개` : '');
  const lq = z.liq ? `<div><span class="tag liq">청산 클러스터 겹침 · ${z.liq.side==='short'?'숏':'롱'} 청산 ${fmt(z.liq.low)}~${fmt(z.liq.high)} 추정 ${esc(z.liq.usd_ko)}</span></div>` : '';
  return `<div class="zone"><span class="no">${i}</span><div class="rng">${rng}<span class="d ${z.dist_pct<0?'inv':'tgt'}">${z.dist_pct>0?'+':''}${z.dist_pct}%</span><span class="cnt">독립 관점 ${z.n_tf}개(가중 ${z.weight}) · 계산법 ${z.n_methods}개</span></div><div class="src">${src}</div>${lq}</div>`;
}
function drawZones(){
  const Z = D.zones, box = document.getElementById('zonebody');
  if (!Z || !(Z.zones||[]).length){ box.innerHTML = '<div class="note">현재가 앞쪽에 남은 목표가·피보나치 레벨이 없습니다.</div>'; return; }
  const more = (Z.more||[]).length ? `<details class="more"><summary>다른 구간 ${Z.more.length}개 더 보기</summary>${Z.more.map((z,i) => zoneHtml(z, i+4)).join('')}</details>` : '';
  const near = (Z.near||[]).length ? `<div class="zinv"><b>${esc(Z.near_label||'현재가 근처')}</b> <span class="note">(현재가 ${Z.near_pct}% 안 · 목표 아님)</span>`+
     Z.near.map(z => `<div class="src">${z.low===z.high?fmt(z.low):fmt(z.low)+' ~ '+fmt(z.high)} (${z.dist_pct>0?'+':''}${z.dist_pct}%) · ${z.sources.slice(0,4).map(x => esc(x.text)).join(' · ')}${z.sources.length>4?' 외 '+(z.sources.length-4)+'개':''}</div>`).join('')+'</div>' : '';
  const inv = Z.invalidation ? `<div class="zinv"><b class="inv">무효화</b> ${esc(Z.invalidation.text)}</div>` : '';
  box.innerHTML = `<div class="note" style="margin-bottom:4px">${esc(Z.view)} 기준 · ${esc(Z.rule)}</div>` + Z.zones.map((z,i) => zoneHtml(z, i+1)).join('') + more + near + inv;
}
document.getElementById('fibbtn').addEventListener('click', e => { fibOn = !fibOn; e.currentTarget.setAttribute('aria-pressed', fibOn); drawInterp(); });


// ---------------- 청산맵 (estimated liquidation band on the 4시간·일봉 charts)
const LQ = (D.liq && D.liq.ok) ? D.liq : null;
const LIQ_TFS = ['4h','d'];
let liqOn = true, liqSig = '';
const cv = document.getElementById('liqcv'), liqbtn = document.getElementById('liqbtn');
function liqActive(){ return !!(chart && LQ && liqOn && LIQ_TFS.includes(tf)); }
function drawLiq(force){
  const ctx = cv.getContext('2d'), dpr = window.devicePixelRatio || 1;
  const W = el.clientWidth, Hh = el.clientHeight;
  if (!liqActive()){ if (cv.width){ cv.width = 0; cv.height = 0; } liqSig=''; return; }
  const psw = chart.priceScale('right').width(), tsh = chart.timeScale().height();
  const paneW = Math.max(0, W - psw), paneH = Math.max(0, Hh - tsh);
  const y0 = candle.priceToCoordinate(LQ.price), y1 = candle.priceToCoordinate(LQ.price*1.1);
  const sig = [W,Hh,psw,tsh,y0,y1].map(v => Math.round((v||0)*10)).join(',') + css('--liqS');
  if (!force && sig === liqSig) return;
  liqSig = sig;
  cv.style.width = W+'px'; cv.style.height = Hh+'px'; cv.width = Math.round(W*dpr); cv.height = Math.round(Hh*dpr);
  ctx.setTransform(dpr,0,0,dpr,0,0); ctx.clearRect(0,0,W,Hh);
  if (y0==null || y1==null) return;
  const rows = Math.ceil(paneH), Lr = new Float64Array(rows+1), Sr = new Float64Array(rows+1);
  const half = (LQ.bin_pct||0.1)/200;
  LQ.bins.forEach(b => {
    const ya = candle.priceToCoordinate(b[0]*(1+half)), yb = candle.priceToCoordinate(b[0]*(1-half));
    if (ya==null || yb==null) return;
    let a = Math.max(0, Math.floor(Math.min(ya,yb))), z = Math.min(rows, Math.ceil(Math.max(ya,yb)));
    if (z <= a) z = a+1; if (a >= rows || z <= 0) return;
    const n = z-a;
    for (let r=a; r<z && r<=rows; r++){ Lr[r] += b[1]/n; Sr[r] += b[2]/n; }
  });
  let mx = 0; for (let r=0; r<=rows; r++) mx = Math.max(mx, Lr[r], Sr[r]);
  if (mx <= 0) return;
  const maxW = paneW*0.32, cS = css('--liqS'), cL = css('--liqL');
  ctx.globalAlpha = 0.6;
  for (let r=0; r<=rows; r++){
    if (Sr[r] > 0){ ctx.fillStyle = cS; const w = Sr[r]/mx*maxW; ctx.fillRect(paneW-w, r, w, 1); }
    if (Lr[r] > 0){ ctx.fillStyle = cL; const w = Lr[r]/mx*maxW; ctx.fillRect(paneW-w, r, w, 1); }
  }
  ctx.globalAlpha = 1;
  const H = (LQ.hl && LQ.hl.bins) || [];
  let hm = 0; H.forEach(b => hm = Math.max(hm, b[1], b[2]));
  if (hm > 0) H.forEach(b => {
    const y = candle.priceToCoordinate(b[0]); if (y==null || y<0 || y>paneH) return;
    [[b[1],'--liqLh'],[b[2],'--liqSh']].forEach(([v,c]) => { if (v>0){ const w = Math.max(4, v/hm*paneW*0.16);
      ctx.fillStyle = css(c); ctx.fillRect(paneW-w, Math.round(y)-1, w, 2); }});
  });
  ctx.fillStyle = css('--muted'); ctx.font = '11px -apple-system,sans-serif'; ctx.textAlign = 'right';
  ctx.fillText('청산맵(추정)', paneW-4, 12);
}
function liqLoop(){ if (liqActive()) drawLiq(false); requestAnimationFrame(liqLoop); }
function updateLiqBtn(){
  const ok = !!LQ && LIQ_TFS.includes(tf);
  liqbtn.disabled = !ok; liqbtn.setAttribute('aria-pressed', ok && liqOn);
  liqbtn.title = !LQ ? '청산맵 데이터 없음' : (ok ? '' : '4시간·일봉 차트에서만 표시');
  document.querySelector('.legend').classList.toggle('liqon', ok && liqOn);
  drawLiq(true);
}
liqbtn.addEventListener('click', () => { liqOn = !liqOn; updateLiqBtn(); });
const usdk = v => { v = +v||0; return v>=1e8 ? '$'+(v/1e8).toFixed(1)+'억' : (v>=1e4 ? '$'+Math.round(v/1e4).toLocaleString('en-US')+'만' : '$'+Math.round(v).toLocaleString('en-US')); };
function drawLiqCard(){
  const box = document.getElementById('liqbody'), Q = D.liq;
  if (!Q){ box.innerHTML = '<div class="note">이번 빌드에는 청산맵이 없습니다.</div>'; return; }
  const srcs = (Q.sources||[]).map(x => `<li><span class="${x.ok?'ok':'bad'}">${x.ok?'수신':'실패'}</span> ${esc(x.name)} <span class="note">${esc(x.detail)}</span></li>`).join('');
  const lim = `<div class="liqlim">${esc(Q.limits||'추정치·실제 주문 아님·방향 예측 아님')}</div>`;
  if (!Q.ok){ box.innerHTML = `<div class="note">청산맵을 만들지 못했습니다: ${esc(Q.error||'')}</div><ul class="plain srcs">${srcs}</ul>${lim}`; return; }
  const row = (c,i) => `<div class="lc"><span class="no">${i+1}</span><span class="r ${c.side==='short'?'sideS':'sideL'}">${fmt(c.low)} ~ ${fmt(c.high)}</span><span class="u">${esc(c.usd_ko)}</span><span class="d">현재가 대비 ${c.dist_pct>0?'+':''}${c.dist_pct}% · 중심 ${fmt(c.peak)}</span></div>`;
  const list = (a, t) => `<div><h3 class="note" style="margin:6px 0 2px">${t}</h3>${a.length?a.map(row).join(''):'<div class="note">없음</div>'}</div>`;
  const imb = (Q.imbalance||[]).map(m => `<li>±${m.span_pct}% 안: 위(숏 청산) ${esc(m.above_ko)} / 아래(롱 청산) ${esc(m.below_ko)} → <b>${m.ratio==null?'-':m.ratio+'배'}</b> ${m.ratio==null?'':(m.ratio>1.15?'(위쪽이 더 두꺼움)':(m.ratio<0.87?'(아래쪽이 더 두꺼움)':'(비슷함)'))}</li>`).join('');
  const V = Q.validation;
  const vs = V ? `<p class="note" style="margin:4px 0 0">${esc(V.from_utc)} UTC 이후 ${V.hours}시간. 예측한 상위 3개 클러스터에 가격이 닿은 시간 ${V.n_touch}번 중 <b>${V.n_hit}번(${V.hit_rate==null?'-':V.hit_rate+'%'})</b>에 실제 청산 급증(${esc(V.spike_rule)})이 같이 있었습니다.
     비교: 아무 시간이나 고르면 롱 ${V.long.base_rate??'-'}% · 숏 ${V.short.base_rate??'-'}%, <b>같은 크기로 움직였지만 클러스터에 안 닿은 시간은 롱 ${V.long.ctrl_rate??'-'}% · 숏 ${V.short.ctrl_rate??'-'}%</b>.
     (롱 ${V.long.n_hit}/${V.long.n_touch}, 숏 ${V.short.n_hit}/${V.short.n_touch}) 모델이 지운 양과 실제 청산액의 순위 상관 ${V.rank_corr??'-'}.
     → 큰 움직임이면 원래 청산이 많이 나므로, 클러스터만의 추가 효과는 '터치 적중률 − 안 닿은 시간 비율' 정도로 보세요.</p>` : '<p class="note">Gate.io 실제 청산 기록이 부족해 검증 수치가 없습니다.</p>';
  const H = Q.hl;
  let hl = '<div class="note">하이퍼리퀴드 실제 포지션 데이터 없음.</div>';
  if (H){
    const lt = Object.entries(H.long_to||{}).sort((a,b)=>b[0]-a[0]).map(([k,v]) => `<li>${fmt(+k)}까지 내리면: 롱 ${usdk(v)}</li>`).join('');
    const st = Object.entries(H.short_to||{}).sort((a,b)=>a[0]-b[0]).map(([k,v]) => `<li>${fmt(+k)}까지 오르면: 숏 ${usdk(v)}</li>`).join('');
    const topb = (i, cls) => (H.bins||[]).filter(b => b[i]>0).sort((a,b)=>b[i]-a[i]).slice(0,3).map(b => `<span class="${cls}">${fmt(b[0])} ${usdk(b[i])}</span>`).join(' · ') || '없음';
    hl = `<p class="note" style="margin:2px 0 6px">리더보드 상위 ${H.n_addr}개 주소(계정가치·30일 거래량 기준)의 BTC 포지션 청산가를 실제로 조회해 0.5% 칸으로 합산. 조회 ${esc((H.asof_utc||'').slice(0,16))} UTC.</p>
      <div>BTC 포지션 ${H.n_pos}개 · 롱 ${H.n_long}개 ${usdk(H.long_usd)} · 숏 ${H.n_short}개 ${usdk(H.short_usd)}</div>
      <div class="liqgrid" style="margin-top:6px"><ul class="plain">${lt||'<li class="note">현재가 아래 기준가 없음</li>'}</ul><ul class="plain">${st||'<li class="note">현재가 위 기준가 없음</li>'}</ul></div>
      <div class="note" style="margin-top:4px">가장 큰 칸 — 숏: ${topb(2,'sideS')} / 롱: ${topb(1,'sideL')}</div>`;
  }
  const okx = Q.okx_recent ? `<li>OKX 최근 실제 청산 ${Q.okx_recent.n}건(약 ${Q.okx_recent.minutes}분, ~${esc(Q.okx_recent.until_utc)} UTC): 롱 ${esc(Q.okx_recent.long_ko)} · 숏 ${esc(Q.okx_recent.short_ko)}</li>` : '';
  const ven = (Q.venues||[]).map(v => `${esc(v.name)} ${v.bars}시간(~${esc(v.last_utc)})`).join(' · ');
  box.innerHTML = `<p class="note" style="margin:0 0 8px">기준 ${esc(Q.asof_kst)} KST · 현재가 ${fmt(Q.price)} · 4시간·일봉 차트 오른쪽 띠로도 표시 (주황 = 위쪽 숏 청산, 파랑 = 아래쪽 롱 청산)</p>
    <div class="liqgrid">${list(Q.top_above||[], '위쪽 숏 청산 클러스터 상위 3 (가격이 오르면 터짐)')}${list(Q.top_below||[], '아래쪽 롱 청산 클러스터 상위 3 (가격이 내리면 터짐)')}</div>
    <h3 class="note" style="margin:12px 0 2px">위아래 불균형 (위 ÷ 아래)</h3><ul class="plain">${imb}</ul>
    <h3 class="note" style="margin:12px 0 2px">하이퍼리퀴드 실제 포지션 (상위 ${H?H.n_addr:'N'}개 주소, 전체 아님)</h3>${hl}
    <h3 class="note" style="margin:12px 0 2px">검증 — 과거 클러스터 터치 vs Gate.io 실제 청산</h3>${vs}
    <h3 class="note" style="margin:12px 0 2px">데이터 출처</h3><ul class="plain srcs">${srcs}${okx}</ul>
    <div class="note">모델에 들어간 OI: ${ven||'-'}</div>
    <details class="more"><summary>계산 방법</summary><p class="note">${esc(Q.method||'')}</p></details>
    ${lim}`;
}

function draw(){
  TFS.forEach(k => document.getElementById('tab-'+k).setAttribute('aria-selected', k===tf));
  drawCandles(); drawSide(); drawInterp(); drawFib(); updateLiqBtn();
}

// ---------------- grading + backtests
function gradeTable(rows, head){
  if (!rows.length) return '<div class="note">아직 채점할 기록이 없습니다.</div>';
  return `<div class="tblwrap"><table><thead><tr><th>${head}</th><th class="num">건수</th><th class="num">목표 먼저</th><th class="num">무효화 먼저</th><th class="num">미결</th><th class="num">적중률</th></tr></thead><tbody>`+
    rows.map(r => `<tr><td>${esc(r.label)}</td><td class="num">${r.n}</td><td class="num">${r.target}</td><td class="num">${r.invalid}</td><td class="num">${r.open + r.no_target}</td><td class="num">${r.hit_rate==null?'-':r.hit_rate+'%'}</td></tr>`).join('')+'</tbody></table></div>';
}
function drawGrading(){
  const G = D.grading||{}, TFN = {w:'주봉',d:'일봉','4h':'4시간','1h':'1시간'}, OUT = {target:'목표 먼저',invalid:'무효화 먼저',open:'미결',no_target:'목표 없음'};
  const byTf = (G.by_tf||[]).map(r => Object.assign({label:TFN[r.key]||r.key}, r));
  const fam = {}; TFS.forEach(k => (D.timeframes[k].interpretations||[]).forEach(i => fam[i.family]=i.family_ko));
  const byPat = (G.by_pattern||[]).map(r => Object.assign({label:fam[r.key]||r.key}, r));
  const recent = (G.predictions||[]).slice(0,12).map(p => `<tr><td>${esc(TFN[p.tf])}</td><td>${esc(p.name_ko)}</td><td>${esc((p.start_utc||'').slice(0,16))}</td><td class="num">${fmt(p.target)}</td><td class="num">${fmt(p.invalidation)}</td><td>${esc(OUT[p.outcome]||p.outcome)}</td></tr>`).join('');
  document.getElementById('grading').innerHTML =
    `<p class="note">${esc(G.rule||'')} 기록 시작: ${esc((G.first_run||'-').slice(0,16))} UTC · 실행 ${G.n_runs||0}회. 과거 구간을 거꾸로 채워 넣지 않았습니다 — 지금부터 쌓이는 기록만 셉니다.</p>
     <h3 class="note">시간 관점별</h3>${gradeTable(byTf,'관점')}
     <h3 class="note">패턴별</h3>${gradeTable(byPat,'패턴')}
     <h3 class="note">최근 1위 해석</h3>${recent?`<div class="tblwrap"><table><thead><tr><th>관점</th><th>해석</th><th>시작(UTC)</th><th class="num">목표</th><th class="num">무효화</th><th>결과</th></tr></thead><tbody>${recent}</tbody></table></div>`:'<div class="note">없음</div>'}`;
}
document.getElementById('bt').innerHTML = (D.backtests||[]).map(b => `<li><b>${esc(b.name)}</b> — ${esc(b.result)} <span class="note">(${esc(b.file)})</span></li>`).join('');

initChart(); drawZones(); drawLiqCard(); draw(); drawGrading(); requestAnimationFrame(liqLoop);
window.__waveMapReady = true;
})();
"""


def render_html(data: dict) -> str:
    s = data["summary"]
    blob = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    cls = "conflict" if s["conflict"] else "agree"
    return f"""<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>파동 지도 BTC</title>
<meta name="description" content="BTC 주봉·일봉·4시간·1시간 자동 파동 카운팅 해석. {_esc(data['disclaimer'])}">
<style>{CSS}</style>
</head>
<body>
<div class="wrap">
<header>
  <div class="brand"><h1>파동 지도 · BTC</h1><span class="sub">NEoWave 자동 카운팅 해석</span></div>
  <div class="price">${data['price']:,.0f}</div>
  <div class="asof">기준 {_esc(data['asof_kst'])} KST · {_esc(data['asof_utc'][:16])} UTC (마감된 봉까지)</div>
  <div class="disc" role="note">{_esc(data['disclaimer'])}</div>
  <div class="summary"><span class="lbl">관점별 1위 해석</span><span class="{cls}">{_esc(s['line'])}</span></div>
  <section class="zones" aria-label="목표 구간"><span class="lbl">목표 구간 · 서로 독립된 관점의 목표가·피보나치가 겹치는 가격대 (상위 3)</span><div id="zonebody"></div>
    <div class="znote">{_esc(ZONE_NOTE)}</div></section>
</header>
<nav class="tabs" id="tabs" role="tablist" aria-label="시간 관점"></nav>
<div class="main" id="tfpanel" role="tabpanel">
  <div class="panel">
    <div class="chartbox"><div id="chart" aria-label="캔들 차트와 파동 라벨"></div><canvas id="liqcv" aria-hidden="true"></canvas></div>
    <div class="legend"><span><i style="border-color:var(--wave)"></i>파동 꼭짓점 연결</span><span><i style="border-top-style:dashed;border-color:var(--inv)"></i>무효화</span><span><i style="border-top-style:dotted;border-color:var(--target)"></i>목표 (굵은 선 = 주 목표)</span><span><i style="border-top-style:dotted;border-color:var(--muted)"></i>피보나치</span><span class="liqleg"><i class="sq" style="background:var(--liqS)"></i>숏 청산(위·추정)</span><span class="liqleg"><i class="sq" style="background:var(--liqL)"></i>롱 청산(아래·추정)</span><span class="liqleg"><i style="border-color:var(--liqSh)"></i><i style="border-color:var(--liqLh);margin-left:-3px"></i>하이퍼리퀴드 실제(일부)</span><button class="tbtn" id="liqbtn" aria-pressed="true" title="4시간·일봉 차트에서만">청산맵 표시</button><button class="tbtn" id="fibbtn" aria-pressed="true" style="margin-left:0">피보나치 표시</button></div>
    <div class="note" style="margin-top:6px">시간축은 한국 시간(KST). 라벨 뒤 ?는 아직 진행 중인 꼭짓점. <a id="png" href="#">PNG</a></div>
    <div id="fib"></div>
  </div>
  <div class="panel">
    <div class="alts" id="alts" aria-label="해석 선택"></div>
    <div id="card"></div>
  </div>
</div>
<section class="block panel" id="liq" aria-label="청산맵"><h2>청산맵 <span class="note">(추정 · 시장 전체 아님)</span></h2><div id="liqbody"></div></section>
<section class="block panel"><h2>채점 기록</h2><div id="grading"></div></section>
<section class="block panel"><h2>과거 백테스트 결과 요약</h2>
  <p class="note">이 카운팅 엔진으로 만든 매매 규칙은 모든 검증에서 불합격했습니다. 그래서 이 페이지는 진입·손절을 내지 않고 해석만 보여 줍니다.</p>
  <ul class="plain bt" id="bt"></ul>
</section>
<footer>
  <div>데이터: {_esc(data['source'])}</div>
  <div>엔진: {_esc(data['engine'])}</div>
  <div>생성 {_esc(data['generated_utc'][:19])} UTC · 차트 TradingView Lightweight Charts (Apache-2.0)</div>
  <div style="margin-top:6px;font-weight:600">{_esc(data['disclaimer'])}</div>
</footer>
</div>
<script type="application/json" id="wave-data">{blob}</script>
<script src="{LWC}"></script>
<script>{JS}</script>
</body>
</html>
"""
