"""Q6. 실적 발표 뒤 주가는 며칠 만에 반응을 끝내는가

저장소 루트에서 실행:
    python financial_statements/run_q6.py [fundamentals_events.csv 경로]

입력
  - data_processed/clean_q.pkl        (data_prep/run_q12.py 결과)
  - ~/fundamentals_events.csv          (extract_fundamentals.py 결과, 인자로 경로 변경 가능)

출력 (표: tables/financial/, 그림: figures/financial/)
  - q6_events.csv        이벤트(종목×분기) 목록: 발표일, 추정·확정 영업이익, 서프라이즈, 발표 전·당일·후 수익률
  - q6_car_by_day.csv    상대 거래일(t=-10~+10)별 평균 수익률·t값·누적 수익률 (그룹 × 수익률 종류)
  - q6_summary.txt       이벤트 수, 그룹별 반응 종료일, 주요 누적 수익률
  - q6_event_car.png     그림 2패널

정의
  실적 발표일   : 분기(PeriodType=Q) 값이 추정치(IsEstimate=1)에서 확정치(0)로 처음 나타난 표 관측일.
                  그 날이 수집일이 아니면 이후 첫 거래일을 t=0 으로 한다.
                  종목이 표에 처음 관측된 날(first_obs)과 같은 날은 발표일로 보지 않는다.
  비정상 수익률 : AR = 종목 일별 수익률 − 같은 날 시장 수익률(유니버스 동일가중 평균). 비교용으로 원수익률(raw).
  누적 수익률   : CAR(t) = t=-10 부터 t 까지 평균 AR 의 합. 발표 후 반응은 t=-1 을 0으로 맞춘 CAR.
  반응 종료일   : t=0 이후, 그 날 뒤로 +10일까지 모든 날의 평균 AR 이 5% 유의수준(|t|<1.96)에서
                  0과 다르지 않게 되는 첫 날 d. (t=0 이후 유의한 날이 없으면 0)
  서프라이즈    : (확정 영업이익 − 발표 직전 마지막 추정 영업이익) / |추정 영업이익|.
                  beat > 0, miss < 0. 비교용으로 |서프라이즈| ≥ 10% 인 경우만(big_beat / big_miss).
  제외          : 앞뒤 10거래일 창이 다 갖춰지지 않은 이벤트, 비보통주, 추정치가 0인 경우(서프라이즈만).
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

WIN = 10
T_CRIT = 1.96
BIG = 0.10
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

# ---------- 1. 일별 수익률과 시장 수익률 ----------
df = pd.read_pickle('data_processed/clean_q.pkl')
df['date'] = pd.to_datetime(df['date'])
df = df.sort_values(['code', 'date']).reset_index(drop=True)
df['rc'] = df['ret'].fillna(0.0)
mkt = df.groupby('date')['rc'].mean()
df['ar'] = df['rc'] - df['date'].map(mkt)
df['pos'] = df.groupby('code').cumcount()
names = df.groupby('code')['name'].last()
secs = df.groupby('code')['sec'].last()

# ---------- 2. 실적 발표일과 서프라이즈 ----------
fund = pd.read_csv(FUND_CSV, usecols=['Date', 'Code', 'PeriodType', 'FiscalPeriod', 'IsEstimate', 'op_profit'],
                   dtype={'Code': str, 'FiscalPeriod': str})
fund['Code'] = fund['Code'].str.zfill(6)
fund['Date'] = pd.to_datetime(fund['Date'])
first_seen = fund.groupby('Code')['Date'].min()
q = fund[fund['PeriodType'] == 'Q'].sort_values('Date')

act = q[q['IsEstimate'] == 0].groupby(['Code', 'FiscalPeriod']).first()[['Date', 'op_profit']]
act.columns = ['ann_date', 'op_act']
act = act.reset_index()
act = act[act['ann_date'] > act['Code'].map(first_seen)]

est = q[q['IsEstimate'] == 1][['Code', 'FiscalPeriod', 'Date', 'op_profit']]
est = est.merge(act[['Code', 'FiscalPeriod', 'ann_date']], on=['Code', 'FiscalPeriod'])
est = est[est['Date'] < est['ann_date']].groupby(['Code', 'FiscalPeriod'])['op_profit'].last().rename('op_est')

ev = act.merge(est, on=['Code', 'FiscalPeriod'], how='left').rename(columns={'Code': 'code'})
ev = ev[ev['code'].isin(secs.index)]
ok = ev['op_est'].notna() & (ev['op_est'] != 0) & ev['op_act'].notna()
ev['surprise'] = np.where(ok, (ev['op_act'] - ev['op_est']) / ev['op_est'].abs(), np.nan)
ev['group'] = np.select([ev['surprise'] > 0, ev['surprise'] < 0, ev['surprise'] == 0],
                        ['beat', 'miss', 'inline'], 'no_est')

# 발표일 → 이후 첫 거래일(t=0)
ev = ev.sort_values('ann_date')
tr = df[['code', 'date', 'pos']].sort_values('date')
ev = pd.merge_asof(ev, tr, left_on='ann_date', right_on='date', by='code', direction='forward')
ev = ev.dropna(subset=['pos']).rename(columns={'date': 'event_date'})
ev['pos'] = ev['pos'].astype(int)
ev = ev.reset_index(drop=True)
ev['eid'] = ev.index

# ---------- 3. 이벤트 창 ----------
ks = np.arange(-WIN, WIN + 1)
win = ev[['eid', 'code', 'pos']].loc[ev.index.repeat(len(ks))].copy()
win['k'] = np.tile(ks, len(ev))
win['pos'] = win['pos'] + win['k']
win = win.merge(df[['code', 'pos', 'ar', 'rc']], on=['code', 'pos'], how='inner')
full = win.groupby('eid')['k'].count()
keep = full[full == len(ks)].index
win = win[win['eid'].isin(keep)]
ev = ev[ev['eid'].isin(keep)].copy()

wa = win.pivot(index='eid', columns='k', values='ar')
wr = win.pivot(index='eid', columns='k', values='rc')
ev = ev.set_index('eid')
ev['car_pre'] = wa.loc[:, -WIN:-1].sum(axis=1) * 100
ev['ar_0'] = wa[0] * 100
ev['car_post'] = wa.loc[:, 1:WIN].sum(axis=1) * 100
ev['raw_0'] = wr[0] * 100
ev['raw_post'] = ((1 + wr.loc[:, 1:WIN]).prod(axis=1) - 1) * 100

out_ev = ev[['code', 'FiscalPeriod', 'ann_date', 'event_date', 'op_est', 'op_act', 'surprise', 'group',
             'car_pre', 'ar_0', 'car_post', 'raw_0', 'raw_post']].copy()
out_ev.insert(1, 'name', out_ev['code'].map(names))
out_ev.insert(2, 'sector', out_ev['code'].map(secs))
out_ev['surprise'] = (out_ev['surprise'] * 100).round(2)
num = out_ev.select_dtypes('number').columns
out_ev[num] = out_ev[num].round(3)
out_ev.to_csv(f'{OUT}/q6_events.csv', index=False, encoding='utf-8-sig')

# ---------- 4. 상대 거래일별 평균·t값·CAR ----------
groups = {
    'all': ev.index,
    'beat': ev.index[ev['group'] == 'beat'],
    'miss': ev.index[ev['group'] == 'miss'],
    'big_beat': ev.index[ev['surprise'] >= BIG],
    'big_miss': ev.index[ev['surprise'] <= -BIG],
    'no_est': ev.index[ev['group'] == 'no_est'],
}
rows, end_day = [], {}
for measure, w in [('ar', wa), ('raw', wr)]:
    for gname, idx in groups.items():
        sub = w.loc[idx]
        n = len(sub)
        if n < 2:
            continue
        m = sub.mean()
        t = m / (sub.std(ddof=1) / np.sqrt(n))
        car = m.cumsum() * 100
        car_post = (m.where(m.index >= 0, 0)).cumsum() * 100
        for k in ks:
            rows.append((measure, gname, int(k), n, round(m[k] * 100, 4), round(t[k], 2),
                         round(car[k], 3), round(car_post[k], 3) if k >= 0 else np.nan))
        sig = [k for k in ks if k >= 0 and abs(t[k]) >= T_CRIT]
        end_day[(measure, gname)] = int(max(sig)) if sig else 0
cbd = pd.DataFrame(rows, columns=['measure', 'group', 'k', 'n_events', 'mean_ret_pct', 't_stat',
                                  'car_from_m10_pct', 'car_from_t0_pct'])
cbd.to_csv(f'{OUT}/q6_car_by_day.csv', index=False, encoding='utf-8-sig')

# ---------- 5. 요약 ----------
def g(measure, grp, k, col):
    r = cbd[(cbd['measure'] == measure) & (cbd['group'] == grp) & (cbd['k'] == k)]
    return None if r.empty else float(r[col].iloc[0])

res = {
    'n_events': int(len(ev)),
    'n_events_by_group': {k: int(len(v)) for k, v in groups.items()},
    'reaction_end_day_ar': {k[1]: v for k, v in end_day.items() if k[0] == 'ar'},
    'reaction_end_day_raw': {k[1]: v for k, v in end_day.items() if k[0] == 'raw'},
}
for grp in ['all', 'beat', 'miss', 'big_beat', 'big_miss']:
    res[f'{grp}_ar0_pct'] = g('ar', grp, 0, 'mean_ret_pct')
    res[f'{grp}_car_t0_to_p10_pct'] = g('ar', grp, WIN, 'car_from_t0_pct')
    res[f'{grp}_car_m10_to_m1_pct'] = g('ar', grp, -1, 'car_from_m10_pct')
with open(f'{OUT}/q6_summary.txt', 'w', encoding='utf-8') as f:
    for k, v in res.items():
        f.write(f'{k}: {v}\n')
meta_path = 'tables/meta.json'
meta = json.load(open(meta_path, encoding='utf-8')) if os.path.exists(meta_path) else {}
meta.update({f'q6_{k}': v for k, v in res.items()})
json.dump(meta, open(meta_path, 'w', encoding='utf-8'), ensure_ascii=False)

# ---------- 6. 그림 ----------
fig, axes = plt.subplots(1, 2, figsize=(15, 5.5), dpi=150)
colors = {'all': 'black', 'beat': '#c00000', 'miss': '#1f4e78', 'big_beat': '#ff7f7f', 'big_miss': '#7fa7d9'}
ax = axes[0]
for grp, c in colors.items():
    s = cbd[(cbd['measure'] == 'ar') & (cbd['group'] == grp)]
    if s.empty:
        continue
    ls = '--' if grp.startswith('big') else '-'
    ax.plot(s['k'], s['car_from_m10_pct'], color=c, ls=ls, lw=2 if grp == 'all' else 1.6,
            marker='o', ms=3, label=f"{grp} (n={int(s['n_events'].iloc[0]):,})")
ax.axvline(0, color='gray', lw=0.8); ax.axhline(0, color='gray', lw=0.8)
ax.set_xticks(ks); ax.set_xlabel('실적 발표일 기준 상대 거래일 (t)')
ax.set_ylabel('누적 비정상 수익률 CAR (%)')
ax.set_title('Q6-A. 실적 발표 전후 CAR (시장조정)', fontweight='bold')
ax.legend(fontsize=8); ax.grid(alpha=0.3)

ax = axes[1]
wbar = 0.38
for i, (grp, c) in enumerate([('beat', '#c00000'), ('miss', '#1f4e78')]):
    s = cbd[(cbd['measure'] == 'ar') & (cbd['group'] == grp)]
    if s.empty:
        continue
    sig = s['t_stat'].abs() >= T_CRIT
    ax.bar(s['k'] + (i - 0.5) * wbar, s['mean_ret_pct'], wbar, color=np.where(sig, c, '#cccccc'),
           edgecolor=c, label=f"{grp} (반응 종료일 t+{end_day.get(('ar', grp), '-')})")
ax.axhline(0, color='black', lw=0.8); ax.axvline(0, color='gray', lw=0.8)
ax.set_xticks(ks); ax.set_xlabel('실적 발표일 기준 상대 거래일 (t)')
ax.set_ylabel('평균 비정상 수익률 AR (%)')
ax.set_title('Q6-B. 일별 평균 AR (색: |t|≥1.96, 회색: 유의하지 않음)', fontweight='bold')
ax.legend(fontsize=8); ax.grid(axis='y', alpha=0.3)

plt.tight_layout()
plt.savefig(f'{FIG}/q6_event_car.png', bbox_inches='tight')
plt.close()

for k, v in res.items():
    print(f'{k}: {v}')
print('Q6 완료: tables/financial/q6_*.csv, q6_summary.txt, figures/financial/q6_event_car.png')
