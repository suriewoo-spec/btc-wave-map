"""Korean (and English) wording for counts: pattern names, satisfied rules, penalty notes,
target calculation methods, invalidation meaning. Pure functions, no data access.

Rule ids follow wave/patterns.py / patterns_v2.py (NEoWave rules file). A count that the v2
counter returns has passed every HARD rule of its family that applies to the legs it has, so
"근거" lists exactly those rules plus the measured leg ratios.
"""
from __future__ import annotations

import re

DISCLAIMER = "정보 제공용 · 매매 신호 아님 · 검증 결과 매매 우위 확인 안 됨"

_SUB = {
    "impulse-ext1": ("충격파 (1파 연장)", "Impulse, 1st-wave extension"),
    "impulse-ext3": ("충격파 (3파 연장)", "Impulse, 3rd-wave extension"),
    "impulse-ext5": ("충격파 (5파 연장)", "Impulse, 5th-wave extension"),
    "impulse": ("충격파", "Impulse"),
    "terminal-contracting": ("종결 충격파 (수렴형)", "Terminal impulse, contracting"),
    "terminal-expanding": ("종결 충격파 (확산형)", "Terminal impulse, expanding"),
    "terminal-3rdext": ("종결 충격파 (3파 연장)", "Terminal impulse, 3rd extension"),
    "terminal": ("종결 충격파", "Terminal impulse"),
    "zigzag-normal": ("지그재그 (보통)", "Zigzag, normal"),
    "zigzag-truncated": ("지그재그 (C 짧음)", "Zigzag, truncated"),
    "zigzag-elongated": ("지그재그 (C 늘어남)", "Zigzag, elongated"),
    "zigzag": ("지그재그", "Zigzag"),
    "flat-bfailure": ("플랫 (B 미달형)", "Flat, B-failure"),
    "flat-doublefailure": ("플랫 (B·C 모두 미달)", "Flat, double failure"),
    "flat-cfailure": ("플랫 (C 미달형)", "Flat, C-failure"),
    "flat-common": ("보통 플랫", "Common flat"),
    "flat-common-long": ("보통 플랫 (긴 C)", "Common flat, long C"),
    "flat-irregular": ("불규칙 플랫", "Irregular flat"),
    "flat-running": ("러닝 플랫", "Running flat"),
    "flat-irregularfailure": ("불규칙 미달 플랫", "Irregular failure flat"),
    "flat": ("플랫", "Flat"),
    "triangle-contracting": ("수렴 삼각형", "Contracting triangle"),
    "triangle-contracting-irregular": ("수렴 삼각형 (불규칙)", "Contracting triangle, irregular"),
    "triangle-running": ("러닝 삼각형", "Running triangle"),
    "triangle-expanding": ("확산 삼각형", "Expanding triangle"),
    "double-zigzag": ("이중 지그재그", "Double zigzag"),
    "combination-zz-flat": ("복합 조정 (지그재그+플랫)", "Combination, zigzag + flat"),
    "combination-flat-zz": ("복합 조정 (플랫+지그재그)", "Combination, flat + zigzag"),
    "double-flat": ("이중 플랫", "Double flat"),
    "combination-zz-triangle": ("복합 조정 (지그재그+삼각형)", "Combination, zigzag + triangle"),
    "combination-flat-triangle": ("복합 조정 (플랫+삼각형)", "Combination, flat + triangle"),
    "triple-zigzag": ("삼중 지그재그", "Triple zigzag"),
    "triple-combination": ("삼중 복합 조정", "Triple combination"),
    "diametric-bowtie": ("다이아메트릭 (나비넥타이형)", "Diametric, bow-tie"),
    "diametric-diamond": ("다이아메트릭 (다이아몬드형)", "Diametric, diamond"),
}

FAMILY_KO = {"impulse": "충격파", "terminal": "종결 충격파", "zigzag": "지그재그", "flat": "플랫",
             "triangle-c": "수렴 삼각형", "triangle-e": "확산 삼각형", "double": "이중·복합 조정",
             "comb-tri": "복합 조정(삼각형 끝)", "triple": "삼중 조정", "diametric": "다이아메트릭"}


def pattern_names(sub: str) -> tuple[str, str]:
    partial = sub.endswith("-partial")
    base = sub[: -len("-partial")] if partial else sub
    ko, en = _SUB.get(base) or _SUB.get(base.split("-")[0]) or (base, base)
    if partial:
        ko, en = ko + " · 진행 중", en + " (in progress)"
    return ko, en


# (min finished legs, text). Hard rules that a surviving count has satisfied.
_RULES = {
    "impulse": [(2, "IMP-2 · 2파가 1파를 61.8% 넘게 되돌리지 않음"),
                (3, "IMP-3 · 3파가 2파보다 김"),
                (4, "IMP-6 · 4파가 1파 가격 영역에 들어가지 않음"),
                (4, "IMP-6 · 4파가 3파를 100% 되돌리지 않음"),
                (5, "IMP-3 · 3파가 1·3·5파 중 가장 짧지 않음"),
                (5, "IMP-4 · 5파가 4파의 38.2% 이상"),
                (5, "IMP-5 · 연장 규칙: 가장 긴 파동이 다음으로 긴 파동의 1.618배 이상")],
    "terminal": [(2, "IMP-2 · 2파가 1파를 100% 되돌리지 않음(종결형은 99%까지 허용)"),
                 (3, "IMP-3 · 3파가 2파보다 김"),
                 (4, "IMP-6 · 4파가 1파 가격 영역과 겹침(종결형의 필수 조건)"),
                 (5, "IMP-3 · 3파가 가장 짧지 않음"),
                 (5, "IMP-4 · 5파가 4파의 38.2% 이상")],
    "zigzag": [(2, "ZZ-1 · B가 A의 61.8%를 넘게 되돌리지 않음"),
               (3, "ZZ · C가 A의 끝을 넘어감"),
               (3, "ZZ · C 길이가 A의 38.2~261.8% 안")],
    "flat": [(2, "FL-1 · B가 A의 61.8% 이상 되돌림"),
             (3, "FL · C가 A의 38.2% 이상, 161.8% 이하")],
    "triangle-c": [(2, "TR-1 · B가 A의 38.2~261.8%"),
                   (4, "TR-1 · D가 B의 가격 범위와 겹침"),
                   (3, "TR-3 · C가 A보다 길지 않음"),
                   (5, "TR-1 · 5개 중 3개 이상이 직전 파동의 50% 이상 되돌림"),
                   (5, "TR-3 · E가 C의 38.2~99%(가장 짧은 축)")],
    "triangle-e": [(2, "TR-1 · B가 A의 38.2~261.8%"),
                   (3, "TR-4 · C가 A의 101~161.8%"),
                   (4, "TR-1 · D가 B의 가격 범위와 겹침"),
                   (5, "TR-4 · E가 C보다 김(확산)")],
    "double": [(4, "X-3 · X파가 W의 61.8% 이하"),
               (3, "W가 지그재그/플랫 규칙 통과"),
               (7, "Y가 지그재그/플랫 규칙 통과, W의 끝을 넘어감")],
    "comb-tri": [(4, "X-3 · X파가 W의 61.8% 이하"), (9, "CPX-1 · 마지막 조정이 삼각형 규칙 통과")],
    "triple": [(4, "X-3 · 각 X파가 앞 조정의 61.8% 이하"), (11, "W·Y·Z 각각 지그재그/플랫 규칙 통과")],
    "diametric": [(7, "DIA-1 · 나비넥타이(D가 가장 김) 또는 다이아몬드(D가 가장 짧음) 모양"),
                  (7, "DIA-2 · 이웃 파동 시간이 서로 61.8~161.8%(예외 1개까지)"),
                  (7, "DIA-3 · 모든 파동이 직전 파동의 61.8% 넘게 되돌림")],
}

STRUCT_RULE = "하위 파동 구조(:5/:3)를 한 단계 촘촘한 파동으로 확인 — 명백한 모순 없음"


def rules_satisfied(family: str, n_legs: int, live: bool) -> list[str]:
    done = n_legs - 1 if live else n_legs
    out = [txt for k, txt in _RULES.get(family, []) if done >= k]
    if done >= 1:
        out.append(STRUCT_RULE)
    return out


def leg_ratios(labels: list[str], prices: list[float]) -> str:
    """'B/A 62% · C/A 105%' style ratios of each leg to the first leg (price %, log-free)."""
    if len(prices) < 3:
        return ""
    L = [abs(prices[i + 1] - prices[i]) for i in range(len(prices) - 1)]
    names = [lab.rstrip("?") for lab in labels[1:]]
    parts = []
    for i in range(1, len(L)):
        if L[i - 1] > 0:
            parts.append(f"{names[i]}/{names[i - 1]} {L[i] / L[i - 1] * 100:.0f}%")
    return " · ".join(parts)


_NOTE_PATTERNS = [
    (r"w2>61\.8%", "2파가 1파의 61.8%보다 깊게 되돌림 (규칙끼리 해석이 엇갈리는 항목이라 거부 대신 감점)"),
    (r"T\(w2\)<T\(w1\)", "2파가 1파보다 짧은 시간에 끝남 (보통 2파가 더 오래 걸림, IMP-9)"),
    (r"no alternation", "2파와 4파의 깊이·시간이 비슷함 (교대 원칙이 약함, IMP-8)"),
    (r"w5 outside", "5파 길이가 1·3파 중 긴 것의 38.2~261.8% 범위 밖"),
    (r"1st-ext but w2 deep", "1파 연장형인데 2파가 깊음 (IMP-T1)"),
    (r"sub-structure 3-3-3-3-3 not verified", "종결형의 하위 구조(3-3-3-3-3)를 이 단계에서 확인하지 못함"),
    (r"T\(b\)<T\(a\): triangle-like", "B파가 A파보다 짧은 시간에 끝남 → 지그재그보다 삼각형의 일부일 수 있음 (ZZ-2)"),
    (r"elongated zz", "C가 A의 161.8%를 넘는 늘어난 지그재그 (삼각형 밖에서는 드묾, ZZ-3)"),
    (r"T\(b\)<T\(a\) with b>61\.8%", "B파가 A의 61.8% 넘게 되돌렸는데 시간은 A보다 짧음 (애매 규칙 AMB-7 → 감점 처리)"),
    (r"T\(b\)<T\(a\) \(FL-2\)", "B파가 A파보다 짧은 시간에 끝남 (플랫에서는 드묾, FL-2)"),
    (r"irregular flat outside", "불규칙 플랫이 삼각형·종결형 바깥에서 나옴 (드문 경우라 감점)"),
    (r"T\(x\)>T\((W|prior)\)", "X파가 앞 조정(W)보다 오래 걸림 (X-1)"),
    (r"T\(g\)>T\(d\)\+T\(e\)\+T\(f\)", "g파 시간이 d·e·f파 시간을 합친 것보다 김 (DIA-3)"),
]


def translate_note(note: str) -> str:
    m = re.match(r"leg(\d+) leans :(\d) \(needs :(\d)\)", note)
    if m:
        i, have, need = m.groups()
        return f"{i}번째 파동의 하위 구조가 :{have}에 가까움 (이 패턴은 :{need}이어야 함, 감점 12)"
    for pat, ko in _NOTE_PATTERNS:
        if re.search(pat, note):
            return ko
    return note


def target_method(name: str) -> str:
    """Korean explanation of how a counter target was computed (wave/counter.py _annotate).
    All distances are measured in log price, i.e. as percentage moves."""
    n = name.strip()
    m = re.fullmatch(r"([\d.]+)% retr", n)
    if m:
        return f"패턴 전체 등락률의 {m.group(1)}%만큼 끝점에서 되돌림"
    table = {
        "w4 end": "4파 끝 가격 (완성된 충격파는 보통 4파 구간까지 되돌림)",
        "terminal start": "종결 충격파 시작점(0)까지 되돌림 (종결형은 시작점까지 빠르게 되돌리는 경우가 많음)",
        "pattern start": "패턴 시작점(0)까지 되돌림",
        "g start": "g파 시작점까지 되돌림",
        "0.618 widest": "가장 긴 파동 폭(등락률) × 0.618을 E에서 다음 방향으로 더함 (삼각형 돌파 폭)",
        "1.0 widest": "가장 긴 파동 폭(등락률) × 1.0을 E에서 다음 방향으로 더함",
        "0.382 e": "E파 폭 × 0.382만큼 E 끝에서 반대로",
        "0.5 e": "E파 폭 × 0.5만큼 E 끝에서 반대로",
        "w4 38.2%": "4파 = 3파의 38.2% 되돌림",
        "w5=w1": "5파 길이 = 1파 길이 (4파 끝에서)",
        "w5=0.618 w1": "5파 길이 = 1파 × 0.618",
        "w5=0.618 w1-3": "5파 길이 = (1파 시작~3파 끝) × 0.618",
        "w5=0.618 w3": "5파 길이 = 3파 × 0.618",
        "w5=w3": "5파 길이 ≈ 3파 길이",
        "e=0.618c": "E파 = C파 × 0.618 (D 끝에서)",
        "Y=W": "Y파 길이 = W파 길이 (X 끝에서)",
        "Y=0.618W": "Y파 길이 = W파 × 0.618 (X 끝에서)",
    }
    if n in table:
        return table[n]
    m = re.fullmatch(r"w3=([\d.]+) w1", n)
    if m:
        return f"3파 길이 = 1파 × {m.group(1)} (2파 끝에서)"
    m = re.fullmatch(r"c=([\d.]*)a", n)
    if m:
        k = m.group(1) or "1.0"
        return f"C파 길이 = A파 × {k} (B 끝에서)"
    return n


def invalidation_meaning(complete: bool, label: str, inv: float, price: float) -> str:
    side = "아래로" if inv < price else "위로"
    if complete:
        return (f"가격이 이 선을 {side} 넘으면 마지막 꼭짓점({label})이 끝이 아니었다는 뜻 → "
                f"패턴이 아직 안 끝났으므로 이 해석은 버립니다.")
    return (f"가격이 이 선을 {side} 넘으면 규칙상 진행 중인 파동({label})을 이렇게 셀 수 없음 → "
            f"이 해석은 버립니다.")


def view_label(next_dir: int) -> str:
    return "상승 해석" if next_dir > 0 else "하락 해석"
