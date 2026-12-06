"""교수 아카이브(~2026-09-02)와 네이버 API 시세(2026-03 ~ 12월)를 겹치는 날로 대조하고 업종 전체를 잇는다.
직접 수집한 CSV(stock_collecter_Areum)는 이어 붙인 값이 맞는지 한 번 더 확인하는 데 쓴다.

저장소 루트에서 실행 (아카이브 정제 자료가 있는 서버에서):
    python sector/link_prices.py
    python sector/link_prices.py --collect-dir ../stock_collecter_Areum/data/전자장비와기기

입력
  - data_processed/clean_q.pkl     아카이브 일별 자료 (1차 data_prep/run_q12.py 결과)
  - data/sector/naver_prices.csv   sector/fetch_naver_prices.py 결과
  - sector/pcb_codes.csv           그림에서 강조할 PCB 종목
  - (선택) 직접 수집한 CSV 폴더    YYYY-MM-DD.csv, '전일' 열 = 그 직전 거래일 공식 종가
출력
  - data_processed/sector_prices.pkl  업종 종목 × 거래일: close, source(archive/api), ret
  - tables/sector/link_check.csv      종목별 대조 결과와 이었는지 여부
  - tables/sector/link_mismatch.csv   겹치는 기간에 값이 다른 날 목록
  - tables/sector/link_summary.json   요약 (슬라이드용)
  - figures/sector/link_prices.png    자료 출처별 종목 수 + PCB 4종목의 두 자료 겹쳐 보기

잇는 규칙
  1. 겹치는 기간 = 아카이브 날짜 중 API 공식 종가가 있는 날 (대략 2026-03-16 ~ 09-02).
  2. 종목마다 아카이브 종가와 API 공식 종가를 비교한다. 1원 미만 차이를 '일치'로 본다.
  3. 다음을 모두 만족하면 잇는다(status=linked):
       겹치는 날 MIN_OVERLAP 일 이상, 마지막 20일 일치율 90% 이상, 아카이브 마지막 날 일치.
     비율이 일정하게 1에서 벗어나면(status=ratio) 액면분할 뒤 API가 과거 가격을 고친 '수정주가'일 수 있어
     잇지 않고 목록으로 남긴다. 그 밖의 불일치는 status=mismatch.
  4. 이은 종목은 아카이브 마지막 날 다음 거래일부터 API 공식 종가를 붙인다.
  5. 이은 지점과 그 뒤의 하루 수익률이 ±30.5% 를 넘으면 표시한다 (1차와 같은 규칙으로 ret 은 NaN).
"""
import argparse
import glob
import json
import os

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.font_manager as fm
import matplotlib.ticker
import numpy as np
import pandas as pd

from sector_io import default, read_table

p = argparse.ArgumentParser()
p.add_argument('--clean', default=default('clean'))
p.add_argument('--api', default='data/sector/naver_prices.csv')
p.add_argument('--pcb', default='sector/pcb_codes.csv')
p.add_argument('--sector', default='전자장비와기기')
p.add_argument('--start', default='2024-04-15')
p.add_argument('--end-archive', default='2026-09-02')
p.add_argument('--collect-dir', default=None)
p.add_argument('--out-pkl', default='data_processed/sector_prices.pkl')
p.add_argument('--out', default='tables/sector')
p.add_argument('--fig', default='figures/sector')
a = p.parse_args()
os.makedirs(a.out, exist_ok=True)
os.makedirs(a.fig, exist_ok=True)
os.makedirs(os.path.dirname(a.out_pkl), exist_ok=True)

MIN_OVERLAP = 20
LIMIT = 0.305
NXT_CHANGE = '2026-09-14'   # API closePrice 가 공식 종가와 달라지기 시작한 날 (그림 표시용)

for fp in ['NanumGothic.ttf', 'NanumGothic.otf', '/usr/share/fonts/truetype/nanum/NanumGothic.ttf',
           'C:/Windows/Fonts/malgun.ttf', '/System/Library/Fonts/AppleSDGothicNeo.ttc']:
    if os.path.exists(fp):
        fm.fontManager.addfont(fp)
        plt.rcParams['font.family'] = fm.FontProperties(fname=fp).get_name()
        break
plt.rcParams['axes.unicode_minus'] = False

# ---------- 1. 두 자료 읽기 ----------
df = read_table(a.clean)
df['code'] = df['code'].astype(str).str.zfill(6)
df['date'] = pd.to_datetime(df['date']).dt.strftime('%Y-%m-%d')
arch = df[(df['sec'] == a.sector) & (df['date'] >= a.start) & (df['date'] <= a.end_archive)]
arch = arch[['code', 'name', 'date', 'close']].dropna(subset=['close'])
names = arch.sort_values('date').groupby('code')['name'].last()
arch_last_day = arch['date'].max()

api = pd.read_csv(a.api, dtype={'code': str, 'date': str})
api['code'] = api['code'].str.zfill(6)
api = api[api['code'].isin(names.index)]

pcb = pd.read_csv(a.pcb, dtype={'code': str})
pcb_codes = list(pcb['code'].str.zfill(6))

# ---------- 2. 겹치는 기간 대조 ----------
both = arch.merge(api[['code', 'date', 'official_close']].dropna(), on=['code', 'date'], how='inner')
both['diff'] = both['close'] - both['official_close']
both['match'] = both['diff'].abs() < 1
both['ratio'] = both['close'] / both['official_close']
both[~both['match']].assign(pct=(both['ratio'] - 1) * 100).round(4).to_csv(
    f'{a.out}/link_mismatch.csv', index=False, encoding='utf-8-sig')

checks = []
for code in names.index:
    a_dates = arch[arch['code'] == code]['date']
    b = both[both['code'] == code].sort_values('date')
    row = {'code': code, 'name': names[code], 'pcb': code in pcb_codes,
           'archive_first': a_dates.min(), 'archive_last': a_dates.max(),
           'api_rows': int((api['code'] == code).sum()), 'overlap_days': len(b),
           'overlap_match': int(b['match'].sum()),
           'match_last20': round(float(b.tail(20)['match'].mean()), 3) if len(b) else None,
           'max_abs_pct_diff': round(float((b['ratio'] - 1).abs().max() * 100), 3) if len(b) else None,
           'median_ratio': round(float(b['ratio'].median()), 4) if len(b) else None}
    if row['api_rows'] == 0:
        status = 'no_api'                 # API 에 없음 (상장폐지·코드 변경 등)
    elif row['archive_last'] < arch_last_day:
        status = 'archive_ended'          # 아카이브 기간 안에 관측이 끝남 → 이을 대상이 아님
    elif len(b) < MIN_OVERLAP:
        status = 'short_overlap'
    elif row['match_last20'] >= 0.9 and bool(b.iloc[-1]['match']):
        status = 'linked'
    elif abs(row['median_ratio'] - 1) > 0.01 and b['ratio'].tail(20).std() < 0.002:
        status = 'ratio'                  # 일정한 비율로 다름: 수정주가(분할 등) 의심
    else:
        status = 'mismatch'
    row['status'] = status
    checks.append(row)
checks = pd.DataFrame(checks)

# ---------- 3. 잇기 ----------
linked = checks[checks['status'] == 'linked']['code']
ext = api[api['code'].isin(linked) & (api['date'] > arch_last_day)].dropna(subset=['official_close'])
merged = pd.concat([
    arch.assign(source='archive'),
    ext.assign(close=ext['official_close'], name=ext['code'].map(names))[['code', 'name', 'date', 'close']]
       .assign(source='api'),
]).sort_values(['code', 'date']).reset_index(drop=True)
merged['raw_ret'] = merged.groupby('code')['close'].pct_change()
merged['ret'] = merged['raw_ret'].where(merged['raw_ret'].abs() <= LIMIT)
seam = merged[(merged['source'] == 'api') & (merged['raw_ret'].abs() > LIMIT)]
merged.to_pickle(a.out_pkl)

last_api = ext.groupby('code')['date'].max()
checks['linked_until'] = checks['code'].map(last_api)
checks['jump_after_link'] = checks['code'].isin(seam['code'])

# ---------- 4. 직접 수집분으로 확인 ----------
collect = None
if a.collect_dir:
    files = sorted(glob.glob(os.path.join(a.collect_dir, '*.csv')))
    api_days = sorted(api['date'].unique())
    prev_day = {api_days[i + 1]: api_days[i] for i in range(len(api_days) - 1)}
    rows = []
    for f in files:
        c = pd.read_csv(f, dtype={'종목코드': str})
        fd = os.path.basename(f)[:10]
        if fd not in prev_day:
            continue
        c['code'] = c['종목코드'].str.zfill(6)
        c['prev'] = pd.to_numeric(c['전일'].astype(str).str.replace(',', ''), errors='coerce')
        c['now'] = pd.to_numeric(c['현재가(종가)'], errors='coerce')
        rows.append(c[['code', 'prev', 'now']].assign(file=fd, date=prev_day[fd], file_date=fd))
    col = pd.concat(rows)
    m = col.merge(merged[['code', 'date', 'close']], on=['code', 'date'], how='inner')
    m_now = col.merge(merged[['code', 'date', 'close']].rename(columns={'date': 'file_date'}),
                      on=['code', 'file_date'], how='inner')
    collect = {
        'files': len(files), 'stocks_in_collection': int(col['code'].nunique()),
        'prev_close_vs_linked (match, compared)': [int(((m['prev'] - m['close']).abs() < 1).sum()), int(len(m))],
        'saved_now_price_vs_official_close (match, compared)':
            [int(((m_now['now'] - m_now['close']).abs() < 1).sum()), int(len(m_now))],
        'saved_now_price_median_abs_pct_diff':
            round(float(((m_now['now'] / m_now['close'] - 1).abs() * 100).median()), 2) if len(m_now) else None,
        'collection_codes_not_in_archive_sector':
            sorted(set(col['code']) - set(names.index)),
    }

checks.to_csv(f'{a.out}/link_check.csv', index=False, encoding='utf-8-sig')

# ---------- 5. 요약 ----------
summary = {
    'sector': a.sector,
    'archive_period': f'{arch["date"].min()} ~ {arch_last_day}',
    'api_period': f'{api["date"].min()} ~ {api["date"].max()}',
    'linked_period_end': merged['date'].max(),
    'n_sector_stocks': int(len(names)),
    'status_counts': checks['status'].value_counts().to_dict(),
    'overlap_period': f'{both["date"].min()} ~ {both["date"].max()}' if len(both) else None,
    'overlap_match (match, compared)': [int(both['match'].sum()), int(len(both))],
    'overlap_match_last_archive_day': [int(both[both['date'] == arch_last_day]['match'].sum()),
                                       int((both['date'] == arch_last_day).sum())],
    'jumps_after_link': seam[['code', 'name', 'date', 'raw_ret']].round(4).values.tolist(),
    'pcb': checks[checks['pcb']][['name', 'status', 'overlap_days', 'overlap_match', 'linked_until']]
        .to_dict('records'),
    'collection_check': collect,
    'note': 'API closePrice 는 2026-09-14 부터 공식 종가가 아니어서, 다음 거래일의 기준가(closePrice − 전일대비)로 되살린 값을 썼다.',
}
json.dump(summary, open(f'{a.out}/link_summary.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1,
          default=str)

# ---------- 6. 그림 ----------
GREY, BLUE, INK, ORANGE = '#B0B8C1', '#3182F6', '#191F28', '#FF9F43'
fig, axes = plt.subplots(1, 2, figsize=(17, 5.6), dpi=150, gridspec_kw={'width_ratios': [1.1, 1]})

ax = axes[0]
cnt = merged.groupby(['date', 'source'])['code'].nunique().unstack(fill_value=0)
x = pd.to_datetime(cnt.index)
ax.fill_between(x, 0, cnt.get('archive', 0), color=GREY, step='post', label='교수 아카이브')
ax.fill_between(x, 0, cnt.get('api', 0), color=BLUE, step='post', label='네이버 API (공식 종가로 되살림)')
ov = pd.to_datetime(both['date'])
if len(ov):
    ax.axvspan(ov.min(), ov.max(), color=ORANGE, alpha=.15, label='겹치는 기간 (대조)')
ax.axvline(pd.Timestamp(NXT_CHANGE), color=INK, lw=.8, ls=':')
ax.text(pd.Timestamp(NXT_CHANGE), ax.get_ylim()[1] * .97, ' 9/14부터 API 종가 ≠ 공식 종가', fontsize=8,
        color=INK, va='top')
ax.set_ylabel('그날 종가가 있는 종목 수')
ax.legend(loc='upper left', bbox_to_anchor=(0, -.08), ncol=3, fontsize=9, frameon=False)
ax.set_title(f'① 자료 출처별 종목 수 · 겹치는 날 일치 {int(both["match"].sum()):,}/{len(both):,}',
             loc='left', fontsize=12, fontweight='bold', color=INK)

ax = axes[1]
lo = pd.Timestamp(a.end_archive) - pd.Timedelta(days=200)
for k, code in enumerate(pcb_codes):
    if code not in names.index:
        continue
    ar = arch[(arch['code'] == code) & (pd.to_datetime(arch['date']) >= lo)]
    ap = api[(api['code'] == code) & (pd.to_datetime(api['date']) >= lo)].dropna(subset=['official_close'])
    base = ar['close'].iloc[-1] if len(ar) else ap['official_close'].iloc[0]
    ax.plot(pd.to_datetime(ar['date']), ar['close'] / base, color=GREY, lw=4.5, alpha=.8,
            label='교수 아카이브' if k == 0 else None)
    ax.plot(pd.to_datetime(ap['date']), ap['official_close'] / base, color=BLUE, lw=1.3,
            label='네이버 API' if k == 0 else None)
    ax.annotate(names[code], (pd.to_datetime(ap['date']).iloc[-1], ap['official_close'].iloc[-1] / base),
                xytext=(4, 0), textcoords='offset points', fontsize=9, color=BLUE, va='center')
ax.axvline(pd.Timestamp(arch_last_day), color=INK, lw=.8, ls='--')
ax.text(pd.Timestamp(arch_last_day), ax.get_ylim()[1], ' 아카이브 마지막 날', fontsize=8, va='top', color=INK)
ax.set_yscale('log')
ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f'{v:g}'))
ax.yaxis.set_minor_formatter(matplotlib.ticker.NullFormatter())
ax.set_ylabel(f'{arch_last_day} 종가 = 1 (로그 눈금)')
ax.legend(loc='upper left', fontsize=9, frameon=False)
ax.set_title('② PCB 4종목: 겹치는 기간에 두 선이 포개지는가', loc='left', fontsize=12, fontweight='bold', color=INK)
for ax in axes:
    for s in ['top', 'right']:
        ax.spines[s].set_visible(False)
plt.tight_layout()
plt.savefig(f'{a.fig}/link_prices.png', bbox_inches='tight')
plt.close()

for k, v in summary.items():
    print(f'{k}: {v}')
print(f'\n완료: {a.out_pkl}, {a.out}/link_*.csv, link_summary.json, {a.fig}/link_prices.png')
