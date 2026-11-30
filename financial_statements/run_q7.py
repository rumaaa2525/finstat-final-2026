"""Q7. 추정치는 어느 업종에서 가장 많이 빗나갔는가

저장소 루트에서 실행:
    python financial_statements/run_q7.py [fundamentals_events.csv 경로]

입력
  - data_processed/clean_q.pkl        (data_prep/run_q12.py 결과: 보통주와 종료일 기준 업종)
  - ~/fundamentals_events.csv          (extract_fundamentals.py 결과, 인자로 경로 변경 가능)

출력 (표: tables/financial/, 그림: figures/financial/)
  - q7_events.csv          이벤트(종목×분기)별 확정치, 직전 추정치, 추정 오차, 발표 0~6개월 전 추정치
  - q7_sector_error.csv    업종별 오차 크기·분포·방향(쏠림) 통계
  - q7_revision_path.csv   발표 h개월 전 추정치의 오차 경로 (전체·업종별)
  - q7_summary.txt         요약 수치
  - q7_estimate_error.png  그림 3패널

정의
  실적 발표일      : Q6 과 같다. 분기(Q) 영업이익이 추정치에서 확정치로 처음 나타난 표 관측일
                     (종목의 첫 관측일과 같은 날은 제외).
  추정 오차        : (확정 영업이익 − 발표 직전 마지막 추정치) / |추정치| × 100 (%). 양수 = 실적이 추정을 넘음.
                     비교용: (확정 − 추정) / 확정 매출액 × 100 (%p, 영업이익률 단위). 추정치가 0 근처일 때 폭주하지 않는다.
  업종 오차 크기   : 업종 안 |추정 오차| 의 중앙값 (기본), 비교용으로 매출액 기준 |오차| 의 평균.
  방향 쏠림        : 업종 안에서 확정치가 추정치보다 낮았던(추정이 낙관적이었던) 비율과
                     50% 대비 z 값 = (비율 − 0.5) / sqrt(0.25 / n). |z| ≥ 1.96 이면 한쪽으로 쏠렸다고 본다.
  추정치 수정 경로 : 발표일 h개월(h×30일) 전 시점에 표에 있던 같은 분기 추정치로 계산한 오차 (h = 0~6).
                     h 가 커질수록 오차가 어떻게 줄어드는지(수정 방향)를 본다.
  제외             : 추정치가 없거나 0인 이벤트, 비보통주, 이벤트가 MIN_EVENTS 개 미만인 업종.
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

H_MAX = 6
MIN_EVENTS = 30
CLIP = 100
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

# ---------- 1. 유니버스(보통주·업종) ----------
df = pd.read_pickle('data_processed/clean_q.pkl')
names = df.groupby('code')['name'].last()
secs = df.groupby('code')['sec'].last()

# ---------- 2. 발표일·확정치·직전 추정치 (Q6 과 같은 기준) ----------
fund = pd.read_csv(FUND_CSV, usecols=['Date', 'Code', 'PeriodType', 'FiscalPeriod', 'IsEstimate', 'revenue', 'op_profit'],
                   dtype={'Code': str, 'FiscalPeriod': str})
fund['Code'] = fund['Code'].str.zfill(6)
fund['Date'] = pd.to_datetime(fund['Date'])
first_seen = fund.groupby('Code')['Date'].min()
q = fund[(fund['PeriodType'] == 'Q') & fund['Code'].isin(secs.index)].sort_values('Date')

act = q[q['IsEstimate'] == 0].groupby(['Code', 'FiscalPeriod']).first()[['Date', 'op_profit', 'revenue']]
act.columns = ['ann_date', 'op_act', 'rev_act']
act = act.reset_index()
act = act[act['ann_date'] > act['Code'].map(first_seen)]

est = q[q['IsEstimate'] == 1][['Code', 'FiscalPeriod', 'Date', 'op_profit']].dropna(subset=['op_profit'])
est = est.merge(act[['Code', 'FiscalPeriod', 'ann_date']], on=['Code', 'FiscalPeriod'])
est = est[est['Date'] < est['ann_date']].sort_values('Date')

# 발표 h개월 전 시점의 추정치: 그 시점 이전 마지막 추정치 (표는 바뀐 날만 저장되므로 그 값이 유지된 것으로 본다)
tg = act[['Code', 'FiscalPeriod', 'ann_date']].loc[act.index.repeat(H_MAX + 1)].copy()
tg['h'] = np.tile(np.arange(H_MAX + 1), len(act))
tg['target'] = tg['ann_date'] - pd.to_timedelta(tg['h'] * 30, unit='D') - pd.Timedelta(seconds=1)
tg = tg.sort_values('target')
tg = pd.merge_asof(tg, est[['Code', 'FiscalPeriod', 'Date', 'op_profit']].rename(columns={'op_profit': 'est_h'}),
                   left_on='target', right_on='Date', by=['Code', 'FiscalPeriod'], direction='backward')
est_h = tg.pivot_table(index=['Code', 'FiscalPeriod'], columns='h', values='est_h', aggfunc='first')
est_h.columns = [f'est_m{h}' for h in est_h.columns]

ev = act.merge(est_h, left_on=['Code', 'FiscalPeriod'], right_index=True, how='left').rename(columns={'Code': 'code'})
ev = ev[ev['est_m0'].notna() & (ev['est_m0'] != 0) & ev['op_act'].notna()].copy()
ev['op_est'] = ev['est_m0']
ev['sector'] = ev['code'].map(secs)
ev['err_pct'] = (ev['op_act'] - ev['op_est']) / ev['op_est'].abs() * 100
ev['abs_err_pct'] = ev['err_pct'].abs()
ev['err_rev_pctp'] = np.where(ev['rev_act'] > 0, (ev['op_act'] - ev['op_est']) / ev['rev_act'] * 100, np.nan)
for h in range(H_MAX + 1):
    c = f'est_m{h}'
    if c in ev:
        ev[f'err_m{h}'] = np.where(ev[c].notna() & (ev[c] != 0), (ev['op_act'] - ev[c]) / ev[c].abs() * 100, np.nan)

cols = ['code', 'sector', 'FiscalPeriod', 'ann_date', 'op_est', 'op_act', 'rev_act', 'err_pct', 'abs_err_pct',
        'err_rev_pctp'] + [c for c in ev.columns if c.startswith('est_m')]
out = ev[cols].copy()
out.insert(1, 'name', out['code'].map(names))
num = out.select_dtypes('number').columns
out[num] = out[num].round(3)
out.to_csv(f'{OUT}/q7_events.csv', index=False, encoding='utf-8-sig')

# ---------- 3. 업종별 오차 크기·분포·방향 ----------
n_by = ev.groupby('sector').size()
keep = n_by[n_by >= MIN_EVENTS].index
evk = ev[ev['sector'].isin(keep)]
gs = evk.groupby('sector')
sector = pd.DataFrame({
    'n_events': gs.size(),
    'n_stocks': gs['code'].nunique(),
    'median_abs_err_pct': gs['abs_err_pct'].median(),
    'mean_abs_err_rev_pctp': gs['err_rev_pctp'].apply(lambda s: s.abs().mean()),
    'median_err_pct': gs['err_pct'].median(),
    'p25_err_pct': gs['err_pct'].quantile(0.25),
    'p75_err_pct': gs['err_pct'].quantile(0.75),
    'share_optimistic': gs['err_pct'].apply(lambda s: (s < 0).mean()),
})
sector['z_optimistic'] = (sector['share_optimistic'] - 0.5) / np.sqrt(0.25 / sector['n_events'])
sector['bias'] = np.select([sector['z_optimistic'] >= 1.96, sector['z_optimistic'] <= -1.96],
                           ['낙관(실적<추정)', '보수(실적>추정)'], '쏠림 없음')
sector = sector.sort_values('median_abs_err_pct', ascending=False)
sector['share_optimistic'] = sector['share_optimistic'] * 100
sector = sector.round(2)
sector.index.name = 'sector'
sector.to_csv(f'{OUT}/q7_sector_error.csv', encoding='utf-8-sig')

# ---------- 4. 추정치 수정 경로 ----------
err_cols = [f'err_m{h}' for h in range(H_MAX + 1) if f'err_m{h}' in ev]
rows = []
for grp, d in [('전체', ev)] + list(evk.groupby('sector')):
    for h, c in enumerate(err_cols):
        s = d[c].dropna()
        if len(s) == 0:
            continue
        rows.append((grp, h, len(s), round(s.median(), 2), round(s.abs().median(), 2), round((s < 0).mean() * 100, 2)))
path = pd.DataFrame(rows, columns=['group', 'months_before', 'n_events', 'median_err_pct', 'median_abs_err_pct',
                                   'share_optimistic_pct'])
path.to_csv(f'{OUT}/q7_revision_path.csv', index=False, encoding='utf-8-sig')

# 같은 이벤트에서 3개월 전 → 직전 추정치가 내려갔는가(하향 수정 비율)
if 'est_m3' in ev:
    both = ev.dropna(subset=['est_m3'])
    down_share = float((both['est_m0'] < both['est_m3']).mean() * 100) if len(both) else None
    up_share = float((both['est_m0'] > both['est_m3']).mean() * 100) if len(both) else None
else:
    down_share = up_share = None

# ---------- 5. 요약 ----------
allp = path[path['group'] == '전체'].set_index('months_before')
res = {
    'n_events': int(len(ev)), 'n_sectors': int(len(sector)),
    'overall_median_abs_err_pct': round(float(ev['abs_err_pct'].median()), 2),
    'overall_median_err_pct': round(float(ev['err_pct'].median()), 2),
    'overall_share_optimistic_pct': round(float((ev['err_pct'] < 0).mean() * 100), 2),
    'top5_most_missed_sectors': list(sector.head(5).index),
    'top5_median_abs_err_pct': [float(x) for x in sector.head(5)['median_abs_err_pct']],
    'sectors_optimistic_bias': int((sector['bias'] == '낙관(실적<추정)').sum()),
    'sectors_conservative_bias': int((sector['bias'] == '보수(실적>추정)').sum()),
    'median_abs_err_by_months_before': {int(k): float(v) for k, v in allp['median_abs_err_pct'].items()},
    'share_revised_down_3m_to_0m_pct': None if down_share is None else round(down_share, 2),
    'share_revised_up_3m_to_0m_pct': None if up_share is None else round(up_share, 2),
}
with open(f'{OUT}/q7_summary.txt', 'w', encoding='utf-8') as f:
    for k, v in res.items():
        f.write(f'{k}: {v}\n')
meta_path = 'tables/meta.json'
meta = json.load(open(meta_path, encoding='utf-8')) if os.path.exists(meta_path) else {}
meta.update({f'q7_{k}': v for k, v in res.items()})
json.dump(meta, open(meta_path, 'w', encoding='utf-8'), ensure_ascii=False)

# ---------- 6. 그림 ----------
fig, axes = plt.subplots(1, 3, figsize=(20, 7), dpi=150, gridspec_kw={'width_ratios': [1.3, 1, 1]})

ax = axes[0]
order = list(sector.index[:15])[::-1]
data = [evk.loc[evk['sector'] == s, 'err_pct'].clip(-CLIP, CLIP).values for s in order]
try:  # matplotlib 3.10+
    ax.boxplot(data, orientation='horizontal', showfliers=False, widths=0.6)
except TypeError:
    ax.boxplot(data, vert=False, showfliers=False, widths=0.6)
ax.set_yticks(range(1, len(order) + 1)); ax.set_yticklabels(order, fontsize=8)
ax.axvline(0, color='gray', lw=0.8, ls='--')
ax.set_xlabel(f'추정 오차 (%, ±{CLIP}%에서 자름)')
ax.set_title('Q7-A. |오차| 중앙값 상위 15개 업종의 오차 분포', fontweight='bold')
ax.grid(axis='x', alpha=0.3)

ax = axes[1]
ax.plot(allp.index, allp['median_abs_err_pct'], color='black', lw=2.2, marker='o', label='전체')
for s, c in zip(sector.index[:3], ['#c00000', '#ed7d31', '#7f6000']):
    p = path[path['group'] == s]
    ax.plot(p['months_before'], p['median_abs_err_pct'], color=c, lw=1.5, marker='o', ms=3, label=s)
ax.invert_xaxis()
ax.set_xlabel('발표 몇 개월 전 추정치인가 (h)')
ax.set_ylabel('|추정 오차| 중앙값 (%)')
ax.set_title('Q7-B. 발표가 다가올수록 추정치가 맞아지는가', fontweight='bold')
ax.legend(fontsize=8); ax.grid(alpha=0.3)

ax = axes[2]
sb = sector.sort_values('share_optimistic')
colr = np.select([sb['z_optimistic'] >= 1.96, sb['z_optimistic'] <= -1.96], ['#c00000', '#1f4e78'], '#bbbbbb')
ax.barh(range(len(sb)), sb['share_optimistic'], color=colr)
ax.set_yticks(range(len(sb))); ax.set_yticklabels(sb.index, fontsize=6)
ax.axvline(50, color='black', lw=0.8)
ax.set_xlabel('추정이 낙관적이었던 비율 (%, 실적 < 추정)')
ax.set_title('Q7-C. 빗나간 방향 (빨강: 낙관 쏠림, 파랑: 보수 쏠림)', fontweight='bold')
ax.grid(axis='x', alpha=0.3)

plt.tight_layout()
plt.savefig(f'{FIG}/q7_estimate_error.png', bbox_inches='tight')
plt.close()

for k, v in res.items():
    print(f'{k}: {v}')
print('Q7 완료: tables/financial/q7_*.csv, q7_summary.txt, figures/financial/q7_estimate_error.png')
