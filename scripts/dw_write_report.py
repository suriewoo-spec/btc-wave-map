"""report/dw_report.md from report/dw_results.json (Korean)."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
R = json.loads((ROOT / "report/dw_results.json").read_text())
P = json.loads((ROOT / "report/dw_protocol.json").read_text())
LOG = json.loads((ROOT / "report/dw_run_log.json").read_text())
b = R["btc"]
NAMES = {"A": "A 일봉 셋업 + 주봉 필터", "B": "B 일봉 셋업 (주봉 필터 없음)", "C": "C 주봉·일봉 방향 일치 (롱/숏)",
         "D": "D C의 롱 전용"}
pc = lambda x: "-" if x is None else f"{x*100:+.1f}%"
pp = lambda x: "-" if x is None else f"{x*100:.1f}%"
f2 = lambda x: "-" if x is None else f"{x:.2f}"
ok = lambda v: "통과" if v else "실패"
L = []
w = L.append
w("# 일봉+주봉 파동 스윙 전략(dw) 검증 보고서")
w("")
w(f"- 라벨: **{b['label']}** — BTC 2014~2026 데이터는 v1~v3에서 이미 본 구간입니다. 진짜 미래 검증이 아닙니다.")
w(f"- 사전 선언: `report/dw_protocol.json` (작성 {P['written_utc'][:19]} UTC, 해시 {P['sha256_16']}) — 어떤 결과도 보기 전에 고정")
w(f"- 실행 기록: `report/dw_run_log.json` (BTC 워크포워드 1회, 알트 참고 1회, 재실행 없음)")
w(f"- 데이터: 일봉 마감 {b['data_last_daily'][:10]} 까지 (고정 시각 2026-12-02 12:00 UTC), 비트스탬프 2014-01~2019-09-08, 이후 바이낸스 무기한 선물")
w(f"- 비용: 수수료 0.05% + 슬리피지 0.02% (편도) + 실제 펀딩비(선물 구간). 다중검정 시도 수 {b['n_trials']}회(기존 500 + 이번 10)")
w("")
w("## 한 줄 결론")
w("")
w("**4개 변형 모두 FAIL.** 일봉·주봉 카운트만으로 결정하고 손절을 넓히고 오래 들고 가도, 랜덤 진입보다 낫다는 증거가 없고(95퍼센타일 미달), "
  "낙폭이 60~87%로 기준(25%)을 크게 넘습니다. 수익이 난 C·D도 BTC 단순 보유(buy&hold)와 추세 V11보다 낙폭 대비 나을 게 없습니다.")
w("")
w("## 변형별 판정 (워크포워드 OOS 2017-01 ~ 2026-12, 1배, 기본 비용)")
w("")
w("| 변형 | 거래 | 승률 | 거래당 기대값 | PF | 최대낙폭(1x, 일별 평가) | 누적 | 연복리 | 랜덤 대비 퍼센타일 | DSR 확률 | 판정 |")
w("|---|---|---|---|---|---|---|---|---|---|---|")
for v in "ABCD":
    r = b["base"][v]; s = r["stitched"]
    w(f"| {NAMES[v]} | {s['trades']} | {pp(s['win'])} | {pc(s['exp'])} | {f2(s['pf'])} | {pp(s['maxdd'])} | {pc(s['total'])} | "
      f"{pc(s['cagr'])} | {r['random']['pct']:.1f} | {r['dsr']['dsr']:.3f} | **{r['verdict']}** |")
w("")
w("게이트별 (기준: 거래≥30, 기대값>0, PF≥1.3, 최대낙폭≤25%, 랜덤 ≥95퍼센타일, DSR 확률≥0.95)")
w("")
w("| 변형 | 거래수 | 기대값 | PF | 낙폭 | 랜덤 | DSR |")
w("|---|---|---|---|---|---|---|")
for v in "ABCD":
    g = b["base"][v]["gate"]
    w(f"| {v} | {ok(g['trades'])} | {ok(g['exp'])} | {ok(g['pf'])} | {ok(g['maxdd'])} | {ok(g['random'])} | {ok(g['dsr'])} |")
w("")
w("- 거래 빈도가 낮습니다(A·B는 10년에 25~28건, 1년에 2~4건). 30건 기준도 못 넘고, 넘더라도 30건은 통계적으로 약한 표본입니다.")
w("- '기대값 플러스·PF 1.3 이상'인데 누적이 마이너스(A)인 이유: 한 번에 -15~-41% 손실(손절 25% + 큰 펀딩비)이 나와 복리로 깎입니다.")
w("- 랜덤 대조군(1000회): 같은 해·같은 방향·같은 손절/목표 거리(C·D는 같은 보유일수)로 아무 날에나 들어간 경우. "
  f"A 랜덤 평균 {pc(b['base']['A']['random']['mean'])}/거래 vs 실제 {pc(b['base']['A']['random']['actual'])}, "
  f"C 랜덤 평균 {pc(b['base']['C']['random']['mean'])} vs 실제 {pc(b['base']['C']['random']['actual'])}. "
  "BTC가 크게 오른 시기라 아무 때나 같은 방향으로 들어가도 비슷하게 벌었습니다.")
w(f"- 슬리피지 0.10% 민감도: A {pc(b['slip0.1']['A']['stitched']['total'])}, B {pc(b['slip0.1']['B']['stitched']['total'])}, "
  f"C {pc(b['slip0.1']['C']['stitched']['total'])}, D {pc(b['slip0.1']['D']['stitched']['total'])} (거래가 적어 비용 영향은 작음)")
w("")
w("## 주봉 필터의 기여 (A vs B)")
w("")
sa, sb = b["base"]["A"]["stitched"], b["base"]["B"]["stitched"]
w(f"주봉 방향이 맞을 때만 들어간 A(PF {sa['pf']:.2f}, 누적 {pc(sa['total'])})가 필터 없는 B(PF {sb['pf']:.2f}, 누적 {pc(sb['total'])})보다 "
  "오히려 나빴습니다. 이 표본에서는 주봉 카운트 방향이 일봉 셋업을 걸러주는 효과가 보이지 않습니다(둘 다 표본이 작아 차이 자체도 우연일 수 있음).")
w("")
w("셋업 종류별 (OOS 전체)")
w("")
w("| 변형 | 셋업 | 거래 | 기대값 | PF |")
w("|---|---|---|---|---|")
for v in "AB":
    for k, s in b["base"][v]["by_setup"].items():
        w(f"| {v} | {k} | {s['trades']} | {pc(s['exp'])} | {f2(s['pf'])} |")
w("")
w("S4(삼각형 돌파)는 두 변형 모두 크게 손실, S1·S2는 건수가 4~10건이라 판단 불가입니다.")
w("")
w("## 연도별 OOS 수익률 비교 (같은 연도, 1배)")
w("")
w("| 연도 | A | B | C | D | BTC 보유 | 추세 V11 |")
w("|---|---|---|---|---|---|---|")
v11y = b["ref_trend_v11"]["yearly"]
for y in range(2017, 2027):
    ys = str(y)
    cells = [pc(b["base"][v]["yearly_ret"].get(ys)) for v in "ABCD"]
    w(f"| {y} | " + " | ".join(cells) + f" | {pc(b['ref_bh']['yearly'].get(ys))} | {pc(v11y.get(ys))} |")
w("")
w("| 전체 2017-01~2026-12 | 누적 | 최대낙폭 | 플러스 연도 |")
w("|---|---|---|---|")
for v in "ABCD":
    s = b["base"][v]
    w(f"| {NAMES[v]} | {pc(s['stitched']['total'])} | {pp(s['stitched']['maxdd'])} | {s['positive_years']}/10 |")
w(f"| BTC 단순 보유 | {pc(b['ref_bh']['total'])} | {pp(b['ref_bh']['maxdd'])} | {sum(1 for x in b['ref_bh']['yearly'].values() if x > 0)}/10 |")
w(f"| 추세 V11 (4h EMA20/50 롱·관망 + 변동성 타깃) | {pc(b['ref_trend_v11']['total'])} | {pp(b['ref_trend_v11']['maxdd'])} | {sum(1 for x in b['ref_trend_v11']['yearly'].values() if x > 0)}/10 |")
w("")
w("주: 추세 V11 수치는 trend/ 연구 결과를 이어붙인 것으로 2019-09~2020-03은 데이터 공백(관망 처리), 2019·2020은 부분 연도입니다.")
w("")
w("C·D의 최대낙폭은 보유 중 평가손익까지 매일 반영한 값입니다(거래 단위로만 보면 C 38%, D 50%).")
w("")
w("![equity](dw_equity_btc.png)")
w("")
w("## 레버리지 1/2/3배 (OOS 거래 순서 그대로, 격리 청산 = 보유 중 최대 역행 ≥ 1/L - 0.4%)")
w("")
w("| 변형 | 배수 | 최종 자산(시작 1) | 연복리 | 최대낙폭(거래 단위) | 청산 횟수 | 파산확률(자산≤10%, 부트스트랩 2000) |")
w("|---|---|---|---|---|---|---|")
for v in "ABCD":
    for lv, s in b["base"][v]["leverage"].items():
        w(f"| {v} | {lv}x | {s['final']:.2f} | {pc(s['cagr'])} | {pp(s['maxdd'])} | {s['liquidations']} | {pp(s['ruin_prob'])} |")
w("")
w("손절이 15~25%로 넓어서 3배부터는 손절 전에 청산되거나 파산확률이 크게 뜁니다. 이 전략에 레버리지는 맞지 않습니다.")
w("")
w("## 알트코인 참고 (게이트 아님, BTC 2014~2022로 고정한 값)")
a = R["alts"]
w("")
w(f"고정 파라미터: A {a['frozen_params']['A']}, B {a['frozen_params']['B']}, C·D 파라미터 없음. 각 코인 선물 상장 14일 후부터 2026-12-01까지, 1회 실행.")
w("")
w("| 코인 | 시작 | 보유 수익 | A 거래/PF/누적 | B 거래/PF/누적 | C 거래/PF/누적 | D 거래/PF/누적 |")
w("|---|---|---|---|---|---|---|")
for sym, r in a["coins"].items():
    cells = [f"{r[v]['trades']} / {f2(r[v]['pf'])} / {pc(r[v]['total'])}" for v in "ABCD"]
    w(f"| {sym} | {r['start']} | {pc(r['bh'])} | " + " | ".join(cells) + " |")
w("")
w("| 합산 | 거래 | 기대값 | PF | PF≥1.2 코인 수 | 보유보다 나은 코인 수 |")
w("|---|---|---|---|---|---|")
for v in "ABCD":
    s = a["pooled"][v]
    w(f"| {v} | {s['trades']} | {pc(s['exp'])} | {f2(s['pf'])} | {s['coins_pf_ge_1_2']}/6 | {s['coins_beat_bh']}/6 |")
w("")
w("알트에서도 거래당 기대값은 플러스지만, 6개 중 5개 코인에서 단순 보유보다 못했고 낙폭은 65~99%였습니다.")
w("")
c = R["current"]
w("## 현재 판독 (2026-12-01 일봉 마감 기준, 참고용 — 검증 실패한 전략이므로 매매 신호 아님)")
w("")
w(f"- BTC 종가 {c['btc_close']:,.0f}. 마지막 마감 주봉 {c['last_weekly_bar'][:10]} 주.")
wt = c["weekly_top"][0]
w(f"- 주봉 1순위: {wt['pattern']} (완성), 점수 {wt['score']}, 다음 방향 **하락**. 점: " +
  ", ".join(f"{p['label']} {p['time'][:10]} {p['price']:,.0f}" for p in wt["points"]) +
  f". 무효화 {wt['invalidation']:,.0f} 돌파.")
if len(c["weekly_top"]) > 2:
    w3 = c["weekly_top"][2]
    w(f"- 주봉 3순위: {w3['pattern']} 진행 중(3파 하락 진행?), 다음 방향 하락, 무효화 {w3['invalidation']:,.0f}, 목표 " +
      ", ".join(f"{t['name']} {t['price']:,.0f}" for t in w3["targets"]))
dt = c["daily_top"][0]
w(f"- 일봉 1순위: {dt['pattern']} (완성), 다음 방향 **하락**, 무효화 {dt['invalidation']:,.0f}, 목표 " +
  ", ".join(f"{t['name']} {t['price']:,.0f}" for t in dt["targets"]))
w("")
w("| 변형 | 지금 할 일(규칙대로라면) |")
w("|---|---|")
op = c["open_positions"].get("C")
w(f"| C | 주봉·일봉 모두 하락 → **숏 유지** ({op['entry_date']} 진입 {op['entry']:,.0f}, 손절 {op['stop']:,.0f}, 미실현 {op['unrealized_pct']:+.1f}%). 둘 중 하나라도 상승으로 바뀌면 다음 일봉 시가 청산 |" if op else "| C | 숏 |")
w("| D | 롱 전용이라 **관망** (방향 일치가 상승일 때만 롱) |")
for v in "AB":
    s = c[f"setups_{v}"]
    arm = "; ".join(f"{x['setup']} {('숏' if x['dir'] < 0 else '롱')} ({x['pattern']}), 트리거 {x['trigger_level']:,.0f} 아래 일봉 마감, TP1 {x['tp1']:,.0f}"
                    for x in s["armed"])
    w(f"| {v} | 포지션 없음. 대기 셋업: {arm}. 오늘 종가에선 미발동. S2는 TP1({s['armed'][-1]['tp1']:,.0f})이 이미 현재가 위라 규칙상 진입 불가, "
      "S4는 트리거(약 52,951)와 TP1(약 52,940)이 거의 같아 발동해도 TP1 조건에 걸려 진입되지 않을 가능성이 큼 |")
w("")
w("주봉 목표 중 '50% 되돌림 529' 같은 값은 2011~2025 전체를 한 패턴으로 본 결과라 실전 의미가 없습니다(TP2 규칙이 이런 값을 그대로 쓰는 것도 이 전략의 약점).")
w("")
w("## 알게 된 것")
w("")
w("1. 일봉·주봉으로 올려도 파동 카운트 셋업(A·B)은 1년에 2~4번만 나오고, 랜덤 진입보다 낫지 않습니다(9~22퍼센타일).")
w("2. 주봉 필터는 도움이 되지 않았습니다(A가 B보다 나쁨).")
w("3. 방향 일치 국면(C·D)은 돈은 벌었지만 BTC 상승장 덕이고(랜덤 75~82퍼센타일), 낙폭 60~65%로 보유와 비슷하게 아픕니다. 추세 V11이 낙폭 47%로 더 낫습니다.")
w("   또 C·D 자산은 2021년 4월 고점 이후 5년 넘게 신고점을 못 냈습니다(그래프). 수익 대부분이 2017·2020 두 해에서 나왔습니다.")
w("4. 넓은 손절 + 긴 보유는 2020~2021 같은 시기에 펀딩비가 크게 붙습니다(한 거래에서 -16% 수준).")
w("5. v1·v2·v3에 이어 dw도 실패. 파동 카운트 기반 결정은 이 엔진으로는 검증을 통과하지 못했습니다.")
w("")
w("## 파일")
w("")
w("- `report/dw_protocol.json` 사전 선언, `report/dw_run_log.json` 실행 기록")
w("- `report/dw_results.json` 전체 수치(btc / alts / current), `report/dw_trades_btc.csv` 거래 목록, `report/dw_equity_btc.png` 자산곡선")
w("- 코드: `wave/dw/engine.py`, `wave/dw/data.py`, `scripts/dw_protocol.py`, `scripts/dw_walkforward.py`, `scripts/dw_alts.py`, `scripts/dw_write_report.py`, 테스트 `tests/test_dw.py`")
(ROOT / "report/dw_report.md").write_text("\n".join(L) + "\n")
print("ok")
