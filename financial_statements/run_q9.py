"""Q9. PBR이 1 아래인 종목은 2년 반 뒤 어떻게 됐는가

저장소 루트에서 실행:
    python financial_statements/run_q9.py [fundamentals_events.csv 경로]

입력
  - data_processed/clean_q.pkl        (data_prep/run_q12.py 결과, 일별 pbr 열 포함)
  - ~/fundamentals_events.csv          (extract_fundamentals.py 결과, 인자로 경로 변경 가능)

출력 (표: tables/financial/, 그림: figures/financial/)
  - q9_stock_table.csv     종목별 시작·종료 PBR, ROE, 누적 수익률, 저PBR 여부, 해소 여부, 상태
  - q9_sector_lowpbr.csv   업종별 저PBR 종목 수·비율·저PBR 종목 평균 수익률
  - q9_group_returns.csv   그룹별(저PBR×ROE, 해소×ROE, PBR≥1 비교군) 누적 수익률 통계
  - q9_summary.txt         요약 수치
  - q9_lowpbr.png          그림 3패널

정의
  저PBR 종목     : 시작 시점(분석 시작 후 첫 5거래일 안에서 처음 관측된 값)의 PBR 이 0 초과 1 미만인 보통주.
                   비교군 = 같은 시점 PBR 1 이상.
  ROE            : 연간 확정 실적(FY2023, IsEstimate=0)의 ROE(지배주주, %). 양수 / 0 이하로 나눈다.
  누적 수익률    : 시작 시점 다음 거래일부터 종료일(또는 마지막 관측일)까지 일별 수익률(±30.5% 초과일 0 처리)의 복리 연쇄곱.
  저PBR 해소     : 종료 시점(마지막 5거래일 안에서 마지막으로 관측된 값) PBR 이 1 이상이면 해소, 1 미만이면 유지.
  상태           : 종료일 직전 5거래일 안에 관측이 없으면 '중도 이탈'(상장폐지·거래정지·수집 누락 등).
  제외           : 비보통주, 시작 PBR 결측·0 이하, 10종목 미만 업종(업종 집계만).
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
SNAP_DAYS = 5
MIN_STOCKS = 10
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

# ---------- 1. 시작·종료 PBR과 누적 수익률 ----------
df = pd.read_pickle('data_processed/clean_q.pkl').sort_values(['code', 'date'])
df['rc'] = df['ret'].fillna(0.0)
dates = sorted(df['date'].unique())
first_win, last_win = dates[:SNAP_DAYS], dates[-SNAP_DAYS:]

p = df[df['pbr'].notna() & (df['pbr'] > 0)]
pbr0 = p[p['date'].isin(first_win)].groupby('code')[['date', 'pbr']].first()
pbr0.columns = ['start_date', 'pbr_start']
pbr1 = p[p['date'].isin(last_win)].groupby('code')['pbr'].last().rename('pbr_end')
last_seen = df.groupby('code')['date'].max().rename('last_date')

st = pbr0.join(pbr1).join(last_seen)
st['sec'] = df.groupby('code')['sec'].last().reindex(st.index)
st['name'] = df.groupby('code')['name'].last().reindex(st.index)

d = df.merge(st[['start_date']], left_on='code', right_index=True)
d = d[d['date'] > d['start_date']]
st['cumret'] = (np.exp(np.log1p(d['rc']).groupby(d['code']).sum()) - 1).reindex(st.index).fillna(0) * 100
st['status'] = np.where(st['last_date'] >= last_win[0], '생존', '중도 이탈')

# ---------- 2. ROE ----------
fund = pd.read_csv(FUND_CSV, usecols=['Date', 'Code', 'PeriodType', 'FiscalPeriod', 'IsEstimate', 'roe'],
                   dtype={'Code': str, 'FiscalPeriod': str})
fund['Code'] = fund['Code'].str.zfill(6)
fund = fund[(fund['PeriodType'] == 'Y') & (fund['IsEstimate'] == 0) & (fund['Date'].astype(str) <= END_DATE)
            & (fund['FiscalPeriod'].str[:4] == BASE_FY)]
roe = fund.sort_values('Date').groupby('Code')['roe'].last()
st['roe'] = roe.reindex(st.index)
st['roe_grp'] = np.select([st['roe'] > 0, st['roe'] <= 0], ['ROE 양수', 'ROE 0 이하'], 'ROE 없음')

st['low_pbr'] = st['pbr_start'] < 1
st['resolve'] = np.select([~st['low_pbr'], st['pbr_end'].isna(), st['pbr_end'] >= 1],
                          ['해당 없음', '종료 PBR 없음', '해소'], '유지')

out = st[['name', 'sec', 'start_date', 'pbr_start', 'pbr_end', 'roe', 'roe_grp', 'low_pbr', 'resolve',
          'status', 'last_date', 'cumret']].copy()
out.index.name = 'code'
num = out.select_dtypes('number').columns
out[num] = out[num].round(3)
out.to_csv(f'{OUT}/q9_stock_table.csv', encoding='utf-8-sig')

# ---------- 3. 저PBR이 몰린 업종 ----------
n_sec = st.groupby('sec').size()
sk = st[st['sec'].isin(n_sec[n_sec >= MIN_STOCKS].index)]
low = sk[sk['low_pbr']]
gs = sk.groupby('sec')
sector = pd.DataFrame({
    'n_stocks': gs.size(),
    'n_low_pbr': gs['low_pbr'].sum(),
    'share_low_pbr_pct': gs['low_pbr'].mean() * 100,
    'share_of_all_low_pbr_pct': gs['low_pbr'].sum() / max(int(st['low_pbr'].sum()), 1) * 100,
    'median_pbr_start': gs['pbr_start'].median(),
    'low_pbr_mean_ret': low.groupby('sec')['cumret'].mean(),
    'low_pbr_resolved_pct': low.groupby('sec')['resolve'].apply(lambda s: (s == '해소').mean() * 100),
}).sort_values('share_low_pbr_pct', ascending=False).round(2)
sector.index.name = 'sector'
sector.to_csv(f'{OUT}/q9_sector_lowpbr.csv', encoding='utf-8-sig')

# ---------- 4. 그룹별 수익률 ----------
def stats(dd, grp, label):
    r = dd['cumret']
    return dict(group=grp, subgroup=label, n=len(dd), mean_ret=r.mean(), median_ret=r.median(),
                share_positive=(r > 0).mean() * 100, share_dropout=(dd['status'] == '중도 이탈').mean() * 100,
                share_resolved=(dd['resolve'] == '해소').mean() * 100 if dd['low_pbr'].all() and len(dd) else np.nan)

L, H = st[st['low_pbr']], st[~st['low_pbr']]
rows = [stats(L, '저PBR 전체', '전체'), stats(H, '비교군', 'PBR≥1')]
for g in ['ROE 양수', 'ROE 0 이하', 'ROE 없음']:
    rows.append(stats(L[L['roe_grp'] == g], '저PBR × ROE', g))
    rows.append(stats(H[H['roe_grp'] == g], 'PBR≥1 × ROE', g))
for rz in ['해소', '유지']:
    rows.append(stats(L[L['resolve'] == rz], '저PBR × 해소', rz))
    for g in ['ROE 양수', 'ROE 0 이하']:
        rows.append(stats(L[(L['resolve'] == rz) & (L['roe_grp'] == g)], '저PBR × 해소 × ROE', f'{rz} / {g}'))
grp = pd.DataFrame(rows).round(2)
grp.to_csv(f'{OUT}/q9_group_returns.csv', index=False, encoding='utf-8-sig')

# ---------- 5. 요약 ----------
def gv(group, sub, col):
    r = grp[(grp['group'] == group) & (grp['subgroup'] == sub)]
    return None if r.empty or r['n'].iloc[0] == 0 else float(r[col].iloc[0])

res = {
    'n_stocks': int(len(st)), 'n_low_pbr': int(len(L)), 'share_low_pbr_pct': round(float(st['low_pbr'].mean() * 100), 2),
    'top5_sectors_by_share': list(sector.head(5).index),
    'top5_share_low_pbr_pct': [float(x) for x in sector.head(5)['share_low_pbr_pct']],
    'low_pbr_median_ret': gv('저PBR 전체', '전체', 'median_ret'),
    'high_pbr_median_ret': gv('비교군', 'PBR≥1', 'median_ret'),
    'low_pbr_roe_pos_median_ret': gv('저PBR × ROE', 'ROE 양수', 'median_ret'),
    'low_pbr_roe_neg_median_ret': gv('저PBR × ROE', 'ROE 0 이하', 'median_ret'),
    'low_pbr_roe_pos_mean_ret': gv('저PBR × ROE', 'ROE 양수', 'mean_ret'),
    'low_pbr_roe_neg_mean_ret': gv('저PBR × ROE', 'ROE 0 이하', 'mean_ret'),
    'low_pbr_resolved_pct': gv('저PBR 전체', '전체', 'share_resolved'),
    'resolved_rate_roe_pos_pct': gv('저PBR × ROE', 'ROE 양수', 'share_resolved'),
    'resolved_rate_roe_neg_pct': gv('저PBR × ROE', 'ROE 0 이하', 'share_resolved'),
    'resolved_median_ret': gv('저PBR × 해소', '해소', 'median_ret'),
    'maintained_median_ret': gv('저PBR × 해소', '유지', 'median_ret'),
    'low_pbr_dropout_pct': gv('저PBR 전체', '전체', 'share_dropout'),
}
with open(f'{OUT}/q9_summary.txt', 'w', encoding='utf-8') as f:
    for k, v in res.items():
        f.write(f'{k}: {v}\n')
meta_path = 'tables/meta.json'
meta = json.load(open(meta_path, encoding='utf-8')) if os.path.exists(meta_path) else {}
meta.update({f'q9_{k}': v for k, v in res.items()})
json.dump(meta, open(meta_path, 'w', encoding='utf-8'), ensure_ascii=False)

# ---------- 6. 그림 ----------
fig, axes = plt.subplots(1, 3, figsize=(19, 6.5), dpi=150, gridspec_kw={'width_ratios': [1.1, 1, 1]})

ax = axes[0]
top = sector.head(15).iloc[::-1]
ax.barh(range(len(top)), top['share_low_pbr_pct'], color='#1f4e78')
for i, (n, r) in enumerate(top.iterrows()):
    ax.text(r['share_low_pbr_pct'] + 1, i, f"{int(r['n_low_pbr'])}/{int(r['n_stocks'])}", va='center', fontsize=7)
ax.set_yticks(range(len(top))); ax.set_yticklabels(top.index, fontsize=8)
ax.axvline(res['share_low_pbr_pct'], color='gray', ls='--', lw=0.8, label=f"전체 평균 {res['share_low_pbr_pct']:.0f}%")
ax.set_xlabel('업종 내 저PBR(PBR<1) 종목 비율 (%)')
ax.set_title('Q9-A. 저PBR 종목이 몰린 업종 (상위 15)', fontweight='bold')
ax.legend(fontsize=8); ax.grid(axis='x', alpha=0.3)

ax = axes[1]
labels = ['저PBR\nROE 양수', '저PBR\nROE 0 이하', 'PBR≥1\nROE 양수', 'PBR≥1\nROE 0 이하']
keys = [('저PBR × ROE', 'ROE 양수'), ('저PBR × ROE', 'ROE 0 이하'), ('PBR≥1 × ROE', 'ROE 양수'), ('PBR≥1 × ROE', 'ROE 0 이하')]
med = [gv(a, b, 'median_ret') or 0 for a, b in keys]
mean = [gv(a, b, 'mean_ret') or 0 for a, b in keys]
ns = [int(gv(a, b, 'n') or 0) for a, b in keys]
x = np.arange(4)
ax.bar(x - 0.2, med, 0.4, color=['#c00000', '#ff9999', '#1f4e78', '#9fb7d9'], label='중앙값')
ax.bar(x + 0.2, mean, 0.4, color='none', edgecolor='black', hatch='//', label='평균')
ax.set_xticks(x); ax.set_xticklabels([f'{l}\n(n={n})' for l, n in zip(labels, ns)], fontsize=8)
ax.axhline(0, color='black', lw=0.8)
ax.set_ylabel('누적 수익률 (%)')
ax.set_title('Q9-B. ROE 부호별 이후 누적 수익률', fontweight='bold')
ax.legend(fontsize=8); ax.grid(axis='y', alpha=0.3)

ax = axes[2]
cats = [('해소', 'ROE 양수'), ('해소', 'ROE 0 이하'), ('유지', 'ROE 양수'), ('유지', 'ROE 0 이하')]
vals = [gv('저PBR × 해소 × ROE', f'{a} / {b}', 'median_ret') or 0 for a, b in cats]
ns = [int(gv('저PBR × 해소 × ROE', f'{a} / {b}', 'n') or 0) for a, b in cats]
ax.bar(range(4), vals, color=['#c00000', '#ff9999', '#7f7f7f', '#cccccc'])
ax.set_xticks(range(4)); ax.set_xticklabels([f'{a}\n{b}\n(n={n})' for (a, b), n in zip(cats, ns)], fontsize=8)
ax.axhline(0, color='black', lw=0.8)
ax.set_ylabel('누적 수익률 중앙값 (%)')
rr = res['low_pbr_resolved_pct']
ax.set_title(f"Q9-C. 저PBR 해소 vs 유지 (해소 비율 {rr if rr is None else round(rr, 1)}%)", fontweight='bold')
ax.grid(axis='y', alpha=0.3)

plt.tight_layout()
plt.savefig(f'{FIG}/q9_lowpbr.png', bbox_inches='tight')
plt.close()

for k, v in res.items():
    print(f'{k}: {v}')
print('Q9 완료: tables/financial/q9_*.csv, q9_summary.txt, figures/financial/q9_lowpbr.png')
