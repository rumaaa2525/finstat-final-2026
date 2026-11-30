"""Q5. 영업이익률이 높은 업종이 주가 수익률도 높았는가

저장소 루트에서 실행:
    python financial_statements/run_q5.py [fundamentals_events.csv 경로]

입력
  - data_processed/clean_q.pkl        (data_prep/run_q12.py 결과: 보통주·업종·일별 수익률)
  - ~/fundamentals_events.csv          (extract_fundamentals.py 결과, 인자로 경로 변경 가능)

출력 (표: tables/financial/, 그림: figures/financial/)
  - q5_sector_table.csv   업종별 영업이익률(기초·기말·개선폭, VW/EW)과 누적 수익률(VW/EW)
  - q5_stock_table.csv    종목별 영업이익률(기초·기말·개선폭)과 누적 수익률
  - q5_within_sector.csv  업종 안에서 고마진 vs 저마진 종목의 평균 누적 수익률
  - q5_group_2x2.csv      '원래 높았던' vs '올라간' 2x2 그룹별 평균 누적 수익률 (업종·종목 단위)
  - q5_summary.txt        상관계수 등 요약 수치
  - q5_opm_vs_return.png  그림 3패널

정의
  업종 누적 수익률 : run_q2.py 와 동일. 일별 종목 수익률(±30.5% 초과일 0 처리)을
                     전일 시가총액 가중(VW, 기본) 또는 동일 가중(EW)으로 평균해 업종 일별 수익률을 만들고,
                     분석 시작 직후 9거래일을 뺀 뒤 종료일까지 복리 연쇄곱.
  업종 영업이익률  : 연간 확정 실적(IsEstimate=0)의 매출액·영업이익으로
                     VW = Σ영업이익 / Σ매출액 × 100 (기본), EW = 종목 영업이익률의 단순평균.
                     기초 = FY2023, 기말 = FY2025, 개선폭 = 기말 − 기초 (%p).
  제외             : 추정치, 매출액 0 이하·결측, 두 결산기 중 하나라도 없는 종목,
                     Q2 기준 10종목 미만 업종, 영업이익률 자료가 있는 종목이 10개 미만인 업종.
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

BASE_FY, END_FY = '2023', '2025'
END_DATE = '2026-09-02'
MIN_STOCKS = 10
OUT = 'tables/financial'      # 표(csv·txt)
FIG = 'figures/financial'     # 그림
os.makedirs(OUT, exist_ok=True); os.makedirs(FIG, exist_ok=True)
FUND_CSV = sys.argv[1] if len(sys.argv) > 1 else os.path.expanduser('~/fundamentals_events.csv')

# ---------- 한글 폰트 ----------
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

# ---------- 1. 누적 수익률 (run_q2.py 와 동일) ----------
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
cum_vw = ((1 + sec_vw).cumprod() - 1).iloc[-1] * 100
cum_ew = ((1 + sec_ew).cumprod() - 1).iloc[-1] * 100

# 종목별 누적 수익률: 업종 수익률과 같은 날짜 구간
start_date = sec_vw.index[0]
st = sub[sub['date'] >= start_date]
stock_ret = (np.exp(np.log1p(st['rc']).groupby(st['code']).sum()) - 1) * 100
names = df.groupby('code')['name'].last()
secs = df.groupby('code')['sec'].last()

# ---------- 2. 영업이익률 ----------
fund = pd.read_csv(FUND_CSV, usecols=['Date', 'Code', 'PeriodType', 'FiscalPeriod', 'IsEstimate', 'revenue', 'op_profit'],
                   dtype={'Code': str, 'FiscalPeriod': str})
fund['Code'] = fund['Code'].str.zfill(6)
fund = fund[(fund['PeriodType'] == 'Y') & (fund['IsEstimate'] == 0) & (fund['Date'].astype(str) <= END_DATE)]
fund['FY'] = fund['FiscalPeriod'].str[:4]
fund = fund[fund['FY'].isin([BASE_FY, END_FY])]
# 같은 결산기 확정치가 정정된 경우 종료일 이전 마지막 관측값을 쓴다
fund = fund.sort_values('Date').groupby(['Code', 'FY'])[['revenue', 'op_profit']].last().reset_index()
fund = fund[(fund['revenue'] > 0) & fund['op_profit'].notna()]

wide = fund.pivot(index='Code', columns='FY', values=['revenue', 'op_profit']).dropna()
wide.columns = [f'{a}_{b}' for a, b in wide.columns]
wide = wide[wide.index.isin(secs.index)]
wide['sec'] = secs.reindex(wide.index)
wide = wide[wide['sec'].isin(valid_sec)]
for fy, tag in [(BASE_FY, 'base'), (END_FY, 'end')]:
    wide[f'opm_{tag}'] = wide[f'op_profit_{fy}'] / wide[f'revenue_{fy}'] * 100
wide['opm_chg'] = wide['opm_end'] - wide['opm_base']
wide['cumret'] = stock_ret.reindex(wide.index)
wide = wide.dropna(subset=['cumret'])

cnt = wide.groupby('sec').size()
keep = cnt[cnt >= MIN_STOCKS].index
wide = wide[wide['sec'].isin(keep)]

# ---------- 3. 업종 표 ----------
gs = wide.groupby('sec')
sector = pd.DataFrame({
    'n_stocks': gs.size(),
    'opm_base_vw': gs[f'op_profit_{BASE_FY}'].sum() / gs[f'revenue_{BASE_FY}'].sum() * 100,
    'opm_end_vw': gs[f'op_profit_{END_FY}'].sum() / gs[f'revenue_{END_FY}'].sum() * 100,
    'opm_base_ew': gs['opm_base'].mean(),
    'opm_end_ew': gs['opm_end'].mean(),
    'opm_base_ew_median': gs['opm_base'].median(),
    'opm_end_ew_median': gs['opm_end'].median(),
})
sector['opm_chg_vw'] = sector['opm_end_vw'] - sector['opm_base_vw']
sector['opm_chg_ew'] = sector['opm_end_ew'] - sector['opm_base_ew']
sector['cumret_vw'] = cum_vw.reindex(sector.index)
sector['cumret_ew'] = cum_ew.reindex(sector.index)
sector = sector.sort_values('cumret_vw', ascending=False).round(2)
sector.index.name = 'sector'
sector.to_csv(f'{OUT}/q5_sector_table.csv', encoding='utf-8-sig')

stock = wide[['sec', 'opm_base', 'opm_end', 'opm_chg', 'cumret']].copy()
stock.insert(0, 'name', names.reindex(stock.index))
stock.index.name = 'code'
stock.round(2).to_csv(f'{OUT}/q5_stock_table.csv', encoding='utf-8-sig')

# ---------- 4. 업종 안: 고마진 vs 저마진 ----------
wide['med'] = gs['opm_base'].transform('median')
wide['opm_grp'] = np.where(wide['opm_base'] >= wide['med'], 'high', 'low')
within = wide.pivot_table(index='sec', columns='opm_grp', values='cumret', aggfunc=['mean', 'size'])
within.columns = [f'{a}_{b}' for a, b in within.columns]
within = within.rename(columns={'mean_high': 'ret_high_opm', 'mean_low': 'ret_low_opm',
                                'size_high': 'n_high', 'size_low': 'n_low'})
within['diff_high_minus_low'] = within['ret_high_opm'] - within['ret_low_opm']
within = within.sort_values('diff_high_minus_low', ascending=False).round(2)
within.index.name = 'sector'
within.to_csv(f'{OUT}/q5_within_sector.csv', encoding='utf-8-sig')

# ---------- 5. '원래 높았던' vs '올라간' 2x2 ----------
def two_by_two(d, lvl, chg, ret, unit):
    d = d.copy()
    d['level'] = np.where(d[lvl] >= d[lvl].median(), '기초 이익률 높음', '기초 이익률 낮음')
    d['change'] = np.where(d[chg] > 0, '이익률 상승', '이익률 하락')
    r = d.groupby(['level', 'change'])[ret].agg(['mean', 'median', 'size']).round(2).reset_index()
    r.insert(0, 'unit', unit)
    return r

g2 = pd.concat([two_by_two(sector, 'opm_base_vw', 'opm_chg_vw', 'cumret_vw', 'sector_vw'),
                two_by_two(sector, 'opm_base_ew', 'opm_chg_ew', 'cumret_ew', 'sector_ew'),
                two_by_two(wide, 'opm_base', 'opm_chg', 'cumret', 'stock')])
g2.to_csv(f'{OUT}/q5_group_2x2.csv', index=False, encoding='utf-8-sig')

# ---------- 6. 요약 ----------
def corr(a, b):
    # Spearman = 순위끼리의 Pearson (scipy 없이)
    return round(float(a.corr(b)), 3), round(float(a.rank().corr(b.rank())), 3)

res = {
    'period': f'{pd.Timestamp(start_date).date()} ~ {END_DATE}',
    'n_sectors': int(len(sector)), 'n_stocks': int(len(wide)),
    'corr_level_vw (pearson, spearman)': corr(sector['opm_base_vw'], sector['cumret_vw']),
    'corr_change_vw': corr(sector['opm_chg_vw'], sector['cumret_vw']),
    'corr_level_ew': corr(sector['opm_base_ew'], sector['cumret_ew']),
    'corr_change_ew': corr(sector['opm_chg_ew'], sector['cumret_ew']),
    'corr_level_stock': corr(wide['opm_base'], wide['cumret']),
    'corr_change_stock': corr(wide['opm_chg'], wide['cumret']),
    'within_sector_high_beats_low': f"{int((within['diff_high_minus_low'] > 0).sum())} / {len(within)}",
    'within_sector_mean_diff': round(float(within['diff_high_minus_low'].mean()), 2),
}
with open(f'{OUT}/q5_summary.txt', 'w', encoding='utf-8') as f:
    for k, v in res.items():
        f.write(f'{k}: {v}\n')
meta_path = 'tables/meta.json'
meta = json.load(open(meta_path, encoding='utf-8')) if os.path.exists(meta_path) else {}
meta.update({f'q5_{k}': v for k, v in res.items()})
json.dump(meta, open(meta_path, 'w', encoding='utf-8'), ensure_ascii=False)

# ---------- 7. 그림 ----------
fig, axes = plt.subplots(1, 3, figsize=(19, 6), dpi=150)

ax = axes[0]
sc = ax.scatter(sector['opm_base_vw'], sector['cumret_vw'], c=sector['opm_chg_vw'], cmap='RdBu_r',
                vmin=-10, vmax=10, s=60, edgecolors='black', linewidths=0.6)
lab = pd.concat([sector.head(5), sector.tail(3)])
for s, r in lab.iterrows():
    ax.annotate(s, (r['opm_base_vw'], r['cumret_vw']), xytext=(4, 4), textcoords='offset points', fontsize=8)
ax.axhline(0, color='gray', lw=0.8, ls='--')
plt.colorbar(sc, ax=ax).set_label(f'영업이익률 개선폭 (%p, FY{BASE_FY}→FY{END_FY})')
ax.set_xlabel(f'기초 영업이익률 (%, FY{BASE_FY}, VW)')
ax.set_ylabel('업종 누적 수익률 (%, 시총가중)')
ax.set_title(f"Q5-A. 기초 이익률 vs 누적 수익률\n(Spearman {res['corr_level_vw (pearson, spearman)'][1]})", fontweight='bold')
ax.grid(alpha=0.3)

ax = axes[1]
ax.scatter(sector['opm_chg_vw'], sector['cumret_vw'], color='#1f4e78', s=50, edgecolors='black', linewidths=0.6)
for s, r in lab.iterrows():
    ax.annotate(s, (r['opm_chg_vw'], r['cumret_vw']), xytext=(4, 4), textcoords='offset points', fontsize=8)
ax.axhline(0, color='gray', lw=0.8, ls='--'); ax.axvline(0, color='gray', lw=0.8, ls='--')
ax.set_xlabel(f'영업이익률 개선폭 (%p, FY{BASE_FY}→FY{END_FY}, VW)')
ax.set_ylabel('업종 누적 수익률 (%, 시총가중)')
ax.set_title(f"Q5-B. 이익률 개선폭 vs 누적 수익률\n(Spearman {res['corr_change_vw'][1]})", fontweight='bold')
ax.grid(alpha=0.3)

ax = axes[2]
w = within.sort_values('diff_high_minus_low')
y = np.arange(len(w))
ax.barh(y, w['diff_high_minus_low'], color=np.where(w['diff_high_minus_low'] > 0, '#c00000', '#1f4e78'))
ax.set_yticks(y); ax.set_yticklabels(w.index, fontsize=7)
ax.axvline(0, color='black', lw=0.8)
ax.set_xlabel('고마진 − 저마진 종목 평균 누적 수익률 (%p)')
ax.set_title(f"Q5-C. 업종 안: 고마진이 더 오른 업종 {res['within_sector_high_beats_low']}", fontweight='bold')
ax.grid(axis='x', alpha=0.3)

plt.tight_layout()
plt.savefig(f'{FIG}/q5_opm_vs_return.png', bbox_inches='tight')
plt.close()

for k, v in res.items():
    print(f'{k}: {v}')
print('Q5 완료: tables/financial/q5_*.csv, q5_summary.txt, figures/financial/q5_opm_vs_return.png')
