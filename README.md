# wave-signal

BTC 엘리어트/NEoWave 자동 파동 카운팅 엔진 + 셋업 백테스트 (연구용).
알림(ntfy)·주문 기능은 없습니다. 결과 요약은 `report/backtest_report.md`.

## 설치
```
python3 -m venv .venv
.venv/bin/pip install pandas numpy requests matplotlib pyarrow pytest
```

## 실행 순서
```
.venv/bin/python -m wave.data              # 데이터 받기/갱신 → data/*.parquet
.venv/bin/python scripts/precompute.py     # (ATR배수 × N) 그리드별 시점 카운트 스냅샷 (인과적, 캐시)
.venv/bin/python scripts/tune.py           # TRAIN(2019-09~2022-12)만으로 파라미터 고정 → report/frozen_params.json
.venv/bin/python scripts/evaluate.py       # TRAIN/TEST 평가 1회 (재실행은 --force, '오염' 표시됨)
.venv/bin/python scripts/walkforward.py    # 연도별 워크포워드
.venv/bin/python scripts/make_charts.py    # 예시 차트 + 현재 차트 + report/current_signal.json
.venv/bin/python scripts/write_report.py   # report/backtest_report.md
.venv/bin/python -m pytest -q tests        # 단위 테스트
```

연구용 고정 데이터 시각은 `data/asof.json`에 있습니다(모든 백테스트가 같은 스냅샷을 씀).

## 현재 신호 (나중에 ntfy 연결용)
```python
from wave.signal import current_signal
sig = current_signal(update=True)   # 최신 데이터 받아서 계산, dict 반환
# {direction, setup, status, entry, stop, tp1, tp2, invalidation, top_counts[...], setups[...], warning, ...}
```
`python -m wave.signal` 로 JSON 출력. 백테스트 판정(PASS/FAIL)이 `warning`에 같이 들어갑니다.

## 구조
- `wave/data.py` 데이터 다운로드·캐시 (fapi 막히면 data.binance.vision zip으로 대체)
- `wave/zigzag.py` 로그가격 ATR 지그재그, 피벗 확정 시점(known) 기록
- `wave/patterns.py` NEoWave 규칙: 하드룰=거부, 소프트룰=감점
- `wave/counter.py` 카운트 나열·점수·상위 K·무효화·목표
- `wave/setups.py` S1~S4 셋업 생성 (S5는 합의 필터)
- `wave/backtest.py` 1h 봉 단위 백테스트, 비용·펀딩, 지표, 랜덤 대조군, 레버리지/청산, EMA 기준
- `wave/signal.py` `current_signal()`
- `wave/chart.py` 카운트 차트

## v2 (하위 파동 검증 + 홀드아웃) — `report/v2_report.md`
```
.venv/bin/python -m wave.data_bitstamp        # 홀드아웃 데이터 (Bitstamp 1h/4h, 2013-09~2019-08)
.venv/bin/python scripts/v2_precompute.py     # v2 카운트 스냅샷 (TRAIN 그리드)
.venv/bin/python scripts/v2_tune.py           # TRAIN만으로 고정 → report/v2_frozen_params.json
.venv/bin/python scripts/v2_evaluate.py       # 홀드아웃 1회 (이미 실행됨; 재실행은 --force = 오염)
.venv/bin/python scripts/v2x_ablation.py      # 홀드아웃 이후 추가 기능(동적 청산·매물대) TRAIN/2023+ 전용
.venv/bin/python scripts/v2_write_report.py
python live/run.py --dry-run                  # 모의매매 실행기 (NTFY_TOPIC 없으면 출력만)
```

## v3 (주봉→일봉→4h→1h 중첩 카운팅) — `report/v3_report.md`
```
.venv/bin/python -m wave.v3.data                    # 알트코인 6개 1h(현물 예열+선물)·펀딩 받기
.venv/bin/python scripts/v3_precompute.py BTCUSDT   # 등급별(1w/1d/4h/1h) 시점 카운트 스냅샷
.venv/bin/python scripts/v3_walkforward.py          # 주 판정: BTC 워크포워드 2017~2026 (1회, 재실행은 --force)
.venv/bin/python scripts/v3_tune.py --freeze        # BTC TRAIN(2019-09~2022-12) 고정 → report/v3_frozen_params.json
.venv/bin/python scripts/v3_holdout_alts.py         # 보조: 알트 6개 1회 (재실행은 --force = 오염)
.venv/bin/python scripts/v3_btc_v2ref.py            # v2 비교(BTC 2017~2026)
.venv/bin/python scripts/v3_charts.py               # 중첩 차트 + report/v3_current_signal.json
.venv/bin/python scripts/v3_write_report.py         # report/v3_report.md, report/v3_results.json
```
```python
from wave.v3.signal3 import current_signal_v3
sig = current_signal_v3(update=False)   # 등급별 카운트·시나리오·투표·셋업 dict (알림/주문 없음)
```
