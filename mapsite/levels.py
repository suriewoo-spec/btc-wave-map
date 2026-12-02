"""Fibonacci table per timeframe and 목표 구간 (target-zone confluence) across timeframes.

Fibonacci swing for the #1 interpretation of a timeframe (shown for 하락 해석; mirrored for 상승):
  * top T = last point of the pattern if it is complete (a complete pattern followed by a fall
    ends on a high), else the highest point of the (still running) pattern;
  * the swing low L is found by walking back over the pivots of ALL interpretations of that
    timeframe (unconfirmed '?' points left out): keep taking earlier, lower lows until the fall
    into the current low (from the highest pivot between it and the next earlier lower low) is
    at least DEGREE_RATIO of the rise L -> T in log terms. That fall marks the start of the
    up-swing of this degree (weekly: 2022-11 low -> 2025-10 top), or a pivot above T stops it.
  * retracements 23.6..78.6% of L->T in linear AND log price;
  * extensions of the current down-leg: first wave W1 = T -> first low L1 after T, bounce high
    B1 = next higher pivot; levels B1 - k*(T-L1) (linear) and B1*(L1/T)^k (log), k=1,1.272,1.618.
  * 'passed' = price has already gone through the level since T (since B1 for extensions).

목표 구간: all realistic targets ahead of price + not-yet-reached fib levels ahead of price from the
top-2 interpretations (in the overall #1 direction) of every timeframe, clustered so that every
cluster spans at most CLUSTER_PCT, ranked by (distinct timeframes, sources, distance).
Information only: computed levels, no forecast.
"""
from __future__ import annotations

import math
import re

RETR = (0.236, 0.382, 0.5, 0.618, 0.786)
EXTS = (1.0, 1.272, 1.618)
DEGREE_RATIO = 0.5
CLUSTER_PCT = 0.025
MAX_DIST = 0.70
TF_KO = {"w": "주봉", "d": "일봉", "4h": "4시간", "1h": "1시간"}
ZONE_NOTE = "목표 구간은 계산 결과이며 도달을 예측·보장하지 않음"


def _r(x):
    return None if x is None else round(float(x), 1)


def pivot_union(its: list[dict]) -> list[tuple[int, float]]:
    """(unix time, price) of every confirmed point of every interpretation, sorted by time."""
    pts: dict[int, float] = {}
    for it in its:
        for p in it.get("points", []):
            if str(p["label"]).endswith("?"):
                continue
            pts.setdefault(int(p["t"]), float(p["price"]))
    return sorted(pts.items())


def swing_anchor(pivots, t_end: int, p_end: float, e: int, ratio: float = DEGREE_RATIO):
    """Start of the swing that ends at (t_end, p_end). e=+1: the swing ends on a top (find its
    low); e=-1: ends on a bottom (find its high). Returns (t, price) or None."""
    start, between = None, None
    for t, p in reversed([q for q in pivots if q[0] < t_end]):
        if e * (p - p_end) >= 0:  # a pivot beyond the end: the swing cannot start earlier
            break
        if start is None or e * (p - start[1]) < 0:  # new, lower low (e=+1)
            if start is not None and between is not None:
                fall = abs(math.log(between / start[1]))
                rise = abs(math.log(p_end / start[1]))
                if fall >= ratio * rise:
                    break
            start, between = (t, p), None
        elif between is None or e * (p - between) > 0:
            between = p
    return start


def first_wave(pivots, t_end: int, p_end: float, e: int):
    """First wave after the extreme (t_end, p_end) and its bounce: ((t1,p1),(tb,pb)) or None.
    e=+1: T is a top, the wave goes down."""
    after = [q for q in pivots if q[0] > t_end]
    if not after or e * (after[0][1] - p_end) >= 0:
        return None
    low = after[0]
    for q in after[1:]:
        if e * (q[1] - low[1]) < 0:  # still extending the first wave
            low = q
        elif e * (q[1] - p_end) < 0:  # bounce that stays below T
            return low, q
        else:
            return None
    return None


def _extreme_since(candles, t0: int, price: float, s: int) -> float:
    """Most extreme price in direction s (s=-1 lowest low) since t0, incl. the current price."""
    if s < 0:
        return min([b["l"] for b in candles if b["t"] >= t0] + [price])
    return max([b["h"] for b in candles if b["t"] >= t0] + [price])


def _passed(level, extreme, s) -> bool:
    return level is not None and s * (extreme - level) >= 0


def _swing_rows(lo, hi, s, e, candles, price, t_end, piv=None):
    ext_since = _extreme_since(candles, t_end, price, s)
    rows = []
    for r in RETR:
        lin = hi - r * (hi - lo)
        lg = math.exp(math.log(hi) - r * (math.log(hi) - math.log(lo)))
        rows.append(dict(kind="retr", ratio=r, label=f"{r * 100:g}% 되돌림", lin=_r(lin), log=_r(lg),
                         lin_passed=_passed(lin, ext_since, s), log_passed=_passed(lg, ext_since, s)))
    wave = None
    fw = first_wave(piv, t_end, hi, e) if piv is not None else None
    if fw:
        (t1, p1), (tb, pb) = fw
        wave = dict(t1=t1, p1=_r(p1), tb=tb, pb=_r(pb))
        ext_b = _extreme_since(candles, tb, price, s)
        for k in EXTS:
            lin = pb - k * (hi - p1) if e > 0 else pb + k * (p1 - hi)
            lin = lin if lin > 0 else None
            lg = pb * (p1 / hi) ** k
            rows.append(dict(kind="ext", ratio=k, label=f"{k:g} 확장", lin=_r(lin), log=_r(lg),
                             lin_passed=_passed(lin, ext_b, s), log_passed=_passed(lg, ext_b, s)))
    return rows, wave


def fib_table(its: list[dict], candles: list[dict], price: float) -> dict | None:
    """Fibonacci tables for the #1 interpretation of one timeframe (see module doc).
    Main: the swing the #1 interpretation retraces = pattern start -> pattern extreme (highest
    point for a 하락 view), e.g. daily terminal 24,920 -> 126,272. If the log 50% level of that
    swing is unrealistic (>70% from price, e.g. weekly 751 -> 126,272) the start falls back to the
    degree low found by swing_anchor (weekly 2022-11 15,479). Extensions of the leg after the extreme.
    Secondary '직전 반등 되돌림': the last leg ending at the pattern's last point (complete patterns),
    shown only when it differs from the main swing."""
    if not its:
        return None
    top = its[0]
    s = int(top["next_dir"])
    e = -s  # +1: swing ends on a top
    pts = [(int(p["t"]), float(p["price"])) for p in top["points"]]
    ext = max(pts, key=lambda q: e * q[1])
    piv = pivot_union(its)
    for q in (ext, pts[-1]):
        if q not in piv and not str(top["points"][pts.index(q)]["label"]).endswith("?"):
            piv = sorted(piv + [q])
    start = pts[0] if pts[0] != ext else None
    how = "패턴 시작점"
    if start is not None:
        mid = math.sqrt(start[1] * ext[1])
        if abs(mid / price - 1) > MAX_DIST:
            start = None
    if start is None:
        start = swing_anchor(piv, ext[0], ext[1], e)
        how = "이 관점 피벗 기준 같은 차수 저점" if e > 0 else "이 관점 피벗 기준 같은 차수 고점"
    if start is None:
        return None
    lo, hi = start[1], ext[1]
    rows, wave = _swing_rows(lo, hi, s, e, candles, price, ext[0], piv)
    sw = "상승" if e > 0 else "하락"
    secondary = None
    if top["complete"] and pts[-1] != ext:
        st2 = swing_anchor(piv, pts[-1][0], pts[-1][1], e)
        if st2 is not None and st2 != start:
            r2, _ = _swing_rows(st2[1], pts[-1][1], s, e, candles, price, pts[-1][0])
            secondary = dict(start=dict(t=st2[0], price=_r(st2[1])), end=dict(t=pts[-1][0], price=_r(pts[-1][1])),
                             rows=r2, basis=f"직전 반등 {st2[1]:,.0f} → {pts[-1][1]:,.0f} (1위 해석의 마지막 꼭짓점까지)의 되돌림.")
    return dict(
        interp_id=top["id"], next_dir=s, swing_dir=e,
        start=dict(t=start[0], price=_r(lo)), end=dict(t=ext[0], price=_r(hi)),
        first_wave=wave, rows=rows, secondary=secondary,
        basis=(f"1위 해석이 되돌리는 {sw} 스윙 {lo:,.0f} → {hi:,.0f} (시작 = {how})."
               + (f" 확장 = 꼭짓점 뒤 첫 {'하락' if e > 0 else '상승'}파 {hi:,.0f}→{wave['p1']:,.0f}을 반등 꼭짓점 {wave['pb']:,.0f}에서 투영."
                  if wave else " 꼭짓점 뒤 첫 파동+반등이 아직 없어 확장은 계산하지 않음.")),
    )


# ------------------------------------------------------------------ short labels
def short_target(name: str) -> str:
    n = name.strip()
    m = re.fullmatch(r"([\d.]+)% retr", n)
    if m:
        return f"패턴 {m.group(1)}% 되돌림"
    m = re.fullmatch(r"w3=([\d.]+) w1", n)
    if m:
        return f"3파={m.group(1)}×1파"
    m = re.fullmatch(r"c=([\d.]*)a", n)
    if m:
        return f"C={m.group(1) or '1'}×A"
    table = {"pattern start": "패턴 시작점", "terminal start": "종결형 시작점", "w4 end": "4파 끝",
             "g start": "g파 시작점", "0.618 widest": "삼각형 돌파 0.618", "1.0 widest": "삼각형 돌파 1.0",
             "0.382 e": "E×0.382", "0.5 e": "E×0.5", "e=0.618c": "E=0.618×C", "Y=W": "Y=W",
             "Y=0.618W": "Y=0.618×W", "w4 38.2%": "4파 38.2%"}
    if n in table:
        return table[n]
    m = re.fullmatch(r"w5=(.+)", n)
    if m:
        return "5파=" + m.group(1).replace(" w", "×").replace("w", "")
    return n


# ------------------------------------------------------------------ confluence
def overall_dir(tfs: dict) -> int:
    tops = {tf: (v.get("interpretations") or [None])[0] for tf, v in tfs.items()}
    s = sum(int(t["next_dir"]) for t in tops.values() if t)
    if s:
        return 1 if s > 0 else -1
    d = tops.get("d")
    return int(d["next_dir"]) if d else -1


TF_ORDER = ["w", "d", "4h", "1h"]
TF_WEIGHT = {"w": 3.0, "d": 2.0, "4h": 1.0, "1h": 0.5}
NEAR_PCT = 0.015


def interp_sig(it: dict) -> tuple:
    """Identity of an interpretation's pivots across timeframes: family + rounded point prices
    (a 4h and a 1h count with the same pivots open their bars at different hours)."""
    return ("i", it.get("family"), tuple(round(float(p["price"]), 1) for p in it.get("points", [])))


def tf_groups(tfs: dict) -> dict:
    """tf -> canonical group key. Timeframes whose top-2 interpretations share identical pivots
    are one independent view (union-find); the group's weight is its highest-degree member."""
    parent = {tf: tf for tf in tfs}

    def find(x):
        while parent[x] != x:
            x = parent[x]
        return x
    sigs: dict[tuple, str] = {}
    for tf in sorted(tfs, key=TF_ORDER.index):
        for it in (tfs[tf].get("interpretations") or [])[:2]:
            sg = interp_sig(it)
            if sg in sigs:
                a, b = find(sigs[sg]), find(tf)
                if a != b:
                    parent[b] = a
            else:
                sigs[sg] = tf
    return {tf: find(tf) for tf in tfs}


def _fib_levels(fib, tf, price, s, prefix, out):
    sg = ("f", fib["start"]["price"], fib["end"]["price"])
    for r in fib["rows"]:
        for sc, ko in (("log", "로그"), ("lin", "선형")):
            p = r.get(sc)
            if p is None or r.get(f"{sc}_passed") or s * (p - price) <= 0 or abs(p / price - 1) > MAX_DIST:
                continue
            out.append(dict(price=p, tf=tf, kind="fib", sig=sg + (sc, r["label"]),
                            method=f"{prefix}{r['label']}({ko})"))


def collect_levels(tfs: dict, price: float, s: int) -> list[dict]:
    """Every level ahead of price, deduplicated: the same method on the same pivots from two
    timeframes becomes ONE source listing both timeframes."""
    raw = []
    for tf, v in tfs.items():
        for it in [it for it in (v.get("interpretations") or [])[:2] if int(it["next_dir"]) == s]:
            for t in it.get("targets", []):
                p = t["price"]
                if t.get("unrealistic") or s * (p - price) <= 0:
                    continue
                raw.append(dict(price=p, tf=tf, kind="target", sig=interp_sig(it), method=short_target(t["name"])))
        fib = v.get("fib")
        if fib and int(fib["next_dir"]) == s:
            _fib_levels(fib, tf, price, s, "피보 ", raw)
            if fib.get("secondary"):
                _fib_levels(fib["secondary"], tf, price, s, "직전 반등 ", raw)
    merged: dict[tuple, dict] = {}
    for lv in raw:
        k = (lv["sig"], lv["method"], round(lv["price"], 1))
        if k in merged:
            if lv["tf"] not in merged[k]["tfs"]:
                merged[k]["tfs"].append(lv["tf"])
        else:
            merged[k] = dict(lv, tfs=[lv["tf"]])
    out = []
    for lv in merged.values():
        lv["tfs"].sort(key=TF_ORDER.index)
        lv["tf"] = lv["tfs"][0]
        lv["text"] = f"{'·'.join(TF_KO[t] for t in lv['tfs'])} {lv['method']}"
        out.append(lv)
    return out


def cluster(levels: list[dict], pct: float = CLUSTER_PCT) -> list[list[dict]]:
    """Sort by price; a level joins the current cluster while it is within pct of the cluster's
    lowest level (so every cluster spans at most pct)."""
    out: list[list[dict]] = []
    for lv in sorted(levels, key=lambda x: x["price"]):
        if out and lv["price"] <= out[-1][0]["price"] * (1 + pct):
            out[-1].append(lv)
        else:
            out.append([lv])
    return out


def rank_clusters(clusters, price: float, groups: dict | None = None) -> list[dict]:
    """Rank: weighted independent timeframes (주봉 3, 일봉 2, 4시간 1, 1시간 0.5; timeframes with
    identical pivots = one group weighted by its highest degree), then distinct methods, then distance."""
    zs = []
    for c in clusters:
        lo, hi = min(x["price"] for x in c), max(x["price"] for x in c)
        mid = (lo + hi) / 2
        tfs = sorted({t for x in c for t in x.get("tfs", [x["tf"]])}, key=TF_ORDER.index)
        g = groups or {}
        grp: dict[str, float] = {}
        for t in tfs:
            key = g.get(t, t)
            grp[key] = max(grp.get(key, 0.0), TF_WEIGHT[t])
        methods = {x.get("method", x.get("text")) for x in c}
        near = min(abs(lo / price - 1), abs(hi / price - 1))
        zs.append(dict(low=_r(lo), high=_r(hi), mid=_r(mid), dist_pct=round((mid / price - 1) * 100, 1),
                       near_pct=round(near * 100, 2), weight=round(sum(grp.values()), 1), n_tf=len(grp),
                       n_methods=len(methods), n_src=len(c), tfs=tfs,
                       sources=[dict(text=x["text"], price=x["price"], tf=x["tf"], kind=x["kind"])
                                for x in sorted(c, key=lambda x: x["price"])]))
    zs.sort(key=lambda z: (-z["weight"], -z["n_methods"], abs(z["dist_pct"])))
    return zs


def nearest_invalidation(tfs: dict, price: float, s: int) -> dict | None:
    """Invalidation prices (on the far side of price) of every interpretation in direction s.
    nearest: closest one; majority: the price beyond which at least half are invalidated."""
    inv = []
    for tf, v in tfs.items():
        for it in v.get("interpretations") or []:
            if int(it["next_dir"]) != s or it["invalidation"].get("broken_now"):
                continue
            p = it["invalidation"]["price"]
            if -s * (p - price) > 0:
                inv.append((p, tf))
    if not inv:
        return None
    inv.sort(key=lambda x: abs(x[0] - price))  # nearest first
    n = len(inv)
    near = inv[0][0]
    near_tfs = sorted({tf for p, tf in inv if p == near}, key=["w", "d", "4h", "1h"].index)
    n_near = sum(1 for p, _ in inv if p == near)
    k = math.ceil(n / 2)
    maj = inv[k - 1][0]
    n_maj = sum(1 for p, _ in inv if abs(p - price) <= abs(maj - price))
    word = "하락" if s < 0 else "상승"
    side = "위" if s < 0 else "아래"
    if n_near * 2 >= n:
        text = f"{near:,.0f} {side}로 가면 {word} 해석 대부분 무효 ({n}개 중 {n_near}개)"
    else:
        text = (f"{near:,.0f} {side}로 가면 {'·'.join(TF_KO[t] for t in near_tfs)} {word} 해석 무효 ({n}개 중 {n_near}개) · "
                f"{maj:,.0f} {side}로 가면 {word} 해석 대부분 무효 ({n}개 중 {n_maj}개)")
    return dict(price=_r(near), tfs=near_tfs, n=n_near, total=n, majority_price=_r(maj), n_majority=n_maj,
                dist_pct=round((near / price - 1) * 100, 1), text=text)


def build_zones(tfs: dict, price: float, top_n: int = 3) -> dict:
    s = overall_dir(tfs)
    zs = rank_clusters(cluster(collect_levels(tfs, price, s)), price, tf_groups(tfs))
    near = sorted([z for z in zs if z["near_pct"] < NEAR_PCT * 100], key=lambda z: z["near_pct"])
    far = [z for z in zs if z["near_pct"] >= NEAR_PCT * 100]
    w = "하락" if s < 0 else "상승"
    return dict(direction=s, view=f"{w} 해석", pct=CLUSTER_PCT * 100, near_pct=NEAR_PCT * 100,
                zones=far[:top_n], more=far[top_n:top_n + 7], near=near[:4], near_label="현재가 근처 " + ("지지" if s < 0 else "저항"),
                n_clusters=len(zs), invalidation=nearest_invalidation(tfs, price, s), note=ZONE_NOTE,
                rule=(f"관점마다 1·2위 {w} 해석의 목표가(비현실적 목표 제외)와 1위 기준 피보나치 레벨(아직 안 지난 것) 중 현재가 앞쪽만 모아 "
                      f"서로 {CLUSTER_PCT * 100:g}% 안에 드는 것끼리 묶음. 같은 꼭짓점을 쓰는 관점(예: 4시간·1시간)은 하나로 셈. "
                      "순위 = 관점 가중치 합(주봉 3·일봉 2·4시간 1·1시간 0.5) → 서로 다른 계산법 수 → 가까운 순. "
                      f"현재가에서 {NEAR_PCT * 100:g}% 안의 구간은 목표가 아니라 '현재가 근처'로 따로 표시."))


def zone_lines(zones: dict | None, n: int = 3) -> list[str]:
    if not zones or not zones.get("zones"):
        return []
    out = [f"목표 구간 ({zones['view']} 기준):"]
    for i, z in enumerate(zones["zones"][:n], 1):
        rng = f"{z['low']:,.0f}" if z["low"] == z["high"] else f"{z['low']:,.0f}~{z['high']:,.0f}"
        src = " · ".join(f"{x['text']} {x['price']:,.0f}" for x in z["sources"][:4])
        more = f" 외 {len(z['sources']) - 4}" if len(z["sources"]) > 4 else ""
        out.append(f"{i}) {rng} ({z['dist_pct']:+.1f}%) {src}{more}")
    if zones.get("near"):
        z = zones["near"][0]
        out.append(f"{zones.get('near_label', '현재가 근처')}: {z['low']:,.0f}~{z['high']:,.0f} ({z['dist_pct']:+.1f}%)")
    if zones.get("invalidation"):
        out.append("무효화: " + zones["invalidation"]["text"])
    out.append(ZONE_NOTE)
    return out
