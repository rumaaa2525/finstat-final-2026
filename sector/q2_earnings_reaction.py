"""재무제표 질문 2. 실적 발표 뒤 주가는 며칠 만에 반응을 끝내는가

    (a) 업종 안 종목의 실적 표가 바뀐 날 찾기
    (b) 발표 전후 10일 누적 수익률
    (c) 영업이익이 추정치를 넘긴 경우와 못 미친 경우의 차이

저장소 루트에서 실행 (먼저 sector/link_prices.py, 학교 서버):
    python3 sector/q2_earnings_reaction.py --fund ~/fundamentals_events.csv

입력
  - data_processed/sector_prices.pkl  sector/link_prices.py 결과: 업종 종목 일별 종가 (~9/2 아카이브, 9/3~ API 공식 종가)
  - ~/fundamentals_events.csv         financial_statements/extract_fundamentals.py 결과 (기업실적분석 표가 바뀐 날만 저장)
  - data/sector/naver_index.csv       코스피 지수 (민감도: 시장 조정)
  - sector/pcb_codes.csv              그림에서 강조할 PCB 종목
  - sector/report_q2_checks.csv       보고서가 말한 분기 영업이익 (보고서와 비교)

출력
  - tables/sector/q2_events.csv         이벤트(종목 × 분기): 표가 바뀐 날, 분기 말부터 걸린 날, 추정·확정 영업이익, 어닝 서프라이즈, 전후 CAR
  - tables/sector/q2_car_by_day.csv     상대 거래일(t=-10~+10)별 평균 AR, t값, CAR, 95% 구간 (그룹별)
  - tables/sector/q2_sensitivity.csv    정의를 바꿨을 때의 반응 종료일과 beat−miss 차이
  - tables/sector/q2_report_check.csv   보고서의 분기 영업이익 vs 실적 표
  - tables/sector/q2_summary.json
  - figures/sector/q2_earnings_reaction.png

정의 (추천값, 이유는 README)
  실적 발표일   : 분기 값(PeriodType=Q)이 확정치(IsEstimate=0)로 처음 나타난 표의 저장일 (1차 run_q6.py 와 같다).
                  종목이 처음 관측된 날 이미 확정치였던 분기는 뺀다. t=0 = 그날 또는 그 뒤 첫 거래일.
  분기 말부터 걸린 날 : 발표일 − 분기 마지막 날 (달력 일). 표가 실제 공시보다 늦게 바뀌는지 보려고 함께 낸다.
  비정상 수익률 : AR = 종목 하루 수익률 − 같은 날 업종 동일 가중 평균(그 종목 제외).
                  업종 전체의 움직임을 빼고 남은 '그 종목만의 반응'. 민감도: 코스피 조정, 원수익률.
  하루 수익률   : 종가 수익률. |하루 수익률| > 30.5% 는 0 (질문 1과 같다). 공휴일에 저장된 날(업종 80% 이상 0)은 뺀다.
  옛 분기       : 분기 말 후 120일 넘게 지나 확정치로 처음 나타난 분기는 표 구조가 바뀌며 다시 보인 옛 분기라 발표로 보지 않는다.
  창            : t=-10 ~ +10 거래일이 모두 있는 이벤트만. 창 안에 수집이 8일 넘게 빈 곳(2025-05, 07, 10)이 있으면 뺀다.
  CAR           : t=-10 부터 t 까지 평균 AR 의 합. 발표 뒤 반응 = t=0 ~ +10 의 합.
  반응 종료일   : t=0 이후 평균 AR 이 5% 수준에서 0과 다른(|t| ≥ 1.96) 마지막 날 (1차와 같다). 유의한 날이 없으면 0.
  추정치 표시   : 2025년 중반부터 표의 '(E)'가 HTML 코드('&#40;E&#41;')로 저장돼 추출 때 확정치로 읽혔다. 그런 행은 추정치로 바로잡는다.
  어닝 서프라이즈    : (확정 영업이익 − 발표 전 마지막 추정 영업이익) / |추정|. 추정치가 있는 이벤트만. beat > 0, miss < 0.
  beat − miss   : 발표 뒤 CAR(0~+10) 평균의 차이. p 값은 beat/miss 이름표를 섞는 순열검정 20,000 회.
"""
import argparse
import html
import json
import os
import re

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.font_manager as fm
import numpy as np
import pandas as pd

from sector_io import default, read_table

p = argparse.ArgumentParser()
p.add_argument('--prices', default=default('prices'))
p.add_argument('--fund', default=default('fund'))
p.add_argument('--index', default='data/sector/naver_index.csv')
p.add_argument('--pcb', default='sector/pcb_codes.csv')
p.add_argument('--report', default='sector/report_q2_checks.csv')
p.add_argument('--start', default='2024-04-15')
p.add_argument('--end', default='2026-12-03')
p.add_argument('--end-archive', default='2026-09-02')
p.add_argument('--win', type=int, default=10)
p.add_argument('--big', type=float, default=0.10, help='큰 어닝 서프라이즈 기준 (민감도)')
p.add_argument('--gap-days', type=int, default=8, help='창 안에 이보다 긴 달력 공백이 있으면 뺀다')
p.add_argument('--max-lag', type=int, default=120, help='분기 말 후 이보다 늦게 나타난 분기는 발표로 보지 않는다')
p.add_argument('--n-perm', type=int, default=20000)
p.add_argument('--out', default='tables/sector')
p.add_argument('--fig', default='figures/sector')
p.add_argument('--font', default=None)
a = p.parse_args()
os.makedirs(a.out, exist_ok=True)
os.makedirs(a.fig, exist_ok=True)
rng = np.random.default_rng(0)
LIMIT, T_CRIT = 0.305, 1.96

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
# 1. 일별 수익률, AR
# =====================================================================
px = read_table(a.prices)
px['date'] = pd.to_datetime(px['date'])
px['code'] = px['code'].astype(str).str.zfill(6)
px = px[(px['date'] >= a.start) & (px['date'] <= a.end)].sort_values(['code', 'date'])
names = px.groupby('code')['name'].last()

R = px.pivot(index='date', columns='code', values='close').pct_change(fill_method=None)
R.iloc[0] = np.nan
R = R.where(R.abs() <= LIMIT, 0.0).where(R.notna())          # 30.5% 초과는 0, 거래 없음은 NaN
# 공휴일에 저장된 날: 그날 수익률이 있는 종목의 80% 이상이 정확히 0
zero_share = (R == 0).sum(axis=1) / R.notna().sum(axis=1)
holiday = zero_share.index[(zero_share >= 0.8)]
R = R.drop(holiday)
dates = R.index
gap = pd.Series(dates.to_series().diff().dt.days.values, index=dates).fillna(0)   # 직전 저장일과의 달력 간격

n_t = R.notna().sum(axis=1)
s_t = R.sum(axis=1)
others = (s_t.values[:, None] - R.values) / (n_t.values[:, None] - 1)                 # 그 종목을 뺀 업종 평균
AR_sec = R.values - others
AR_sec = pd.DataFrame(AR_sec, index=dates, columns=R.columns).where(R.notna())

ix = pd.read_csv(a.index, encoding='utf-8-sig')
ix['date'] = pd.to_datetime(ix['date'])
kospi = ix[ix['index'] == 'KOSPI'].set_index('date')['close'].sort_index()
k_r = kospi.reindex(kospi.index.union(dates)).ffill().loc[dates].pct_change()
AR_kospi = R.sub(k_r, axis=0)

pos = pd.Series(np.arange(len(dates)), index=dates)

# =====================================================================
# 2. 실적 표가 바뀐 날과 어닝 서프라이즈
# =====================================================================
fund = pd.read_csv(a.fund, usecols=['Date', 'Code', 'PeriodType', 'FiscalPeriod', 'IsEstimate', 'op_profit'],
                   dtype={'Code': str, 'FiscalPeriod': str})
fund['Code'] = fund['Code'].str.zfill(6)
# 2025년 중반부터 표의 '(E)' 가 '&#40;E&#41;' 로 저장돼 추출 때 확정치(IsEstimate=0)로 잘못 읽혔다. 여기서 바로잡는다.
fp_ = fund['FiscalPeriod'].astype(str).map(html.unescape)
est_label = fp_.str.contains('(E)', regex=False)
n_label_fixed = int((est_label & (fund['IsEstimate'] == 0) & fund['Code'].isin(R.columns)).sum())   # 업종 종목만 센다
fund['IsEstimate'] = np.where(est_label, 1, fund['IsEstimate'])
fund['FiscalPeriod'] = fp_.str.replace('(E)', '', regex=False).str.strip()
fund = fund[fund['Code'].isin(R.columns)]
fund['Date'] = pd.to_datetime(fund['Date'])
first_seen = fund.groupby('Code')['Date'].min()
q = fund[fund['PeriodType'] == 'Q'].sort_values('Date')

act = q[q['IsEstimate'] == 0].groupby(['Code', 'FiscalPeriod']).first()[['Date', 'op_profit']]
act.columns = ['ann_date', 'op_act']
act = act.reset_index()
act = act[act['ann_date'] > act['Code'].map(first_seen)]
est = q[q['IsEstimate'] == 1][['Code', 'FiscalPeriod', 'Date', 'op_profit']]
est = est.merge(act[['Code', 'FiscalPeriod', 'ann_date']], on=['Code', 'FiscalPeriod'])
est = est[est['Date'] < est['ann_date']].sort_values('Date')
est_last = est.groupby(['Code', 'FiscalPeriod']).agg(op_est=('op_profit', 'last'), est_date=('Date', 'last'),
                                                     est_first=('op_profit', 'first'))
ev = act.merge(est_last, on=['Code', 'FiscalPeriod'], how='left').rename(columns={'Code': 'code', 'FiscalPeriod': 'period'})


def quarter_end(s):
    m = re.match(r'(\d{4})\D?(\d{1,2})', str(s))
    return pd.Timestamp(int(m.group(1)), int(m.group(2)), 1) + pd.offsets.MonthEnd(0) if m else pd.NaT


ev['q_end'] = ev['period'].map(quarter_end)
ev['lag_days'] = (ev['ann_date'] - ev['q_end']).dt.days
ev['is_q4'] = ev['q_end'].dt.month == 12
ok = ev['op_est'].notna() & (ev['op_est'] != 0) & ev['op_act'].notna()
ev['surprise'] = np.where(ok, (ev['op_act'] - ev['op_est']) / ev['op_est'].abs(), np.nan)
ev['group'] = np.select([ev['surprise'] > 0, ev['surprise'] < 0, ev['surprise'] == 0], ['beat', 'miss', 'inline'], 'no_est')
ev['name'] = ev['code'].map(names)

# t=0
ev = ev[ev['ann_date'] <= dates[-1]].copy()
ev['event_date'] = [dates[dates.searchsorted(d)] if dates.searchsorted(d) < len(dates) else pd.NaT for d in ev['ann_date']]
ev['p0'] = ev['event_date'].map(pos)
n_found = len(ev)


def windows(win, ar):
    """이벤트별 t=-win~+win AR 행렬, 남는 이벤트 목록"""
    ks = np.arange(-win, win + 1)
    rows, keep, why = [], [], {}
    for i, e in ev.iterrows():
        p0 = e['p0']
        if e['lag_days'] > a.max_lag:
            why[i] = f'분기 말 후 {a.max_lag}일 넘게 지나 나타난 옛 분기 (발표가 아님)'
            continue
        if pd.isna(p0) or p0 - win < 1 or p0 + win >= len(dates):
            why[i] = '창이 기간 밖'
            continue
        p0 = int(p0)
        sl = slice(p0 - win, p0 + win + 1)
        if (gap.iloc[p0 - win + 1:p0 + win + 1] > a.gap_days).any():
            why[i] = f'창 안에 {a.gap_days}일 넘는 수집 공백'
            continue
        v = ar[e['code']].iloc[sl].values
        if np.isnan(v).any():
            why[i] = '창 안에 거래 없는 날'
            continue
        rows.append(v)
        keep.append(i)
    return pd.DataFrame(rows, index=keep, columns=ks), why


W, why = windows(a.win, AR_sec)
dropped = pd.Series(why).value_counts().to_dict()
ev_all = ev.copy()
ev_all['excluded'] = ev_all.index.map(lambda i: why.get(i, ''))
ev = ev.loc[W.index].copy()
ev['car_pre'] = W.loc[:, -a.win:-1].sum(axis=1) * 100
ev['ar_0'] = W[0] * 100
ev['car_post'] = W.loc[:, 0:a.win].sum(axis=1) * 100
ev['car_post1'] = W.loc[:, 1:a.win].sum(axis=1) * 100

pcb = pd.read_csv(a.pcb, dtype={'code': str}, encoding='utf-8-sig')
pcb_codes = set(pcb['code'].str.zfill(6))
ev['pcb'] = ev['code'].isin(pcb_codes)

out = ev_all[['code', 'name', 'period', 'ann_date', 'lag_days', 'event_date', 'op_est', 'est_first', 'op_act', 'surprise', 'group', 'excluded']].copy()
out = out.join(ev[['car_pre', 'ar_0', 'car_post', 'car_post1', 'pcb']])
out['surprise'] = (out['surprise'] * 100).round(1)
out[['car_pre', 'ar_0', 'car_post', 'car_post1']] = out[['car_pre', 'ar_0', 'car_post', 'car_post1']].round(2)
out.sort_values(['ann_date', 'code']).to_csv(f'{a.out}/q2_events.csv', index=False, encoding='utf-8-sig')


# =====================================================================
# 3. 상대 거래일별 평균 AR, 반응 종료일
# =====================================================================
def path(Wm):
    n = len(Wm)
    m = Wm.mean()
    se = Wm.std(ddof=1) / np.sqrt(n)
    t = m / se
    car = m.cumsum()
    car_post = m.where(m.index >= 0, 0).cumsum()
    # CAR 의 95% 구간: 이벤트를 다시 뽑는 부트스트랩 2,000 회
    bs = np.array([Wm.values[rng.integers(0, n, n)].mean(axis=0).cumsum() for _ in range(2000)])
    sig = [k for k in Wm.columns if k >= 0 and abs(t[k]) >= T_CRIT]
    return dict(n=n, m=m, t=t, car=car, car_post=car_post, lo=np.percentile(bs, 2.5, axis=0), hi=np.percentile(bs, 97.5, axis=0),
                end=int(max(sig)) if sig else 0)


def groups_of(e):
    return {'all': e.index, 'beat': e.index[e['group'] == 'beat'], 'miss': e.index[e['group'] == 'miss'],
            'no_est': e.index[e['group'] == 'no_est'],
            'big_beat': e.index[e['surprise'] >= a.big], 'big_miss': e.index[e['surprise'] <= -a.big]}


G = groups_of(ev)
res, rows = {}, []
for gname, idx in G.items():
    if len(idx) < 5:
        continue
    r_ = path(W.loc[idx])
    res[gname] = r_
    for j, k in enumerate(W.columns):
        rows.append(dict(group=gname, k=int(k), n_events=r_['n'], mean_ar_pct=round(r_['m'][k] * 100, 3), t_stat=round(r_['t'][k], 2),
                         car_pct=round(r_['car'][k] * 100, 3), car_lo_pct=round(r_['lo'][j] * 100, 3), car_hi_pct=round(r_['hi'][j] * 100, 3),
                         car_from_t0_pct=round(r_['car_post'][k] * 100, 3) if k >= 0 else np.nan))
cbd = pd.DataFrame(rows)
cbd.to_csv(f'{a.out}/q2_car_by_day.csv', index=False, encoding='utf-8-sig')


def perm_diff(x, y):
    x, y = np.asarray(x, float), np.asarray(y, float)
    if len(x) < 5 or len(y) < 5:
        return None, None
    obs = x.mean() - y.mean()
    allv = np.r_[x, y]
    n = len(x)
    sims = np.empty(a.n_perm)
    for i in range(a.n_perm):
        rng.shuffle(allv)
        sims[i] = allv[:n].mean() - allv[n:].mean()
    return round(float(obs), 2), round(float((np.sum(np.abs(sims) >= abs(obs)) + 1) / (a.n_perm + 1)), 4)


b, m_ = ev[ev['group'] == 'beat'], ev[ev['group'] == 'miss']
diff_post = perm_diff(b['car_post'], m_['car_post'])
diff_pre = perm_diff(b['car_pre'], m_['car_pre'])
diff_ar0 = perm_diff(b['ar_0'], m_['ar_0'])

# =====================================================================
# 4. 민감도
# =====================================================================
sens = []


def sens_row(name, Wm, e):
    g = groups_of(e)
    row = {'variant': name, 'n_events': len(e)}
    for gn in ['all', 'beat', 'miss']:
        idx = g[gn]
        if len(idx) >= 5:
            Wg = Wm.loc[idx]
            t = Wg.mean() / (Wg.std(ddof=1) / np.sqrt(len(Wg)))
            sig = [k for k in Wg.columns if k >= 0 and abs(t[k]) >= T_CRIT]
            row[f'end_day_{gn}'] = int(max(sig)) if sig else 0
            row[f'car_post_{gn}_pct'] = round(Wg.loc[:, 0:].sum(axis=1).mean() * 100, 2)
            row[f'n_{gn}'] = len(idx)
    post = Wm.loc[:, 0:].sum(axis=1) * 100
    d_, p_ = perm_diff(post[g['beat']], post[g['miss']]) if len(g['beat']) >= 5 and len(g['miss']) >= 5 else (None, None)
    row['beat_minus_miss_pctp'], row['p'] = d_, p_
    pre = Wm.loc[:, :-1].sum(axis=1) * 100
    d2, p2 = perm_diff(pre[g['beat']], pre[g['miss']]) if len(g['beat']) >= 5 and len(g['miss']) >= 5 else (None, None)
    row['pre_beat_minus_miss_pctp'], row['p_pre'] = d2, p2
    sens.append(row)


sens_row(f'기본: 업종 조정, ±{a.win}일', W, ev)
for nm, ar in [('코스피 조정', AR_kospi), ('원수익률', R)]:
    Wx, _ = windows(a.win, ar)
    sens_row(nm, Wx, ev_all.loc[Wx.index])
for w_ in [5, 20]:
    Wx, _ = windows(w_, AR_sec)
    sens_row(f'창 ±{w_}일', Wx, ev_all.loc[Wx.index])
sens_row('4분기(연간 실적) 빼기', W.loc[ev.index[~ev['is_q4']]], ev[~ev['is_q4']])
sens_row('분기 말 후 60일 안에 바뀐 표만', W.loc[ev.index[ev['lag_days'] <= 60]], ev[ev['lag_days'] <= 60])
big = ev[ev['surprise'].abs() >= a.big]
sens_row(f'|어닝 서프라이즈| ≥ {a.big:.0%} 만', W.loc[big.index], big)
sens = pd.DataFrame(sens)
sens.to_csv(f'{a.out}/q2_sensitivity.csv', index=False, encoding='utf-8-sig')

# =====================================================================
# 5. 보고서와 비교
# =====================================================================
rep_rows = []
if os.path.exists(a.report):
    rp = pd.read_csv(a.report, dtype={'code': str, 'period': str}, encoding='utf-8-sig')
    rp['code'] = rp['code'].str.zfill(6)
    for _, r_ in rp.iterrows():
        e = ev_all[(ev_all['code'] == r_['code']) & (ev_all['period'] == r_['period'])]
        row = r_.to_dict()
        if len(e):
            e = e.iloc[0]
            row.update(ann_date=str(e['ann_date'].date()), lag_days=int(e['lag_days']), op_est_table=e['op_est'], op_act_table=e['op_act'],
                       report_err_pct=round((e['op_act'] - r_['report_op']) / abs(r_['report_op']) * 100, 1) if pd.notna(e['op_act']) else None,
                       beat_table_est=bool(e['op_act'] > e['op_est']) if pd.notna(e['op_est']) else None,
                       days_report_minus_table=(pd.Timestamp(r_['published']) - e['ann_date']).days,
                       car_post=round(ev.loc[e.name, 'car_post'], 2) if e.name in ev.index else None,
                       car_pre=round(ev.loc[e.name, 'car_pre'], 2) if e.name in ev.index else None)
        else:
            row.update(ann_date='표에 없음 (아카이브 9/2 이후이거나 바뀐 날을 찾지 못함)')
        rep_rows.append(row)
rep = pd.DataFrame(rep_rows)
rep.to_csv(f'{a.out}/q2_report_check.csv', index=False, encoding='utf-8-sig')

# =====================================================================
# 6. 요약
# =====================================================================
lag = ev_all.loc[ev_all['lag_days'] <= a.max_lag, 'lag_days']
q4m = ev_all.loc[lag.index, 'is_q4']
summary = {
    'n_events_found': n_found, 'n_events_used': len(ev), 'n_stocks': int(ev['code'].nunique()),
    'excluded': dropped, 'holiday_dates_dropped': len(holiday), 'estimate_label_rows_fixed': n_label_fixed,
    'n_by_group': {k: int(len(v)) for k, v in G.items()},
    'lag_days_median': {'all': float(lag.median()), 'q1_q3': float(lag[~q4m].median()), 'q4': float(lag[q4m].median())},
    'lag_days_p10_p90': [float(lag.quantile(.1)), float(lag.quantile(.9))],
    'n_old_period': int((ev_all['lag_days'] > a.max_lag).sum()),
    'share_lag_over_45': round(float((lag[~q4m] > 45).mean()) * 100, 1),
    'reaction_end_day': {k: v['end'] for k, v in res.items()},
    'ar0_pct': {k: round(float(v['m'][0]) * 100, 2) for k, v in res.items()},
    'car_pre_pct': {k: round(float(v['car'][-1]) * 100, 2) for k, v in res.items()},
    'car_post_pct': {k: round(float(v['car_post'][a.win]) * 100, 2) for k, v in res.items()},
    'sig_days_after_0': {k: [int(x) for x in v['t'].index if x >= 0 and abs(v['t'][x]) >= T_CRIT] for k, v in res.items()},
    'beat_minus_miss_post': diff_post, 'beat_minus_miss_pre': diff_pre, 'beat_minus_miss_ar0': diff_ar0,
    'pcb_events': ev[ev['pcb']][['name', 'period', 'ann_date', 'lag_days', 'surprise', 'car_pre', 'car_post']]
        .assign(ann_date=lambda d: d['ann_date'].dt.date.astype(str), surprise=lambda d: (d['surprise'] * 100).round(1),
                car_pre=lambda d: d['car_pre'].round(1), car_post=lambda d: d['car_post'].round(1)).to_dict('records'),
    'report_check': rep.to_dict('records'),
}
with open(f'{a.out}/q2_summary.json', 'w', encoding='utf-8') as f:
    json.dump(summary, f, ensure_ascii=False, indent=2, default=lambda o: o.item() if hasattr(o, 'item') else str(o))

# =====================================================================
# 7. 그림
# =====================================================================
GREY, BLUE, RED, INK, SUB, LG = '#B0B8C1', '#3182F6', '#F04452', '#191F28', '#6B7684', '#E5E8EB'
COL = {'beat': RED, 'miss': BLUE, 'no_est': GREY}
LAB = {'beat': '추정치 넘김 (beat)', 'miss': '추정치 못 미침 (miss)', 'no_est': '추정치 없음'}
fig, axes = plt.subplots(2, 2, figsize=(17, 11.5), dpi=150, gridspec_kw={'hspace': .42, 'wspace': .22})
for ax in axes.flat:
    for s_ in ['top', 'right']:
        ax.spines[s_].set_visible(False)
ks = W.columns.values

# ① CAR 경로
ax = axes[0, 0]
for gname in ['no_est', 'miss', 'beat']:
    if gname not in res:
        continue
    r_ = res[gname]
    ax.fill_between(ks, r_['lo'] * 100, r_['hi'] * 100, color=COL[gname], alpha=.12, lw=0)
    ax.plot(ks, r_['car'] * 100, color=COL[gname], lw=2.2 if gname != 'no_est' else 1.6, marker='o', ms=3.5,
            label=f"{LAB[gname]} (n={r_['n']}) · 반응 종료 t+{r_['end']}")
ax.axvline(0, color=INK, lw=.8)
ax.axhline(0, color=GREY, lw=.8)
ax.set_xticks(ks)
ax.set_xlabel('실적 표가 바뀐 날 기준 상대 거래일 (t)')
ax.set_ylabel('누적 비정상 수익률 CAR (%, 업종 대비)')
ax.legend(loc='upper left', fontsize=9, frameon=False)
ax.set_title('① 발표 전후 10일 누적 수익률 (음영 = 95% 구간)', loc='left', fontsize=13, fontweight='bold', color=INK, pad=20)
dp = f"beat - miss, 발표 뒤 CAR(0~+{a.win}) {diff_post[0]:+.1f}%p (p={diff_post[1]})" if diff_post[0] is not None else ''
ax.text(0, 1.01, dp, transform=ax.transAxes, fontsize=9, color=SUB)

# ② 일별 평균 AR
ax = axes[0, 1]
wb = .38
for i, gname in enumerate(['beat', 'miss']):
    if gname not in res:
        continue
    r_ = res[gname]
    sig = np.abs(r_['t'].values) >= T_CRIT
    ax.bar(ks + (i - .5) * wb, r_['m'].values * 100, wb, color=[COL[gname] if s else LG for s in sig], edgecolor=COL[gname], lw=.8,
           label=f"{LAB[gname]} · 반응 종료 t+{r_['end']}")
ax.axhline(0, color=INK, lw=.8)
ax.axvline(0, color=GREY, lw=.8)
ax.set_xticks(ks)
ax.set_xlabel('상대 거래일 (t)')
ax.set_ylabel('평균 비정상 수익률 AR (%)')
ax.legend(loc='upper left', fontsize=9, frameon=False)
ax.set_title('② 하루씩 본 평균 반응 (진한 색 = 5% 수준에서 0과 다름)', loc='left', fontsize=13, fontweight='bold', color=INK, pad=20)
ax.text(0, 1.01, f"반응 종료일 = t=0 이후 |t| ≥ 1.96 인 마지막 날 · 전체 이벤트 {len(ev)}개, 종목 {ev['code'].nunique()}개", transform=ax.transAxes, fontsize=9, color=SUB)

# ③ 종목 수준: 어닝 서프라이즈 vs 발표 뒤 CAR
ax = axes[1, 0]
e2 = ev[ev['surprise'].notna()].copy()
e2['sx'] = (e2['surprise'] * 100).clip(-150, 150)
ax.scatter(e2.loc[~e2['pcb'], 'sx'], e2.loc[~e2['pcb'], 'car_post'], s=22, color=GREY, alpha=.7, edgecolor='white', lw=.4)
pe = e2[e2['pcb']]
ax.scatter(pe['sx'], pe['car_post'], s=55, color=BLUE, edgecolor='white', lw=.8, zorder=3)
rep_keys = set(zip(rep['code'], rep['period'])) if len(rep) else set()
for _, r_ in pe[[k in rep_keys for k in zip(pe['code'], pe['period'])]].iterrows():   # 보고서가 말한 분기만 이름표
    ax.annotate(f"{r_['name']} {str(r_['period'])[2:]}", (r_['sx'], r_['car_post']), xytext=(5, 4), textcoords='offset points',
                fontsize=7.5, color=BLUE)
ax.axvline(0, color=INK, lw=.8)
ax.axhline(0, color=GREY, lw=.8)
ax.set_xlabel('어닝 서프라이즈 (%, ±150%에서 자름)')
ax.set_ylabel(f'발표 뒤 CAR (t=0~+{a.win}, %)')
rho = e2['sx'].rank().corr(e2['car_post'].rank()) if len(e2) >= 5 else np.nan
ax.set_title('③ 종목 × 분기: 어닝 서프라이즈와 발표 뒤 반응', loc='left', fontsize=13, fontweight='bold', color=INK, pad=20)
ax.text(0, 1.01, f'추정치가 있는 이벤트 {len(e2)}개 · 순위상관 ρ = {rho:.2f} · 파란 점 = PCB 4종목, 이름표 = 보고서가 말한 분기', transform=ax.transAxes, fontsize=9, color=SUB)

# ④ 분기 말부터 표가 바뀐 날까지
ax = axes[1, 1]
lag = lag[lag <= a.max_lag]
bins = np.arange(0, a.max_lag + 5, 5)
ax.hist(lag[~ev_all.loc[lag.index, 'is_q4']].dropna(), bins=bins, color=BLUE, alpha=.75, label=f"1~3분기 (중앙값 {summary['lag_days_median']['q1_q3']:.0f}일)")
ax.hist(lag[ev_all.loc[lag.index, 'is_q4']].dropna(), bins=bins, color='#FF9500', alpha=.6, label=f"4분기 (중앙값 {summary['lag_days_median']['q4']:.0f}일)")
ax.axvline(45, color=INK, lw=1, ls='--')
ax.text(45, .97, ' 분기보고서 제출 기한 45일', transform=ax.get_xaxis_transform(), fontsize=8.5, color=INK, va='top')
ax.axvline(90, color=INK, lw=1, ls=':')
ax.text(90, .88, ' 사업보고서 기한 90일', transform=ax.get_xaxis_transform(), fontsize=8.5, color=INK, va='top')
for _, r_ in rep.iterrows():
    if isinstance(r_.get('lag_days'), (int, float)) and pd.notna(r_.get('lag_days')) and r_['report_id'] == 'S2':
        ax.annotate(f"대덕전자 1Q26: 표 {r_['ann_date'][5:]}\n잠정실적 보고서 {r_['published'][5:]}", (r_['lag_days'], 0),
                    xytext=(r_['lag_days'] + 8, ax.get_ylim()[1] * .55), fontsize=8.5, color=RED,
                    arrowprops=dict(arrowstyle='->', color=RED, lw=.8))
ax.set_xlabel('분기 마지막 날 → 실적 표가 바뀐 날 (달력 일)')
ax.set_ylabel('이벤트 수')
ax.legend(loc='upper right', fontsize=9, frameon=False, bbox_to_anchor=(1, .8))
ax.set_title('④ 실적 표는 분기가 끝나고 며칠 뒤에 바뀌었나', loc='left', fontsize=13, fontweight='bold', color=INK, pad=20)
ax.text(0, 1.01, f"찾은 이벤트 {n_found}개 · 1~3분기 중 45일 넘어 바뀐 비율 {summary['share_lag_over_45']}% · {a.max_lag}일 넘는 {summary['n_old_period']}건은 옛 분기라 축 밖·분석 제외", transform=ax.transAxes, fontsize=9, color=SUB)

fig.text(.01, .01, f"전자장비와기기 보통주 · {a.start} ~ {a.end} · 실적 표 = 교수 아카이브 기업실적분석 표(~{a.end_archive}) · "
         f"AR = 종목 수익률 - 업종 동일 가중 평균(그 종목 제외) · 창 안에 {a.gap_days}일 넘는 수집 공백이 있는 이벤트 제외",
         fontsize=9, color=SUB)
fig.savefig(f'{a.fig}/q2_earnings_reaction.png', bbox_inches='tight', facecolor='white')
print(json.dumps({k: v for k, v in summary.items() if k not in ('pcb_events', 'report_check')}, ensure_ascii=False, indent=1, default=str))
print(sens.to_string(index=False))
print(rep.to_string(index=False))
