"""재무제표 질문 3. 추정치는 업종 안 어느 종목에서 가장 많이 빗나갔는가

    (a) 종목별 추정 오차 분포
    (b) 같은 분기의 추정치가 발표 전 몇 달 동안 어떻게 수정됐는가
    (c) 빗나간 방향이 한쪽으로 쏠리는가

저장소 루트에서 실행 (학교 서버):
    python3 sector/q3_estimate_error.py --fund ~/fundamentals_events.csv

입력
  - ~/fundamentals_events.csv         financial_statements/extract_fundamentals.py 결과 (기업실적분석 표가 바뀐 날만 저장)
  - sector/sector_codes.csv           업종 종목 98개
  - tables/sector/q1_stock_table.csv  시작 시가총액 (대형·소형 나누기)
  - sector/pcb_codes.csv              그림에서 강조할 PCB 종목
  - sector/report_q3_forecasts.csv    보고서에 실린 분기 영업이익 전망 (보고서와 비교)

출력
  - tables/sector/q3_events.csv         종목 × 분기: 마지막 추정치, 확정치, 오차, 처음 추정치와 그 날짜
  - tables/sector/q3_stocks.csv         종목별 오차 요약과 순위 (추정이 있는 분기 4개 이상)
  - tables/sector/q3_revision.csv       발표 몇 달 전 추정치의 오차 (수정 경로)
  - tables/sector/q3_bias.csv           방향 쏠림: 전체·분기·4분기·대형/소형별 못 미친 비율과 부호 검정
  - tables/sector/q3_report_check.csv   보고서 전망 vs 같은 날 표의 추정치 vs 확정치
  - tables/sector/q3_summary.json
  - figures/sector/q3_estimate_error.png

정의 (추천값, 이유는 README)
  이벤트          : 질문 2와 같다. 분기 영업이익이 확정치로 처음 나타난 날 = 발표일. 그 전에 추정치(E)가 하나라도 있었던 분기만.
                    2025년 중반부터 '(E)'가 '&#40;E&#41;' 로 저장된 행은 추정치로 바로잡는다. 분기 말 후 120일 넘게 지나 나타난 옛 분기는 뺀다.
  추정치          : 표가 바뀐 날만 저장돼 있으므로, 어떤 날의 추정치 = 그 날 이전 마지막으로 저장된 값.
  추정 오차 (기본) : (확정 영업이익 − 마지막 추정 영업이익) ÷ 추정 매출액 × 100  (매출액 대비 %p, 곧 '영업이익률 오차').
                    영업이익으로 나누면 추정치가 0에 가까운 적자 전환·흑자 전환 분기에서 오차가 수천 %가 돼 종목 비교가 깨진다.
                    매출액으로 나누면 회사 크기를 맞추면서 0 근처 문제를 피한다. 영업이익 대비 % 오차는 민감도로 낸다.
  가장 많이 빗나간 : 종목별 |오차| 의 중앙값. 추정이 있는 분기가 4개 이상인 종목만 순위를 낸다 (분기 1~2개는 한 번의 우연이다).
  수정 경로       : 발표 1~6개월(30일 단위) 전 날의 추정치로 같은 오차를 다시 잰다. 이벤트마다 그 날 추정치가 있을 때만.
  방향 쏠림       : 확정치가 추정치보다 작았던(못 미친) 비율. 쏠림이 없다면 50%. p 값은 부호 검정(이항분포, 양측).
                    평균 오차의 p 값은 오차의 부호를 무작위로 뒤집는 순열검정 20,000 회.
"""
import argparse
import html
import json
import math
import os
import re

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import matplotlib.font_manager as fm
import numpy as np
import pandas as pd

from sector_io import default, read_table

p = argparse.ArgumentParser()
p.add_argument('--fund', default=default('fund'))
p.add_argument('--codes', default='sector/sector_codes.csv')
p.add_argument('--q1', default='tables/sector/q1_stock_table.csv')
p.add_argument('--pcb', default='sector/pcb_codes.csv')
p.add_argument('--report', default='sector/report_q3_forecasts.csv')
p.add_argument('--start', default='2024-04-15')
p.add_argument('--end-archive', default='2026-09-02')
p.add_argument('--max-lag', type=int, default=120)
p.add_argument('--min-q', type=int, default=4, help='종목 순위를 낼 최소 분기 수')
p.add_argument('--n-perm', type=int, default=20000)
p.add_argument('--out', default='tables/sector')
p.add_argument('--fig', default='figures/sector')
p.add_argument('--font', default=None)
a = p.parse_args()
os.makedirs(a.out, exist_ok=True)
os.makedirs(a.fig, exist_ok=True)
rng = np.random.default_rng(0)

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
# 1. 실적 표: 추정치 이력과 확정치
# =====================================================================
codes = pd.read_csv(a.codes, dtype={'code': str}, encoding='utf-8-sig')
codes['code'] = codes['code'].str.zfill(6)
names = codes.set_index('code')['name']

fund = pd.read_csv(a.fund, usecols=['Date', 'Code', 'PeriodType', 'FiscalPeriod', 'IsEstimate', 'revenue', 'op_profit'],
                   dtype={'Code': str, 'FiscalPeriod': str})
fund['Code'] = fund['Code'].str.zfill(6)
fund = fund[fund['Code'].isin(names.index)].copy()
# 2025년 중반부터 '(E)' 가 '&#40;E&#41;' 로 저장돼 추출 때 확정치(IsEstimate=0)로 잘못 읽혔다. 여기서 바로잡는다.
fp_ = fund['FiscalPeriod'].astype(str).map(html.unescape)
est_label = fp_.str.contains('(E)', regex=False)
n_label_fixed = int((est_label & (fund['IsEstimate'] == 0)).sum())
fund['IsEstimate'] = np.where(est_label, 1, fund['IsEstimate'])
fund['FiscalPeriod'] = fp_.str.replace('(E)', '', regex=False).str.strip()
fund['Date'] = pd.to_datetime(fund['Date'])
fund = fund[fund['Date'] <= a.end_archive]
first_seen = fund.groupby('Code')['Date'].min()
q = fund[fund['PeriodType'] == 'Q'].sort_values('Date')


def quarter_end(s):
    m = re.match(r'(\d{4})\D?(\d{1,2})', str(s))
    return pd.Timestamp(int(m.group(1)), int(m.group(2)), 1) + pd.offsets.MonthEnd(0) if m else pd.NaT


act = q[q['IsEstimate'] == 0].groupby(['Code', 'FiscalPeriod']).first()[['Date', 'op_profit', 'revenue']].reset_index()
act.columns = ['code', 'period', 'ann_date', 'op_act', 'rev_act']
act = act[act['ann_date'] > act['code'].map(first_seen)]
act['q_end'] = act['period'].map(quarter_end)
act['lag_days'] = (act['ann_date'] - act['q_end']).dt.days
n_old = int((act['lag_days'] > a.max_lag).sum())
act = act[act['lag_days'] <= a.max_lag]

est = q[q['IsEstimate'] == 1][['Code', 'FiscalPeriod', 'Date', 'op_profit', 'revenue']]
est.columns = ['code', 'period', 'date', 'op_est', 'rev_est']
est = est.merge(act[['code', 'period', 'ann_date']], on=['code', 'period'])
est = est[(est['date'] < est['ann_date']) & est['op_est'].notna()].sort_values('date')
# 같은 값이 연달아 저장된 행(표의 다른 칸이 바뀐 날)은 수정이 아니므로 값이 바뀐 날만 남긴다
est = est[est.groupby(['code', 'period'])['op_est'].diff().fillna(1) != 0]

g = est.groupby(['code', 'period'])
hist = g.agg(op_est=('op_est', 'last'), rev_est=('rev_est', 'last'), est_last_date=('date', 'last'),
             op_first=('op_est', 'first'), rev_first=('rev_est', 'first'), est_first_date=('date', 'first'),
             n_revisions=('op_est', 'size')).reset_index()
ev = act.merge(hist, on=['code', 'period'], how='inner')
n_actual = len(act)
ev = ev[ev['rev_est'] > 0].copy()
ev['name'] = ev['code'].map(names)
ev['err'] = (ev['op_act'] - ev['op_est']) / ev['rev_est'] * 100                    # 매출액 대비 %p
ev['abs_err'] = ev['err'].abs()
ev['err_pct'] = np.where(ev['op_est'] != 0, (ev['op_act'] - ev['op_est']) / ev['op_est'].abs() * 100, np.nan)
ev['err_first'] = (ev['op_act'] - ev['op_first']) / ev['rev_first'].where(ev['rev_first'] > 0) * 100
ev['drift'] = (ev['op_est'] - ev['op_first']) / ev['rev_est'] * 100               # 처음 → 마지막 추정 수정폭
ev['horizon_days'] = (ev['ann_date'] - ev['est_first_date']).dt.days
ev['last_rev_days_before'] = (ev['ann_date'] - ev['est_last_date']).dt.days
ev['miss'] = ev['op_act'] < ev['op_est']
ev['is_q4'] = ev['q_end'].dt.month == 12

pcb = pd.read_csv(a.pcb, dtype={'code': str}, encoding='utf-8-sig')
pcb_codes = list(pcb['code'].str.zfill(6))
ev['pcb'] = ev['code'].isin(pcb_codes)
q1 = pd.read_csv(a.q1, dtype={'code': str}, encoding='utf-8-sig')
q1['code'] = q1['code'].str.zfill(6)
mcap = q1.set_index('code')['mcap_start']
ev['mcap_start'] = ev['code'].map(mcap)

out = ev[['code', 'name', 'period', 'ann_date', 'lag_days', 'op_est', 'rev_est', 'op_act', 'rev_act', 'err', 'err_pct', 'miss',
          'op_first', 'est_first_date', 'err_first', 'drift', 'n_revisions', 'horizon_days', 'last_rev_days_before', 'pcb']].copy()
for c in ['err', 'err_pct', 'err_first', 'drift']:
    out[c] = out[c].round(2)
out.sort_values(['code', 'period']).to_csv(f'{a.out}/q3_events.csv', index=False, encoding='utf-8-sig')

# =====================================================================
# 2. 종목별 오차
# =====================================================================
st = ev.groupby('code').agg(name=('name', 'first'), n=('err', 'size'), med_abs_err=('abs_err', 'median'),
                            mean_err=('err', 'mean'), med_err=('err', 'median'), miss_share=('miss', 'mean'),
                            med_abs_err_pct=('err_pct', lambda s: s.abs().median()), max_abs_err=('abs_err', 'max'))
st['pcb'] = st.index.isin(pcb_codes)
st['mcap_start'] = st.index.map(mcap)
rk = st[st['n'] >= a.min_q].sort_values('med_abs_err', ascending=False).copy()
rk['rank'] = np.arange(1, len(rk) + 1)
st = st.join(rk['rank'])
st['miss_share'] = (st['miss_share'] * 100).round(0)
st.round(2).sort_values('med_abs_err', ascending=False).to_csv(f'{a.out}/q3_stocks.csv', index_label='code', encoding='utf-8-sig')
rk_med = float(rk['med_abs_err'].median()) if len(rk) else np.nan
# 순위가 우연인지: 종목 이름표를 섞었을 때 1위 종목의 |오차| 중앙값이 이만큼 클 확률
if len(rk) >= 5:
    sub = ev[ev['code'].isin(rk.index)]
    lab, val = sub['code'].values, sub['abs_err'].values
    obs_top = rk['med_abs_err'].iloc[0]
    sims = np.empty(2000)
    for i in range(2000):
        sims[i] = pd.Series(val).groupby(rng.permutation(lab)).median().max()
    p_top = float((np.sum(sims >= obs_top) + 1) / 2001)
    disp_obs = rk['med_abs_err'].std()
    sims2 = np.empty(2000)
    for i in range(2000):
        sims2[i] = pd.Series(val).groupby(rng.permutation(lab)).median().std()
    p_disp = float((np.sum(sims2 >= disp_obs) + 1) / 2001)
else:
    p_top = p_disp = None

# =====================================================================
# 3. 수정 경로: 발표 m개월 전의 추정치
# =====================================================================
rev_rows = []
for (c, per), h in est.groupby(['code', 'period']):
    e = ev[(ev['code'] == c) & (ev['period'] == per)]
    if e.empty:
        continue
    e = e.iloc[0]
    for m in range(1, 7):
        d = e['ann_date'] - pd.Timedelta(days=30 * m)
        hh = h[h['date'] <= d]
        if hh.empty:
            continue
        v = hh.iloc[-1]
        rev_rows.append(dict(code=c, period=per, months_before=m, op_est_then=v['op_est'],
                             err_then=(e['op_act'] - v['op_est']) / e['rev_est'] * 100, miss_then=e['op_act'] < v['op_est']))
    rev_rows.append(dict(code=c, period=per, months_before=0, op_est_then=e['op_est'], err_then=e['err'], miss_then=e['miss']))
rv = pd.DataFrame(rev_rows)
rv_sum = rv.groupby('months_before').agg(n=('err_then', 'size'), med_err=('err_then', 'median'),
                                         q25=('err_then', lambda s: s.quantile(.25)), q75=('err_then', lambda s: s.quantile(.75)),
                                         med_abs_err=('err_then', lambda s: s.abs().median()), miss_share=('miss_then', 'mean')).reset_index()
rv_sum['miss_share'] = (rv_sum['miss_share'] * 100).round(1)
rv_sum.round(3).to_csv(f'{a.out}/q3_revision.csv', index=False, encoding='utf-8-sig')

# =====================================================================
# 4. 방향 쏠림
# =====================================================================
def binom_p(k, n):
    """양측 부호 검정: 50% 에서 k/n 만큼 떨어질 확률"""
    if n == 0:
        return None
    pk = [math.comb(n, i) * 0.5 ** n for i in range(n + 1)]
    obs = pk[k]
    return round(min(1.0, sum(x for x in pk if x <= obs + 1e-12)), 4)


def signflip_p(x):
    x = np.asarray(x, float)
    if len(x) < 5:
        return None
    obs = abs(x.mean())
    s = rng.choice([-1, 1], size=(a.n_perm, len(x)))
    return round(float((np.sum(np.abs((s * x).mean(axis=1)) >= obs) + 1) / (a.n_perm + 1)), 4)


big_cut = ev['mcap_start'].median()
bias_rows = []
for nm, m in [('전체', ev.index == ev.index), ('1~3분기', ~ev['is_q4']), ('4분기(연간 실적)', ev['is_q4']),
              ('시작 시총 상위 절반', ev['mcap_start'] >= big_cut), ('시작 시총 하위 절반', ev['mcap_start'] < big_cut),
              ('PCB 4종목', ev['pcb'])] + [(f'분기 {per}', ev['period'] == per) for per in sorted(ev['period'].unique())]:
    s = ev[m]
    if len(s) == 0:
        continue
    k = int(s['miss'].sum())
    bias_rows.append(dict(group=nm, n=len(s), miss=k, miss_share=round(k / len(s) * 100, 1), p_sign=binom_p(k, len(s)),
                          mean_err=round(s['err'].mean(), 2), median_err=round(s['err'].median(), 2),
                          p_mean=signflip_p(s['err']) if nm in ('전체', '1~3분기', '4분기(연간 실적)', '시작 시총 상위 절반', '시작 시총 하위 절반', 'PCB 4종목') else None))
bias = pd.DataFrame(bias_rows)
bias.to_csv(f'{a.out}/q3_bias.csv', index=False, encoding='utf-8-sig')

# =====================================================================
# 5. 보고서와 비교
# =====================================================================
rep_rows = []
if os.path.exists(a.report):
    rp = pd.read_csv(a.report, dtype={'code': str, 'period': str}, encoding='utf-8-sig')
    rp['code'] = rp['code'].str.zfill(6)
    for _, r_ in rp.iterrows():
        row = r_.to_dict()
        h = est[(est['code'] == r_['code']) & (est['period'] == r_['period'])]
        e = ev[(ev['code'] == r_['code']) & (ev['period'] == r_['period'])]
        d = pd.Timestamp(r_['published'])
        hh = h[h['date'] < d]
        row['table_est_same_day'] = hh['op_est'].iloc[-1] if len(hh) else None
        if len(e):
            e = e.iloc[0]
            row.update(op_act=e['op_act'], table_est_last=e['op_est'], ann_date=str(e['ann_date'].date()),
                       report_err_pct=round((e['op_act'] - r_['report_op']) / abs(r_['report_op']) * 100, 1),
                       table_same_day_err_pct=round((e['op_act'] - row['table_est_same_day']) / abs(row['table_est_same_day']) * 100, 1) if row['table_est_same_day'] else None,
                       report_closer=bool(abs(e['op_act'] - r_['report_op']) < abs(e['op_act'] - row['table_est_same_day'])) if row['table_est_same_day'] else None)
        rep_rows.append(row)
rep = pd.DataFrame(rep_rows)
rep.to_csv(f'{a.out}/q3_report_check.csv', index=False, encoding='utf-8-sig')

# =====================================================================
# 6. 요약
# =====================================================================
b0 = bias.set_index('group')
summary = {
    'n_actual_quarters': n_actual, 'n_events_with_estimate': len(ev), 'n_stocks_with_estimate': int(ev['code'].nunique()),
    'n_stocks_ranked': len(rk), 'estimate_label_rows_fixed': n_label_fixed, 'old_periods_dropped': n_old,
    'err_median_abs': round(float(ev['abs_err'].median()), 2), 'err_p90_abs': round(float(ev['abs_err'].quantile(.9)), 2),
    'top10': rk.head(10)[['name', 'n', 'med_abs_err', 'med_err', 'miss_share']].round(2).assign(miss_share=lambda d: (d['miss_share'] * 100).round(0)).to_dict('records'),
    'ranked_median_of_med_abs_err': round(rk_med, 2),
    'p_top_stock_vs_shuffle': p_top, 'p_dispersion_vs_shuffle': p_disp,
    'pcb': st[st['pcb']][['name', 'n', 'med_abs_err', 'med_err', 'miss_share', 'rank']].round(2).to_dict('records'),
    'bias': bias[bias['group'].isin(['전체', '1~3분기', '4분기(연간 실적)', '시작 시총 상위 절반', '시작 시총 하위 절반', 'PCB 4종목'])].to_dict('records'),
    'revision': rv_sum.round(2).to_dict('records'),
    'drift_median': round(float(ev['drift'].median()), 2), 'drift_share_down': round(float((ev['drift'] < 0).mean()) * 100, 1),
    'n_revisions_median': float(ev['n_revisions'].median()), 'horizon_days_median': float(ev['horizon_days'].median()),
    'last_rev_days_before_median': float(ev['last_rev_days_before'].median()),
    'corr_size_abs_err': round(float(st.loc[rk.index, 'mcap_start'].rank().corr(rk['med_abs_err'].rank())), 2) if len(rk) >= 5 else None,
    'report_check': rep.to_dict('records'),
}
with open(f'{a.out}/q3_summary.json', 'w', encoding='utf-8') as f:
    json.dump(summary, f, ensure_ascii=False, indent=2, default=lambda o: o.item() if hasattr(o, 'item') else str(o))

# =====================================================================
# 7. 그림
# =====================================================================
GREY, BLUE, RED, INK, SUB, LG, ORANGE = '#B0B8C1', '#3182F6', '#F04452', '#191F28', '#6B7684', '#E5E8EB', '#FF9500'
COLORS = {'007810': '#3182F6', '353200': '#F04452', '222800': '#00B386', '090460': '#FF9500'}
CLIP = 15
fig = plt.figure(figsize=(18, 12.5), dpi=150)
gs = fig.add_gridspec(2, 2, width_ratios=[1.05, 1], hspace=.38, wspace=.28)
axs = [fig.add_subplot(gs[i, j]) for i in range(2) for j in range(2)]
for ax in axs:
    for s_ in ['top', 'right']:
        ax.spines[s_].set_visible(False)

# ① 종목별 오차 분포 (순위 낸 종목, |오차| 중앙값 큰 순)
ax = axs[0]
show = rk.head(20).iloc[::-1]
for i, (c, r_) in enumerate(show.iterrows()):
    v = ev.loc[ev['code'] == c, 'err'].clip(-CLIP, CLIP)
    col = BLUE if r_['pcb'] else GREY
    ax.scatter(v, np.full(len(v), i) + rng.uniform(-.18, .18, len(v)), s=16, color=col, alpha=.75, edgecolor='white', lw=.3)
    ax.scatter([r_['med_err']], [i], marker='|', s=180, color=INK, lw=2)
ax.set_yticks(range(len(show)))
ax.set_yticklabels([f"{r_['name']} ({int(r_['rank'])}위, |오차| {r_['med_abs_err']:.1f}%p)" for _, r_ in show.iterrows()], fontsize=8.5)
for t, (_, r_) in zip(ax.get_yticklabels(), show.iterrows()):
    t.set_color(BLUE if r_['pcb'] else INK)
ax.axvline(0, color=INK, lw=.8)
ax.set_xlim(-CLIP - 1, CLIP + 1)
ax.set_xlabel(f'추정 오차 = (확정 - 추정 영업이익) ÷ 추정 매출액 (%p, ±{CLIP}에서 자름)')
ax.set_title(f'① 종목별 추정 오차 (|오차| 중앙값 상위 {len(show)}개, 분기 {a.min_q}개 이상)', loc='left', fontsize=13, fontweight='bold', color=INK, pad=20)
ax.text(0, 1.01, f"점 = 분기 하나, 막대 = 중앙값 · 순위 낸 종목 {len(rk)}개의 |오차| 중앙값 {rk_med:.1f}%p · 파란색 = PCB", transform=ax.transAxes, fontsize=9, color=SUB)

# ② 수정 경로
ax = axs[1]
r2 = rv_sum.sort_values('months_before', ascending=False)
x = -r2['months_before'].values
ax.fill_between(x, r2['q25'], r2['q75'], color=BLUE, alpha=.15, lw=0, label='가운데 50%')
ax.plot(x, r2['med_err'], color=BLUE, lw=2.2, marker='o', label='오차 중앙값')
for xi, (_, r_) in zip(x, r2.iterrows()):
    ax.annotate(f"못 미침 {r_['miss_share']:.0f}%\nn={int(r_['n'])}", (xi, r_['q25']), xytext=(0, -8), textcoords='offset points',
                ha='center', va='top', fontsize=8, color=SUB)
ax.axhline(0, color=INK, lw=.8)
ax.set_xticks(x)
ax.set_xticklabels([f'{-v}개월 전' if v else '마지막\n추정치' for v in x])
ax.set_ylabel('그때의 추정치로 잰 오차 (%p, 0보다 작으면 추정이 높았음)')
ax.legend(loc='lower right', fontsize=9, frameon=False)
ax.set_title('② 발표가 가까워지며 추정치는 어떻게 수정됐나', loc='left', fontsize=13, fontweight='bold', color=INK, pad=20)
ax.text(0, 1.01, f"처음 → 마지막 추정 수정폭 중앙값 {summary['drift_median']:+.2f}%p · 내려간 비율 {summary['drift_share_down']}%",
        transform=ax.transAxes, fontsize=9, color=SUB)

# ③ 방향: 오차 분포
ax = axs[2]
bins = np.linspace(-CLIP, CLIP, 31)
ax.hist(ev.loc[~ev['is_q4'], 'err'].clip(-CLIP, CLIP), bins=bins, color=BLUE, alpha=.7, label=f"1~3분기 (못 미침 {b0.loc['1~3분기', 'miss_share']:.0f}%)")
if '4분기(연간 실적)' in b0.index:
    ax.hist(ev.loc[ev['is_q4'], 'err'].clip(-CLIP, CLIP), bins=bins, color=ORANGE, alpha=.6, label=f"4분기 (못 미침 {b0.loc['4분기(연간 실적)', 'miss_share']:.0f}%)")
ax.axvline(0, color=INK, lw=1)
ax.set_xlabel(f'추정 오차 (%p, ±{CLIP}에서 자름) · 왼쪽 = 확정치가 추정보다 낮음')
ax.set_ylabel('분기 수')
ax.legend(loc='upper left', fontsize=9, frameon=False)
ax.set_title('③ 빗나간 방향은 한쪽으로 쏠리는가', loc='left', fontsize=13, fontweight='bold', color=INK, pad=20)
ax.text(0, 1.01, f"전체 {b0.loc['전체', 'n']}개 중 못 미침 {b0.loc['전체', 'miss_share']:.0f}% (부호 검정 p={b0.loc['전체', 'p_sign']}) · "
        f"평균 오차 {b0.loc['전체', 'mean_err']:+.2f}%p (p={b0.loc['전체', 'p_mean']})", transform=ax.transAxes, fontsize=9, color=SUB)

# ④ PCB 종목: 보고서가 말한 분기의 추정치 경로
ax = axs[3]
seen_codes = set()                     # 같은 종목의 두 번째 분기는 점선
for _, r_ in (rep.drop_duplicates(['code', 'period']) if len(rep) else rep).iterrows():
    h = est[(est['code'] == r_['code']) & (est['period'] == r_['period'])]
    e = ev[(ev['code'] == r_['code']) & (ev['period'] == r_['period'])]
    if h.empty or e.empty:
        continue
    e = e.iloc[0]
    col = COLORS.get(r_['code'], GREY)
    ls = '--' if r_['code'] in seen_codes else '-'
    seen_codes.add(r_['code'])
    xs = list(h['date']) + [e['ann_date']]
    ys = list(h['op_est'] / e['op_act'] * 100) + [h['op_est'].iloc[-1] / e['op_act'] * 100]
    per = str(r_['period'])
    qlabel = f"{per[:4]}년 {int(per[5:7]) // 3}분기"
    reps = rep[(rep['code'] == r_['code']) & (rep['period'] == r_['period'])].sort_values('published')
    by = ' · '.join(f"{b_['broker'].replace('증권', '')} {pd.Timestamp(b_['published']):%-m/%-d}" for _, b_ in reps.iterrows())
    ax.step(xs, ys, where='post', color=col, lw=1.8, ls=ls,
            label=f"{r_['name']} {qlabel} (보고서 {by} · 확정 {e['op_act']:,.0f}억, 표 {e['ann_date']:%-m/%-d})")
    ax.scatter([e['ann_date']], [100], color=col, s=40, marker='D', zorder=4)
    for _, b_ in rep[(rep['code'] == r_['code']) & (rep['period'] == r_['period'])].iterrows():
        ax.scatter([pd.Timestamp(b_['published'])], [b_['report_op'] / e['op_act'] * 100], color=col, s=80, marker='*', edgecolor=INK, lw=.5, zorder=5)
        ax.annotate(b_['broker'].replace('증권', ''), (pd.Timestamp(b_['published']), b_['report_op'] / e['op_act'] * 100),
                    xytext=(4, 4), textcoords='offset points', fontsize=7.5, color=col)
ax.axhline(100, color=INK, lw=.8)
ax.set_ylabel('추정치 ÷ 확정치 (%, 100 = 맞힘)')
ax.xaxis.set_major_locator(mdates.MonthLocator())
ax.xaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: (lambda d: f'{d:%Y}년\n{d.month}월' if d.month in (1, 12) and (d.month == 1 or v == ax.get_xticks()[0]) else f'{d.month}월')(mdates.num2date(v))))
lo_, hi_ = ax.get_ylim()
ax.set_ylim(max(lo_, -100), min(hi_, 400))
lo_, hi_ = ax.get_ylim()
ax.set_ylim(lo_, hi_ + (hi_ - lo_) * .35)   # 범례가 선을 가리지 않도록 위쪽 여백
ax.legend(loc='upper left', fontsize=8, frameon=False)
ax.set_title('④ 보고서가 말한 분기: 표의 추정치(선)와 보고서 전망(★)', loc='left', fontsize=13, fontweight='bold', color=INK, pad=20)
ax.text(0, 1.01, '◆ = 실적 표가 확정치로 바뀐 날 · 계단 = 그날까지 표에 있던 추정치', transform=ax.transAxes, fontsize=9, color=SUB)

fig.text(.01, .02, f"전자장비와기기 보통주 · 실적 표 = 교수 아카이브 기업실적분석 표 ({a.start} ~ {a.end_archive}) · 분기 영업이익 · "
         f"추정치가 있던 분기 {len(ev)}개 ({ev['code'].nunique()}종목)", fontsize=9, color=SUB)
fig.savefig(f'{a.fig}/q3_estimate_error.png', bbox_inches='tight', facecolor='white')
print(json.dumps({k: v for k, v in summary.items() if k not in ('report_check',)}, ensure_ascii=False, indent=1, default=str))
print(bias.to_string(index=False))
print(rep.to_string(index=False))
