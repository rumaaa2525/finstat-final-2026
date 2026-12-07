"""재무제표 질문 5. 업종 안에서 PBR이 1 아래인 종목은 2년 반 뒤 어떻게 됐는가

    (a) 저PBR 종목의 수와 비중
    (b) ROE가 양수인 종목과 음수인 종목의 이후 수익률 차이
    (c) 저PBR이 해소된 종목과 그대로인 종목

저장소 루트에서 실행 (먼저 sector/link_prices.py, 학교 서버):
    python3 sector/q5_low_pbr.py --clean ~/finstat_final_project/data_processed/clean_q.pkl --fund ~/fundamentals_events.csv

입력
  - clean_q.pkl                       1차 정제 자료 (아카이브 일별 PBR 열: 시장 전체 비교와 직접 계산한 PBR 검증)
  - data_processed/sector_prices.pkl  sector/link_prices.py 결과: 업종 종목 일별 종가 (~9/2 아카이브, 9/3~ API 공식 종가)
  - ~/fundamentals_events.csv         financial_statements/extract_fundamentals.py 결과 (기업실적분석 표가 바뀐 날만 저장)
  - sector/pcb_codes.csv              그림에서 강조할 PCB 종목
  - sector/report_q5_pbr.csv          보고서 재무비율 표의 PBR·BPS·ROE (보고서와 비교)

출력
  - tables/sector/q5_stocks.csv         종목별 시작·끝 PBR, BPS, ROE, 누적 수익률, 해소 여부, PBR 이 1을 처음 넘은 날
  - tables/sector/q5_groups.csv         저PBR × ROE, 저PBR × 해소, PBR≥1 비교군의 수익률
  - tables/sector/q5_market.csv         시장 전체 업종별 저PBR 비중 (아카이브 PBR, 시작 시점)
  - tables/sector/q5_daily_share.csv    업종 안 PBR<1 종목 비중의 일별 추이
  - tables/sector/q5_sensitivity.csv    정의를 바꿨을 때의 결과 (1차 Q9 과 같은 정의, 시장 전체 포함)
  - tables/sector/q5_report_check.csv   보고서 PBR·BPS·ROE vs 실적 표와 주가로 계산한 값
  - tables/sector/q5_summary.json
  - figures/sector/q5_low_pbr.png

정의 (추천값, 이유는 README)
  PBR (기본)      : 그날 종가 ÷ 그날까지 실적 표에 나온 가장 최근 확정 BPS (분기·연간 중 가장 최근 기간, 지배주주 기준).
                    실적 표는 바뀐 날 표 전체가 저장돼 있어 그날 알려져 있던 BPS 를 되살릴 수 있다.
                    아카이브의 PBR 열은 9/2 에서 끝나므로 12/3 까지 같은 방법으로 재려고 직접 계산한다.
                    아카이브 PBR 과 얼마나 같은지 시작·9/2 에서 대조한다. BPS 가 0 이하(완전잠식)면 뺀다.
  저PBR 종목      : 시작 시점(첫 5거래일 안에서 처음 관측된 값) PBR 이 0 초과 1 미만 (1차 Q9 과 같다). 비교군 = 1 이상.
  ROE             : 연간 확정 실적 FY2023 의 ROE(지배주주, %). 시작 때 알려진 값. 양수 / 0 이하로 나눈다 (1차 Q9 과 같다).
  누적 수익률     : 시작일 다음 거래일부터 끝(기본 2026-12-03)까지 하루 수익률의 복리 곱. |하루 수익률| > 30.5% 는 0.
  해소            : 끝 시점(마지막 5거래일 안의 마지막 값) PBR 이 1 이상. 1 미만 = 유지. 끝 5거래일에 값이 없으면 중도 이탈.
  해소의 원인     : log(끝 PBR ÷ 시작 PBR) = log(종가 비율) − log(BPS 비율). 주가가 올라서인지 자본이 줄어서인지 나눈다.
  차이의 검정     : ROE 양수 − 0 이하 누적 수익률 중앙값 차이. p 값은 ROE 이름표를 섞는 순열검정 20,000 회.
                    ROE 부호와 해소 여부의 관계는 Fisher 정확 검정 (양측).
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
import matplotlib.font_manager as fm
import matplotlib.ticker
import numpy as np
import pandas as pd

from sector_io import EXTRACT, default, label_stars, market_pbr_snapshot, read_table

p = argparse.ArgumentParser()
p.add_argument('--clean', default=default('clean'))
p.add_argument('--prices', default=default('prices'))
p.add_argument('--fund', default=default('fund'))
p.add_argument('--market', default=EXTRACT['market'], help='시장 전체 종목별 PBR (clean_q 가 업종 추출본일 때 읽는다)')
p.add_argument('--pcb', default='sector/pcb_codes.csv')
p.add_argument('--report', default='sector/report_q5_pbr.csv')
p.add_argument('--sector', default='전자장비와기기')
p.add_argument('--start', default='2024-04-15')
p.add_argument('--end', default='2026-12-03')
p.add_argument('--end-archive', default='2026-09-02')
p.add_argument('--base-fy', default='2023')
p.add_argument('--snap', type=int, default=5)
p.add_argument('--min-sec', type=int, default=10)
p.add_argument('--n-perm', type=int, default=20000)
p.add_argument('--out', default='tables/sector')
p.add_argument('--fig', default='figures/sector')
p.add_argument('--font', default=None)
a = p.parse_args()
os.makedirs(a.out, exist_ok=True)
os.makedirs(a.fig, exist_ok=True)
rng = np.random.default_rng(0)
LIMIT = 0.305

for fp in [a.font, 'NanumGothic.ttf', 'NanumGothic.otf',
           '/usr/share/fonts/truetype/nanum/NanumGothic.ttf',
           '/usr/share/fonts/truetype/nanum/NanumSquareR.ttf',
           'C:/Windows/Fonts/malgun.ttf', '/System/Library/Fonts/AppleSDGothicNeo.ttc']:
    if fp and os.path.exists(fp):
        fm.fontManager.addfont(fp)
        plt.rcParams['font.family'] = fm.FontProperties(fname=fp).get_name()
        break
plt.rcParams['axes.unicode_minus'] = False


def quarter_end(s):
    m = re.match(r'(\d{4})\D?(\d{1,2})', str(s))
    return pd.Timestamp(int(m.group(1)), int(m.group(2)), 1) + pd.offsets.MonthEnd(0) if m else pd.NaT


# =====================================================================
# 1. 실적 표: BPS (그날 알려진 값), ROE
# =====================================================================
fund = pd.read_csv(a.fund, usecols=['Date', 'Code', 'PeriodType', 'FiscalPeriod', 'IsEstimate', 'roe', 'bps'],
                   dtype={'Code': str, 'FiscalPeriod': str})
fund['Code'] = fund['Code'].str.zfill(6)
fp_ = fund['FiscalPeriod'].astype(str).map(html.unescape)
est_label = fp_.str.contains('(E)', regex=False)
fund['label_fixed'] = est_label & (fund['IsEstimate'] == 0)        # 업종 종목만 세려고 표시해 둔다 (아래 3에서 센다)
fund['IsEstimate'] = np.where(est_label, 1, fund['IsEstimate'])
fund['FiscalPeriod'] = fp_.str.replace('(E)', '', regex=False).str.strip()
fund['Date'] = pd.to_datetime(fund['Date'])
fund = fund[fund['Date'] <= a.end_archive]
fund['fy'] = fund['FiscalPeriod'].str[:4]


def annual(col, fy, codes=None):
    f = fund[(fund['PeriodType'] == 'Y') & (fund['IsEstimate'] == 0) & (fund['fy'] == str(fy)) & fund[col].notna()]
    if codes is not None:
        f = f[f['Code'].isin(codes)]
    return f.sort_values(['Date', 'FiscalPeriod'], kind='mergesort').groupby('Code')[col].last()


roe_all = {fy: annual('roe', fy) for fy in ['2023', '2024', '2025']}

# =====================================================================
# 2. 시장 전체: 아카이브 PBR (1차 Q9 과 같은 정의)
# =====================================================================
cq = read_table(a.clean)
cq = cq[(cq['date'] >= a.start) & (cq['date'] <= a.end_archive)]
if cq['sec'].nunique() > 1:
    # 시장 전체 자료(1차 clean_q)가 있으면 직접 재고, 다른 사람이 쓸 수 있게 종목별 결과를 저장소에 남긴다
    mk = market_pbr_snapshot(cq, a.start, a.end_archive, a.snap, LIMIT)
    for fy in ['2023', '2024', '2025']:
        mk[f'roe_fy{fy}'] = roe_all[fy].reindex(mk.index)
    mk.to_csv(a.market, index_label='code', encoding='utf-8-sig')
    market_src = 'clean_q'
else:
    # 업종 추출본만 있으면 저장소의 시장 전체 결과를 읽는다
    mk = pd.read_csv(a.market, dtype={'code': str}, encoding='utf-8-sig', parse_dates=['start_date'])
    mk['code'] = mk['code'].str.zfill(6)
    mk = mk.set_index('code')
    market_src = a.market
# 시장 전체 ROE: 저장소의 요약(업종 추출본만 있을 때)에는 열로 들어 있다
mk['roe'] = mk[f'roe_fy{a.base_fy}'] if f'roe_fy{a.base_fy}' in mk.columns else roe_all[a.base_fy].reindex(mk.index)
a0 = mk.loc[mk['pbr_start'].notna(), ['start_date', 'pbr_start']]
a1 = mk['pbr_end']
mk = mk[mk['pbr_start'].notna()]                 # 시장 비교는 시작 PBR 이 있는 종목만 (1차 Q9 과 같다)
secs = cq.sort_values('date').groupby('code')['sec'].last()
pb = cq[cq['pbr'].notna() & (cq['pbr'] > 0)].sort_values('date')
arch_daily = pb[pb['code'].isin(secs[secs == a.sector].index)].groupby('date')['pbr'].apply(lambda s: (s < 1).mean() * 100)
del cq, pb

n_sec = mk.groupby('sec').size()
mkt_tab = mk[mk['sec'].isin(n_sec[n_sec >= a.min_sec].index)].groupby('sec').agg(
    n=('pbr_start', 'size'), n_low=('pbr_start', lambda s: int((s < 1).sum())), median_pbr=('pbr_start', 'median'))
mkt_tab['share_low'] = mkt_tab['n_low'] / mkt_tab['n'] * 100
mkt_tab = mkt_tab.sort_values('share_low', ascending=False)
mkt_tab['rank'] = np.arange(1, len(mkt_tab) + 1)
mkt_tab.round(2).to_csv(f'{a.out}/q5_market.csv', encoding='utf-8-sig')
mkt_share = float((mk['pbr_start'] < 1).mean() * 100)
sec_row = mkt_tab.loc[a.sector] if a.sector in mkt_tab.index else None

# =====================================================================
# 3. 업종: 종가와 그날 알려진 BPS 로 PBR 직접 계산
# =====================================================================
px = read_table(a.prices)
px['date'] = pd.to_datetime(px['date'])
px['code'] = px['code'].astype(str).str.zfill(6)
px = px[(px['date'] >= a.start) & (px['date'] <= a.end)].sort_values(['code', 'date'])
names = px.groupby('code')['name'].last()
C = px.pivot(index='date', columns='code', values='close')
R = C.pct_change(fill_method=None)
R.iloc[0] = np.nan
R = R.where(R.abs() <= LIMIT, 0.0)
dates = C.index

fs = fund[fund['Code'].isin(C.columns) & (fund['IsEstimate'] == 0) & fund['bps'].notna()].copy()
fs['q_end'] = fs['FiscalPeriod'].map(quarter_end)
fs['q_first'] = (fs['PeriodType'] == 'Q').astype(int)          # 같은 기간이면 분기 값을 쓴다
snap = fs.sort_values(['Code', 'Date', 'q_end', 'q_first']).groupby(['Code', 'Date']).tail(1)
B = snap.pivot(index='Date', columns='Code', values='bps')
P_ = snap.pivot(index='Date', columns='Code', values='FiscalPeriod')
B = B.reindex(B.index.union(dates)).ffill().reindex(dates).reindex(columns=C.columns)
P_ = P_.reindex(P_.index.union(dates)).ffill().reindex(dates).reindex(columns=C.columns)
PBR = C / B.where(B > 0)
n_label_fixed = int(fund.loc[fund['Code'].isin(C.columns), 'label_fixed'].sum())

n_daily = PBR.notna().sum(axis=1)
full_day = n_daily >= 0.8 * n_daily.median()          # 아카이브에 일부 종목만 저장된 날(예: 2024-09-04, 11-21, 11-22)은 비중이 튀므로 뺀다
share_daily = ((PBR < 1).sum(axis=1) / n_daily * 100)[full_day]
arch_daily = arch_daily[arch_daily.index.isin(share_daily.index)]
pd.DataFrame({'share_own': share_daily.round(2), 'share_archive': arch_daily.reindex(dates).round(2),
              'n_own': n_daily, 'full_day': full_day}).to_csv(f'{a.out}/q5_daily_share.csv', index_label='date', encoding='utf-8-sig')


def snap_value(df, win, first=True):
    sub = df.loc[df.index.isin(win)]
    v = sub.bfill().iloc[0] if first else sub.ffill().iloc[-1]
    d = sub.notna().idxmax() if first else sub.notna()[::-1].idxmax()
    return v, d.where(v.notna())


fw, lw = dates[:a.snap], dates[-a.snap:]
lw_arch = dates[dates <= pd.Timestamp(a.end_archive)][-a.snap:]
pbr_s, d_s = snap_value(PBR, fw)
pbr_e, d_e = snap_value(PBR, lw, first=False)
pbr_e9, d_e9 = snap_value(PBR, lw_arch, first=False)

st = pd.DataFrame({'name': names.reindex(C.columns), 'start_date': d_s, 'pbr_start': pbr_s, 'end_date': d_e, 'pbr_end': pbr_e,
                   'pbr_end_0902': pbr_e9})
st['bps_start'] = [B.at[d, c] if pd.notna(d) else np.nan for c, d in st['start_date'].items()]
st['bps_end'] = [B.at[d, c] if pd.notna(d) else np.nan for c, d in st['end_date'].items()]
st['bps_period_start'] = [P_.at[d, c] if pd.notna(d) else None for c, d in st['start_date'].items()]
st['bps_period_end'] = [P_.at[d, c] if pd.notna(d) else None for c, d in st['end_date'].items()]
st['close_start'] = [C.at[d, c] if pd.notna(d) else np.nan for c, d in st['start_date'].items()]
st['close_end'] = [C.at[d, c] if pd.notna(d) else np.nan for c, d in st['end_date'].items()]
st['pbr_start_archive'] = a0['pbr_start'].reindex(st.index)
st['pbr_0902_archive'] = a1.reindex(st.index)
# 직접 계산한 PBR 이 없으면 아카이브 값으로 채운다
st['pbr_start_src'] = np.where(st['pbr_start'].notna(), 'own', np.where(st['pbr_start_archive'].notna(), 'archive', ''))
st['pbr_start'] = st['pbr_start'].fillna(st['pbr_start_archive'])
for fy in ['2023', '2024', '2025']:
    st[f'roe_fy{fy}'] = roe_all[fy].reindex(st.index)
st['roe'] = st[f'roe_fy{a.base_fy}']

LC = np.log1p(R.fillna(0)).cumsum()


def cumret(start_dates, end):
    out = {}
    last_valid = C.loc[:end].apply(lambda s: s.last_valid_index())
    for c, d0 in start_dates.items():
        d1 = last_valid.get(c)
        if pd.isna(d0) or d1 is None or pd.isna(d1):
            out[c] = np.nan
            continue
        out[c] = (np.exp(LC.at[d1, c] - LC.at[d0, c]) - 1) * 100
    return pd.Series(out)


st['start_date'] = st['start_date'].fillna(a0['start_date'].reindex(st.index))
st['cumret'] = cumret(st['start_date'], pd.Timestamp(a.end))
st['cumret_0902'] = cumret(st['start_date'], pd.Timestamp(a.end_archive))
sector_med_ret = float(st['cumret'].median())

pcb = pd.read_csv(a.pcb, dtype={'code': str}, encoding='utf-8-sig')
pcb_codes = list(pcb['code'].str.zfill(6))
st['pcb'] = st.index.isin(pcb_codes)


def classify(df, ps, pe, roe, thr=1.0):
    d = pd.DataFrame({'ps': ps, 'pe': pe, 'roe': roe}, index=df.index)
    d['low'] = d['ps'] < thr
    d['roe_grp'] = np.select([d['roe'] > 0, d['roe'] <= 0], ['ROE 양수', 'ROE 0 이하'], 'ROE 없음')
    d['resolve'] = np.select([~d['low'], d['pe'].isna(), d['pe'] >= thr], ['비교군', '중도 이탈', '해소'], '유지')
    return d


cl = classify(st, st['pbr_start'], st['pbr_end'], st['roe'])
st['low_pbr'] = cl['low'].where(st['pbr_start'].notna())
st['roe_grp'] = cl['roe_grp']
st['resolve'] = cl['resolve'].where(st['pbr_start'].notna())

# PBR 이 1을 처음 넘은 날, 그 뒤 1 이상이었던 날의 비율
fc, above = {}, {}
for c in st.index[st['low_pbr'] == True]:
    s = PBR[c].loc[st.at[c, 'start_date']:].dropna()
    hit = s[s >= 1]
    fc[c] = hit.index[0] if len(hit) else pd.NaT
    above[c] = round(float((s.loc[hit.index[0]:] >= 1).mean() * 100), 1) if len(hit) else np.nan
st['first_cross'] = pd.Series(fc)
st['share_days_above_after_cross'] = pd.Series(above)
# 해소의 원인: log(PBR 비율) = log(종가 비율) − log(BPS 비율)
st['log_pbr_chg'] = np.log(st['pbr_end'] / st['pbr_start'])
st['log_price_chg'] = np.log(st['close_end'] / st['close_start'])
st['log_bps_chg'] = np.log(st['bps_end'] / st['bps_start'])

# =====================================================================
# 4. 비교와 검정
# =====================================================================
def perm_median_diff(x, y, n_perm=None):
    x, y = np.asarray(x.dropna(), float), np.asarray(y.dropna(), float)
    if len(x) < 3 or len(y) < 3:
        return None, None
    obs = np.median(x) - np.median(y)
    allv = np.r_[x, y]
    n_perm = n_perm or a.n_perm
    perm = rng.permuted(np.tile(allv, (n_perm, 1)), axis=1)
    sims = np.median(perm[:, :len(x)], axis=1) - np.median(perm[:, len(x):], axis=1)
    return round(float(obs), 1), round(float((np.sum(np.abs(sims) >= abs(obs) - 1e-9) + 1) / (n_perm + 1)), 4)


def fisher_p(t):
    """2×2 표 [[a, b], [c, d]] 의 Fisher 정확 검정 (양측)"""
    (a_, b_), (c_, d_) = t
    r1, r2, c1, n = a_ + b_, c_ + d_, a_ + c_, a_ + b_ + c_ + d_
    if n == 0:
        return None

    def pr(x):
        return math.comb(r1, x) * math.comb(r2, c1 - x) / math.comb(n, c1)
    obs = pr(a_)
    lo, hi = max(0, c1 - r2), min(r1, c1)
    return round(min(1.0, sum(pr(x) for x in range(lo, hi + 1) if pr(x) <= obs + 1e-12)), 4)


def summarize(label, ps, pe, roe, ret, thr=1.0, universe=None):
    d = classify(ps.to_frame(), ps, pe, roe, thr)
    d['ret'] = ret
    d = d[d['ps'].notna() & (d['ps'] > 0)]
    L = d[d['low']]
    H = d[~d['low']]
    pos, neg = L[L['roe_grp'] == 'ROE 양수'], L[L['roe_grp'] == 'ROE 0 이하']
    diff, pv = perm_median_diff(pos['ret'], neg['ret'], n_perm=5000 if universe else None)
    t = [[int((pos['resolve'] == '해소').sum()), int((pos['resolve'] == '유지').sum())],
         [int((neg['resolve'] == '해소').sum()), int((neg['resolve'] == '유지').sum())]]
    ok = L[L['resolve'].isin(['해소', '유지'])]
    return dict(case=label, n=len(d), n_low=len(L), share_low=round(len(L) / max(len(d), 1) * 100, 1),
                med_ret_low=round(float(L['ret'].median()), 1), med_ret_high=round(float(H['ret'].median()), 1),
                n_roe_pos=len(pos), med_ret_roe_pos=round(float(pos['ret'].median()), 1) if len(pos) else None,
                n_roe_neg=len(neg), med_ret_roe_neg=round(float(neg['ret'].median()), 1) if len(neg) else None,
                diff_pos_minus_neg=diff, p_diff=pv,
                n_resolved=int((ok['resolve'] == '해소').sum()), n_stayed=int((ok['resolve'] == '유지').sum()),
                n_dropped=int((L['resolve'] == '중도 이탈').sum()),
                resolved_share=round(float((ok['resolve'] == '해소').mean() * 100), 1) if len(ok) else None,
                resolved_share_roe_pos=round(t[0][0] / max(sum(t[0]), 1) * 100, 1),
                resolved_share_roe_neg=round(t[1][0] / max(sum(t[1]), 1) * 100, 1), p_fisher_roe_resolve=fisher_p(t))


sens = [summarize(f'기본 (직접 계산 PBR, FY{a.base_fy} ROE, ~{a.end})', st['pbr_start'], st['pbr_end'], st['roe'], st['cumret'])]
sens.append(summarize(f'끝 = {a.end_archive} (아카이브 마지막 날)', st['pbr_start'], st['pbr_end_0902'], st['roe'], st['cumret_0902']))
sens.append(summarize(f'1차 Q9 과 같은 정의 (아카이브 PBR, ~{a.end_archive})', st['pbr_start_archive'], st['pbr_0902_archive'], st['roe'], st['cumret_0902']))
sens.append(summarize('ROE = FY2024 (기간 중 나온 값)', st['pbr_start'], st['pbr_end'], st['roe_fy2024'], st['cumret']))
sens.append(summarize('저PBR = 0.7 미만', st['pbr_start'], st['pbr_end'], st['roe'], st['cumret'], thr=0.7))
sens.append(summarize(f'시장 전체 (1차 Q9 재계산, 아카이브 PBR, ~{a.end_archive})', mk['pbr_start'], mk['pbr_end'], mk['roe'], mk['cumret'], universe=True))
sens_df = pd.DataFrame(sens)
sens_df.to_csv(f'{a.out}/q5_sensitivity.csv', index=False, encoding='utf-8-sig')
base = sens[0]


def gstats(d, unit, grp):
    return dict(unit=unit, group=grp, n=len(d), median_ret=round(float(d['cumret'].median()), 1) if len(d) else None,
                mean_ret=round(float(d['cumret'].mean()), 1) if len(d) else None,
                share_up=round(float((d['cumret'] > 0).mean() * 100), 1) if len(d) else None,
                beat_sector_median=round(float((d['cumret'] > sector_med_ret).mean() * 100), 1) if len(d) else None,
                median_pbr_start=round(float(d['pbr_start'].median()), 2) if len(d) else None,
                median_pbr_end=round(float(d['pbr_end'].median()), 2) if len(d) else None,
                median_log_price=round(float(d['log_price_chg'].median()), 3) if len(d) else None,
                median_log_bps=round(float(d['log_bps_chg'].median()), 3) if len(d) else None)


L = st[st['low_pbr'] == True]
H = st[st['low_pbr'] == False]
rows = [gstats(st[st['pbr_start'].notna()], '업종 전체', '전체'), gstats(H, '비교군', 'PBR≥1'), gstats(L, '저PBR', '전체')]
for g in ['ROE 양수', 'ROE 0 이하', 'ROE 없음']:
    rows.append(gstats(L[L['roe_grp'] == g], '저PBR × ROE', g))
    rows.append(gstats(H[H['roe_grp'] == g], 'PBR≥1 × ROE', g))
for rz in ['해소', '유지', '중도 이탈']:
    rows.append(gstats(L[L['resolve'] == rz], '저PBR × 해소', rz))
    for g in ['ROE 양수', 'ROE 0 이하']:
        rows.append(gstats(L[(L['resolve'] == rz) & (L['roe_grp'] == g)], '저PBR × 해소 × ROE', f'{rz} / {g}'))
groups = pd.DataFrame(rows)
groups.to_csv(f'{a.out}/q5_groups.csv', index=False, encoding='utf-8-sig')
dres, pres = perm_median_diff(L.loc[L['resolve'] == '해소', 'cumret'], L.loc[L['resolve'] == '유지', 'cumret'])
dlh, plh = perm_median_diff(L['cumret'], H['cumret'])
res = L[L['resolve'] == '해소']
price_driven = int(((res['log_price_chg'] > 0) & (res['log_price_chg'] >= -res['log_bps_chg'])).sum())

# 직접 계산한 PBR 과 아카이브 PBR 대조
chk = {}
for nm, own, arch in [('start', 'pbr_start', 'pbr_start_archive'), ('0902', 'pbr_end_0902', 'pbr_0902_archive')]:
    m = st[own].notna() & st[arch].notna() & (st['pbr_start_src'] == 'own' if nm == 'start' else True)
    r_ = st.loc[m, own] / st.loc[m, arch]
    chk[nm] = dict(n=int(m.sum()), median_ratio=round(float(r_.median()), 3), within_10pct=round(float((abs(r_ - 1) <= .1).mean() * 100), 1),
                   same_side_of_1=round(float(((st.loc[m, own] < 1) == (st.loc[m, arch] < 1)).mean() * 100), 1))

# =====================================================================
# 5. 보고서와 비교
# =====================================================================
def year_end_pbr(c, fy):
    s = C[c].loc[:f'{fy}-12-31'].dropna() if c in C.columns else pd.Series(dtype=float)
    if s.empty or s.index[-1] < pd.Timestamp(f'{fy}-12-01'):
        return np.nan
    b = annual('bps', fy, [c]).get(c, np.nan)
    return s.iloc[-1] / b if pd.notna(b) and b > 0 else np.nan


rep_rows = []
if os.path.exists(a.report):
    rp = pd.read_csv(a.report, dtype={'code': str, 'fy': str}, encoding='utf-8-sig')
    rp['code'] = rp['code'].str.zfill(6)
    for _, r_ in rp.iterrows():
        row = r_.to_dict()
        c, fy = r_['code'], r_['fy']
        row.update(table_bps=annual('bps', fy, [c]).get(c, np.nan), table_roe=annual('roe', fy, [c]).get(c, np.nan),
                   calc_year_end_pbr=round(year_end_pbr(c, fy), 2) if pd.notna(year_end_pbr(c, fy)) else None,
                   pbr_now=round(float(st.at[c, 'pbr_end']), 2) if c in st.index and pd.notna(st.at[c, 'pbr_end']) else None,
                   pbr_start=round(float(st.at[c, 'pbr_start']), 2) if c in st.index else None,
                   resolve=st.at[c, 'resolve'] if c in st.index else None)
        rep_rows.append(row)
rep = pd.DataFrame(rep_rows)
rep.to_csv(f'{a.out}/q5_report_check.csv', index=False, encoding='utf-8-sig')

out = st.drop(columns=[]).copy()
for c in ['start_date', 'end_date', 'first_cross']:
    out[c] = pd.to_datetime(out[c]).dt.strftime('%Y-%m-%d')
out.round(3).sort_values('pbr_start').to_csv(f'{a.out}/q5_stocks.csv', index_label='code', encoding='utf-8-sig')

# =====================================================================
# 6. 요약
# =====================================================================
summary = {
    'n_stocks_prices': int(C.shape[1]), 'n_with_pbr_start': int(st['pbr_start'].notna().sum()),
    'pbr_start_source': st['pbr_start_src'].value_counts().to_dict(), 'estimate_label_rows_fixed': n_label_fixed,
    'start_window': [str(pd.Timestamp(fw[0]).date()), str(pd.Timestamp(fw[-1]).date())],
    'end_window': [str(pd.Timestamp(lw[0]).date()), str(pd.Timestamp(lw[-1]).date())],
    'own_vs_archive_pbr': chk,
    'sector_low_n': base['n_low'], 'sector_low_share': base['share_low'], 'sector_median_pbr_start': round(float(st['pbr_start'].median()), 2),
    'market_source': market_src, 'market_low_share': round(mkt_share, 1), 'market_n': int(len(mk)),
    'sector_rank_low_share': int(sec_row['rank']) if sec_row is not None else None, 'n_sectors_ranked': int(len(mkt_tab)),
    'n_partial_days_dropped': int((~full_day).sum()),
    'share_low_end': round(float(share_daily.iloc[-1]), 1), 'share_low_min': round(float(share_daily.min()), 1),
    'share_low_min_date': str(share_daily.idxmin().date()), 'share_low_max': round(float(share_daily.max()), 1),
    'share_low_max_date': str(share_daily.idxmax().date()),
    'sector_median_cumret': round(sector_med_ret, 1),
    'low_minus_high_median_ret': dlh, 'p_low_vs_high': plh,
    'resolved_minus_stayed_median_ret': dres, 'p_resolved_vs_stayed': pres,
    'resolved_price_driven': price_driven, 'n_resolved': int(len(res)),
    'first_cross_median': str(pd.to_datetime(res['first_cross']).median().date()) if len(res) else None,
    'base': base, 'sensitivity': sens_df.to_dict('records'),
    'groups': groups.to_dict('records'),
    'pcb': out[out['pcb']][['name', 'pbr_start', 'pbr_end', 'roe', 'cumret', 'resolve', 'first_cross']].to_dict('records'),
    'low_pbr_stocks': out[out['low_pbr'] == True][['name', 'pbr_start', 'pbr_end', 'roe', 'cumret', 'resolve', 'first_cross']].to_dict('records'),
    'report_check': rep.to_dict('records'),
}
with open(f'{a.out}/q5_summary.json', 'w', encoding='utf-8') as f:
    json.dump(summary, f, ensure_ascii=False, indent=2, default=lambda o: o.item() if hasattr(o, 'item') else str(o))

# =====================================================================
# 7. 그림
# =====================================================================
GREY, BLUE, RED, INK, SUB, LG, ORANGE, GREEN = '#B0B8C1', '#3182F6', '#F04452', '#191F28', '#6B7684', '#E5E8EB', '#FF9500', '#00B386'
COLORS = {'007810': BLUE, '353200': RED, '222800': GREEN, '090460': ORANGE, '051370': '#8B5CF6'}
fig = plt.figure(figsize=(18, 12.5), dpi=150)
gs = fig.add_gridspec(2, 2, width_ratios=[1.05, 1], hspace=.4, wspace=.25)
axs = [fig.add_subplot(gs[i, j]) for i in range(2) for j in range(2)]
for ax in axs:
    for s_ in ['top', 'right']:
        ax.spines[s_].set_visible(False)

# ① 업종 안 저PBR 비중의 추이
ax = axs[0]
ax.plot(share_daily.index, share_daily, color=BLUE, lw=2, label='업종 안 PBR<1 비중 (종가 ÷ 그날 알려진 BPS)')
if len(arch_daily):
    ax.plot(arch_daily.index, arch_daily, color=GREY, lw=1.2, ls='--', label=f'아카이브 PBR 열 (~{a.end_archive})')
ax.axhline(mkt_share, color=INK, lw=1, ls=':')
ax.text(share_daily.index[len(share_daily) // 3], mkt_share, f'시장 전체 시작 {mkt_share:.0f}% (1차 정제 자료)', va='bottom', ha='center', fontsize=9,
        color=INK, bbox=dict(boxstyle='round,pad=.15', fc='white', ec='none', alpha=.85))
for d_, v_ in [(share_daily.index[0], share_daily.iloc[0]), (share_daily.index[-1], share_daily.iloc[-1]),
               (share_daily.idxmax(), share_daily.max()), (share_daily.idxmin(), share_daily.min())]:
    ax.scatter([d_], [v_], color=BLUE, s=30, zorder=4)
    ax.annotate(f'{v_:.0f}%\n{d_:%y.%m}', (d_, v_), xytext=(0, 8), textcoords='offset points', ha='center', fontsize=8.5, color=BLUE)
ax.set_ylim(0, max(100, share_daily.max() * 1.15))
ax.set_ylabel('PBR 1 미만 종목 비중 (%)')
ax.legend(loc='lower left', fontsize=9, frameon=False)
rk_txt = f" · 시장 {len(mkt_tab)}개 업종 중 {int(sec_row['rank'])}위" if sec_row is not None else ''
ax.set_title('① 업종 안 저PBR 종목의 수와 비중', loc='left', fontsize=13, fontweight='bold', color=INK, pad=20)
ax.text(0, 1.01, f"시작 {base['n_low']}개 / {base['n']}개 ({base['share_low']:.0f}%){rk_txt} · 끝 {share_daily.iloc[-1]:.0f}%",
        transform=ax.transAxes, fontsize=9, color=SUB)

# ② 저PBR 종목의 누적 수익률: ROE 양수 vs 0 이하, 비교군
ax = axs[1]
cats = [('ROE 양수', L[L['roe_grp'] == 'ROE 양수'], BLUE), ('ROE 0 이하', L[L['roe_grp'] == 'ROE 0 이하'], RED), ('PBR≥1 비교군', H, GREY)]
for i, (lab, d, col) in enumerate(cats):
    y = 1 + d['cumret'].dropna() / 100
    y = y.clip(lower=0.05)
    x = i + rng.uniform(-.22, .22, len(y))
    res_m = d.loc[y.index, 'resolve'] == '해소'
    ax.scatter(x[res_m.values], y[res_m.values], s=34, color=col, alpha=.85, edgecolor='white', lw=.4)
    ax.scatter(x[~res_m.values], y[~res_m.values], s=34, facecolor='white', edgecolor=col, lw=1.2)
    if len(y):
        med = y.median()
        ax.hlines(med, i - .32, i + .32, color=INK, lw=2.2)
        ax.text(i + .34, med, f'{(med - 1) * 100:+.0f}%', va='center', fontsize=10, color=INK, fontweight='bold')
    for c in d.index[d['pcb']]:
        if c in y.index:
            ax.annotate(d.at[c, 'name'], (x[list(y.index).index(c)], y[c]), xytext=(5, 3), textcoords='offset points',
                        fontsize=8.5, color=COLORS.get(c, BLUE), fontweight='bold')
ax.set_yscale('log')
ax.set_yticks([.1, .2, .5, 1, 2, 3, 5, 10, 20])
ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f'{(v - 1) * 100:+.0f}%'))
ax.yaxis.set_minor_formatter(matplotlib.ticker.NullFormatter())
lo_y = min(1 + st['cumret'].min() / 100, .9) if st['cumret'].notna().any() else .5
ax.set_ylim(max(.02, lo_y * .8), (1 + st['cumret'].max() / 100) * 1.3 if st['cumret'].notna().any() else 10)
ax.axhline(1, color=INK, lw=.8)
ax.set_xticks(range(3))
ax.set_xticklabels([f'저PBR · {lab}\n{len(d)}종목' if i < 2 else f'{lab}\n{len(d)}종목' for i, (lab, d, _) in enumerate(cats)])
ax.set_xlim(-.6, 2.8)
ax.set_ylabel(f'누적 수익률 (~{a.end}, 로그축)')
ax.set_title('② 저PBR 종목의 이후 수익률: ROE 양수 vs 0 이하', loc='left', fontsize=13, fontweight='bold', color=INK, pad=20)
ax.text(0, 1.01, f"막대 = 중앙값 · 채운 점 = 저PBR 해소 · 빈 점 = 유지 · 중앙값 차이 {base['diff_pos_minus_neg']}%p (p={base['p_diff']})",
        transform=ax.transAxes, fontsize=9, color=SUB)

# ③ 시작 PBR → 끝 PBR
ax = axs[2]
m_ = st['pbr_start'].notna() & st['pbr_end'].notna()
ax.scatter(st.loc[m_ & (st['low_pbr'] == False), 'pbr_start'], st.loc[m_ & (st['low_pbr'] == False), 'pbr_end'], s=20, color=LG, edgecolor=GREY, lw=.4, label='시작 PBR≥1')
for g, col in [('ROE 양수', BLUE), ('ROE 0 이하', RED), ('ROE 없음', ORANGE)]:
    d = st[m_ & (st['low_pbr'] == True) & (st['roe_grp'] == g)]
    if len(d):
        ax.scatter(d['pbr_start'], d['pbr_end'], s=46, color=col, edgecolor=INK, lw=.4, label=f'저PBR · {g} ({len(d)})', zorder=3)
for c, r_ in st[m_ & st['pcb']].iterrows():
    off = {'007810': (-6, 6), '353200': (6, -12)}.get(c, (5, 4))
    ax.annotate(r_['name'], (r_['pbr_start'], r_['pbr_end']), xytext=off, textcoords='offset points', fontsize=8.5,
                ha='right' if off[0] < 0 else 'left',
                color=COLORS.get(c, BLUE), fontweight='bold')
ax.set_xscale('log')
ax.set_yscale('log')
ax.axvline(1, color=INK, lw=.8)
ax.axhline(1, color=INK, lw=.8)
lims = [min(st.loc[m_, ['pbr_start', 'pbr_end']].min().min(), .2) * .8, st.loc[m_, ['pbr_start', 'pbr_end']].max().max() * 1.3]
ax.plot(lims, lims, color=GREY, lw=.8, ls=':')
ax.set_xlim(lims)
ax.set_ylim(lims)
for axis in [ax.xaxis, ax.yaxis]:
    axis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f'{v:g}'))
ax.text(.03, .97, f"해소 {base['n_resolved']}개", transform=ax.transAxes, va='top', fontsize=11, color=INK, fontweight='bold')
ax.text(.03, .03, f"유지 {base['n_stayed']}개", transform=ax.transAxes, va='bottom', fontsize=11, color=INK, fontweight='bold')
ax.set_xlabel(f'시작 PBR ({pd.Timestamp(fw[0]):%Y-%m-%d} 무렵, 로그축)')
ax.set_ylabel(f'끝 PBR ({pd.Timestamp(lw[-1]):%Y-%m-%d} 무렵, 로그축)')
ax.legend(loc='lower right', fontsize=8.5, frameon=False)
ax.set_title('③ 저PBR이 해소된 종목과 그대로인 종목', loc='left', fontsize=13, fontweight='bold', color=INK, pad=20)
ax.text(0, 1.01, f"해소 비율: ROE 양수 {base['resolved_share_roe_pos']}% · 0 이하 {base['resolved_share_roe_neg']}% (Fisher p={base['p_fisher_roe_resolve']}) · "
        f"해소 {len(res)}개 중 주가 상승이 주된 원인 {price_driven}개", transform=ax.transAxes, fontsize=9, color=SUB)

# ④ 보고서의 PBR vs 계산한 PBR
ax = axs[3]
stars = []
if len(rep):
    for k, (c, g_) in enumerate(rep.groupby('code', sort=False)):
        col = COLORS.get(c, GREY)
        xs, ys = [], []
        for fy in ['2024', '2025']:
            v = year_end_pbr(c, fy)
            xs.append(int(fy)); ys.append(v)
        if c in st.index and pd.notna(st.at[c, 'pbr_end']):
            xs.append(2026); ys.append(st.at[c, 'pbr_end'])
        ax.plot(xs, ys, color=col, lw=2, marker='o', label=f"{g_['name'].iloc[0]} (시작 PBR {st.at[c, 'pbr_start']:.2f})" if c in st.index else g_['name'].iloc[0])
        for _, b_ in g_.iterrows():
            if b_['kind'] == 'F':      # 전망: 별, 종목끼리 겹치지 않게 조금씩 옆으로
                ax.scatter([int(b_['fy']) + (k - 2) * 0.05], [b_['report_pbr']], marker='*', s=110,
                           color=col, edgecolor=INK, lw=.5, zorder=5)
                stars.append((int(b_['fy']) + (k - 2) * 0.05, b_['report_pbr'], col, c,
                              f"{b_['broker'].replace('증권', '')} {pd.Timestamp(b_['published']):%-m/%-d}"))
            else:                      # 실적: 계산한 점을 감싸는 굵은 빈 원 (같은 값이면 점이 원 한가운데)
                ax.scatter([int(b_['fy'])], [b_['report_pbr']], marker='o', s=230, facecolors='none',
                           edgecolors=col, lw=2.2, zorder=5)
    ax.set_yscale('log')
    ax.set_yticks([.3, .5, 1, 2, 3, 5, 10])
    ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f'{v:g}'))
    ax.yaxis.set_minor_formatter(matplotlib.ticker.NullFormatter())
    ax.axhline(1, color=INK, lw=.8)
    ax.set_xticks([2023, 2024, 2025, 2026])
    ax.set_xticklabels(['2023년 말', '2024년 말', '2025년 말', f'2026년\n(★ 전망, ● {pd.Timestamp(lw[-1]):%m/%d})'])
    ax.legend(loc='upper left', ncol=3, fontsize=8.5, frameon=False, bbox_to_anchor=(0, -.12))
    label_stars(ax, stars)
ax.set_ylabel('PBR (배, 로그축)')
ax.set_title('④ 보고서의 PBR(○ 실적, ★ 전망)과 주가·실적 표로 계산한 PBR(선·점)', loc='left', fontsize=13, fontweight='bold', color=INK, pad=20)
ax.text(0, 1.01, '선·점 = 연말 종가 ÷ 그해 BPS (2026은 마지막 날 종가 ÷ 그날 알려진 BPS) · 점이 원 한가운데 = 보고서 실적과 같음', transform=ax.transAxes, fontsize=9, color=SUB)

fig.text(.01, .0, f"전자장비와기기 보통주 · 주가 {a.start} ~ {a.end} (~{a.end_archive} 교수 아카이브, 이후 네이버 공식 종가) · "
         f"BPS·ROE = 아카이브 기업실적분석 표 · 시장 전체 = 1차 정제 자료의 아카이브 PBR", fontsize=9, color=SUB)
fig.savefig(f'{a.fig}/q5_low_pbr.png', bbox_inches='tight', facecolor='white')
print(json.dumps({k: v for k, v in summary.items() if k not in ('report_check', 'groups', 'sensitivity', 'low_pbr_stocks')},
                 ensure_ascii=False, indent=1, default=str))
print(sens_df.to_string(index=False))
print(groups.to_string(index=False))
print(rep.to_string(index=False))
