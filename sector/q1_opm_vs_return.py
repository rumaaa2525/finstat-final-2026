"""재무제표 질문 1. 업종 안에서 영업이익률이 높은 종목이 주가 수익률도 높았는가

    (a) 종목별 영업이익률과 누적 수익률의 관계
    (b) 이익률이 '올라간' 종목과 '원래 높았던' 종목 중 어느 쪽이 더 올랐는가

저장소 루트에서 실행 (먼저 sector/fetch_naver_prices.py → sector/link_prices.py):
    python sector/q1_opm_vs_return.py --fund ~/fundamentals_events.csv

입력
  - data_processed/sector_prices.pkl sector/link_prices.py 결과: 업종 종목 일별 종가
                                     (~2026-09-02 교수 아카이브, 그 뒤 네이버 API 공식 종가로 이음)
  - data_processed/clean_q.pkl       시작 시가총액(점 크기·민감도용)만 가져온다
  - tables/sector/link_check.csv     (있으면) 이어지지 않은 종목의 이유를 요약에 적는다
  - ~/fundamentals_events.csv        financial_statements/extract_fundamentals.py 결과 (기업실적분석 표 변경분)
  - sector/pcb_codes.csv             중간고사 때 고른 PCB 종목 (그림에서 강조만 하고 분석 대상은 업종 전체)

출력
  - tables/sector/q1_stock_table.csv    종목별 FY2023·FY2025 영업이익률, 변화폭, 누적 수익률, 그룹
  - tables/sector/q1_groups.csv         2×2 그룹(기초 이익률 높음/낮음 × 이익률 상승/하락)별 수익률
  - tables/sector/q1_sensitivity.csv    정의를 바꿨을 때의 순위상관
  - tables/sector/q1_check_jumps.csv    하루 ±25% 넘게 움직인 날 (액면분할 등 수작업 확인용)
  - tables/sector/q1_summary.json       요약 수치 (슬라이드용)
  - figures/sector/q1_opm_vs_return.png 그림 3칸

정의 (추천값, 이유는 README·발표 정의 메모에 적는다)
  업종            : 종료일 기준 네이버 업종이 '전자장비와기기'인 보통주 (1차 run_q12.py 의 sec 와 같음)
  분석 기간       : 2024-04-15 ~ 2026-12-03 (교수 아카이브 ~9/2 + 네이버 API 9/3~12/3).
                    12/3 은 공식 종가를 되살릴 수 있는 마지막 날 (12/4 종가는 다음 거래일 자료가 있어야 나온다).
                    비교용으로 같은 종목을 9/2 에서 끊은 결과도 계산한다 (1차와 같은 기간).
  포함 종목       : 시작 후 5거래일 안에 처음 관측되고, 종료 전 5거래일 안에 마지막으로 관측된 종목
                    (기간 도중 상장·상장폐지 종목, 아카이브와 API 대조를 통과하지 못해 9/2 에서 끊긴 종목은
                     '같은 기간 수익률'이 아니므로 뺀다)
  누적 수익률     : 일별 종가 수익률의 복리 연쇄곱. |하루 수익률| > 30.5% 인 날은 0 으로 둔다
                    (가격제한폭 30% 를 넘는 움직임은 액면분할·병합 같은 가격 단위 변화). 배당은 빠진다.
  영업이익률      : 연간 확정 실적(IsEstimate=0)의 영업이익 ÷ 매출액 × 100.
                    기초 = FY2023(분석 시작 때 이미 알려진 마지막 연간 실적),
                    기말 = FY2025(분석 종료 때 확정된 마지막 연간 실적), 변화폭 = 기말 − 기초 (%p).
                    같은 결산기 값이 정정된 경우 종료일 이전 마지막 표의 값을 쓴다. 매출액 0 이하는 뺀다.
  관계의 크기     : Spearman 순위상관 ρ (종목 수가 적고 이익률에 극단값이 있어 Pearson 대신).
                    p 값은 수익률을 무작위로 섞는 순열검정 20,000 회.
  높다/올랐다     : 기초 이익률이 업종 안 중앙값 이상이면 '높음', 변화폭 > 0 이면 '상승'.
                    그룹 수익률은 중앙값을 기본으로 본다 (몇 종목의 급등이 평균을 끌기 때문).
"""
import argparse
import html
import json
import os

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.font_manager as fm
import numpy as np
import pandas as pd

from sector_io import default, read_table

p = argparse.ArgumentParser()
p.add_argument('--prices', default=default('prices'))
p.add_argument('--clean', default=default('clean'))
p.add_argument('--link-check', default='tables/sector/link_check.csv')
p.add_argument('--fund', default=default('fund'))
p.add_argument('--pcb', default='sector/pcb_codes.csv')
p.add_argument('--sector', default='전자장비와기기')
p.add_argument('--start', default='2024-04-15')
p.add_argument('--end', default='2026-12-03')
p.add_argument('--end-archive', default='2026-09-02', help='비교용 종료일, 재무 표 기준일')
p.add_argument('--base-fy', default='2023')
p.add_argument('--end-fy', default='2025')
p.add_argument('--out', default='tables/sector')
p.add_argument('--fig', default='figures/sector')
p.add_argument('--n-perm', type=int, default=20000)
a = p.parse_args()

os.makedirs(a.out, exist_ok=True)
os.makedirs(a.fig, exist_ok=True)
rng = np.random.default_rng(0)
EDGE = 5            # 시작·종료 관측 허용 범위 (거래일)
LIMIT = 0.305       # 가격제한폭 30% + 반올림 여유
JUMP_CHECK = 0.25   # 수작업 확인용 목록 기준

# ---------- 한글 폰트 ----------
for fp in ['NanumGothic.ttf', 'NanumGothic.otf',
           '/usr/share/fonts/truetype/nanum/NanumGothic.ttf',
           '/usr/share/fonts/truetype/nanum/NanumSquareR.ttf',
           'C:/Windows/Fonts/malgun.ttf',
           '/System/Library/Fonts/AppleSDGothicNeo.ttc']:
    if os.path.exists(fp):
        fm.fontManager.addfont(fp)
        plt.rcParams['font.family'] = fm.FontProperties(fname=fp).get_name()
        break
plt.rcParams['axes.unicode_minus'] = False


# =====================================================================
# 1. 업종 종목과 누적 수익률
# =====================================================================
px = read_table(a.prices)
px['date'] = pd.to_datetime(px['date'])
px['code'] = px['code'].astype(str).str.zfill(6)
px = px[(px['date'] >= a.start) & (px['date'] <= a.end)].sort_values(['code', 'date'])
days = np.sort(px['date'].unique())               # 이은 자료의 거래일
n_sector_all = px['code'].nunique()

# 시작 시가총액은 아카이브(clean_q)에서
cq = read_table(a.clean)[['code', 'date', 'market_cap']]
cq['code'] = cq['code'].astype(str).str.zfill(6)
cq['date'] = pd.to_datetime(cq['date'])
mcap_start = cq[cq['date'] >= a.start].sort_values('date').groupby('code')['market_cap'].first()

span = px.groupby('code')['date'].agg(['min', 'max'])
full = span[(span['min'] <= days[EDGE - 1]) & (span['max'] >= days[-EDGE])].index
dropped_period = span[~span.index.isin(full)].copy()
sec = px[px['code'].isin(full)].copy()

# 하루 수익률 극단값: 30.5% 초과는 0, 25~30.5% 는 확인 목록에만
sec['r'] = sec['close'].groupby(sec['code']).pct_change()
first_day = sec.groupby('code')['date'].transform('min') == sec['date']
sec.loc[first_day, 'r'] = 0.0                     # 첫 관측일의 수익률은 기간 밖 가격을 쓰므로 뺀다
jumps = sec[sec['r'].abs() > JUMP_CHECK][['code', 'name', 'date', 'source', 'close', 'r']]
jumps.assign(r=jumps['r'].round(4), zeroed=jumps['r'].abs() > LIMIT).to_csv(
    f'{a.out}/q1_check_jumps.csv', index=False, encoding='utf-8-sig')
sec['r'] = sec['r'].where(sec['r'].abs() <= LIMIT, 0.0).fillna(0.0)
compound = lambda r: (np.exp(np.log1p(r).sum()) - 1) * 100
arch_part = sec[sec['date'] <= a.end_archive]

g = sec.groupby('code')
stock = pd.DataFrame({
    'name': g['name'].last(),
    'date_end': g['date'].last(),
    'cumret': sec.groupby('code')['r'].apply(compound),                    # 기본: ~12/3
    'cumret_archive': arch_part.groupby('code')['r'].apply(compound),      # 비교: 같은 종목 ~9/2
})
stock['mcap_start'] = mcap_start.reindex(stock.index)
pcb = pd.read_csv(a.pcb, dtype={'code': str})
pcb['code'] = pcb['code'].str.zfill(6)
stock['pcb'] = stock.index.isin(pcb['code'])


# =====================================================================
# 2. 영업이익률 (연간 확정치)
# =====================================================================
fund = pd.read_csv(a.fund, usecols=['Date', 'Code', 'PeriodType', 'FiscalPeriod', 'IsEstimate',
                                    'revenue', 'op_profit'],
                   dtype={'Code': str, 'FiscalPeriod': str, 'Date': str})
fund['Code'] = fund['Code'].str.zfill(6)
# 2025년 중반부터 표의 '(E)' 가 '&#40;E&#41;' 로 저장돼 추출 때 확정치(IsEstimate=0)로 잘못 읽혔다. 여기서 바로잡는다.
fp_ = fund['FiscalPeriod'].astype(str).map(html.unescape)
est_label = fp_.str.contains('(E)', regex=False)
n_label_fixed = int((est_label & (fund['IsEstimate'] == 0) & fund['Code'].isin(px['code'].unique())).sum())   # 업종 종목만 센다
fund['IsEstimate'] = np.where(est_label, 1, fund['IsEstimate'])
fund['FiscalPeriod'] = fp_.str.replace('(E)', '', regex=False).str.strip()
fund = fund[fund['Code'].isin(stock.index) & (fund['PeriodType'] == 'Y') & (fund['IsEstimate'] == 0)
            & (fund['Date'] <= a.end_archive)].copy()
fund['FY'] = fund['FiscalPeriod'].str[:4]


def opm_table(fys):
    f = fund[fund['FY'].isin(fys)].sort_values(['Date', 'FiscalPeriod'], kind='mergesort')   # 같은 날이면 최근 결산기(결산월 변경 종목)
    f = f.groupby(['Code', 'FY'])[['revenue', 'op_profit']].last().reset_index()   # 정정 시 마지막 값
    f = f[(f['revenue'] > 0) & f['op_profit'].notna()]
    f['opm'] = f['op_profit'] / f['revenue'] * 100
    return f.pivot(index='Code', columns='FY', values='opm')


opm = opm_table([a.base_fy, a.end_fy, str(int(a.base_fy) + 1)])
stock['opm_base'] = opm.get(a.base_fy)
stock['opm_end'] = opm.get(a.end_fy)
stock['opm_mid'] = opm.get(str(int(a.base_fy) + 1))   # 민감도용 (FY2024 기초)
stock['opm_chg'] = stock['opm_end'] - stock['opm_base']

n_price = len(stock)
no_fin = stock[stock['opm_base'].isna() | stock['opm_end'].isna()]
d = stock.dropna(subset=['opm_base', 'opm_end']).copy()
med = d['opm_base'].median()
d['level'] = np.where(d['opm_base'] >= med, '원래 높음', '원래 낮음')
d['change'] = np.where(d['opm_chg'] > 0, '상승', '하락')


# =====================================================================
# 3. 관계: 순위상관 + 순열검정
# =====================================================================
def spearman(x, y):
    m = x.notna() & y.notna()
    x, y = x[m].rank().to_numpy(), y[m].rank().to_numpy()
    if len(x) < 5:      # 4개 이하로 낸 순위상관은 의미가 없어 비운다
        return None, None, int(len(x))
    rho = np.corrcoef(x, y)[0, 1]
    perm = np.array([np.corrcoef(x, rng.permutation(y))[0, 1] for _ in range(a.n_perm)])
    pval = (np.sum(np.abs(perm) >= abs(rho)) + 1) / (a.n_perm + 1)
    return round(float(rho), 3), round(float(pval), 4), int(len(x))


rho_level = spearman(d['opm_base'], d['cumret'])
rho_change = spearman(d['opm_chg'], d['cumret'])
rho_end = spearman(d['opm_end'], d['cumret'])
pearson_level = round(float(d['opm_base'].corr(d['cumret'])), 3)

# 2×2 그룹
grp = (d.groupby(['level', 'change'])['cumret']
        .agg(n='size', median='median', mean='mean').round(1).reset_index())
grp['pcb_in_group'] = grp.apply(lambda r: ', '.join(
    d[(d['level'] == r['level']) & (d['change'] == r['change']) & d['pcb']]['name']), axis=1)
grp.to_csv(f'{a.out}/q1_groups.csv', index=False, encoding='utf-8-sig')


def gmed(level, change):
    s = d[(d['level'] == level) & (d['change'] == change)]['cumret']
    return (round(float(s.median()), 1) if len(s) else None), int(len(s))


# 질문의 두 그룹: '원래 높았던'(높음·상승 아님) vs '올라간'(낮음→상승)
orig_high = d[d['level'] == '원래 높음']['cumret']
rose = d[d['change'] == '상승']['cumret']
only_orig_high = gmed('원래 높음', '하락')
only_rose = gmed('원래 낮음', '상승')


# =====================================================================
# 4. 정의를 바꾸면 (민감도)
# =====================================================================
sens = []


def add(name, x, y, note=''):
    rho, pval, n = spearman(x, y)
    sens.append({'정의': name, 'n': n, 'rho': rho, 'p': pval, '비고': note})


add('기본: FY2023 이익률 vs 누적 수익률', d['opm_base'], d['cumret'])
add('기본: 이익률 변화폭(FY23→25) vs 누적 수익률', d['opm_chg'], d['cumret'])
add('기말 FY2025 이익률 vs 누적 수익률', d['opm_end'], d['cumret'], '사후에 알게 된 이익률')
add('기초를 FY2024로', d['opm_mid'], d['cumret'], 'FY2024 확정치가 있는 종목')
add('변화폭을 FY24→25로', d['opm_end'] - d['opm_mid'], d['cumret'])
prof = d[d['opm_base'] > 0]
add('FY2023 흑자 종목만: 이익률', prof['opm_base'], prof['cumret'], '적자 종목의 극단값 제외')
add('FY2023 흑자 종목만: 변화폭', prof['opm_chg'], prof['cumret'])
big = d[d['mcap_start'] >= d['mcap_start'].median()]
add('시작 시총 상위 절반만: 이익률', big['opm_base'], big['cumret'], '소형주 잡음 제외')
add('시작 시총 상위 절반만: 변화폭', big['opm_chg'], big['cumret'])

add('종료일을 9/2로 (아카이브만, 같은 종목): 이익률', d['opm_base'], d['cumret_archive'], '1차와 같은 기간')
add('종료일을 9/2로 (아카이브만, 같은 종목): 변화폭', d['opm_chg'], d['cumret_archive'])
pcb_only = d[d['pcb']]
add('PCB 종목만: 이익률', pcb_only['opm_base'], pcb_only['cumret'], '5개 미만이라 순위상관을 계산하지 않음')

sens = pd.DataFrame(sens)
sens.to_csv(f'{a.out}/q1_sensitivity.csv', index=False, encoding='utf-8-sig')

out_cols = ['name', 'pcb', 'mcap_start', 'opm_base', 'opm_mid', 'opm_end', 'opm_chg', 'level', 'change',
            'cumret', 'cumret_archive']
d.sort_values('cumret', ascending=False)[out_cols].round(2).rename_axis('code').to_csv(
    f'{a.out}/q1_stock_table.csv', encoding='utf-8-sig')


# =====================================================================
# 5. 요약
# =====================================================================
# 기간을 다 채우지 못해 뺀 종목과 이유
lc = pd.read_csv(a.link_check, dtype={'code': str}).set_index('code') if os.path.exists(a.link_check) else None
def why(code, r):
    if r['min'] > days[EDGE - 1]:
        return '시작 뒤 상장·관측 시작'
    if lc is not None and code in lc.index and lc.loc[code, 'status'] != 'linked':
        return f"9/2 뒤 잇지 못함 ({lc.loc[code, 'status']})"
    return '종료 전 관측 끝 (상장폐지·거래정지 등)'
dropped_reasons = {}
for code, r in dropped_period.iterrows():
    dropped_reasons.setdefault(why(code, r), []).append(code)
dropped_reasons = {k: len(v) for k, v in dropped_reasons.items()}

pcb_rows = d[d['pcb']].sort_values('cumret', ascending=False)
summary = {
    'estimate_label_rows_fixed': n_label_fixed,
    'sector': a.sector, 'period': f'{pd.Timestamp(days[0]).date()} ~ {pd.Timestamp(days[-1]).date()}',
    'n_sector_stocks_in_period': int(n_sector_all),
    'n_full_period': int(n_price),
    'dropped_not_full_period': dropped_reasons,
    'n_with_opm': int(len(d)),
    'dropped_no_financials': no_fin['name'].tolist(),
    'opm_base_median': round(float(med), 2),
    'spearman_level (rho, p, n)': rho_level,
    'spearman_change (rho, p, n)': rho_change,
    'spearman_end_opm (rho, p, n)': rho_end,
    'pearson_level_reference': pearson_level,
    'median_ret_orig_high': round(float(orig_high.median()), 1),
    'median_ret_opm_rose': round(float(rose.median()), 1),
    'median_ret_high_and_fell (only orig high)': only_orig_high,
    'median_ret_low_and_rose (only rose)': only_rose,
    'median_ret_all': round(float(d['cumret'].median()), 1),
    'pcb': [{'name': r['name'], 'opm_base': round(r['opm_base'], 1), 'opm_end': round(r['opm_end'], 1),
             'cumret': round(r['cumret'], 1), 'cumret_archive': round(r['cumret_archive'], 1),
             'rank_ret': int((d['cumret'] > r['cumret']).sum() + 1)} for _, r in pcb_rows.iterrows()],
    'pcb_missing': sorted(set(pcb['name']) - set(pcb_rows['name'])),
    'spearman_level_end_archive (rho, p, n)': spearman(d['opm_base'], d['cumret_archive']),
    'spearman_change_end_archive (rho, p, n)': spearman(d['opm_chg'], d['cumret_archive']),
    'median_ret_all_end_archive': round(float(d['cumret_archive'].median()), 1),
    'n_jump_days_checked': int(len(jumps)),
}
json.dump(summary, open(f'{a.out}/q1_summary.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)


# =====================================================================
# 6. 그림
# =====================================================================
GREY, BLUE, INK = '#B0B8C1', '#3182F6', '#191F28'
CLIP = 40   # 그림에서만 이익률 축을 ±40 으로 자른다 (넘는 점은 가장자리에 세모로)


def scatter(ax, xcol, xlabel, rho, rho_alt):
    x = d[xcol].clip(-CLIP, CLIP)
    yv = 1 + d['cumret'] / 100
    out = d[xcol].abs() > CLIP
    size = 20 + 280 * np.sqrt(d['mcap_start'] / d['mcap_start'].max())
    for is_pcb, color, z in [(False, GREY, 1), (True, BLUE, 3)]:
        m = d['pcb'] == is_pcb
        ax.scatter(x[m & ~out], yv[m & ~out], s=size[m & ~out], c=color, alpha=.85,
                   edgecolors='white', linewidths=.6, zorder=z)
        for side, mk in [(d[xcol] < -CLIP, '<'), (d[xcol] > CLIP, '>')]:
            ax.scatter(x[m & side], yv[m & side], s=60, c=color, marker=mk, zorder=z)
    ax.axhline(1, color=GREY, lw=.8)
    ax.axvline(0, color=GREY, lw=.8)
    # 세로축: 1원이 몇 원이 됐나(배수)를 로그 눈금으로. -50% 와 +100% 가 같은 거리에 놓인다.
    ax.set_yscale('log')
    lo_, hi_ = yv.min(), yv.max()
    ax.set_ylim(lo_ / 1.25, hi_ * 1.4)
    ticks = [t for t in [-95, -90, -75, -50, 0, 100, 300, 900, 1900, 4900]
             if lo_ / 1.25 <= 1 + t / 100 <= hi_ * 1.4]
    ax.set_yticks([1 + t / 100 for t in ticks])
    ax.set_yticklabels([f'{t:+d}%' if t else '0%' for t in ticks])
    ax.minorticks_off()
    # 이름표: PCB 4종목과 그 밖의 수익률 상위 3종목. 이미 놓인 이름표와 겹치지 않는 자리를 차례로 고른다.
    ax.figure.canvas.draw()
    placed = []
    labels = [(c_, BLUE, 10, 'bold') for c_ in d[d['pcb']].sort_values('cumret', ascending=False).index]
    labels += [(c_, '#4E5968', 8, 'normal') for c_ in d[~d['pcb']].nlargest(3, 'cumret').index]
    pt = ax.figure.dpi / 72
    for c_, *_ in labels:      # 이름표를 붙일 점 자체도 가리지 않도록 장애물로 넣는다
        qx, qy = ax.transData.transform((x[c_], yv[c_]))
        placed.append((qx - 7 * pt, qy - 7 * pt, qx + 7 * pt, qy + 7 * pt))
    for c_, color, fs, fw in labels:
        px_, py_ = ax.transData.transform((x[c_], yv[c_]))
        w, h = len(d.loc[c_, 'name']) * fs * pt * 1.05 + 4 * pt, fs * pt * 1.4
        for dx, dy in [(8, 2), (8, -14), (8, 16), (-8, 2), (-8, -14), (-8, 16), (8, 30), (8, -28),
                       (-8, 30), (-8, -28), (30, 2), (-30, 2)]:
            x0 = px_ + dx * pt - (w if dx < 0 else 0)
            y0 = py_ + dy * pt
            box = (x0, y0, x0 + w, y0 + h)
            if not any(box[0] < b[2] and b[0] < box[2] and box[1] < b[3] and b[1] < box[3] for b in placed):
                break
        placed.append(box)
        ax.annotate(d.loc[c_, 'name'], (x[c_], yv[c_]), xytext=(dx, dy), textcoords='offset points',
                    ha='right' if dx < 0 else 'left', fontsize=fs, color=color, fontweight=fw,
                    arrowprops=dict(arrowstyle='-', color=color, lw=.5) if abs(dy) > 10 else None)
    ax.set_xlabel(xlabel)
    ax.set_ylabel('누적 수익률 (로그 눈금)')
    ax.set_title(f'ρ = {rho[0]}  (p = {rho[1]}, n = {rho[2]})   ·   9/2까지로 끊으면 ρ = {rho_alt[0]}',
                 fontsize=11, loc='left', color=INK)
    for s in ['top', 'right']:
        ax.spines[s].set_visible(False)


fig, axes = plt.subplots(1, 3, figsize=(19, 6.2), dpi=150, gridspec_kw={'width_ratios': [1, 1, .8]})
scatter(axes[0], 'opm_base', f'FY{a.base_fy} 영업이익률 (%)', rho_level,
        summary['spearman_level_end_archive (rho, p, n)'])
scatter(axes[1], 'opm_chg', f'영업이익률 변화폭 FY{a.base_fy}→FY{a.end_fy} (%p)', rho_change,
        summary['spearman_change_end_archive (rho, p, n)'])
axes[0].text(0, 1.10, '① 원래 이익률이 높았던 종목이 더 올랐나', transform=axes[0].transAxes,
             fontsize=13, fontweight='bold', color=INK)
axes[1].text(0, 1.10, '② 이익률이 올라간 종목이 더 올랐나', transform=axes[1].transAxes,
             fontsize=13, fontweight='bold', color=INK)

ax = axes[2]
order = [('원래 높음', '상승'), ('원래 높음', '하락'), ('원래 낮음', '상승'), ('원래 낮음', '하락')]
gi = grp.set_index(['level', 'change'])
vals = [gi.loc[k, 'median'] if k in gi.index else 0 for k in order]
ns = [int(gi.loc[k, 'n']) if k in gi.index else 0 for k in order]
colors = [BLUE if k in [('원래 높음', '하락'), ('원래 낮음', '상승')] else GREY for k in order]
y = np.arange(len(order))[::-1]
ax.barh(y, vals, color=colors, height=.6)
ax.set_yticks(y)
ax.set_yticklabels([f'{l} · {c}\n(n={n})' for (l, c), n in zip(order, ns)])
for yy, v in zip(y, vals):
    ax.text(v, yy, f' {v:+.0f}% ' if v >= 0 else f' {v:+.0f}% ', va='center',
            ha='left' if v >= 0 else 'right', fontsize=10, color=INK)
lo, hi = min(0, min(vals)), max(0, max(vals))
ax.set_xlim(lo - (hi - lo) * .25 - 1, hi + (hi - lo) * .25 + 1)
ax.axvline(0, color=INK, lw=.8)
ax.set_xlabel('누적 수익률 중앙값 (%)')
ax.text(0, 1.10, "③ '원래 높았던' vs '올라간'", transform=ax.transAxes, fontsize=13, fontweight='bold',
        color=INK)
ax.set_title(f'기준: FY{a.base_fy} 이익률 업종 중앙값 {med:.1f}%', fontsize=10, loc='left', color='#4E5968')
for s in ['top', 'right']:
    ax.spines[s].set_visible(False)

fig.text(.01, -.02, f'{a.sector} 보통주 {len(d)}개 · {summary["period"]} · 점 크기 = 시작 시가총액 · '
         f'~9/2 교수 아카이브, 9/3~ 네이버 API 공식 종가 · 파란 점 = 중간고사 PCB 4종목 · 이익률 ±{CLIP}% 밖의 점은 가장자리에 ◀ ▶ 로 표시',
         fontsize=9, color='#4E5968')
plt.tight_layout()
plt.savefig(f'{a.fig}/q1_opm_vs_return.png', bbox_inches='tight')
plt.close()

for k, v in summary.items():
    print(f'{k}: {v}')
print('\n민감도'); print(sens.to_string(index=False))
print(f'\n완료: {a.out}/q1_*.csv, q1_summary.json, {a.fig}/q1_opm_vs_return.png')
