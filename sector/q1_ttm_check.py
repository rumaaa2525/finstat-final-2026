"""질문 1 민감도: 기말 이익률을 2025년 연간 대신 '최근 4개 분기'로 바꾸면 결론이 그대로인가.

2026년 연간 실적은 분석 종료일(12/3)에 아직 확정되지 않았다. 대신 확정된 최근 4개 분기
(2025.12 ~ 2026.09)의 영업이익 합 ÷ 매출액 합 × 100 을 기말 이익률로 쓴다.

저장소 루트에서 실행 (먼저 sector/q1_opm_vs_return.py, sector/fetch_naver_quarter.py):
    python sector/q1_ttm_check.py

입력
  - tables/sector/q1_stock_table.csv  종목별 2023년 이익률, 2025년 이익률, 누적 수익률 (질문 1 결과)
  - data/sector/naver_quarter.csv     현재 네이버 분기 실적 표 (2025.09 ~ 2026.09 확정치)
  - data/sector/fundamentals_sector.csv.gz  (대조용) 9/2 까지의 실적 표 분기 확정치
출력
  - tables/sector/q1_ttm_stock.csv    종목별 최근 4개 분기 이익률과 변화폭
  - tables/sector/q1_ttm_check.csv    정의별 순위상관
  - tables/sector/q1_ttm_summary.json 요약
"""
import html
import json

import numpy as np
import pandas as pd

from sector_io import default

N_PERM = 20000
rng = np.random.default_rng(0)
LAST4 = ['2025.12', '2026.03', '2026.06', '2026.09']
LAST4_0902 = ['2025.09', '2025.12', '2026.03', '2026.06']   # 9/2 에 알 수 있던 최근 4개 분기

d = pd.read_csv('tables/sector/q1_stock_table.csv', dtype={'code': str}).set_index('code')
q = pd.read_csv('data/sector/naver_quarter.csv', dtype={'code': str, 'period': str})
q = q[q['is_consensus'] == 0]


def ttm(df, periods):
    f = df[df['period'].isin(periods)].dropna(subset=['revenue', 'op_profit'])
    g = f.groupby('code').agg(n=('period', 'nunique'), rev=('revenue', 'sum'), op=('op_profit', 'sum'))
    g = g[(g['n'] == 4) & (g['rev'] > 0)]
    return g['op'] / g['rev'] * 100


d['opm_ttm'] = ttm(q, LAST4)
d['chg_ttm'] = d['opm_ttm'] - d['opm_base']

# 대조: 겹치는 분기(2025.09 ~ 2026.06)의 API 값과 9/2 까지의 실적 표 값
fund = pd.read_csv(default('fund'), dtype={'Code': str, 'FiscalPeriod': str, 'Date': str},
                   usecols=['Date', 'Code', 'PeriodType', 'FiscalPeriod', 'IsEstimate', 'revenue', 'op_profit'])
fund['Code'] = fund['Code'].str.zfill(6)
fp = fund['FiscalPeriod'].map(html.unescape)
fund = fund[(fund['PeriodType'] == 'Q') & ~fp.str.contains('(E)', regex=False) & (fund['IsEstimate'] == 0)]
fund = fund.assign(period=fp[fund.index].str.strip()).sort_values('Date')
fund = fund.groupby(['Code', 'period'])[['revenue', 'op_profit']].last().reset_index().rename(columns={'Code': 'code'})
cmp_ = q.merge(fund, on=['code', 'period'], suffixes=('_api', '_arch'))
cmp_ = cmp_[cmp_['period'].isin(LAST4_0902)].dropna()
same_rev = (cmp_['revenue_api'] == cmp_['revenue_arch']).mean()
same_op = (cmp_['op_profit_api'] == cmp_['op_profit_arch']).mean()
d['opm_ttm_0902'] = ttm(fund, LAST4_0902)


def spearman(x, y):
    m = x.notna() & y.notna()
    x, y = x[m].rank().to_numpy(), y[m].rank().to_numpy()
    rho = np.corrcoef(x, y)[0, 1]
    perm = np.array([np.corrcoef(x, rng.permutation(y))[0, 1] for _ in range(N_PERM)])
    return round(float(rho), 3), round(float((np.sum(np.abs(perm) >= abs(rho)) + 1) / (N_PERM + 1)), 4), int(m.sum())


rows = []
def add(name, x, y=None, note=''):
    rho, p, n = spearman(x, d['cumret'] if y is None else y)
    rows.append({'정의': name, 'n': n, 'rho': rho, 'p': p, '비고': note})


add('기존: 2023년 이익률 (원래 수준)', d['opm_base'])
add('기존: 개선폭 2023→2025년', d['opm_chg'])
add('최근 4개 분기 이익률 (2025.12~2026.09)', d['opm_ttm'], note='사후에 알게 된 이익률')
add('개선폭 2023년→최근 4개 분기', d['chg_ttm'])
add('개선폭 2023년→9/2 기준 최근 4개 분기 (2025.09~2026.06)', d['opm_ttm_0902'] - d['opm_base'], note='9/2 실적 표로 계산')
add('개선폭 2025년→최근 4개 분기', d['opm_ttm'] - d['opm_end'], note='2026년 들어 더 좋아졌나')
add('개선폭 2023년→최근 4개 분기, 9/2까지 수익률', d['chg_ttm'], d['cumret_archive'], note='1차와 같은 기간')
prof = d['opm_base'] > 0
add('2023년 흑자 종목만: 개선폭 2023년→최근 4개 분기', d['chg_ttm'].where(prof))
res = pd.DataFrame(rows)
res.to_csv('tables/sector/q1_ttm_check.csv', index=False, encoding='utf-8-sig')

# 2×2: '원래 높음/낮음'은 그대로, '상승/하락'만 최근 4개 분기 기준으로
dd = d.dropna(subset=['chg_ttm']).copy()
dd['change_ttm'] = np.where(dd['chg_ttm'] > 0, '상승', '하락')
grp = dd.groupby(['level', 'change_ttm'])['cumret'].agg(n='size', median='median').round(1)
flip = dd[dd['change'] != dd['change_ttm']]

dd[['name', 'pcb', 'opm_base', 'opm_end', 'opm_ttm', 'opm_ttm_0902', 'opm_chg', 'chg_ttm', 'level', 'change',
    'change_ttm', 'cumret']].round(2).sort_values('chg_ttm', ascending=False).to_csv(
    'tables/sector/q1_ttm_stock.csv', encoding='utf-8-sig')

summary = {
    'n_stocks': int(len(d)), 'n_with_ttm': int(d['opm_ttm'].notna().sum()),
    'no_ttm': d[d['opm_ttm'].isna()]['name'].tolist(),
    'api_vs_archive_quarters_compared': int(len(cmp_)),
    'api_vs_archive_same_revenue': round(float(same_rev), 3), 'api_vs_archive_same_op_profit': round(float(same_op), 3),
    'median_opm_2023': round(float(dd['opm_base'].median()), 2), 'median_opm_2025': round(float(dd['opm_end'].median()), 2),
    'median_opm_ttm': round(float(dd['opm_ttm'].median()), 2),
    'median_chg_2023_2025': round(float(dd['opm_chg'].median()), 2), 'median_chg_2023_ttm': round(float(dd['chg_ttm'].median()), 2),
    'groups_ttm': {f'{l} · {c}': v for (l, c), v in grp.to_dict('index').items()},
    'median_ret_rose_ttm': round(float(dd[dd['change_ttm'] == '상승']['cumret'].median()), 1),
    'median_ret_fell_ttm': round(float(dd[dd['change_ttm'] == '하락']['cumret'].median()), 1),
    'n_change_flipped': int(len(flip)), 'flipped': flip['name'].tolist(),
    'rank_corr_chg_2025_vs_ttm': round(float(dd['opm_chg'].rank().corr(dd['chg_ttm'].rank())), 3),
}
json.dump(summary, open('tables/sector/q1_ttm_summary.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print(res.to_string(index=False))
for k, v in summary.items():
    print(f'{k}: {v}')
