"""발표 슬라이드용 그림: 분석 그림에서 대본이 가리키는 패널만 잘라 다시 붙인다.

분석 그림(figures/sector/*.png)은 그대로 두고, figures/sector/slide/ 에 슬라이드용 그림을 따로 만든다.
패널 번호(①②③④)는 분석 그림의 번호를 그대로 둔다 (README와 대본이 같은 번호로 가리키도록).
분석 스크립트를 다시 돌려 그림 크기가 바뀌면 아래 자르는 상자도 다시 맞춰야 한다.

  python3 sector/make_slide_figures.py
"""
from pathlib import Path

from PIL import Image

SRC = Path('figures/sector')
OUT = SRC / 'slide'
GAP = 40  # 붙인 패널 사이 여백 (px)

# 그림 이름: (붙이는 방향, [(패널, 자르는 상자 (왼, 위, 오른, 아래))])
PLAN = {
    'market_position': ('h', [('① 56개 업종', (0, 0, 1010, 931)),
                              ('② 지수와 견준 누적 수익률', (1010, 0, 2000, 931))]),
    'q1_opm_vs_return': ('h', [('① 원래 이익률', (0, 0, 1000, 900)),
                               ('② 이익률 개선폭', (1000, 0, 1990, 900))]),
    'report_vs_price': ('v', [('① 주가와 보고서 시점', (0, 0, 2124, 642)),
                              ('② 예상 개선폭과 보고서 뒤 수익률', (0, 700, 914, 1384))]),
    'q2_earnings_reaction': ('h', [('① 발표 전후 누적 수익률', (0, 0, 1250, 691)),
                                   ('④ 표가 바뀐 날까지 걸린 날', (1250, 794, 2299, 1470))]),
    'q3_estimate_error': ('h', [('① 종목별 추정 오차', (0, 0, 1380, 749)),
                                ('③ 빗나간 방향', (0, 852, 1380, 1586))]),
    'q4_debt_volatility': ('h', [('① 부채비율과 변동성', (0, 0, 1330, 755)),
                                 ('③ 코스피 급락 구간 (범례 포함)', (0, 852, 1330, 1708))]),
    'q5_low_pbr': ('h', [('③ 해소와 유지', (0, 857, 1340, 1587)),
                         ('② ROE 부호별 수익률', (1340, 0, 2441, 735))]),
}


# 자른 경계에 걸려 글자가 잘리는 주석은 지운다: (그림, 상자, 상자 안에서 원래 배경을 칠할 x 범위와 색)
ERASE = {
    # ② 의 '9/3~ 업종만 네이버 API로 이음' 은 ③ 쪽으로 넘어가 잘린다. 회색 음영(x 1845~1913)은 살린다.
    'market_position': [((1846, 80, 2010, 125), (1845, 1914, (239, 241, 243)))],
}


def compose(name, how, parts):
    img = Image.open(SRC / f'{name}.png').convert('RGB')
    for (x0, y0, x1, y1), (s0, s1, shade) in ERASE.get(name, []):
        img.paste((255, 255, 255), (x0, y0, x1, y1))
        img.paste(shade, (max(x0, s0), y0, min(x1, s1), y1))
    tiles = [img.crop(box) for _, box in parts]
    if how == 'h':
        W = sum(t.width for t in tiles) + GAP * (len(tiles) - 1)
        H = max(t.height for t in tiles)
    else:
        W = max(t.width for t in tiles)
        H = sum(t.height for t in tiles) + GAP * (len(tiles) - 1)
    out = Image.new('RGB', (W, H), 'white')
    pos = 0
    for t in tiles:
        if how == 'h':
            out.paste(t, (pos, (H - t.height) // 2))
            pos += t.width + GAP
        else:
            out.paste(t, ((W - t.width) // 2, pos))
            pos += t.height + GAP
    return out


if __name__ == '__main__':
    OUT.mkdir(parents=True, exist_ok=True)
    for name, (how, parts) in PLAN.items():
        im = compose(name, how, parts)
        im.save(OUT / f'{name}.png')
        print(f'{name}: {", ".join(p for p, _ in parts)} -> {im.size}')
