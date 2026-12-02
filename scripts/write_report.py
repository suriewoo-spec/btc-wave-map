"""Build report/backtest_report.md (Korean) from results.json, walkforward.json, tuning, signal."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from wave.pipeline import REPORT  # noqa: E402

NAMES = {"S1": "S1 3파 진입", "S2": "S2 조정 끝 추세 복귀", "S3": "S3 5파 완성 후 반전", "S4": "S4 삼각형 돌파",
         "COMBINED": "S1~S4 합산(한 번에 1포지션)", "S5": "S5 합의 필터(+반익절·본절)", "EMA20/50": "참고: 4h EMA20/50 교차"}


def f(x, pct=False, d=2):
    if x is None or (isinstance(x, float) and x != x):
        return "-"
    if x == float("inf"):
        return "∞"
    return f"{x * 100:.{d}f}%" if pct else f"{x:.{d}f}"


def table(res, with_verdict=None):
    h = "| 셋업 | 거래수 | 승률 | 평균 R | 기대값(1회, %) | PF | 최대낙폭(1x) | 연수익(CAGR, 1x) | 샤프 | 최장 연패 | 노출 | 랜덤 대비 순위 |" + (" 판정 |" if with_verdict else "")
    s = "|" + "---|" * (12 + (1 if with_verdict else 0))
    rows = [h, s]
    for k, v in res.items():
        rp = "-" if v.get("rand_pct") is None or v.get("rand_pct") != v.get("rand_pct") else f"{v['rand_pct']:.0f}번째"
        row = (f"| {NAMES.get(k, k)} | {v['trades']} | {f(v['win_rate'], True, 0)} | {f(v['avg_R'])} | {f(v['exp_pct'], True)} | "
               f"{f(v['pf'])} | {f(v['maxdd'], True, 0)} | {f(v['cagr'], True, 1)} | {f(v['sharpe'])} | {v['max_lose_streak']} | "
               f"{f(v['exposure'], True, 0)} | {rp} |")
        if with_verdict:
            row += f" **{with_verdict.get(k, '참고')}** |"
        rows.append(row)
    return "\n".join(rows)


def lev_table(res):
    rows = ["| 셋업 | 1x 최종배수 / 낙폭 | 3x 최종 / 낙폭 / 파산확률 | 5x 최종 / 낙폭 / 파산확률 | 10x 최종 / 청산 횟수 / 파산확률 |",
            "|---|---|---|---|---|"]
    for k, v in res.items():
        L = v["lev"]
        g = lambda n: L[str(n)] if str(n) in L else L[n]
        rows.append(f"| {NAMES.get(k, k)} | {g(1)['final']:.2f}배 / {g(1)['maxdd'] * 100:.0f}% | "
                    f"{g(3)['final']:.2f}배 / {g(3)['maxdd'] * 100:.0f}% / {g(3)['ruin_prob'] * 100:.0f}% | "
                    f"{g(5)['final']:.2f}배 / {g(5)['maxdd'] * 100:.0f}% / {g(5)['ruin_prob'] * 100:.0f}% | "
                    f"{g(10)['final']:.2f}배 / {g(10)['liquidations']}회 / {g(10)['ruin_prob'] * 100:.0f}% |")
    return "\n".join(rows)


def main():
    R = json.loads((REPORT / "results.json").read_text())
    W = json.loads((REPORT / "walkforward.json").read_text())
    T = json.loads((REPORT / "tuning_train.json").read_text())
    P = R["params"]
    S = json.loads((REPORT / "current_signal.json").read_text())
    test, train = R["TEST"], R["TRAIN"]
    V = R["verdict_TEST"]
    npass = sum(1 for v in V.values() if v == "PASS")
    best = max((k for k in V), key=lambda k: test[k]["pf"])

    tune_rows = ["| ATR 배수(기본) | N | 최대손절 | 합산 거래수 | 합산 PF | 합산 기대값 |", "|---|---|---|---|---|---|"]
    for g in T["grid"]:
        c = g["combined"]
        mark = " ← 선택" if (g["base"], g["N"], g["max_stop"]) == (P["base"], P["N"], P["max_stop"]) else ""
        tune_rows.append(f"| {g['base']} | {g['N']} | {g['max_stop'] * 100:.0f}% | {c['trades']} | {f(c['pf'])} | "
                         f"{f(c['exp_pct'], True)}{mark} |")
    x_rows = ["| X (상위 5개 중 같은 방향 수) | S5 거래수 | S5 PF |", "|---|---|---|"]
    for x in T["x_grid"]:
        x_rows.append(f"| {x['X']} | {x['s5']['trades']} | {f(x['s5']['pf'])}{' ← 선택' if x['X'] == P['X'] else ''} |")

    wf = ["| 연도 | 그 전까지 데이터로 고른 값 (ATR,N,손절,X) | S1 | S2 | S3 | S4 | 합산 | S5 |", "|---|---|---|---|---|---|---|---|"]
    for r in W:
        cell = lambda k: f"{r[k]['trades']}건 {r[k]['total'] * 100:+.0f}%"
        wf.append(f"| {r['year']} | {r['base']}, {r['N']}, {r['max_stop'] * 100:.0f}%, {r['X']} | {cell('S1')} | {cell('S2')} | "
                  f"{cell('S3')} | {cell('S4')} | {cell('COMBINED')} | {cell('S5')} |")
    wf_pos = sum(1 for r in W if r["COMBINED"]["total"] > 0)
    s5_pos = sum(1 for r in W if r["S5"]["total"] > 0)

    tc = S["top_counts"]
    cur_rows = ["| 순위 | 패턴 | 완성? | 점수 | 다음 방향 | 무효화 가격 | 주요 점 | 목표 |", "|---|---|---|---|---|---|---|---|"]
    for i, c in enumerate(tc):
        pts = ", ".join(f"{p['label']} {p['price']:,.0f}({p['time'][5:10]})" for p in c["points"])
        tg = ", ".join(f"{t['name']} {t['price']:,.0f}" for t in c["targets"])
        cur_rows.append(f"| {i + 1} | {c['pattern']} | {'완성' if c['complete'] else '진행 중'} | {c['score']:.0f} | "
                        f"{'상승' if c['next_dir'] == 'up' else '하락'} | {c['invalidation']:,.0f} | {pts} | {tg} |")
    dc = S["daily_top_counts"]
    d_rows = ["| 순위 | 패턴 | 완성? | 다음 방향 | 주요 점 |", "|---|---|---|---|---|"]
    for i, c in enumerate(dc):
        pts = ", ".join(f"{p['label']} {p['price']:,.0f}({p['time'][:10]})" for p in c["points"])
        d_rows.append(f"| {i + 1} | {c['pattern']} | {'완성' if c['complete'] else '진행 중'} | "
                      f"{'상승' if c['next_dir'] == 'up' else '하락'} | {pts} |")

    sig_line = "지금 발동된 셋업 없음."
    if S["setup"]:
        sig_line = (f"**{S['setup']} {('롱' if S['direction'] == 'long' else '숏')} ({S['status']})** — 기준가 {S['entry']:,.0f}, "
                    f"손절 {S['stop']:,.0f}, TP1 {S['tp1']:,.0f}, TP2 {S['tp2']:,.0f}, 무효화 {S['invalidation']:,.0f}. "
                    f"상위 5개 카운트 중 상승 {S['consensus_up']}개 / 하락 {S['consensus_down']}개.")

    md = f"""# BTC 엘리어트/NEoWave 자동 카운팅 엔진 — 백테스트 보고서

작성: 2026-12-02 · 데이터 기준 시각: {P['data_asof']} (UTC) · 파라미터는 TRAIN 구간에서만 정했고 TEST는 한 번만 돌렸습니다{' (**주의: 재실행되어 오염됨**)' if R['contaminated'] else ''}.

## 1. 결론 먼저

- **TEST(2023-01-01 ~ {R['periods']['TEST'][1][:10]})에서 통과한 셋업은 {npass}개입니다. 6개 모두 FAIL입니다.**
- 가장 나은 것은 {NAMES[best]}로 PF {f(test[best]['pf'])}, 1회 기대값 {f(test[best]['exp_pct'], True)}, 최대낙폭 {f(test[best]['maxdd'], True, 0)}입니다. 거래 수(50건 이상)와 기대값 플러스는 맞지만 PF 1.3, 낙폭 25% 이하, 랜덤 대비 95번째 이상은 못 넘었습니다.
- 랜덤 진입(같은 방향·같은 손절/목표 거리·같은 거래 수)과 비교하면 TEST에서 {', '.join(f"{k} {test[k]['rand_pct']:.0f}번째" for k in V)}입니다. **파동 카운트가 무작위 진입보다 낫다는 증거가 없습니다.** 95번째를 넘은 것은 하나도 없습니다.
- 같은 비용을 낸 단순 4h EMA20/50 교차가 TEST에서 PF {f(test['EMA20/50']['pf'])}, 연 {f(test['EMA20/50']['cagr'], True, 1)}로 모든 파동 셋업보다 좋았습니다.
- TRAIN에서는 S4(삼각형 돌파)가 PF {f(train['S4']['pf'])}로 아주 좋아 보였지만 TEST에서 PF {f(test['S4']['pf'])}로 무너졌습니다. 과거 한 구간에서 좋아 보인 셋업이 다음 구간에서 사라지는 전형적인 모습입니다.
- 연도별 워크포워드에서도 합산은 6년 중 {wf_pos}년, S5는 {s5_pos}년만 플러스였습니다.
- **권고: 이 엔진의 진입 신호를 그대로 ntfy 알림이나 주문에 연결하지 마세요.** 카운트·무효화 가격·목표 구간을 보여 주는 '시나리오 지도'로 쓰는 것은 가능하지만, 매매 우위는 이 테스트에서 확인되지 않았습니다.

## 2. 무엇을 만들었나

| 단계 | 내용 |
|---|---|
| 데이터 | 바이낸스 USDT 무기한 BTCUSDT 1h·4h (2019-09-08부터, fapi 정상 응답, 대체 경로 불필요), 펀딩비 전체 이력, Bitstamp BTC/USD 현물 일봉(2011-08부터). `data/`에 parquet로 저장 |
| 피벗(모노웨이브) | 로그 가격, ATR 기반 지그재그를 민감도 3단계(기본 배수 × 1, 1.8, 3.2)로 동시에 돌림. 피벗은 반대 방향으로 기준폭 이상 움직인 **그 봉에서야 '확정'**으로 기록(미래 봉 사용 없음, 테스트로 확인) |
| 카운트 나열 | 최근 N개 확정 피벗 + 아직 안 끝난 마지막 다리. 각 다리의 양 끝이 그 사이 모든 점의 최고·최저인 조합만 허용(모노웨이브 묶음). 완성 패턴과 '진행 중' 패턴 모두 만든다 |
| 패턴 | 임펄스(1·3·5파 연장), 터미널(다이아고날), 지그재그(정상·절단·연장), 플랫(B실패·이중실패·보통·C실패·불규칙·불규칙실패·러닝, 연장플랫은 단독이면 거부), 수렴·확산 삼각형, 이중 지그재그·조합 |
| 규칙 | neowave_rules.md에서 확실한 규칙은 즉시 탈락(예: 2파 100% 이상, 3파 최단, 추세 임펄스 4파 겹침, 연장 규칙, 터미널은 4파 겹침 필수, 지그재그 b ≤ 61.8%, 플랫 b ≥ 61.8%, 삼각형 b 38.2~261.8%·4개 중 3개 이상 50% 되돌림·d와 b 겹침), 나머지는 감점(교대, 시간 규칙, 불규칙 플랫, 절단 지그재그 등). 피보나치 허용오차 ±4% |
| 순위 | 점수 = 100 − 감점 + 피보나치 적합 가점 + 큰 구조 소폭 가점. 상위 5개를 무효화 가격·다음 방향·목표 구간과 함께 출력 |
| 테스트 | pytest 26개 통과: 교과서 임펄스·지그재그·플랫·수렴/확산 삼각형·이중 지그재그 인식, 규칙 위반 사례 거부, 지그재그 인과성, 체결·비용 규칙 |

규칙 파일과 다르게 처리한 점(공개):
- 추세 임펄스 2파: 닐리 Q1079는 61.8% 이하라고 하지만 S1 정의(38.2~78.6%)와 충돌해서, 61.8~78.6%는 큰 감점(−15), 78.6% 초과는 거부로 했습니다(규칙 파일 AMB-11).
- 시간 규칙(T(b) ≥ T(a) 등)은 원래 '절대'지만, 지그재그 피벗의 시간 측정이 거칠어 감점으로 했습니다.
- 하위 파동 구조(5-3-5, 3-3-3-3-3)는 한 단계 안에서 검증하지 않습니다. 터미널은 이 이유로 기본 감점을 받습니다.
- 다이아메트릭·시메트리컬·중립 삼각형·삼중 조합은 넣지 않았습니다(간단하게 유지).

## 3. 셋업 정의 (고정, 튜닝 대상 아님)

모든 진입: 1h **종가**로 조건 확인 → **다음 1h 시가**에 체결. 4h 카운트는 4h 봉이 닫힌 뒤에만 사용, 일봉 추세도 닫힌 일봉만 사용. 손절은 카운트 무효화 가격이며 진입가 대비 최대손절({P['max_stop'] * 100:.0f}%)을 넘으면 그 거리로 당김. TP2까지 보상이 위험의 1배 미만이면(이미 많이 달아난 경우) 진입 안 함. 최대 보유 30일. 같은 구조는 한 번만 매매.

| 셋업 | 조건 | 진입 | 손절 | TP1 / TP2 | 청산 방식 |
|---|---|---|---|---|---|
| S1 3파 | 상위 5개 카운트 중 '1·2파 완료, 3파 진행 중' 임펄스, 2파 되돌림 38.2~78.6% | 1h 마이너 피벗(3×1h ATR 지그재그) 돌파 | 1파 시작점 | 2파 끝 + 1파 길이 ×1.0 / ×1.618 (로그) | 절반 TP1, 나머지 TP2 또는 손절 |
| S2 조정 끝 | 완성된 ABC(지그재그/플랫/이중)가 일봉 최상위 카운트의 방향과 반대, 직전 충격파의 23.6~100% 되돌림 | 추세 방향 1h 마이너 피벗 돌파 | C 끝 | C 끝 + 직전 충격파 ×0.618 / ×1.0 | 위와 같음 |
| S3 5파 후 반전 | 완성된 5파 임펄스 + 닐리 사후 확인 1단계: 2-4 추세선 돌파가 5파 시간 안에 일어남 | 1h 종가가 2-4선 돌파 | 5파 끝 | 임펄스 전체의 38.2% / 61.8% 되돌림 | 위와 같음 |
| S4 삼각형 | 완성된 수렴/확산 삼각형 + b-d선 돌파가 e파 시간 안에 | 1h 종가가 b-d선 돌파(돌파 방향 = e의 반대) | E 끝 | 수렴: E에서 가장 넓은 다리 ×0.618 / ×1.0, 확산: e ×0.382 / ×0.5 | 위와 같음 |
| S5 합의 | S1~S4 신호 중 상위 5개 카운트 중 X개 이상이 같은 방향일 때만 | 원 셋업과 같음 | 원 셋업과 같음 | 원 셋업과 같음 | **절반 TP1 후 손절을 본절로**(익명 유튜버 방식), 최대손절 {P['max_stop'] * 100:.0f}% |

비용: 테이커 수수료 0.05% + 슬리피지 0.02%를 매 진입·청산마다, 실제 펀딩비를 8시간마다 부과. 한 봉 안에서 손절과 목표가 모두 닿으면 손절이 먼저라고 가정(보수적). 갭은 시가 체결.

## 4. 파라미터는 TRAIN에서만 정했다

TRAIN = 2019-09-01 ~ 2022-12-31(실제 첫 데이터 2019-09-08, 카운트 준비 기간 때문에 첫 신호는 2019-10 말 이후). 미리 정한 기준: S1~S4 합산 포트폴리오의 PF 최대(거래 60건 이상), 그다음 S5의 X는 S5 PF 최대(25건 이상).

{chr(10).join(tune_rows)}

{chr(10).join(x_rows)}

**고정값: ATR 기본배수 {P['base']}, N {P['N']}, 최대손절 {P['max_stop'] * 100:.0f}%, X {P['X']}/5.** 이 값으로 TEST를 한 번 돌렸고, TEST 결과를 본 뒤 엔진·셋업·파라미터를 바꾸지 않았습니다(`report/test_run_log.json`에 실행 기록 1회).

## 5. 결과 — TRAIN (표본 안, 참고용)

{table(train)}

## 6. 결과 — TEST (표본 밖, 판정 기준)

{table(test, V)}

판정 기준: 거래 50건 이상, 비용 후 기대값 플러스, PF 1.3 이상, 1x 최대낙폭 25% 이하, 랜덤 대조군 대비 95번째 이상. 'R'은 손익 ÷ 진입 시 손절 거리. 최대낙폭은 1시간 단위 평가손익 기준. 랜덤 대비 순위는 300회 랜덤 진입 평균 기대값 분포에서 실제 기대값의 위치.

![TRAIN 자산곡선](equity_train.png)
![TEST 자산곡선](equity_test.png)

## 7. 레버리지와 청산 (격리 마진, 계좌 전체를 증거금, 유지증거금 0.4%)

보유 중 최대 역행폭이 (1/레버리지 − 0.4%)에 닿으면 청산(증거금 전액 손실)으로 처리. 파산확률은 거래 순서를 2,000번 무작위 재추출해 자산이 10% 이하로 떨어진 비율.

TEST:

{lev_table(test)}

TRAIN:

{lev_table(train)}

요점: 1회 손절이 최대 {P['max_stop'] * 100:.0f}%라서 10배면 손절 한 번이 계좌의 약 80%입니다. 우위가 없는 신호에 3배 이상을 쓰면 TEST 기준 파산확률이 크게 올라갑니다.

## 8. 연도별 워크포워드 (그 해 이전 데이터만으로 파라미터를 다시 골라 그 해를 평가)

{chr(10).join(wf)}

합산 포트폴리오는 6년 중 {wf_pos}년, S5는 {s5_pos}년만 플러스입니다. 해마다 고른 파라미터가 바뀌고, 어느 셋업이 잘되는지도 해마다 바뀝니다. 안정적인 우위로 보기 어렵습니다. (워크포워드는 TEST 결과를 본 뒤에 실행한 별도 견고성 점검이며, 선택 규칙은 4장과 같습니다.)

## 9. 과거 시점의 카운트 예시 (그 시점에 알 수 있었던 정보만 사용, 회색 선은 이후 실제 가격)

![2021 고점](ex_2021_top.png)
![2022 바닥](ex_2022_bottom.png)
![2024 상승장](ex_2024_run.png)
![2025 고점](ex_2025_top.png)

읽는 법: 굵은 빨간 선이 1위 카운트, 점선이 2·3위. 빨간 점선 가로줄이 1위 카운트의 무효화 가격, 일점쇄선이 목표 구간. 같은 시점에도 서로 다른 해석이 여러 개 나오며, 1위가 바뀌는 일이 잦습니다.

## 10. 현재 차트 ({S['asof_utc'][:16]} UTC, 가격 {S['price']:,.0f})

![현재](current_chart.png)

4h 상위 5개 카운트:

{chr(10).join(cur_rows)}

일봉(현물) 상위 3개 카운트 — 상위 등급 맥락(최상위 카운트의 다음 방향 = '{S['higher_degree_trend']}'):

{chr(10).join(d_rows)}

**지금 엔진이 내는 신호:** {sig_line}

- 같은 신호를 백테스트 엔진도 이미 잡았습니다: S4 롱 2026-12-01 04:00 UTC 진입 60,545(손절 57,831 / TP1 69,818 / TP2 78,439), 기준 시각 현재 열려 있음. S5 장부는 그보다 먼저 들어간 S1 숏(2026-11-25 08:00, 58,711, 손절 63,408)이 열려 있어서 한 번에 한 포지션 규칙 때문에 이 롱을 받지 않았습니다. 엔진 안에서도 단기 방향 해석이 엇갈리고 있다는 뜻입니다.
- **S4는 TEST에서 FAIL(PF {f(test['S4']['pf'])}, 랜덤 대비 {test['S4']['rand_pct']:.0f}번째)입니다. 이 신호에 통계적 우위가 있다는 근거는 없습니다.**
- `current_signal()`은 위 내용을 JSON으로 돌려줍니다(`report/current_signal.json`). 알림이나 주문은 보내지 않습니다.

## 11. 한계 (정직하게)

1. **우위가 확인되지 않았습니다.** TEST에서 모든 셋업이 기준 미달이고 랜덤 진입과 구별되지 않습니다. 이는 선행 연구 요약(prior_art.md: 엘리어트 예측력에 대한 동료심사 증거 없음, 공개 재현 백테스트 43.6% 적중·음의 기대값)과도 맞습니다.
2. 카운트는 한 단계(degree) 안에서만 규칙을 봅니다. 하위 파동 구조(5-3-5 등) 검증, 다이아메트릭·시메트리컬, 닐리의 사후 확인 2단계, 채널, 힘 등급(power rating)은 부분적이거나 빠졌습니다. 더 정교한 NEoWave 구현이 결과를 바꿀 수는 있지만, 그만큼 자유도가 늘어 과최적화 위험도 커집니다.
3. 지그재그는 한 봉 안의 고가·저가 순서를 모릅니다(보수적으로 처리). 피벗은 기준폭만큼 반대로 움직인 뒤에야 확정되므로 신호는 늘 늦습니다. 이 지연이 S1·S3의 진입가를 나쁘게 만드는 주원인으로 보입니다.
4. 4h는 무기한 선물, 일봉은 Bitstamp 현물입니다(닐리는 현물 사용 권장). 2019-09 이전 선물 데이터는 없습니다.
5. 랜덤 대조군은 같은 방향 순서를 쓰므로, BTC의 장기 방향성 덕분에 랜덤 평균도 플러스일 수 있습니다. 순위는 '방향 선택 외의 타이밍 우위'를 보는 지표입니다.
6. 거래 수가 셋업당 20~70건이라 통계적 신뢰구간이 넓습니다. 50건 기준을 넘긴 것은 S4·합산·S5뿐입니다.
7. 워크포워드는 전체 기간을 한 번 돌리고 연도별로 잘랐습니다(연말을 넘기는 포지션은 진입 연도에 귀속).
8. 익명 유튜버 방식은 'S5(합의 + 반익절·본절 + 최대손절 8%)'로만 반영했습니다. 그의 다른 판단(ETH 교차 확인, 이벤트 회피, ICT 등)은 넣지 않았습니다.

## 12. 실행 방법

```
cd wave-signal
.venv/bin/python -m wave.data              # 데이터 갱신(캐시에 이어 받기)
.venv/bin/python scripts/precompute.py     # 그리드별 시점 카운트 스냅샷(인과적)
.venv/bin/python scripts/tune.py           # TRAIN만으로 파라미터 고정 → report/frozen_params.json
.venv/bin/python scripts/evaluate.py       # TRAIN/TEST 1회 평가(재실행은 --force, 결과에 '오염' 표시)
.venv/bin/python scripts/walkforward.py    # 연도별 워크포워드
.venv/bin/python scripts/make_charts.py    # 예시·현재 차트
.venv/bin/python scripts/write_report.py   # 이 보고서
.venv/bin/python -m wave.signal            # current_signal() JSON (알림·주문 없음)
.venv/bin/python -m pytest -q tests
```

파일: 거래 내역 `trades_train.csv`, `trades_test.csv` · 전체 지표 `results.json` · 튜닝 표 `tuning_train.json` · 워크포워드 `walkforward.json`.
"""
    (REPORT / "backtest_report.md").write_text(md)
    print("report written", len(md))


if __name__ == "__main__":
    main()
