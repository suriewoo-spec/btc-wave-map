# trend/ — BTC 추세추종 검증 (연구용)

결과 요약은 `report.md`에 있습니다. 이 폴더는 wave/, live/, report/ 를 건드리지 않습니다.
`../data/`의 바이낸스 캐시는 읽기만 하고, 사용하는 데이터는 모두 `trend/data/`에 따로 저장합니다.

## 실행 순서 (wave-signal 폴더에서)
```
.venv/bin/python -m trend.data              # 바이낸스 캐시 복사 + 비트스탬프 4h/1d 다운로드 → trend/data/
.venv/bin/python -m trend.run_train         # TRAIN 선발 → selection.json (이미 있으면 거부)
.venv/bin/python -m trend.evaluate HOLDOUT  # 1회만. holdout_run_log.json 기록, 재실행 거부(--force 시 '오염' 표시)
.venv/bin/python -m trend.evaluate TRAIN
.venv/bin/python -m trend.evaluate CONTAM   # 2023~현재, 이미 본 구간
.venv/bin/python -m trend.make_charts       # equity_*.png, results/*_yearly.csv
.venv/bin/python -m trend.signal            # 현재 신호 JSON
```
필요 패키지: pandas numpy requests matplotlib scipy pyarrow

## 파일
- `strategy_list.json` 사전에 고정한 변형 11개, 선발 기준, 게이트 (타임스탬프 포함)
- `selection.json` TRAIN 선발 결과 동결 (strategy_list 해시 포함)
- `holdout_run_log.json` HOLDOUT 실행 기록
- `strategies.py` 신호 (봉 마감 계산 → 다음 봉 시가 체결)
- `backtest.py` 시뮬레이터(코인 수량 고정, 비용, 펀딩 부호, ATR 손절, 격리 청산), 지표, 랜덤 대조군, DSR, White RC, 파산 부트스트랩
- `evaluate.py` 기간별 평가 → `results/<PERIOD>.json/.pkl`
- `signal.py` `trend_signal()`

## 현재 신호 (나중에 ntfy 연결용)
```python
from trend.signal import trend_signal
sig = trend_signal()
# {strategy, direction(LONG/FLAT), entry_ref, stop(None: 고정 손절 없음, exit_rule 참고), since, next_check,
#  size_mult, size_if_entered_now, ema20, ema50, holdout_gate, warning, ...}
```
4h 봉 마감(UTC 00/04/08/12/16/20시) 직후에 호출하면 됩니다. 바이낸스 접속에 실패하면 캐시를 쓰고, 이때 `data_source`에 표시됩니다.
