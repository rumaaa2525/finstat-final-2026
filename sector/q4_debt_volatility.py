"""재무제표 질문 4. 부채비율이 높은 종목이 더 크게 흔들렸는가

    (a) 업종 안 종목의 부채비율과 수익률 변동성의 관계
    (b) 시장이 급락한 구간과 보통 구간의 비교

저장소 루트에서 실행 (먼저 sector/link_prices.py, 학교 서버):
    python3 sector/q4_debt_volatility.py --fund ~/fundamentals_events.csv

입력
  - data_processed/sector_prices.pkl  sector/link_prices.py 결과: 업종 종목 일별 종가 (~9/2 아카이브, 9/3~ API 공식 종가)
  - ~/fundamentals_events.csv         financial_statements/extract_fundamentals.py 결과 (기업실적분석 표가 바뀐 날만 저장)
  - data/sector/naver_index.csv       코스피·코스닥 지수 (급락일·급락 구간)
  - tables/sector/q1_stock_table.csv  시작 시가총액 (민감도: 크기 통제)
  - sector/pcb_codes.csv              그림에서 강조할 PCB 종목
  - sector/report_q4_debt.csv         보고서 재무비율 표의 부채비율 (보고서와 비교)

출력
  - tables/sector/q4_stocks.csv         종목별 부채비율(FY2023~2025), 변동성, 베타, 급락일·보통날 수익률과 변동성, 급락 구간 수익률
  - tables/sector/q4_groups.csv         부채비율 3분위별 중앙값
  - tables/sector/q4_episodes.csv       코스피 급락 구간별 부채비율과 수익률의 순위상관, 3분위별 수익률
  - tables/sector/q4_sensitivity.csv    정의를 바꿨을 때의 순위상관
  - tables/sector/q4_report_check.csv   보고서 부채비율 vs 실적 표
  - tables/sector/q4_summary.json
  - figures/sector/q4_debt_volatility.png

정의 (추천값, 이유는 README)
  부채비율 (기본) : 연간 확정 실적 FY2023 의 부채비율(%) = 부채 ÷ 자본 × 100. 기간 시작(2024-04) 때 이미 알려진 값이라
                    뒤의 주가를 보고 고른 값이 아니다 (1차 Q8 과 같은 기준). 값 없음(완전잠식)·0 이하는 뺀다.
                    민감도: FY2024, FY2025, 그리고 기간을 세 토막으로 나눠 토막마다 직전 해 확정치(시점별).
                    2025년 중반부터 '(E)' 가 '&#40;E&#41;' 로 저장된 행은 추정치로 바로잡는다 (질문 2·3과 같다).
  하루 수익률     : 종가 수익률. |하루 수익률| > 30.5% 는 0 (질문 1과 같다). 공휴일에 저장된 날(업종 80% 이상 0)은 뺀다.
                    직전 저장일과 8일 넘게 떨어진 날의 수익률(수집 공백을 건너뛴 여러 날 수익률)은 뺀다.
  흔들림 (변동성) : 하루 수익률 표준편차 × √252 (연율 %, 1차 Q8 과 같다). 수익률이 250일 이상인 종목만.
                    함께 내는 값: 코스피 베타, 고유 변동성(코스피로 설명되지 않는 부분의 표준편차).
  시장 급락일     : 기간 중 코스피 하루 수익률이 하위 10% 인 날 (1차 Q8 은 유니버스 시총가중 하위 10%). 나머지 = 보통날.
                    급락일에 얼마나 떨어졌나 = 급락일 평균 수익률. 급락일 변동성과 보통날 변동성도 따로 잰다.
  시장 급락 구간  : 코스피가 고점에서 10% 넘게 떨어진 구간 (10% 넘게 되오르기 전까지의 저점). 고점 다음 날 ~ 저점의 누적 수익률.
                    급락일은 하루짜리 충격, 급락 구간은 몇 주 ~ 몇 달에 걸친 하락이다.
  관계            : Spearman 순위상관. p 값은 부채비율 순서를 섞는 순열검정 20,000 회.
                    급락일의 관계가 아무 날이나 같은 수만큼 고른 날보다 강한지는 무작위 날짜 2,000 번과 비교한다.
  3분위           : 부채비율 순위로 종목을 저·중·고 세 묶음으로 나눈다. 고부채 − 저부채 차이를 함께 낸다.
"""
import argparse
import html
import json
import math
import os

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.font_manager as fm
import matplotlib.ticker
import numpy as np
import pandas as pd

from sector_io import default, label_stars, read_table

p = argparse.ArgumentParser()
p.add_argument('--prices', default=default('prices'))
p.add_argument('--fund', default=default('fund'))
p.add_argument('--index', default='data/sector/naver_index.csv')
p.add_argument('--q1', default='tables/sector/q1_stock_table.csv')
p.add_argument('--pcb', default='sector/pcb_codes.csv')
p.add_argument('--report', default='sector/report_q4_debt.csv')
p.add_argument('--start', default='2024-04-15')
p.add_argument('--end', default='2026-12-03')
p.add_argument('--end-archive', default='2026-09-02')
p.add_argument('--base-fy', default='2023')
p.add_argument('--crash-q', type=float, default=0.10, help='급락일 = 코스피 하루 수익률 하위 몇 %')
p.add_argument('--dd', type=float, default=0.10, help='급락 구간 = 고점에서 이만큼 넘게 하락')
p.add_argument('--min-days', type=int, default=250)
p.add_argument('--gap-days', type=int, default=8)
p.add_argument('--n-perm', type=int, default=20000)
p.add_argument('--out', default='tables/sector')
p.add_argument('--fig', default='figures/sector')
p.add_argument('--font', default=None)
a = p.parse_args()
os.makedirs(a.out, exist_ok=True)
os.makedirs(a.fig, exist_ok=True)
rng = np.random.default_rng(0)
LIMIT, ANN = 0.305, np.sqrt(252)

for fp in [a.font, 'NanumGothic.ttf', 'NanumGothic.otf',
           '/usr/share/fonts/truetype/nanum/NanumGothic.ttf',
           '/usr/share/fonts/truetype/nanum/NanumSquareR.ttf',
           'C:/Windows/Fonts/malgun.ttf', '/System/Library/Fonts/AppleSDGothicNeo.ttc']:
    if fp and os.path.exists(fp):
        fm.fontManager.addfont(fp)
        plt.rcParams['font.family'] = fm.FontProperties(fname=fp).get_name()
        break
plt.rcParams['axes.unicode_minus'] = False

# =====================================================================
# 1. 일별 수익률과 시장
# =====================================================================
px = read_table(a.prices)
px['date'] = pd.to_datetime(px['date'])
px['code'] = px['code'].astype(str).str.zfill(6)
px = px[(px['date'] >= a.start) & (px['date'] <= a.end)].sort_values(['code', 'date'])
names = px.groupby('code')['name'].last()

R = px.pivot(index='date', columns='code', values='close').pct_change(fill_method=None)
R.iloc[0] = np.nan
R = R.where(R.abs() <= LIMIT, 0.0).where(R.notna())
zero_share = (R == 0).sum(axis=1) / R.notna().sum(axis=1)
R = R.drop(zero_share.index[zero_share >= 0.8])
gap = R.index.to_series().diff().dt.days.fillna(0)
n_gap = int((gap > a.gap_days).sum())
R = R[gap <= a.gap_days]
dates = R.index

ix = pd.read_csv(a.index, encoding='utf-8-sig')
ix['date'] = pd.to_datetime(ix['date'])
idx = {}
for nm in ['KOSPI', 'KOSDAQ']:
    s = ix[ix['index'] == nm].set_index('date')['close'].sort_index()
    idx[nm] = s.reindex(s.index.union(dates)).ffill()
mret = {nm: s.pct_change().reindex(dates) for nm, s in idx.items()}
kr = mret['KOSPI']


def crash_mask(m, q):
    return (m <= m.quantile(q)) & m.notna()


crash = crash_mask(kr, a.crash_q)


def zigzag_down(s, dd):
    """고점 → 저점 하락이 dd 넘는 구간. 저점에서 dd 넘게 되올라야 다음 고점을 찾는다."""
    piv, mode, ext = [], 'up', (s.index[0], s.iloc[0])
    for d, v in s.items():
        if mode == 'up':
            if v > ext[1]:
                ext = (d, v)
            elif v <= ext[1] * (1 - dd):
                piv.append(('peak', *ext)); mode, ext = 'down', (d, v)
        else:
            if v < ext[1]:
                ext = (d, v)
            elif v >= ext[1] * (1 + dd):
                piv.append(('trough', *ext)); mode, ext = 'up', (d, v)
    if mode == 'down':
        piv.append(('trough', *ext))
    eps = []
    for (k1, d1, v1), (k2, d2, v2) in zip(piv[:-1], piv[1:]):
        if k1 == 'peak' and k2 == 'trough' and v2 / v1 - 1 <= -dd:
            eps.append(dict(peak=d1, trough=d2, kospi_ret=round((v2 / v1 - 1) * 100, 1)))
    return pd.DataFrame(eps)


kospi_lvl = idx['KOSPI'].loc[dates[0]:dates[-1]]
kospi_lvl = kospi_lvl[kospi_lvl.index.isin(dates)]
episodes = zigzag_down(kospi_lvl, a.dd)
in_ep = pd.Series(False, index=dates)
for _, e in episodes.iterrows():
    in_ep |= (dates > e['peak']) & (dates <= e['trough'])

# =====================================================================
# 2. 부채비율 (연간 확정치)
# =====================================================================
fund = pd.read_csv(a.fund, usecols=['Date', 'Code', 'PeriodType', 'FiscalPeriod', 'IsEstimate', 'debt_ratio'],
                   dtype={'Code': str, 'FiscalPeriod': str})
fund['Code'] = fund['Code'].str.zfill(6)
fund = fund[fund['Code'].isin(R.columns)].copy()
fp_ = fund['FiscalPeriod'].astype(str).map(html.unescape)
est_label = fp_.str.contains('(E)', regex=False)
n_label_fixed = int((est_label & (fund['IsEstimate'] == 0)).sum())
fund['IsEstimate'] = np.where(est_label, 1, fund['IsEstimate'])
fund['FiscalPeriod'] = fp_.str.replace('(E)', '', regex=False).str.strip()
fund['Date'] = pd.to_datetime(fund['Date'])
fund = fund[(fund['Date'] <= a.end_archive) & (fund['PeriodType'] == 'Y')].sort_values(['Date', 'FiscalPeriod'], kind='mergesort')   # 같은 날이면 최근 결산기(결산월 변경 종목)
fund['fy'] = fund['FiscalPeriod'].str[:4]


def debt_for(fy, est=0, asof=None):
    f = fund[(fund['fy'] == str(fy)) & (fund['IsEstimate'] == est) & fund['debt_ratio'].notna()]
    if asof is not None:
        f = f[f['Date'] < pd.Timestamp(asof)]
    d = f.groupby('Code')['debt_ratio'].last()
    return d[d > 0]


debts = {fy: debt_for(fy) for fy in ['2023', '2024', '2025']}
debt = debts[a.base_fy]

# =====================================================================
# 3. 종목별 흔들림
# =====================================================================
def stock_metrics(Rs, m, cr, ep=None):
    out = pd.DataFrame(index=Rs.columns)
    out['n_days'] = Rs.notna().sum()
    out['vol'] = Rs.std() * ANN * 100
    mm = m - m.mean()
    rr = Rs.sub(Rs.mean())
    valid = Rs.notna()
    cov = (rr.mul(mm, axis=0)).sum() / (valid.mul(m.notna(), axis=0).sum() - 1)
    var_m = (valid.mul(mm ** 2, axis=0)).sum() / (valid.sum() - 1)
    out['beta'] = cov / var_m
    resid = Rs - np.outer(m.fillna(0).values, out['beta'].values)
    out['vol_idio'] = resid.std() * ANN * 100
    out['ret_crash'] = Rs[cr].mean() * 100
    out['ret_normal'] = Rs[~cr].mean() * 100
    out['vol_crash'] = Rs[cr].std() * ANN * 100
    out['vol_normal'] = Rs[~cr].std() * ANN * 100
    out['n_crash'] = Rs[cr].notna().sum()
    if ep is not None:
        out['vol_ep'] = Rs[ep].std() * ANN * 100
        out['vol_out'] = Rs[~ep].std() * ANN * 100
    return out


st = stock_metrics(R, kr, crash, in_ep)
st.insert(0, 'name', names.reindex(st.index))
for fy, d in debts.items():
    st[f'debt_fy{fy}'] = d.reindex(st.index)
st['debt'] = st[f'debt_fy{a.base_fy}']
pcb = pd.read_csv(a.pcb, dtype={'code': str}, encoding='utf-8-sig')
pcb_codes = list(pcb['code'].str.zfill(6))
st['pcb'] = st.index.isin(pcb_codes)
q1 = pd.read_csv(a.q1, dtype={'code': str}, encoding='utf-8-sig')
q1['code'] = q1['code'].str.zfill(6)
st['mcap_start'] = q1.set_index('code')['mcap_start'].reindex(st.index)

# 급락 구간 수익률
ep_rows = []
for i, e in episodes.iterrows():
    sel = (dates > e['peak']) & (dates <= e['trough'])
    Rs = R[sel]
    ok = Rs.notna().sum() >= 0.8 * sel.sum()
    col = f'ep{i + 1}'
    st[col] = ((1 + Rs.fillna(0)).prod() - 1).where(ok) * 100
use = st[(st['n_days'] >= a.min_days) & st['debt'].notna()].copy()
n_no_debt = int(((st['n_days'] >= a.min_days) & st['debt'].isna()).sum())
n_short = int((st['n_days'] < a.min_days).sum())
# 3분위: 순위 r(1~n)을 floor(3r/n) 로 나눈다 (남는 종목은 고부채 쪽). pd.qcut 은 pandas 버전에 따라 경계 종목이 달라져 직접 나눈다.
_r = use['debt'].rank(method='first')
use['grp'] = pd.Categorical(np.array(['저부채', '중간', '고부채'])[np.minimum((3 * _r // len(use)).astype(int), 2)],
                            categories=['저부채', '중간', '고부채'], ordered=True)
st['grp'] = use['grp']


# =====================================================================
# 4. 검정
# =====================================================================
def spearman(x, y, n_perm=None, z=None):
    """순위상관과 순열 p. z 를 주면 z 의 순위로 설명되는 부분을 둘 다 빼고 잰다 (부분 순위상관)."""
    m = x.notna() & y.notna()
    if z is not None:
        m &= z.notna()
    if m.sum() < 8:
        return np.nan, None, int(m.sum())
    xr, yr = x[m].rank().values, y[m].rank().values
    if z is not None:
        zr = z[m].rank().values
        Z = np.c_[np.ones_like(zr), zr]
        xr = xr - Z @ np.linalg.lstsq(Z, xr, rcond=None)[0]
        yr = yr - Z @ np.linalg.lstsq(Z, yr, rcond=None)[0]
    xs, ys = xr - xr.mean(), yr - yr.mean()
    den = np.sqrt((xs ** 2).sum() * (ys ** 2).sum())
    rho = float(xs @ ys / den)
    n_perm = n_perm or a.n_perm
    sims = rng.permuted(np.tile(xs, (n_perm, 1)), axis=1) @ ys / den
    pval = float((np.sum(np.abs(sims) >= abs(rho) - 1e-12) + 1) / (n_perm + 1))
    return round(rho, 3), round(pval, 4), int(m.sum())


def fp(pv):
    return 'p<0.0001' if pv is not None and pv < 0.0001 else f'p={pv}'


def hi_lo(df, col):
    g = df.groupby('grp', observed=True)[col].median()
    return round(float(g.get('고부채', np.nan) - g.get('저부채', np.nan)), 2)


def binom_p(k, n):
    if n == 0:
        return None
    pk = [math.comb(n, i) * 0.5 ** n for i in range(n + 1)]
    return round(min(1.0, sum(x for x in pk if x <= pk[k] + 1e-12)), 4)


rel = {}
for col in ['vol', 'vol_idio', 'beta', 'vol_normal', 'vol_crash', 'ret_normal', 'ret_crash', 'vol_out', 'vol_ep']:
    rho, pv, n = spearman(use['debt'], use[col])
    rel[col] = dict(rho=rho, p=pv, n=n, hi_minus_lo=hi_lo(use, col))
rel['vol_size_ctrl'] = dict(zip(['rho', 'p', 'n'], spearman(use['debt'], use['vol'], z=use['mcap_start'])))
rel['ret_crash_size_ctrl'] = dict(zip(['rho', 'p', 'n'], spearman(use['debt'], use['ret_crash'], z=use['mcap_start'])))

# 급락일의 관계가 무작위로 고른 같은 수의 날보다 강한가
Ru = R[use.index]
k_crash = int(crash.sum())
dr = use['debt'].rank().values
dr_c = dr - dr.mean()
obs_rho_c = rel['ret_crash']['rho']
sims = []
pool = np.where(kr.notna().values)[0]
for _ in range(2000):
    pick = rng.choice(pool, k_crash, replace=False)
    mr = Ru.iloc[pick].mean().rank().values
    mr_c = mr - mr.mean()
    sims.append(dr_c @ mr_c / np.sqrt((dr_c ** 2).sum() * (mr_c ** 2).sum()))
sims = np.array(sims)
p_crash_vs_random = float((np.sum(sims <= obs_rho_c) + 1) / 2001)   # 단측: 급락일에 고부채가 더 떨어졌나

groups = use.groupby('grp', observed=True).agg(
    n=('debt', 'size'), debt_median=('debt', 'median'), debt_min=('debt', 'min'), debt_max=('debt', 'max'),
    vol=('vol', 'median'), vol_idio=('vol_idio', 'median'), beta=('beta', 'median'),
    vol_normal=('vol_normal', 'median'), vol_crash=('vol_crash', 'median'),
    ret_normal=('ret_normal', 'median'), ret_crash=('ret_crash', 'median'),
    vol_out=('vol_out', 'median'), vol_ep=('vol_ep', 'median'), pcb=('pcb', 'sum'))
groups['crash_over_normal_vol'] = groups['vol_crash'] / groups['vol_normal']
groups.round(3).to_csv(f'{a.out}/q4_groups.csv', encoding='utf-8-sig')

ep_out = []
for i, e in episodes.iterrows():
    col = f'ep{i + 1}'
    rho, pv, n = spearman(use['debt'], use[col], n_perm=5000)
    g = use.groupby('grp', observed=True)[col].median()
    ep_out.append(dict(episode=col, peak=str(e['peak'].date()), trough=str(e['trough'].date()),
                       days=int(((dates > e['peak']) & (dates <= e['trough'])).sum()), kospi_ret=e['kospi_ret'],
                       sector_median_ret=round(float(use[col].median()), 1), n=n, rho=rho, p=pv,
                       low_debt_ret=round(float(g.get('저부채', np.nan)), 1), mid_debt_ret=round(float(g.get('중간', np.nan)), 1),
                       high_debt_ret=round(float(g.get('고부채', np.nan)), 1),
                       in_archive=bool(e['trough'] <= pd.Timestamp(a.end_archive))))
ep_df = pd.DataFrame(ep_out)
ep_df.to_csv(f'{a.out}/q4_episodes.csv', index=False, encoding='utf-8-sig')
n_ep_neg = int((ep_df['rho'] < 0).sum()) if len(ep_df) else 0
p_ep_sign = binom_p(n_ep_neg, len(ep_df)) if len(ep_df) else None

# =====================================================================
# 5. 민감도
# =====================================================================
sens = []


def add(label, debt_s, Rs, m, cr, z=None, vol_col='vol'):
    met = stock_metrics(Rs, m, cr)
    met = met[met['n_days'] >= min(a.min_days, int(0.6 * len(Rs)))]
    d = debt_s.reindex(met.index)
    r1 = spearman(d, met[vol_col], n_perm=5000, z=None if z is None else z.reindex(met.index))
    r2 = spearman(d, met['ret_crash'], n_perm=5000, z=None if z is None else z.reindex(met.index))
    sens.append(dict(case=label, n=r1[2], rho_debt_vol=r1[0], p_vol=r1[1], rho_debt_crash_ret=r2[0], p_crash=r2[1],
                     n_days=len(Rs), n_crash_days=int(cr.sum())))


add(f'기본 (FY{a.base_fy}, 코스피 하위 {a.crash_q:.0%}, ~{a.end})', debt, R, kr, crash)
for fy in ['2024', '2025']:
    if fy != a.base_fy:
        add(f'부채비율 FY{fy}', debts[fy], R, kr, crash)
add('급락일 = 코스피 하위 5%', debt, R, kr, crash_mask(kr, 0.05))
add('급락일 = 코스닥 하위 10%', debt, R, mret['KOSDAQ'], crash_mask(mret['KOSDAQ'], a.crash_q))
arch = dates <= pd.Timestamp(a.end_archive)
add(f'아카이브 구간만 (~{a.end_archive})', debt, R[arch], kr[arch], crash_mask(kr[arch], a.crash_q))
no26 = dates < pd.Timestamp('2026-01-01')
add('2026년 제외 (~2025-12)', debt, R[no26], kr[no26], crash_mask(kr[no26], a.crash_q))
add('부채비율 상위 5% 제외', debt[debt <= debt.quantile(.95)], R, kr, crash)
add('시작 시가총액 통제 (부분 순위상관)', debt, R, kr, crash, z=st['mcap_start'])
add('흔들림 = 고유 변동성', debt, R, kr, crash, vol_col='vol_idio')
add('흔들림 = 코스피 베타', debt, R, kr, crash, vol_col='beta')
# 시점별: 토막마다 직전 해 확정치 (그 해 4월부터 다음 해 3월까지)
blocks = [('2023', a.start, '2025-03-31'), ('2024', '2025-04-01', '2026-03-31'), ('2025', '2026-04-01', a.end)]
for fy, s0, s1 in blocks:
    m_ = (dates >= pd.Timestamp(s0)) & (dates <= pd.Timestamp(s1))
    if m_.sum() < 40:
        continue
    add(f'시점별: {s0[:7]}~{s1[:7]} / FY{fy}', debts[fy], R[m_], kr[m_], crash_mask(kr[m_], a.crash_q))
sens_df = pd.DataFrame(sens)
sens_df.to_csv(f'{a.out}/q4_sensitivity.csv', index=False, encoding='utf-8-sig')

# =====================================================================
# 6. 보고서와 비교
# =====================================================================
rep_rows = []
if os.path.exists(a.report):
    rp = pd.read_csv(a.report, dtype={'code': str, 'fy': str}, encoding='utf-8-sig')
    rp['code'] = rp['code'].str.zfill(6)
    for _, r_ in rp.iterrows():
        row = r_.to_dict()
        act_ = debt_for(r_['fy']).get(r_['code'], np.nan)
        est_same = debt_for(r_['fy'], est=1, asof=r_['published']).get(r_['code'], np.nan)
        row.update(table_actual=act_, table_est_before_report=est_same,
                   diff_vs_actual=round(r_['report_debt'] - act_, 1) if pd.notna(act_) else None,
                   vol=round(float(st['vol'].get(r_['code'], np.nan)), 1),
                   vol_rank=int(use['vol'].rank(ascending=False).get(r_['code'])) if r_['code'] in use.index else None,
                   debt_rank=int(use['debt'].rank(ascending=False).get(r_['code'])) if r_['code'] in use.index else None)
        rep_rows.append(row)
rep = pd.DataFrame(rep_rows)
rep.to_csv(f'{a.out}/q4_report_check.csv', index=False, encoding='utf-8-sig')

out = st.copy()
out['vol_rank'] = use['vol'].rank(ascending=False)
out['debt_rank'] = use['debt'].rank(ascending=False)
out.round(3).sort_values('debt', ascending=False).to_csv(f'{a.out}/q4_stocks.csv', index_label='code', encoding='utf-8-sig')

# =====================================================================
# 7. 요약
# =====================================================================
summary = {
    'n_stocks_prices': int(st.shape[0]), 'n_stocks_used': len(use), 'n_no_debt': n_no_debt, 'n_short_history': n_short,
    'base_fy': a.base_fy, 'estimate_label_rows_fixed': n_label_fixed, 'gap_days_dropped': n_gap,
    'n_days': len(dates), 'n_crash_days': k_crash, 'crash_threshold_pct': round(float(kr[crash].max() * 100), 2),
    'crash_days_by_year': {str(k): int(v) for k, v in crash[crash].groupby(crash[crash].index.year).size().items()},
    'debt_median': round(float(use['debt'].median()), 1), 'debt_q25_q75': [round(float(use['debt'].quantile(q)), 1) for q in (.25, .75)],
    'vol_median': round(float(use['vol'].median()), 1),
    'relations': rel, 'p_crash_vs_random_days': round(p_crash_vs_random, 4),
    'random_days_rho_median': round(float(np.median(sims)), 3),
    'groups': groups.round(2).reset_index().astype({'grp': str}).to_dict('records'),
    'episodes': ep_df.to_dict('records'), 'episodes_rho_negative': n_ep_neg, 'p_episodes_sign': p_ep_sign,
    'pcb': out[out['pcb']][['name', 'debt', 'debt_fy2024', 'debt_fy2025', 'vol', 'beta', 'ret_crash', 'vol_rank', 'debt_rank']].round(2).to_dict('records'),
    'sensitivity': sens_df.to_dict('records'),
    'report_check': rep.to_dict('records'),
}
with open(f'{a.out}/q4_summary.json', 'w', encoding='utf-8') as f:
    json.dump(summary, f, ensure_ascii=False, indent=2, default=lambda o: o.item() if hasattr(o, 'item') else str(o))

# =====================================================================
# 8. 그림
# =====================================================================
GREY, BLUE, RED, INK, SUB, LG, ORANGE, GREEN = '#B0B8C1', '#3182F6', '#F04452', '#191F28', '#6B7684', '#E5E8EB', '#FF9500', '#00B386'
COLORS = {'007810': BLUE, '353200': RED, '222800': GREEN, '090460': ORANGE, '051370': '#8B5CF6'}
GC = {'저부채': '#9EC5FE', '중간': '#4E8EF7', '고부채': '#1B3A8C'}
fig = plt.figure(figsize=(18, 12.5), dpi=150)
gs = fig.add_gridspec(2, 2, width_ratios=[1.05, 1], hspace=.38, wspace=.25)
axs = [fig.add_subplot(gs[i, j]) for i in range(2) for j in range(2)]
for ax in axs:
    for s_ in ['top', 'right']:
        ax.spines[s_].set_visible(False)

# ① 부채비율 vs 변동성
ax = axs[0]
oth = use[~use['pcb']]
ax.scatter(oth['debt'], oth['vol'], s=28, color=GREY, alpha=.8, edgecolor='white', lw=.4, label='업종 종목')
for c, r_ in use[use['pcb']].iterrows():
    ax.scatter(r_['debt'], r_['vol'], s=70, color=COLORS.get(c, BLUE), edgecolor=INK, lw=.6, zorder=4)
    off = {'007810': (6, -12), '353200': (6, 8), '090460': (-8, 10), '222800': (6, 6)}.get(c, (5, 5))
    ax.annotate(f"{r_['name']}", (r_['debt'], r_['vol']), xytext=off, textcoords='offset points', fontsize=9,
                color=COLORS.get(c, BLUE), fontweight='bold', ha='right' if off[0] < 0 else 'left',
                bbox=dict(boxstyle='round,pad=.15', fc='white', ec='none', alpha=.8))
for c, r_ in use[~use['pcb']].nlargest(3, 'vol').iterrows():
    ax.annotate(r_['name'], (r_['debt'], r_['vol']), xytext=(4, -10), textcoords='offset points', fontsize=7.5, color=SUB)
cuts = use.groupby('grp', observed=True)['debt'].agg(['min', 'max'])
for gname, g_ in use.groupby('grp', observed=True):
    med = g_['vol'].median()
    ax.hlines(med, g_['debt'].min(), g_['debt'].max(), color=GC[str(gname)], lw=3, alpha=.9)
ax.set_xscale('log')
ax.set_xlabel(f'부채비율 (%, {a.base_fy}년 확정치, 로그축)')
ax.set_ylabel('하루 수익률 변동성 (연율 %)')
r0 = rel['vol']
ax.set_title('① 부채비율이 높은 종목이 더 크게 흔들렸나', loc='left', fontsize=13, fontweight='bold', color=INK, pad=20)
ax.text(0, 1.01, f"종목 {r0['n']}개 · 순위상관 {r0['rho']:+.2f} ({fp(r0['p'])}) · 시가총액 통제 {rel['vol_size_ctrl']['rho']:+.2f} · "
        f"가로 막대 = 3분위 변동성 중앙값 (" + " / ".join(f"{g} {v:.0f}%" for g, v in use.groupby('grp', observed=True)['vol'].median().items()) + ")", transform=ax.transAxes, fontsize=9, color=SUB)

# ② 급락일 vs 보통날 (3분위)
ax = axs[1]
xg = np.arange(len(groups))
w = .36
b1 = ax.bar(xg - w / 2, groups['vol_normal'], w, color=GREY, label='보통날 변동성')
b2 = ax.bar(xg + w / 2, groups['vol_crash'], w, color=RED, alpha=.85, label=f'급락일 변동성 (코스피 하위 {a.crash_q:.0%}, {k_crash}일)')
for x_, (gname, r_) in zip(xg, groups.iterrows()):
    ax.text(x_ - w / 2, r_['vol_normal'], f"{r_['vol_normal']:.0f}", ha='center', va='bottom', fontsize=9, color=SUB)
    ax.text(x_ + w / 2, r_['vol_crash'], f"{r_['vol_crash']:.0f}", ha='center', va='bottom', fontsize=9, color=RED)
ax.set_xticks(xg)
ax.set_xticklabels([f"{g} (부채비율 {r_['debt_min']:.0f}~{r_['debt_max']:.0f}%)\n하루 평균: 급락일 {r_['ret_crash']:+.2f}%\n보통날 {r_['ret_normal']:+.2f}%"
                    for g, r_ in groups.iterrows()], fontsize=9)
ax.set_ylabel('변동성 중앙값 (연율 %)')
ax.set_ylim(0, groups[['vol_normal', 'vol_crash']].max().max() * 1.2)
ax.legend(loc='upper left', fontsize=9, frameon=False)
ax.set_title('② 시장 급락일과 보통날: 부채비율 3분위별', loc='left', fontsize=13, fontweight='bold', color=INK, pad=20)
rc_ = rel['ret_crash']
ax.text(0, 1.01, f"부채비율 vs 급락일 평균 수익률 순위상관 {rc_['rho']:+.2f} ({fp(rc_['p'])}, 무작위 날짜 대비 p={p_crash_vs_random:.4f}) · "
        f"보통날 {rel['ret_normal']['rho']:+.2f}", transform=ax.transAxes, fontsize=9, color=SUB)

# ③ 급락 구간
ax = axs[2]
if len(ep_df):
    xe = np.arange(len(ep_df))
    w = .27
    for j, (col, gname) in enumerate([('low_debt_ret', '저부채'), ('mid_debt_ret', '중간'), ('high_debt_ret', '고부채')]):
        ax.bar(xe + (j - 1) * w, ep_df[col], w, color=GC[gname], label=f'{gname} 중앙값')
    ax.scatter(xe, ep_df['kospi_ret'], marker='_', s=500, color=INK, lw=2, zorder=5, label='코스피')
    lo_ = min(ep_df[['low_debt_ret', 'mid_debt_ret', 'high_debt_ret', 'kospi_ret']].min().min(), 0)
    for x_, (_, r_) in zip(xe, ep_df.iterrows()):
        ax.text(x_, lo_ * 1.08, f"ρ {r_['rho']:+.2f}", ha='center', va='top', fontsize=8.5,
                color=RED if r_['rho'] < 0 else BLUE, fontweight='bold')
    ax.set_xticks(xe)
    ax.set_xticklabels([f"{pd.Timestamp(r_['peak']):%y.%m.%d}\n~{pd.Timestamp(r_['trough']):%m.%d}\n({r_['days']}일)" for _, r_ in ep_df.iterrows()], fontsize=8)
    ax.set_ylim(lo_ * 1.25, max(5, ep_df[['low_debt_ret', 'mid_debt_ret', 'high_debt_ret']].max().max() * 1.3))
    ax.axhline(0, color=INK, lw=.8)
    ax.legend(loc='lower left', ncol=4, fontsize=8.5, frameon=False, bbox_to_anchor=(0, -.33))
ax.set_ylabel('구간 누적 수익률 (%)')
ax.set_title(f'③ 코스피 급락 구간 (고점에서 {a.dd:.0%} 넘게 하락): 부채비율 3분위별 수익률', loc='left', fontsize=13, fontweight='bold', color=INK, pad=20)
ax.text(0, 1.01, f"ρ = 그 구간의 부채비율 vs 수익률 순위상관 (빨강 = 고부채가 더 떨어짐) · {len(ep_df)}개 중 {n_ep_neg}개 음수 (부호 검정 p={p_ep_sign})",
        transform=ax.transAxes, fontsize=9, color=SUB)

# ④ 보고서 부채비율 vs 실적 표
ax = axs[3]
stars = []
if len(rep):
    for k, (c, g_) in enumerate(rep.groupby('code', sort=False)):
        col = COLORS.get(c, GREY)
        fys = ['2023', '2024', '2025']
        vals = [debts[fy].get(c, np.nan) for fy in fys]
        lab = f"{g_['name'].iloc[0]} (변동성 {use['vol'].rank(ascending=False).get(c, np.nan):.0f}위/{len(use)})" if c in use.index else g_['name'].iloc[0]
        ax.plot([int(f) for f in fys], vals, color=col, lw=2, marker='o', label=lab)
        for _, b_ in g_.iterrows():
            if b_['kind'] == 'F':      # 전망: 별, 종목끼리 겹치지 않게 조금씩 옆으로
                ax.scatter([int(b_['fy']) + (k - 2) * 0.05], [b_['report_debt']], marker='*', s=110,
                           color=col, edgecolor=INK, lw=.5, zorder=5)
                stars.append((int(b_['fy']) + (k - 2) * 0.05, b_['report_debt'], col, c,
                              f"{b_['broker'].replace('증권', '')} {pd.Timestamp(b_['published']):%-m/%-d}"))
            else:                      # 실적: 표의 점을 감싸는 굵은 빈 원 (같은 값이면 점이 원 한가운데)
                ax.scatter([int(b_['fy'])], [b_['report_debt']], marker='o', s=230, facecolors='none',
                           edgecolors=col, lw=2.2, zorder=5)
    ax.set_xticks([2023, 2024, 2025, 2026])
    ax.set_xticklabels(['2023년', '2024년', '2025년', '2026년'])
    ax.set_yscale('log')
    ax.set_yticks([10, 20, 30, 50, 100, 200, 400])
    ax.yaxis.set_major_formatter(matplotlib.ticker.ScalarFormatter())
    ax.yaxis.set_minor_formatter(matplotlib.ticker.NullFormatter())
    ax.legend(loc='upper left', ncol=3, fontsize=8.5, frameon=False, bbox_to_anchor=(0, -.08))
    label_stars(ax, stars, left_dy=-1.3)   # 2025년 별(SK 1/19)의 이름표는 선 아래로
ax.set_ylabel('부채비율 (%, 로그축)')
ax.set_title('④ 보고서의 부채비율(○ 실적, ★ 전망)과 실적 표(선·점)', loc='left', fontsize=13, fontweight='bold', color=INK, pad=20)
ax.text(0, 1.01, '선·점 = 실적 표의 연간 확정치 · 점이 원 한가운데 = 보고서 실적과 같음 · 보고서 전망은 모두 부채비율 하락', transform=ax.transAxes, fontsize=9, color=SUB)

fig.text(.01, .0, f"전자장비와기기 보통주 · 주가 {a.start} ~ {a.end} (~{a.end_archive} 교수 아카이브, 이후 네이버 공식 종가) · "
         f"부채비율 = 아카이브 기업실적분석 표 · 수익률 {a.min_days}일 이상이고 부채비율이 있는 {len(use)}종목", fontsize=9, color=SUB)
fig.savefig(f'{a.fig}/q4_debt_volatility.png', bbox_inches='tight', facecolor='white')
print(json.dumps({k: v for k, v in summary.items() if k not in ('report_check', 'pcb', 'sensitivity', 'episodes', 'groups')},
                 ensure_ascii=False, indent=1, default=str))
print(groups.round(2).to_string())
print(ep_df.to_string(index=False))
print(sens_df.to_string(index=False))
print(rep.to_string(index=False))
