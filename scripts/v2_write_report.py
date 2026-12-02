"""Build report/v2_report.md (Korean) from report/v2_results.json + tuning + run log."""
import copy
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from live.notify import build_messages  # noqa: E402

REPORT = Path(__file__).resolve().parent.parent / "report"
NAMES = {"S1": "S1 3파 진입", "S2": "S2 조정 끝 추세 복귀", "S3": "S3 5파 완성 후 반전", "S4": "S4 삼각형 돌파",
         "COMBINED": "S1~S4 합산(1포지션)", "S5": "S5 합의(+반익절·본절)", "EMA20/50": "참고: 4h EMA20/50"}


def f(x, pct=False, d=2):
    if x is None or (isinstance(x, float) and x != x):
        return "-"
    if x == float("inf"):
        return "∞"
    return f"{x * 100:.{d}f}%" if pct else f"{x:.{d}f}"


def why_fail(mt):
    r = []
    if mt["trades"] < 50:
        r.append(f"거래 {mt['trades']}건<50")
    if not mt["exp_pct"] > 0:
        r.append("기대값≤0")
    if not mt["pf"] >= 1.3:
        r.append(f"PF {f(mt['pf'])}<1.3")
    if not mt["maxdd"] <= 0.25:
        r.append(f"낙폭 {f(mt['maxdd'], True, 0)}>25%")
    if not (mt.get("rand_pct") or 0) >= 95:
        r.append(f"랜덤 {f(mt.get('rand_pct'), d=0)}번째<95")
    return ", ".join(r) if r else "-"


def table(res, verdict=True):
    h = ("| 셋업 | 거래수 | 승률 | 평균 R | 기대값(1회) | PF | 최대낙폭(1x) | CAGR(1x) | 샤프 | 랜덤 대비 순위 | 랜덤 95번째 기대값 |"
         + (" 판정 | 못 넘은 기준 |" if verdict else ""))
    rows = [h, "|" + "---|" * (11 + (2 if verdict else 0))]
    for k, v in res.items():
        rp = "-" if v.get("rand_pct") is None or v.get("rand_pct") != v.get("rand_pct") else f"{v['rand_pct']:.0f}번째"
        row = (f"| {NAMES.get(k, k)} | {v['trades']} | {f(v['win_rate'], True, 0)} | {f(v.get('avg_R'))} | "
               f"{f(v['exp_pct'], True)} | {f(v['pf'])} | {f(v['maxdd'], True, 0)} | {f(v['cagr'], True, 1)} | "
               f"{f(v['sharpe'])} | {rp} | {f(v.get('rand_p95'), True)} |")
        if verdict:
            vd = v.get("verdict", "ref")
            row += (f" **{vd}** | {why_fail(v) if vd == 'FAIL' else '-'} |" if vd != "ref" else " 참고 | - |")
        rows.append(row)
    return "\n".join(rows)


def lev_table(res):
    rows = ["| 셋업 | 1x 최종배수 / 낙폭 | 3x 최종 / 낙폭 / 파산확률 | 5x 최종 / 낙폭 / 파산확률 | 10x 최종 / 청산 / 파산확률 |",
            "|---|---|---|---|---|"]
    for k, v in res.items():
        g = lambda n: v["lev"][str(n)]
        rows.append(f"| {NAMES.get(k, k)} | {g(1)['final']:.2f}배 / {g(1)['maxdd'] * 100:.0f}% | "
                    f"{g(3)['final']:.2f}배 / {g(3)['maxdd'] * 100:.0f}% / {g(3)['ruin_prob'] * 100:.0f}% | "
                    f"{g(5)['final']:.2f}배 / {g(5)['maxdd'] * 100:.0f}% / {g(5)['ruin_prob'] * 100:.0f}% | "
                    f"{g(10)['final']:.2f}배 / {g(10)['liquidations']}회 / {g(10)['ruin_prob'] * 100:.0f}% |")
    return "\n".join(rows)


def compare(R):
    v1, v2 = R["HOLDOUT"]["v1"], R["HOLDOUT"]["v2"]
    rows = ["| 셋업 | v1 거래 / PF / 낙폭 / 랜덤순위 / 판정 | v2 거래 / PF / 낙폭 / 랜덤순위 / 판정 |", "|---|---|---|"]
    for k in ("S1", "S2", "S3", "S4", "COMBINED", "S5"):
        a, b = v1[k], v2[k]
        rows.append(f"| {NAMES[k]} | {a['trades']} / {f(a['pf'])} / {f(a['maxdd'], True, 0)} / {a['rand_pct']:.0f} / {a['verdict']} | "
                    f"{b['trades']} / {f(b['pf'])} / {f(b['maxdd'], True, 0)} / {b['rand_pct']:.0f} / {b['verdict']} |")
    return "\n".join(rows)


def example_messages():
    """Example notifications rendered by the real message code (synthetic position)."""
    base = {"books": {b: {"open": None} for b in ("S1", "S2", "S3", "S4", "S5")}, "closed": [], "stats": {},
            "verdicts": json.loads((REPORT / "v2_results.json").read_text())["verdict_HOLDOUT_v2"],
            "verdict_caveats": {"S4": "다른 구간 불합격: TRAIN 2019-22, 2023+ (이미 본 구간)"}, "source": "binance-usdm",
            "top": {"key": "A", "line": "triangle-contracting(완성) · 다음 상승 · 무효화 57,831 · 0 66,093 A 55,127 B 64,573 C 57,256 D 62,207 E 57,831",
                    "consensus_up": 4, "consensus_down": 1}}
    pos = dict(id="S2-7", book="S2", setup="S2", dir=1, entry=60007.0, entry_time="2026-12-02 13:00:00+00:00",
               stop=57831.0, stop_now=57831.0, tp1=64693.0, tp2=69335.0, invalidation=57831.0, be=False,
               tp1_done=False, remaining=1.0, events=[], count_line=base["top"]["line"])
    new = copy.deepcopy(base)
    new["books"]["S2"]["open"] = copy.deepcopy(pos)
    out = build_messages(base, new)
    closed = copy.deepcopy(new)
    p = closed["books"]["S2"]["open"]
    closed["books"]["S2"]["open"] = None
    p["events"] = [dict(type="SL", time="2026-12-04 09:00:00+00:00", price=57831.0, size=1.0)]
    p["pnl_pct"] = -3.77
    closed["closed"] = [p]
    closed["stats"] = {"S2": {"trades": 1, "wins": 0, "sum_pnl_pct": -3.77, "pf": None}}
    out += build_messages(new, closed)
    chg = copy.deepcopy(closed)
    chg["top"] = {"key": "B", "line": "zigzag-partial(진행 중) · 다음 하락 · 무효화 61,479 · 0 62,207 A 57,831 B 61,479 C? 58,900",
                  "consensus_up": 1, "consensus_down": 4}
    chg["last_invalidated"] = {"key": "A", "level": 57831.0, "time": "2026-12-04 09:00:00+00:00", "line": base["top"]["line"]}
    out += build_messages(closed, chg)
    return out


def extras_section():
    f_ = REPORT / "v2x_extras_results.json"
    if not f_.exists():
        return ""
    X = json.loads(f_.read_text())
    names = {"baseline v2": "기준(v2 고정)", "exit": "동적 무효화 청산", "tp": "매물대 TP", "stop": "매물대 손절",
             "filt": "매물대 진입 필터", "chosen set": "선택 조합"}
    rows = ["| 구성 | 옵션 | 합산 거래 | 합산 PF | 기대값 | 최대낙폭 | 승률 |", "|---|---|---|---|---|---|---|"]
    for r in X["ablation_train"]:
        mm = r["m"]
        rows.append(f"| {names.get(r['name'], r['name'])} | {r['ext'] or '-'} | {mm['trades']} | {f(mm['pf'])} | "
                    f"{f(mm['exp_pct'], True)} | {f(mm['maxdd'], True, 0)} | {f(mm['win_rate'], True, 0)} |")
    def cmp(label):
        out = ["| 셋업 | v2 거래 / PF / 기대값 / 낙폭 / 랜덤 | v2+추가 거래 / PF / 기대값 / 낙폭 / 랜덤 / 판정 |", "|---|---|---|"]
        a, b = X[label]["v2"], X[label]["v2+extras"]
        for k in ("S1", "S2", "S3", "S4", "COMBINED", "S5"):
            u, v = a[k], b[k]
            out.append(f"| {NAMES[k]} | {u['trades']} / {f(u['pf'])} / {f(u['exp_pct'], True)} / {f(u['maxdd'], True, 0)} / {u['rand_pct']:.0f} | "
                       f"{v['trades']} / {f(v['pf'])} / {f(v['exp_pct'], True)} / {f(v['maxdd'], True, 0)} / {v['rand_pct']:.0f} / {v['verdict']} |")
        return "\n".join(out)
    return f"""

## 10. 홀드아웃 이후 추가 시험: 동적 무효화 청산 + 매물대(볼륨 프로파일) — **홀드아웃 재실행 없음**

질문(카운트가 깨지면 청산하나? 매물대를 쓰나?)에 대한 답: v1·v2 백테스트는 **둘 다 하지 않았습니다**(청산은 가격 손절·TP·30일뿐, 거래량은 미사용). 요청에 따라 두 기능을 구현했지만, **2014~2019 홀드아웃은 이미 한 번 썼기 때문에 이 기능으로 다시 돌리지 않았습니다. 이제 깨끗한 홀드아웃은 남아 있지 않고, 남은 깨끗한 시험은 앞으로의 실시간 모의매매뿐입니다.** 아래는 TRAIN(파라미터 선택 구간)과 이미 본 2023+ 구간(참고용) 결과입니다.

구현(`wave/extras.py`, 테스트 `tests/test_extras.py` 6개):
- **동적 무효화 청산**: 진입 후 4h 봉이 닫힐 때마다 진입 근거 카운트를 다시 찾고(같은 패턴 + 고정 피벗이 앞부분에 그대로 있으면 '유지', 3파 진행 → 4파 진행처럼 자라는 것은 유지), 없어지면 다음 1h 시가에 청산. 두 방식: '규칙 무효화'(전체 후보 목록에서 사라짐) / '상위 5개 탈락'. 가격 손절은 그대로 둠.
- **매물대**: 진입 직전 7일 또는 30일의 1h 거래량을 0.5% 로그 가격 칸에 고르게 나눠 POC·가치영역 70%·HVN(평균의 1.5배 이상 봉우리, 2.5배 이상은 '강한 HVN')을 계산(과거 데이터만). (a) TP: 진행 방향 첫 HVN/POC가 피보나치 TP보다 가까우면 그 직전으로 당김, (b) 손절: 진입가 뒤쪽 가장 가까운 HVN 너머로(최대손절 이내일 때), (c) 필터: 진입~TP1 사이, 위험폭 X배 이내에 강한 HVN이 있으면 진입 안 함.
- 선택 규칙(미리 정함): TRAIN 합산 PF 기준, 기준보다 나은 구성요소만 남겨 조합, 조합이 단일보다 못하면 단일.

### TRAIN 구성요소별 효과(합산 S1~S4, 1포지션)
{chr(10).join(rows)}

선택: **{X['chosen'] or '없음'}** (매물대 TP + 매물대 필터, 7일). 동적 무효화 청산은 두 방식 모두 TRAIN에서 PF를 낮춰(규칙 1.32, 상위5 1.04 vs 기준 1.62) 탈락했습니다 — 카운트가 자주 바뀌어 수익 나던 거래를 일찍 끊고 거래 수만 늘렸습니다. 매물대 손절도 PF를 낮춰 탈락.

### TRAIN 2019-09 ~ 2022-12 (선택에 쓴 구간이라 좋아 보이는 게 당연)
{cmp('TRAIN')}

### 2023-01 ~ 2026-12 — **이미 본 구간(참고용)**
{cmp('CONTAMINATED_2023plus')}

해석: TRAIN에서는 합산 PF 1.62→1.83, S5 1.65→1.87로 좋아졌지만(선택 편향 포함), 2023+에서는 합산 1.16→1.18, S4 1.01→0.98로 **사실상 변화가 없습니다.** 모든 셋업이 여전히 불합격입니다. 매물대·동적 청산은 이 엔진의 근본 문제(2019 이후 우위 없음)를 고치지 못했습니다.
한계: 매물대는 거래소 한 곳의 거래량입니다(TRAIN/2023+는 바이낸스 선물, 홀드아웃이었다면 Bitstamp 현물 단일 거래소). 칸 크기·HVN 배수는 고정값이며 튜닝하지 않았습니다. **모의매매 실행기는 이 추가 기능 없이 고정된 v2를 그대로 씁니다**(검증 안 된 기능을 실행기에 넣지 않기 위해).
"""


def main():
    R = json.loads((REPORT / "v2_results.json").read_text())
    P2, P1 = R["v2_params"], R["v1_params"]
    log = json.loads((REPORT / "v2_holdout_run_log.json").read_text())["runs"]
    tun = json.loads((REPORT / "v2_tuning_train.json").read_text())
    H = R["HOLDOUT"]
    tune_rows = ["| ATR 배수 | N | 최대손절 | 합산 거래 | 합산 PF | 합산 기대값 |", "|---|---|---|---|---|---|"]
    for r in tun["grid"]:
        c = r["combined"]
        mark = " ← 선택" if (r["base"], r["N"], r["max_stop"]) == (P2["base"], P2["N"], P2["max_stop"]) else ""
        tune_rows.append(f"| {r['base']} | {r['N']} | {r['max_stop'] * 100:.0f}% | {c['trades']} | {f(c['pf'])} | {f(c['exp_pct'], True)}{mark} |")
    x_rows = ["| X | S5 거래 | S5 PF |", "|---|---|---|"] + [
        f"| {r['X']} | {r['s5']['trades']} | {f(r['s5']['pf'])}{' ← 선택' if r['X'] == P2['X'] else ''} |" for r in tun["x_grid"]]
    msgs = example_messages()
    ex = "\n\n".join(f"**{m['title']}**\n```\n{m['body']}\n```" for m in msgs)
    V = R["verdict_HOLDOUT_v2"]
    passed = [k for k, v in V.items() if v == "PASS"]
    s4 = H["v2"]["S4"]
    md = f"""# BTC 파동 엔진 v2 — 보고서 (하위 파동 검증 + 손대지 않은 홀드아웃)

작성 2026-12-02 · 홀드아웃 실행 기록: `report/v2_holdout_run_log.json` ({log[0]['utc'][:19]} UTC, v2 파라미터 해시 `{log[0]['v2_param_hash']}`, v1 해시 `{log[0]['v1_param_hash']}`, 실행 {len(log)}회)

## 1. 결론 먼저

- **홀드아웃(2014-01 ~ 2019-08, Bitstamp 현물, 처음 보는 구간)에서 v2 셋업 6개 중 {len(passed)}개가 통과했습니다: {', '.join(NAMES[k] for k in passed) or '없음'}.**
  S4는 거래 {s4['trades']}건, PF {f(s4['pf'])}, 1회 기대값 {f(s4['exp_pct'], True)}, 최대낙폭 {f(s4['maxdd'], True, 0)}, 랜덤 진입 대비 {s4['rand_pct']:.0f}번째로 다섯 기준을 모두 넘었고, 슬리피지를 0.1%/회로 올려도 통과합니다(PF {f(H['v2_slip0.1']['S4']['pf'])}, 낙폭 {f(H['v2_slip0.1']['S4']['maxdd'], True, 0)}). 2014~2019 매년 플러스였습니다.
- **나머지는 불합격입니다.** S5(합의)·합산은 PF 2.5대·랜덤 98번째였지만 최대낙폭이 50%를 넘어 떨어졌고, S2는 랜덤 94.7번째로 95에 조금 못 미쳤습니다. S1은 랜덤과 구별되지 않고, S3는 거래가 3건뿐입니다.
- **그러나 S4를 '검증된 우위'라고 부르기엔 이릅니다.** 같은 v2 S4가 TRAIN(2019-22)에서 PF {f(R['TRAIN']['v2']['S4']['pf'])}·낙폭 {f(R['TRAIN']['v2']['S4']['maxdd'], True, 0)}, 이미 본 2023+ 구간에서 PF {f(R['CONTAMINATED_2023plus']['v2']['S4']['pf'])}·랜덤 {R['CONTAMINATED_2023plus']['v2']['S4']['rand_pct']:.0f}번째로 불합격입니다. 즉 **2014~2019 시장에서는 강했고 2019 이후에는 사라졌습니다.** 셋업 6개를 한 번에 시험했다는 점(여러 번 던지면 하나는 맞을 수 있음)도 감안해야 합니다. 다만 랜덤 300회 중 S4보다 좋은 경우가 0번이라, 6개 동시 시험을 보정해도 우연일 가능성은 낮습니다(대략 p<0.02).
- 같은 홀드아웃에서 **v1 S4도 PF {f(H['v1']['S4']['pf'])}·랜덤 {H['v1']['S4']['rand_pct']:.0f}번째**로 거의 통과(낙폭 {f(H['v1']['S4']['maxdd'], True, 0)}로 탈락)했습니다. 삼각형 돌파 아이디어 자체가 그 시기에 통했다는 뜻이며, v2의 하위 파동 검증이 거래를 73→55건으로 줄이며 질을 조금 높였습니다.
- 단순 4h EMA20/50 교차도 홀드아웃에서 PF {f(H['v2']['EMA20/50']['pf'])}, 연 {f(H['v2']['EMA20/50']['cagr'], True, 0)}로 매우 좋았습니다(낙폭 {f(H['v2']['EMA20/50']['maxdd'], True, 0)}). 2014~2019는 추세가 강한 시기였습니다.
- **권고:** 실제 돈은 아직 넣지 마세요. S4만 '홀드아웃 합격' 표시로 모의매매 알림을 받고, 앞으로 최소 6~12개월(또는 S4 30건 이상) 실시간 모의 성적이 홀드아웃과 비슷한지 확인한 뒤 소액으로 판단하세요. 나머지 셋업 알림에는 "모의매매·검증 안 됨" 표시가 붙습니다.

## 2. v2에서 바뀐 것

| 항목 | v1 | v2 |
|---|---|---|
| 하위 파동 구조 | 검사 안 함 | 각 다리를 한 단계 더 촘촘한 지그재그(기본 배수 × 0.55/1.0/1.8, 카운트 단계보다 한 단계 아래)로 읽어 :5인지 :3인지 판정. 임펄스 5-3-5-3-5, 터미널 3-3-3-3-3, 지그재그 5-3-5, 플랫 3-3-5, 삼각형 3-3-3-3-3, 다이아메트릭 3×7, 복합 조정은 부분 구조 + x파 :3 |
| 판정 방식 | - | 아래 3단계. **확실히 반대면 거부(하드), 기울면 큰 감점(−12), 애매하면 작은 감점(−1.5)**, 한 다리짜리(모노웨이브)는 되돌림 규칙(RR 1~7) 기본 라벨과 안 맞으면 −3 |
| 2파 깊이 | 61.8~78.6%는 감점 −15(규칙 파일과 다름) | **규칙 파일대로 되돌림**: 추세 임펄스 2파는 61.8%(±4%) 이하만, 더 깊으면 거부(IMP-2, Q1079). 깊은 2파는 터미널에서만 허용 |
| 터미널 기본 감점 | −8 (구조 미검증 이유) | −4 (구조를 검증하므로) |
| 새 패턴 | 이중 지그재그/조합 | + 삼각형으로 끝나는 이중 조합(W-x-삼각형, 9다리), 삼중 지그재그/조합(W-x-Y-x-Z, 11다리), 다이아메트릭(7다리, 나비넥타이/다이아몬드) — 규칙이 있는 것만, 완성형만 |
| S2 대상 조정 | 지그재그·플랫·이중 | + 위 새 복합 조정 |

하위 구조 판정 규칙(`wave/structure.py`):
- 다리 시작~끝 사이의 촘촘한 피벗(그 시점까지 확정된 것만)으로 수열을 다시 만들고, 3·5·7다리로 묶을 수 있는 모든 경우를 기존 패턴 규칙으로 검사합니다. **가장 많은 다리를 쓰는 해석만** 인정합니다(5개가 보이면 3개로 뭉쳐 '절단 지그재그'로 보는 것을 막기 위해).
- 확실한 :5 = 5다리 이상 해석에서 임펄스/터미널만 맞음. 확실한 :3 = 5다리 이상에서 삼각형·이중·다이아메트릭만 맞음, 또는 3다리 해석인데 가운데 다리가 61.8%를 넘게 되돌림(추세 임펄스 2파가 될 수 없음).
- 기울기만 있는 경우: 얕은 3다리(지그재그일 수도, 작은 4파가 안 보이는 임펄스일 수도) → 마지막 다리가 첫 다리의 161.8% 이상이면 :5 쪽, 아니면 :3 쪽. 어떤 표준 패턴도 안 맞으면 :3 쪽(비표준 = 복합 조정).
- 다리 안 촘촘한 피벗이 너무 많으면(14개 초과, 묶인 다리) 카운트 자신의 단계 피벗으로 읽습니다. 한 단계 아래까지만 보고 재귀하지 않습니다.
- 효과: 완성 임펄스가 5-3-5-3-5를 통과하기 어려워져 S3 거래가 TRAIN 20→1건으로 줄었습니다.

단위 테스트: 총 70개 통과(기존 26개 그대로 + v2 규칙 21개 + 모의매매 실행기 17개 + 홀드아웃 이후 추가 기능 6개). 새 규칙마다 합성 패턴으로 '맞으면 인식, 어기면 거부'를 확인합니다(2파 61.8% 경계, req 구조, 조합·삼중·다이아메트릭 인식과 거부, RR 규칙 번호, :5/:3 판정, 막대 데이터에서 1파가 :3이면 임펄스 거부, 오라클 인과성).

## 3. 파라미터 — TRAIN(2019-09 ~ 2022-12, 바이낸스 선물)에서만 고정

목표는 v1과 똑같이 미리 정함: 합산 PF 최대(60건 이상) → S5 X는 S5 PF 최대(25건 이상).

{chr(10).join(tune_rows)}

{chr(10).join(x_rows)}

**고정값: ATR 기본배수 {P2['base']}, N {P2['N']}, 최대손절 {P2['max_stop'] * 100:.0f}%, X {P2['X']}/5** → `report/v2_frozen_params.json`(해시 `{P2['hash']}`, 고정 시각 {P2['frozen_utc'][:19]} UTC). 홀드아웃은 그 뒤 한 번만 돌렸고, 결과를 본 뒤 엔진·셋업·파라미터를 바꾸지 않았습니다.
(v1 고정값: ATR {P1['base']}, N {P1['N']}, 최대손절 {P1['max_stop'] * 100:.0f}%, X {P1['X']})

## 4. 홀드아웃 결과 — 판정 기준 (2014-01-01 ~ 2019-08-31, Bitstamp BTC/USD 현물)

데이터: Bitstamp 1시간봉(4시간봉은 API 4h, 1h를 묶은 것과 일치 확인), 2013-09부터 받아 지그재그 예열에만 사용(거래는 2014-01-01 진입부터). 상위 등급 맥락은 Bitstamp 일봉(그 시점에 닫힌 일봉만). **현물이라 펀딩비 0**, 수수료 0.05% + 슬리피지 0.02%를 매 진입·청산마다(선물 비용의 대용치). 기준: 거래 50건 이상, 비용 후 기대값 > 0, PF ≥ 1.3, 1x 최대낙폭 ≤ 25%, 랜덤 진입 대조군(같은 거래 수·방향·손절/목표 거리·관리, 300회) 대비 95번째 이상.

### v2 (주 판정)
{table(H['v2'])}

### v2, 슬리피지 0.1%/회 민감도 (2014~2017 유동성이 얇았던 점 반영)
{table(H['v2_slip0.1'])}

### v1 (같은 구간 첫 실행, v1 고정 파라미터)
{table(H['v1'])}

### v1 vs v2 (홀드아웃)
{compare(R)}

![v2 홀드아웃 자산곡선](v2_equity_holdout.png)
![v1 홀드아웃 자산곡선](v1_equity_holdout.png)

S4(v2) 홀드아웃 연도별 합계: 2014 +29% (9건) · 2015 +72% (11건) · 2016 +35% (8건) · 2017 +74% (9건) · 2018 +53% (9건) · 2019 +18% (9건, 1~8월). 롱 31건 +114%, 숏 24건 +166%(단순 합).

## 5. 다른 구간의 v2 (참고)

### TRAIN 2019-09 ~ 2022-12 (파라미터를 고른 구간, 표본 안)
{table(R['TRAIN']['v2'])}

### 2023-01 ~ 2026-12 — **이미 본 구간(참고용)**
이 구간은 v1 때 이미 결과를 봤으므로 오염됐습니다. v2 설계에 영향을 줬을 수 있어 판정에 쓰지 않습니다.
{table(R['CONTAMINATED_2023plus']['v2'])}

![v2 TRAIN](v2_equity_train.png)
![v2 2023+ 이미 본 구간](v2_equity_contaminated_2023plus.png)

## 6. 레버리지와 청산 (홀드아웃 v2; 격리, 계좌 전체 증거금, 유지증거금 0.4%, 파산 = 자산 10% 이하, 거래 순서 2,000번 재추출)

{lev_table(H['v2'])}

S4는 손절폭이 최대 12%라 10배에서는 손절 한 번이 청산입니다(홀드아웃 10x 청산 {H['v2']['S4']['lev']['10']['liquidations']}회, 파산확률 {H['v2']['S4']['lev']['10']['ruin_prob'] * 100:.0f}%). 3배 파산확률 {H['v2']['S4']['lev']['3']['ruin_prob'] * 100:.0f}%, 5배 {H['v2']['S4']['lev']['5']['ruin_prob'] * 100:.0f}%이지만 5배 낙폭 {H['v2']['S4']['lev']['5']['maxdd'] * 100:.0f}%입니다. 다른 구간에서는 S4 우위가 없었으므로 레버리지는 권하지 않습니다.

## 7. 한계 (정직하게)

1. **S4 합격은 한 시대(2014~2019)의 결과입니다.** 2019 이후 두 구간에서는 우위가 없었습니다. 시장 구조(유동성, 변동성, 참여자)가 바뀌면 다시 사라질 수 있습니다.
2. **홀드아웃은 현물(Bitstamp) 대용치입니다.** 펀딩비가 없고, 2014~2017 시간봉 고가·저가에는 얇은 호가의 튀는 값이 섞여 있어 목표가 체결이 실제보다 쉬웠을 수 있습니다(같은 봉 손절 우선 규칙으로 일부만 보정). 슬리피지 0.1% 민감도는 통과했지만 '찍고 내려온 꼬리' 체결 문제는 따로 측정하지 않았습니다.
3. 2014~2019 BTC 흐름(2017 거품, 2018 하락)은 사람에게는 잘 알려진 역사입니다. 엔진 파라미터는 이 구간으로 고르지 않았지만, 엔진 설계자가 '완전히 모르는' 시장은 아닙니다. Bitstamp 일봉 2011~은 v1 때도 상위 등급 맥락으로 쓰였습니다(2018~2019 일부 일봉 피벗은 TRAIN 초반 카운트에 들어감).
4. 셋업 6개 × 엔진 2개를 같은 홀드아웃에서 봤습니다. 여러 번 시험하면 하나는 우연히 통과할 수 있습니다(S4의 랜덤 100번째는 이 보정을 견딜 만큼 강하지만, 0번/300번이라 정확한 확률은 300회 해상도 한계가 있음).
5. 하위 구조 판정은 한 단계 아래 지그재그만 봅니다. 모노웨이브는 판단을 못 하고 작은 감점만 줍니다. NEoWave 원전의 위치 라벨(:F3, :c3, :sL3, :L5 등)과 압축·재평가 루프는 구현하지 않았습니다(되돌림 규칙은 기본 라벨 수준만).
6. 다이아메트릭·삼중 조합은 TRAIN에서 거의 나오지 않았습니다(구현은 보수적). 시메트리컬·중립 삼각형·러닝 이중 3은 넣지 않았습니다.
7. 랜덤 대조군은 같은 방향 순서를 씁니다. 홀드아웃은 상승 추세가 강해 랜덤 평균도 +1%대였고, 순위는 '방향 외 타이밍' 우위를 봅니다.
8. 거래 수가 셋업당 3~87건이라 신뢰구간이 넓습니다.

## 8. 모의매매 실행기 (만들고 로컬 시험만, 배포 안 함)

- `live/run.py` (매시 7분 실행 가정): 바이낸스 선물 1h/4h(2019-09-08부터 4h 전체, 1h 최근 1000개) + Bitstamp 일봉을 받아 v2(기본, `--engine v1` 가능)로 계산. 바이낸스가 막히면(HTTP 451/403, 미국 GitHub 러너에서 흔함) Bitstamp 현물로 자동 대체하고 메시지에 표시합니다.
- 장부 `live/state/ledger.json`: 책 S1~S5별 열린 포지션·대기 주문·거래한 구조·누적 통계. 지난 실행 뒤 닫힌 1시간봉을 **하나씩 다시 돌려** 체결하므로 실행을 건너뛰어도 진입·손절·목표가 순서대로 처리됩니다(테스트: 한 번에 몰아 돌린 장부 = 매시간 돌린 장부). 체결 규칙은 백테스트와 같고(다음 봉 시가 진입, 같은 봉에 손절·목표가 같이 닿으면 손절 먼저, 갭은 시가), 무작위 가격 40개 경로에서 백테스트 `simulate_trade`와 손익이 일치함을 테스트로 확인. 펀딩비는 장부에 반영하지 않습니다.
- 신호 기록 `live/state/signals.jsonl`: 실행마다 한 줄 추가만(과거 줄 수정 없음, 테스트로 확인).
- 알림: `build_messages(prev_state, new_state)`가 **바뀐 것만** 한국어로 만듭니다 — 새 진입, TP1/TP2/손절/본절/만료, 이전 1위 카운팅 무효화, 1위 카운팅 변경. 홀드아웃을 통과한 셋업(S4) 외에는 제목과 본문에 "모의매매·검증 안 됨"이 붙습니다. S4에도 "다른 구간 불합격" 주의 문구가 붙습니다. `send_ntfy()`는 환경변수 `NTFY_TOPIC`이 없으면 화면에만 출력합니다(토픽 하드코딩 없음). 시험 중 실제 전송은 하지 않았습니다.
- `.github/workflows/wave-paper.yml`: 매시 7분 cron, 파이썬 설치, `live/run.py` 실행, `live/state/` 커밋·푸시, 시크릿 `NTFY_TOPIC`. 저장소 생성·푸시는 하지 않았습니다. 배포하려면 이 폴더를 저장소 루트로 올리고 `report/v2_frozen_params.json`, `report/v2_results.json`(판정 표시용)을 함께 커밋해야 합니다.

### 실제로 보낼 메시지 예시 (진짜 메시지 코드로 렌더링, 포지션은 예시)

{ex}

로컬 dry-run(2026-12-02 13:58 UTC, 실데이터): v2 S4 롱이 막 트리거되어 "S4 롱 진입 · BTC 60,007 (손절 57,831, TP1 64,693, TP2 69,335)"과 같은 내용의 S5 진입(모의 표시)이 화면에 출력됐고, 두 번째 실행에서는 변화가 없어 메시지 0개였습니다.

## 9. 파일

- 엔진: `wave/patterns_v2.py`, `wave/structure.py`, `wave/counter_v2.py`, `wave/v2.py`, `wave/data_bitstamp.py` (v1 파일은 S2 대상 조정을 설정으로 받게 한 1줄 외에 그대로)
- 스크립트: `scripts/v2_precompute.py` → `scripts/v2_tune.py` → `scripts/v2_evaluate.py`(홀드아웃 1회, 재실행은 `--force` + 오염 표시) → `scripts/v2_write_report.py`
- 결과: `report/v2_results.json`, `report/v2_frozen_params.json`, `report/v2_tuning_train.json`, `report/v2_holdout_run_log.json`, 거래 내역 `report/v2_trades_*.csv`, `report/v1_trades_holdout.csv`
- 실행기: `live/run.py`, `live/paper.py`, `live/notify.py`, `live/engine.py`, `live/fetch.py`, `.github/workflows/wave-paper.yml`
- 테스트: `tests/test_v2.py`, `tests/test_live.py` (+ 기존 `tests/test_patterns.py`, `tests/test_backtest.py`)
"""
    md += extras_section()
    (REPORT / "v2_report.md").write_text(md)
    print("written", len(md))


if __name__ == "__main__":
    main()
