"""Q8. 부채비율이 높은 업종이 더 크게 흔들렸는가

저장소 루트에서 실행:
    python financial_statements/run_q8.py [fundamentals_events.csv 경로]

입력
  - data_processed/clean_q.pkl        (data_prep/run_q12.py 결과)
  - ~/fundamentals_events.csv          (extract_fundamentals.py 결과, 인자로 경로 변경 가능)

출력 (표: tables/financial/, 그림: figures/financial/)
  - q8_sector_table.csv   업종별 부채비율(중앙값·시총가중)과 변동성·베타·급락일 수익률
  - q8_stock_table.csv    종목별 부채비율, 변동성, 급락일·보통날 평균 수익률
  - q8_debt_groups.csv    부채비율 3분위(업종)·5분위(종목) 그룹별 평균 흔들림
  - q8_summary.txt        상관계수 등 요약 수치
  - q8_debt_vs_vol.png    그림 3패널

정의
  부채비율       : 연간 확정 실적(FY2023, IsEstimate=0)의 부채비율(%) = 부채 / 자본 × 100.
                   완전잠식(값 없음)·음수는 제외. 업종 부채비율 = 업종 내 종목 부채비율의 중앙값(기본),
                   비교용으로 시작일 시가총액 가중 평균.
  업종 수익률    : run_q2.py 와 같다 (전일 시총가중 VW 기본, 동일가중 EW 비교, 시작 직후 9거래일 제외).
  흔들림(변동성) : 업종 일별 수익률의 표준편차 × √252 (연율화, %). 보통날·급락일로 나눠서도 구한다.
  시장 급락일    : 유니버스 전체의 시총가중 일별 수익률이 하위 10% 인 날 (비교용 하위 5%). 나머지 = 보통날.
  급락일 반응    : 급락일 평균 업종 수익률(%)과 시장 베타(전체 기간 업종 수익률을 시장 수익률에 회귀한 기울기).
  제외           : 금융 업종(은행·증권·보험·기타금융 등, 부채비율 의미가 달라 기본에서 제외, 비교용으로 포함),
                   10종목 미만 업종, 부채비율 자료가 있는 종목이 10개 미만인 업종,
                   종목 단위는 수익률 관측 250일 미만 종목.
"""
import os
import sys
import json
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.font_manager as fm
import numpy as np
import pandas as pd

BASE_FY = '2023'
END_DATE = '2026-09-02'
MIN_STOCKS = 10
CRASH_Q, CRASH_Q_ALT = 0.10, 0.05
ANN = np.sqrt(252)
FIN_KEYS = ['은행', '증권', '보험', '금융', '창업투자']
OUT = 'tables/financial'      # 표(csv·txt)
FIG = 'figures/financial'     # 그림
os.makedirs(OUT, exist_ok=True); os.makedirs(FIG, exist_ok=True)
FUND_CSV = sys.argv[1] if len(sys.argv) > 1 else os.path.expanduser('~/fundamentals_events.csv')

for fp in ['NanumGothic.ttf',
           '/usr/share/fonts/truetype/nanum/NanumGothic.ttf',
           '/usr/share/fonts/truetype/nanum/NanumSquareR.ttf',
           'C:/Windows/Fonts/malgun.ttf',
           '/System/Library/Fonts/AppleSDGothicNeo.ttc']:
    if os.path.exists(fp):
        fm.fontManager.addfont(fp)
        plt.rcParams['font.family'] = fm.FontProperties(fname=fp).get_name()
        break
plt.rcParams['axes.unicode_minus'] = False

# ---------- 1. 업종·시장 일별 수익률 (run_q2.py 와 동일) ----------
df = pd.read_pickle('data_processed/clean_q.pkl').sort_values(['code', 'date'])
df['rc'] = df['ret'].fillna(0.0)
df['w_prev'] = df.groupby('code')['market_cap'].shift(1)
n_sec = df.groupby('sec')['code'].nunique()
valid_sec = n_sec[n_sec >= MIN_STOCKS].index
sub = df[df['sec'].isin(valid_sec) & (df['rc'].abs() <= 0.305)].dropna(subset=['rc', 'w_prev']).copy()
sub['wr'] = sub['rc'] * sub['w_prev']
g = sub.groupby(['date', 'sec'])[['wr', 'w_prev']].sum()
sec_vw = (g['wr'] / g['w_prev']).unstack('sec').iloc[9:]
sec_ew = sub.groupby(['date', 'sec'])['rc'].mean().unstack('sec').iloc[9:]
gm = sub.groupby('date')[['wr', 'w_prev']].sum()
mkt = (gm['wr'] / gm['w_prev']).loc[sec_vw.index]

crash = mkt <= mkt.quantile(CRASH_Q)
crash_alt = mkt <= mkt.quantile(CRASH_Q_ALT)
normal = ~crash

# ---------- 2. 부채비율 ----------
fund = pd.read_csv(FUND_CSV, usecols=['Date', 'Code', 'PeriodType', 'FiscalPeriod', 'IsEstimate', 'debt_ratio'],
                   dtype={'Code': str, 'FiscalPeriod': str})
fund['Code'] = fund['Code'].str.zfill(6)
fund = fund[(fund['PeriodType'] == 'Y') & (fund['IsEstimate'] == 0) & (fund['Date'].astype(str) <= END_DATE)
            & (fund['FiscalPeriod'].str[:4] == BASE_FY)]
debt = fund.sort_values('Date').groupby('Code')['debt_ratio'].last()
debt = debt[debt.notna() & (debt >= 0)]

secs = df.groupby('code')['sec'].last()
start_cap = df[df['date'] == df['date'].min()].set_index('code')['market_cap']
st = pd.DataFrame({'debt_ratio': debt})
st['sec'] = secs.reindex(st.index)
st = st[st['sec'].isin(valid_sec)]
st['cap0'] = start_cap.reindex(st.index)
st['is_fin'] = st['sec'].apply(lambda s: any(k in s for k in FIN_KEYS))

# ---------- 3. 업종 표 ----------
def sector_metrics(r, label):
    rc, rn, rk = r, r[normal], r[crash]
    beta = r.apply(lambda s: np.cov(s.fillna(0), mkt)[0, 1] / mkt.var())
    return pd.DataFrame({
        f'vol_all_{label}': rc.std() * ANN * 100,
        f'vol_normal_{label}': rn.std() * ANN * 100,
        f'vol_crash_{label}': rk.std() * ANN * 100,
        f'ret_crash_{label}': rk.mean() * 100,
        f'ret_crash5_{label}': r[crash_alt].mean() * 100,
        f'ret_normal_{label}': rn.mean() * 100,
        f'beta_{label}': beta,
    })

gs = st.groupby('sec')
sector = pd.DataFrame({
    'n_stocks_debt': gs.size(),
    'is_fin': gs['is_fin'].first(),
    'debt_median': gs['debt_ratio'].median(),
    'debt_capw': gs.apply(lambda d: np.average(d['debt_ratio'], weights=d['cap0'].fillna(0)) if d['cap0'].fillna(0).sum() > 0 else np.nan),
})
sector = sector[sector['n_stocks_debt'] >= MIN_STOCKS]
sector = sector.join(sector_metrics(sec_vw, 'vw')).join(sector_metrics(sec_ew, 'ew'))
sector = sector.sort_values('debt_median', ascending=False).round(3)
sector.index.name = 'sector'
sector.to_csv(f'{OUT}/q8_sector_table.csv', encoding='utf-8-sig')
base = sector[~sector['is_fin']]

# ---------- 4. 종목 표 ----------
dates = sec_vw.index
sd = sub[sub['date'].isin(dates)].copy()
sd['crash'] = sd['date'].map(crash)
gst = sd.groupby('code')
stock = pd.DataFrame({
    'n_days': gst.size(),
    'vol': gst['rc'].std() * ANN * 100,
    'ret_crash': sd[sd['crash']].groupby('code')['rc'].mean() * 100,
    'ret_normal': sd[~sd['crash']].groupby('code')['rc'].mean() * 100,
})
stock = st.join(stock, how='inner')
stock = stock[stock['n_days'] >= 250]
stock.index.name = 'code'
stock.round(3).to_csv(f'{OUT}/q8_stock_table.csv', encoding='utf-8-sig')

# ---------- 5. 부채비율 그룹 비교 ----------
cols = ['vol_all_vw', 'vol_normal_vw', 'vol_crash_vw', 'ret_crash_vw', 'beta_vw']
b = base.copy()
b['grp'] = pd.qcut(b['debt_median'].rank(method='first'), 3, labels=['저부채', '중간', '고부채'])
grp_sec = b.groupby('grp', observed=True)[['debt_median'] + cols].mean().round(2)
grp_sec.insert(0, 'unit', 'sector_tercile')
grp_sec.insert(1, 'n', b.groupby('grp', observed=True).size())

s = stock[~stock['is_fin']].copy()
s['grp'] = pd.qcut(s['debt_ratio'].rank(method='first'), 5, labels=['Q1(저)', 'Q2', 'Q3', 'Q4', 'Q5(고)'])
grp_stk = s.groupby('grp', observed=True).agg(debt_median=('debt_ratio', 'median'), vol_median=('vol', 'median'),
                                              ret_crash_mean=('ret_crash', 'mean'), ret_normal_mean=('ret_normal', 'mean')).round(3)
grp_stk.insert(0, 'unit', 'stock_quintile')
grp_stk.insert(1, 'n', s.groupby('grp', observed=True).size())
pd.concat([grp_sec.reset_index(), grp_stk.reset_index()]).to_csv(f'{OUT}/q8_debt_groups.csv', index=False, encoding='utf-8-sig')

# ---------- 6. 요약 ----------
def corr(a, c):
    return round(float(a.corr(c)), 3), round(float(a.rank().corr(c.rank())), 3)

res = {
    'n_days': int(len(mkt)), 'n_crash_days': int(crash.sum()),
    'crash_threshold_pct': round(float(mkt.quantile(CRASH_Q) * 100), 2),
    'n_sectors_base(non-fin)': int(len(base)), 'n_sectors_incl_fin': int(len(sector)), 'n_stocks': int(len(stock)),
    'corr_debt_vol_all_vw (pearson, spearman)': corr(base['debt_median'], base['vol_all_vw']),
    'corr_debt_vol_normal_vw': corr(base['debt_median'], base['vol_normal_vw']),
    'corr_debt_vol_crash_vw': corr(base['debt_median'], base['vol_crash_vw']),
    'corr_debt_ret_crash_vw': corr(base['debt_median'], base['ret_crash_vw']),
    'corr_debt_beta_vw': corr(base['debt_median'], base['beta_vw']),
    'corr_debt_vol_all_ew': corr(base['debt_median'], base['vol_all_ew']),
    'corr_debtcapw_vol_all_vw': corr(base['debt_capw'], base['vol_all_vw']),
    'corr_debt_vol_all_vw_incl_fin': corr(sector['debt_median'], sector['vol_all_vw']),
    'corr_stock_debt_vol': corr(s['debt_ratio'], s['vol']),
    'corr_stock_debt_ret_crash': corr(s['debt_ratio'], s['ret_crash']),
    'tercile_vol_all_vw': {str(k): float(v) for k, v in grp_sec['vol_all_vw'].items()},
    'tercile_ret_crash_vw': {str(k): float(v) for k, v in grp_sec['ret_crash_vw'].items()},
}
with open(f'{OUT}/q8_summary.txt', 'w', encoding='utf-8') as f:
    for k, v in res.items():
        f.write(f'{k}: {v}\n')
meta_path = 'tables/meta.json'
meta = json.load(open(meta_path, encoding='utf-8')) if os.path.exists(meta_path) else {}
meta.update({f'q8_{k}': v for k, v in res.items()})
json.dump(meta, open(meta_path, 'w', encoding='utf-8'), ensure_ascii=False)

# ---------- 7. 그림 ----------
fig, axes = plt.subplots(1, 3, figsize=(19, 6), dpi=150)
lab = pd.concat([base.nlargest(4, 'debt_median'), base.nlargest(3, 'vol_all_vw')]).drop_duplicates()

ax = axes[0]
ax.scatter(base['debt_median'], base['vol_all_vw'], color='#1f4e78', s=50, edgecolors='black', linewidths=0.6)
for n, r in lab.iterrows():
    ax.annotate(n, (r['debt_median'], r['vol_all_vw']), xytext=(4, 4), textcoords='offset points', fontsize=8)
ax.set_xscale('log')
ax.set_xlabel(f'업종 부채비율 중앙값 (%, FY{BASE_FY}, 로그축)')
ax.set_ylabel('업종 수익률 변동성 (연율 %, 시총가중)')
ax.set_title(f"Q8-A. 부채비율 vs 변동성 (Spearman {res['corr_debt_vol_all_vw (pearson, spearman)'][1]})", fontweight='bold')
ax.grid(alpha=0.3)

ax = axes[1]
ax.scatter(base['debt_median'], base['ret_crash_vw'], color='#c00000', s=50, edgecolors='black', linewidths=0.6)
for n, r in lab.iterrows():
    ax.annotate(n, (r['debt_median'], r['ret_crash_vw']), xytext=(4, 4), textcoords='offset points', fontsize=8)
ax.set_xscale('log')
ax.set_xlabel(f'업종 부채비율 중앙값 (%, FY{BASE_FY}, 로그축)')
ax.set_ylabel(f'시장 급락일 평균 업종 수익률 (%, 하위 {int(CRASH_Q*100)}% {int(crash.sum())}일)')
ax.set_title(f"Q8-B. 부채비율 vs 급락일 수익률 (Spearman {res['corr_debt_ret_crash_vw'][1]})", fontweight='bold')
ax.grid(alpha=0.3)

ax = axes[2]
x = np.arange(len(grp_stk))
ax.bar(x, grp_stk['vol_median'], color='#7f7f7f', width=0.55, label='변동성 중앙값 (연율 %)')
ax.set_xticks(x); ax.set_xticklabels(grp_stk.index.astype(str))
ax.set_xlabel('종목 부채비율 5분위 (금융 제외)')
ax.set_ylabel('종목 변동성 중앙값 (연율 %)')
ax2 = ax.twinx()
ax2.plot(x, grp_stk['ret_crash_mean'], color='#c00000', marker='o', lw=2, label='급락일 평균 수익률 (%)')
ax2.plot(x, grp_stk['ret_normal_mean'], color='#1f4e78', marker='s', lw=1.5, ls='--', label='보통날 평균 수익률 (%)')
ax2.set_ylabel('일평균 수익률 (%)')
h1, l1 = ax.get_legend_handles_labels(); h2, l2 = ax2.get_legend_handles_labels()
ax.legend(h1 + h2, l1 + l2, fontsize=8, loc='lower left')
ax.set_title('Q8-C. 종목 단위: 부채비율 5분위별 흔들림', fontweight='bold')

plt.tight_layout()
plt.savefig(f'{FIG}/q8_debt_vs_vol.png', bbox_inches='tight')
plt.close()

for k, v in res.items():
    print(f'{k}: {v}')
print('Q8 완료: tables/financial/q8_*.csv, q8_summary.txt, figures/financial/q8_debt_vs_vol.png')
