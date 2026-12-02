"""Writes report/v3_report.md and report/v3_results.json from the v3 result files."""
import json
import math
from pathlib import Path

R = Path(__file__).resolve().parent.parent / "report"
L = json.loads
W = L((R / "v3_walkforward.json").read_text())
A = L((R / "v3_alts_results.json").read_text())
V2B = L((R / "v3_btc_v2_reference.json").read_text())
F = L((R / "v3_frozen_params.json").read_text())
PR = L((R / "v3_protocol.json").read_text())
MO = L((R / "v3_moments.json").read_text())
CS = L((R / "v3_current_signal.json").read_text())
TU = L((R / "v3_tuning_train.json").read_text())
WL = L((R / "v3_walkforward_run_log.json").read_text())
HL = L((R / "v3_holdout_run_log.json").read_text())
COINS = ["ETHUSDT", "SOLUSDT", "XRPUSDT", "BNBUSDT", "DOGEUSDT", "ADAUSDT"]
RULE_KO = {"any3": "4개 중 3개 이상", "any3+1d": "3개 이상 + 일봉 필수", "any3+4h": "3개 이상 + 4h 필수", "all4": "4개 모두"}
TRIG_KO = {"T1": "1h 조정 완성만", "T1T2": "1h 조정 완성 + 1h 3파 시작"}


def pct(x, d=1):
    return "-" if x is None or (isinstance(x, float) and math.isnan(x)) else f"{x * 100:.{d}f}%"


def f2(x):
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "-"
    return "∞" if x == float("inf") else f"{x:.2f}"


def ok(b):
    return "통과" if b else "**미달**"


b = W["base"]
st = b["stitched"]
g = b["gate"]
lines = []
P = lines.append
P("# BTC 파동 엔진 v3 — 다중 시간대(주봉→일봉→4h→1h) 중첩 카운팅 보고서\n")
P(f"작성 2026-12-02 · 데이터 기준 시각 2026-12-02 12:00 UTC · 연구용이며 투자 조언이 아닙니다\n")
P("> **이 보고서의 BTC 결과는 모두 재검증(이미 본 데이터 재사용)입니다.** BTC 2014~2026은 v1·v2와 추세 연구에서 이미 본 데이터입니다. "
  "그래서 아래 BTC 숫자는 '깨끗한 시험'이 아니라 '같은 데이터를 엄격한 절차로 다시 본 것'입니다.\n")
P("## 1. 결론 먼저\n")
P(f"- **주 판정(BTC 워크포워드 2017~2026, 재검증): {W['base']['verdict']}.** 연도별로 그 전까지의 데이터로만 설정을 고르고 다음 해에 시험한 결과를 이어 붙였습니다. "
  f"거래 {st['trades']}건, PF {f2(st['pf'])}, 1회 기대값 {pct(st['exp'], 2)}, 최대낙폭 {pct(st['maxdd'], 0)}, 랜덤 진입 대비 {b['random']['pct']:.0f}번째, DSR {b['dsr']['dsr']:.2f}(기준 0.95). "
  f"거래 수와 기대값만 넘었고 PF·낙폭·랜덤·DSR은 못 넘었습니다.")
P(f"- 10개 시험 연도 중 플러스는 {b['positive_years']}개입니다. 2017·2019·2020에 크게 벌고 2021·2022에 크게 잃었습니다. 2023 이후는 거의 0 근처입니다.")
ag = A["alt_gate"]
pv = A["pooled"]["v3"]
P(f"- **보조 확인(처음 보는 알트코인 6개, BTC TRAIN에서 고정한 설정): {ag['verdict']}.** 합산 거래 {pv['trades']['trades']}건, PF {f2(pv['trades']['pf'])}, "
  f"기대값 {pct(pv['trades']['exp_pct'], 2)}, 동일비중 장부 낙폭 {pct(pv['book']['maxdd'], 0)}, 랜덤 대비 {pv.get('random_pct', float('nan')):.0f}번째, PF 1.2 이상 코인 {ag['coins_pf_ge_1_2']}/6.")
v2c = A["pooled"]["v2_COMBINED"]
P(f"- **중첩이 도움이 됐나? 아니요.** 같은 알트코인에서 v2(4h만, 고정 설정) 합산 장부는 PF {f2(v2c['trades']['pf'])}·기대값 {pct(v2c['trades']['exp_pct'], 2)}였고, "
  f"BTC 2017~2026에서도 v2 합산 장부가 PF {f2(V2B['COMBINED']['metrics']['pf'])}로 v3 워크포워드(PF {f2(st['pf'])})보다 좋았습니다(단, v2는 2019~22에서 고른 설정이라 그 구간은 표본 안).")
P("- 역사적 세 시점(2017-12 고점, 2020-03 폭락, 2021-11 고점)에서 엔진의 1위 시나리오는 **2017·2021 고점 모두에서 4개 등급이 다 '상승'**이었습니다. 고점을 고점으로 읽지 못했습니다.")
cd = CS.get("setup_detail") or {}
P(f"- 현재(2026-12-02 12:00 UTC, BTC {CS['price']:,.0f}): 1위 시나리오는 주봉 '터미널 완성 → 하락', 일봉 '수축 삼각형 완성 → 하락', 4h '삼각형 진행 중(E파)', 1h '하락 임펄스 3파 시작'으로 네 등급이 모두 하락을 가리킵니다. "
  f"규칙상 **숏 신호(모의)**: 진입 {cd.get('entry'):,.0f}, 손절 {cd.get('stop'):,.0f}, TP1 {cd.get('tp1'):,.0f}, TP2 {cd.get('tp2'):,.0f}. 검증에 떨어진 엔진의 출력이므로 참고만 하세요.")
P("- **권고: v3는 실거래·알림 후보로 올리지 마세요.** 중첩 카운팅은 설명력(차트를 읽는 틀)은 늘렸지만 매매 우위는 보여주지 못했습니다.\n")

P("## 2. 판정표\n")
P("### 2-1. 주 판정: BTC 워크포워드 이어붙인 OOS 2017-01 ~ 2026-12 — 재검증(이미 본 데이터 재사용)\n")
P("| 기준 | 값 | 기준선 | 결과 |\n|---|---|---|---|")
P(f"| 거래 수 | {st['trades']} | ≥100 | {ok(g['trades'])} |")
P(f"| 비용 후 기대값(1회) | {pct(st['exp'], 2)} | >0 | {ok(g['exp'])} |")
P(f"| PF | {f2(st['pf'])} | ≥1.3 | {ok(g['pf'])} |")
P(f"| 최대낙폭(1x) | {pct(st['maxdd'], 0)} | ≤25% | {ok(g['maxdd'])} |")
P(f"| 랜덤 진입 대비 순위(500회) | {b['random']['pct']:.1f}번째 (랜덤 평균 {pct(b['random']['mean'], 2)}) | ≥95 | {ok(g['random'])} |")
P(f"| DSR (시도 500개 가정) | {b['dsr']['dsr']:.2f} (p={b['dsr']['p_value']:.2f}) | ≥0.95 (p<0.05) | {ok(g['dsr'])} |")
P(f"| **판정** | | | **{b['verdict']}** |\n")
s2 = W["slip0.1"]["stitched"]
P(f"슬리피지 0.1%/회 민감도: PF {f2(s2['pf'])}, 기대값 {pct(s2['exp'], 2)}, 낙폭 {pct(s2['maxdd'], 0)}. 같은 기간 참고: 4h EMA20/50 PF {f2(b['ref_ema']['pf'])}·낙폭 {pct(b['ref_ema']['maxdd'], 0)}, "
  f"단순 보유 수익 {b['ref_bh']['total'] * 100:,.0f}%·낙폭 {pct(b['ref_bh']['maxdd'], 0)}. v3 이어붙인 누적 수익 {st['total'] * 100:.0f}%(1x, 연 {pct(st['cagr'], 1)}).\n")
P("연도별(그 해 직전까지 데이터로 고른 설정 → 그 해 시험):\n")
P("| 시험 연도 | 고른 규칙 | 진입 | 최대손절 | 학습 거래/PF | 시험 거래 | 시험 PF | 기대값 | 그 해 수익 | 그 해 낙폭 |\n|---|---|---|---|---|---|---|---|---|---|")
for f in b["folds"]:
    o, p = f["oos"], f["params"]
    P(f"| {f['year']} | {RULE_KO[p['rule']]} | {TRIG_KO[p['trig']]} | {pct(p['max_stop'], 0)} | {f['tune_trades']} / {f2(f['tune_pf'])} | {o['trades']} | {f2(o['pf'])} | {pct(o['exp'], 2)} | {pct(o['total'], 0)} | {pct(o['maxdd'], 0)} |")
P(f"\n플러스 연도 {b['positive_years']}/10. 학습 구간 PF는 매년 1.5~2.5로 좋아 보였지만 다음 해 시험에서는 6개 연도가 1.3 미만이었습니다(과적합·시장 변화).\n")
P("![BTC 워크포워드](v3_equity_btc_walkforward.png)\n")
d = b["dsr"]
P(f"**DSR 계산:** 거래당 샤프 {d['sr']:.3f}(거래 {d['T']}건, 왜도 {d['skew']:.2f}, 첨도 {d['kurt']:.1f}). 시도 수 N=500에서 '우연히 나올 최대 샤프' 기대치 {d['sr0']:.3f}. "
  "N=500은 이 프로젝트 전체에서 시험한 설정 수의 정직한 추정입니다: v1 30개 설정×6개 장부=180, v2 180, v2 추가기능 11×6=66, 추세 연구 11, v3 24 → 461, 올림 500. "
  "시도 간 샤프 분산은 v3 24개 설정을 2014~2026 전체에 돌린 값으로 대신했습니다(대용치).\n")

P("### 2-2. 보조 확인: 알트코인 6개 (처음 보는 데이터, 1회 실행, 판정 아닌 참고)\n")
P(f"설정은 BTC TRAIN(2019-09~2022-12)에서 고정: 규칙 {RULE_KO[F['rule']]}, 진입 {TRIG_KO[F['trig']]}, 최대손절 {pct(F['max_stop'], 0)} (해시 `{F['hash']}`). "
  f"실행 기록 `report/v3_holdout_run_log.json` ({HL['runs'][0]['utc'][:19]} UTC, 1회).\n")
P("| 묶음 | 거래 | PF | 기대값 | 랜덤 순위 | 낙폭(1x) | PF≥1.2? |\n|---|---|---|---|---|---|---|")
pooled_dd = A["pooled"]["v3"]["book"]["maxdd"]
P(f"| **6개 합산(동일비중 장부)** | {pv['trades']['trades']} | {f2(pv['trades']['pf'])} | {pct(pv['trades']['exp_pct'], 2)} | {pv.get('random_pct', float('nan')):.0f} | {pct(pooled_dd, 0)} | - |")
for s in COINS:
    m = A["per_coin"][s]["v3"]
    P(f"| {s} | {m['trades']} | {f2(m['pf'])} | {pct(m['exp_pct'], 2)} | {m.get('rand_pct', float('nan')):.0f} | {pct(m['maxdd'], 0)} | {'예' if m['trades'] and m['pf'] >= 1.2 else '아니오'} |")
c = ag["criteria"]
P(f"\n기준 충족: 거래≥100 {ok(c['trades'])}, 기대값>0 {ok(c['exp'])}, PF≥1.3 {ok(c['pf'])}, 랜덤≥95 {ok(c['random'])}, 장부 낙폭≤25% {ok(c['maxdd'])}, 코인별 PF≥1.2가 4개 이상 {ok(c['per_coin'])} → **{ag['verdict']}**. "
  f"슬리피지 0.1%: PF {f2(A['pooled']['v3_slip0.1']['trades']['pf'])}.\n")
P("![알트 동일비중](v3_equity_alts.png)\n")

P("## 3. v2(4h만) vs v3(중첩) 비교\n")
P("| 구간 | 장부 | 거래 | PF | 기대값 | 낙폭 | 랜덤 순위 |\n|---|---|---|---|---|---|---|")
P(f"| BTC 2017~2026 (재검증) | v3 워크포워드 | {st['trades']} | {f2(st['pf'])} | {pct(st['exp'], 2)} | {pct(st['maxdd'], 0)} | {b['random']['pct']:.0f} |")
for k in ("COMBINED", "S5", "S4"):
    mm = V2B[k]["metrics"]
    P(f"| BTC 2017~2026 (재검증, v2 설정은 2019~22에서 고름) | v2 {k} | {mm['trades']} | {f2(mm['pf'])} | {pct(mm['exp_pct'], 2)} | {pct(mm['maxdd'], 0)} | {V2B[k]['rand_pct']:.0f} |")
for k, nm in (("v3", "v3"), ("v2_COMBINED", "v2 합산"), ("v2_S5", "v2 S5"), ("v2_S4", "v2 S4"), ("EMA20/50", "4h EMA20/50")):
    x = A["pooled"][k]
    rp = x.get("random_pct")
    P(f"| 알트 6개 합산 | {nm} | {x['trades']['trades']} | {f2(x['trades']['pf'])} | {pct(x['trades']['exp_pct'], 2)} | {pct(x['book']['maxdd'], 0)} | {'-' if rp is None else f'{rp:.0f}'} |")
bh = A["pooled"]["buy&hold"]["book"]
P(f"| 알트 6개 | 단순 보유(동일비중) | - | - | - | {pct(bh['maxdd'], 0)} | 누적 {bh['total'] * 100:.0f}% |\n")
P("코인별 v2 합산 PF: " + ", ".join(f"{s[:-4]} {f2(A['per_coin'][s]['v2_COMBINED']['pf'])}" for s in COINS) + ".\n")

P("## 4. v3가 하는 일 (쉬운 설명)\n")
P("1. **등급별 카운트**: 주봉·일봉·4h·1h를 각각 v2 엔진(NEoWave 규칙 + 한 단계 아래 :5/:3 구조 검사)으로 따로 셉니다. 각 봉이 닫힌 시점까지의 데이터만 씁니다. 1h는 매 1시간 마감마다 다시 셉니다(봉당 약 7ms라 4h마다로 줄일 필요가 없었음). 카운터 설정은 v2 고정값(ATR 2.0, N 13, 상위 5개)을 모든 등급에 그대로 썼습니다.")
P("2. **중첩 점수**: 아래 등급 카운트가 위 등급 카운트의 어느 파동 안에 들어가는지 찾습니다.\n"
  "   - 같은 파동의 세분(시작·끝이 위 파동 다리와 20% 이내): 방향이 같고 구조가 맞으면(:5 자리에 임펄스, :3 자리에 조정) +10, 틀리면 −8\n"
  "   - 위 등급의 '지금 진행 중인 파동' 안: 같은 방향 임펄스 +6, 반대 방향 조정(2·4·b파) +6, :5 자리 안의 반대 방향 임펄스 −6, 깊이 78.6%·100% 초과 −3/−8\n"
  "   - 지난 파동 안(현재와 무관) −6, 파동 경계를 가로지름(등급 불일치) −8\n"
  "   - 시간 비율: 아래 등급 평균 다리 길이가 위 등급보다 길면 −5, 1/30~0.7배면 +2 · 다음 방향 일치 ±2 · 아래 등급 무효화 가격이 위 등급 유효 범위 안 ±2")
P("3. **다중 등급 시나리오**: 등급마다 상위 5개 → 625개 조합의 점수 = 각 카운트 점수(그 등급 1위와의 차) 합 + 인접 등급 중첩 점수 합. 1위 시나리오를 씁니다.")
P("4. **동의 투표**: 등급의 카운트가 다음 방향을 d로 보면 찬성. 지금 반대 방향으로 움직이는 중이라도, 위 등급이 d이고 한 단계 아래가 '그 반대 움직임(조정)이 끝났다'고 보면 찬성(조정 끝 확인).")
P("5. **진입**: 1위 시나리오의 1h 카운트가 (T1) 완성된 조정(지그재그·플랫·복합·삼각형) 또는 (T2) 1-2파가 끝나고 3파가 시작된 임펄스일 때, 동의 규칙을 만족하면 다음 1h 시가 진입. 손절 = 1h 카운트 무효화(최대손절로 제한). TP1 = 같은 시나리오의 4h·일봉 목표 중 1R 이상 가장 가까운 것, TP2 = 그 다음(0.5R 이상 더). 없으면 1h 목표, 그것도 없으면 1.5R/2.5R. 절반 TP1, 나머지 TP2/손절/30일. 한 번에 한 포지션, 롱·숏.")
P("6. **조정한 설정(24개, 미리 고정)**: 동의 규칙 4종 × 최대손절 5/8/12% × 진입 종류 2종. 본절 이동·매물대는 끄고 고정.\n")

P("## 5. 역사적 세 시점의 중첩 카운트\n")
names = {"2017-12-17 12:00": ("2017-12 고점 직전", "v3_nested_2017_top.png"),
         "2020-03-13 12:00": ("2020-03 폭락 저점 부근", "v3_nested_2020_crash.png"),
         "2021-11-10 16:00": ("2021-11 고점", "v3_nested_2021_top.png")}
DK = {"1w": "주봉", "1d": "일봉", "4h": "4h", "1h": "1h"}
for t, (nm, fn) in names.items():
    v = MO[t]
    parts = ", ".join(f"{DK[gg]} {dd['pattern']}({'다음 상승' if dd['next_dir'] == 'up' else '다음 하락'})" for gg, dd in v["degrees"].items() if dd)
    up = sum(1 for x in v["votes_up"].values() if x == 1)
    P(f"**{nm}** (BTC {v['price']:,.0f}): {parts}. 중첩 점수 {v['nest']}. 상승 찬성 {up}/4.\n")
    P(f"![{nm}]({fn})\n")
P("해석: 2017·2021 고점에서는 네 등급 모두 '플랫/삼각형 이후 상승'으로 읽어 롱 쪽이었습니다(틀림). 2020-03 폭락 저점에서는 주봉·4h·1h가 상승, 일봉만 하락으로 3/4 상승이었습니다(맞음, 다만 일봉 필수 규칙이면 진입 못 함). "
  "카운트 엔진이 '진행 중인 큰 5파의 끝'보다 '조정 완성 후 추세 재개'를 더 높게 치는 경향이 고점에서 그대로 드러납니다.\n")

P("## 6. 현재 BTC 다중 등급 읽기 (2026-12-02 12:00 UTC, 연구용 데이터 기준)\n")
s0 = CS["scenarios"][0]
P("| 등급 | 1위 시나리오의 카운트 | 상태 | 다음 방향 | 무효화 |\n|---|---|---|---|---|")
for gg, dd in s0["degrees"].items():
    if dd:
        P(f"| {DK[gg]} | {dd['pattern']} | {'완성' if dd['complete'] else '진행 중'} | {'상승' if dd['next_dir'] == 'up' else '하락'} | {dd['invalidation']:,.0f} |")
P(f"\n중첩 점수: 주봉-일봉 {s0['nest']['1w-1d']:+.0f}, 일봉-4h {s0['nest']['1d-4h']:+.0f}, 4h-1h {s0['nest']['4h-1h']:+.0f}. 하락 찬성 {sum(1 for x in s0['votes_down'].values() if x == 1)}/4.")
P(f"엔진 출력(`current_signal_v3()`): 상태 {CS['status']}, 숏 진입 {cd.get('entry'):,.0f} · 손절 {cd.get('stop'):,.0f}(1h 무효화) · TP1 {cd.get('tp1'):,.0f} · TP2 {cd.get('tp2'):,.0f}(4h/일봉 목표). "
  "주봉 '터미널 완성'은 2021-11 고점 이후가 아니라 2025-10 고점을 5파 끝으로 본 해석이며, 일봉 삼각형 E파 이후 하락(삼각형 뒤 추진)이라는 그림입니다. 4h는 2026-11-21 저점 이후 삼각형이 아직 진행 중이라 4h 무효화(57,257) 아래로 가면 4h 그림은 바뀝니다. "
  "**이 엔진은 검증에서 떨어졌으므로 이 신호에 돈을 걸 근거는 없습니다.**\n")
P("![현재](v3_nested_current.png)\n")

P("## 7. 한계 (정직하게)\n")
P("1. **BTC는 깨끗한 시험이 아닙니다.** 2014~2026 전부 이전 버전에서 본 데이터이고, 엔진 설계자도 역사를 압니다. 워크포워드는 '설정 선택'의 미래 정보 누설만 막을 뿐 '설계'의 누설은 못 막습니다. 그런데도 떨어졌으므로 결론(우위 없음) 쪽은 오히려 믿을 만합니다.")
P("2. 알트코인 6개는 처음 보는 데이터지만 BTC와 상관이 높아(같은 시장 국면) 독립 표본 6개가 아닙니다.")
P("3. 카운터 설정(ATR 2.0, N 13)은 v2에서 가져와 모든 등급에 썼고 등급별로 조정하지 않았습니다. 주봉은 바(약 800개)가 적어 카운트가 거칠고, SOL·DOGE 등은 상장 초기에 주봉·일봉 카운트가 없어 투표에서 빠집니다.")
P("4. 중첩 점수의 가중치(+10/−8 등)는 규칙 파일의 원칙(SB-5/SB-6, 하위 구조 :5/:3)을 옮긴 손 설정이며 조정하지 않았습니다. NEoWave 원전의 위치 라벨(:F3, :L5 등)과 압축 루프는 없습니다.")
P("5. BTC 1h/4h는 2019-08-31까지 Bitstamp 현물, 2019-09-08부터 바이낸스 선물입니다(그 사이 약 1주 공백, 현물 구간 펀딩 0). Bitstamp 초기 시간봉의 튀는 고가·저가는 체결을 쉽게 만들 수 있습니다.")
P("6. 랜덤 대조군 순위가 매우 낮은(6.6번째) 이유: 같은 방향·같은 거리로 아무 때나 들어가도 BTC의 큰 추세 덕에 평균 +1.7%였는데, v3 진입 시점은 그보다 나빴습니다. 즉 진입 타이밍이 오히려 손해였습니다.")
P("7. DSR의 '시도 간 샤프 분산'은 v3 24개 설정 값으로 대신했습니다. 시도 수 500도 추정입니다.\n")

P("## 8. 프로토콜과 기록\n")
P(f"- `report/v3_protocol.json` (최초 {PR['written_utc'][:19]} UTC, 수정 1회 {PR['amendments'][0]['utc'][:19]} UTC — 사용자 지시로 BTC 워크포워드를 주 판정으로, 알트를 보조로 변경. 두 시각 모두 어떤 v3 백테스트보다 앞섬). 해시 `{PR['sha256_16']}`.")
P(f"- 워크포워드 실행 기록 `report/v3_walkforward_run_log.json` ({WL['runs'][0]['utc'][:19]} UTC, 1회). 알트 실행 기록 `report/v3_holdout_run_log.json` (1회). 결과를 본 뒤 엔진·설정을 바꾸지 않았습니다.")
P("- 순서: 데이터 받기 → 엔진·테스트 작성 → 프로토콜 → (수정) → BTC 카운트 계산 → 이벤트 개수만 확인(손익 미확인) → 워크포워드 1회 → BTC TRAIN 고정 → 알트 1회.\n")
P("## 9. 파일\n")
P("- 엔진: `wave/v3/data.py`, `degrees.py`, `nest.py`, `bt3.py`, `pooled.py`, `dsr.py`, `chart3.py`, `signal3.py` (`current_signal_v3()`)")
P("- 스크립트: `scripts/v3_precompute.py`, `v3_walkforward.py`, `v3_tune.py`, `v3_holdout_alts.py`, `v3_btc_v2ref.py`, `v3_charts.py`, `v3_write_report.py`")
P("- 결과: `report/v3_results.json`, `v3_walkforward.json`, `v3_alts_results.json`, `v3_btc_v2_reference.json`, `v3_tuning_train.json`, `v3_frozen_params.json`, `v3_current_signal.json`, 거래 `v3_trades_btc_walkforward.csv`, `v3_trades_alts.csv`")
P("- 테스트: `tests/test_v3.py` (합성 중첩 패턴 12개: 같은 파동 세분 :5 일치, 반대 방향 조정 내포, 경계 가로지름 감점, 등급 크기 역전 감점, 조정 끝 확인 투표, 동의 규칙, 일관된 시나리오 우선, 주봉 인과성, 주봉 월요일 정렬, 목표가 선택, 진입 종류, 합성 데이터에서 이벤트 인과성). 전체 82개 통과(기존 70개 그대로).")
(R / "v3_report.md").write_text("\n".join(lines) + "\n")
res = dict(label_btc="재검증(이미 본 데이터 재사용)", primary_btc_walkforward=dict(
    verdict=b["verdict"], stitched=st, gate=g, random=b["random"], dsr=b["dsr"], positive_years=b["positive_years"],
    folds=b["folds"], slip0_1=W["slip0.1"]["stitched"], ref_ema=b["ref_ema"], ref_bh=b["ref_bh"]),
    secondary_alts=dict(verdict=ag["verdict"], gate=ag, pooled=A["pooled"],
                        per_coin={s: {k: A["per_coin"][s][k] for k in A["per_coin"][s]} for s in COINS}),
    v2_btc_reference=V2B, frozen_params_alts=F, protocol_hash=PR["sha256_16"],
    moments=MO, current={k: CS[k] for k in ("asof_utc", "price", "status", "setup_detail")})
(R / "v3_results.json").write_text(json.dumps(res, indent=1, default=float, ensure_ascii=False))
print("written")
