"""발표 조건 2. 전체 시장 안에서 전자장비와기기 업종의 위치 (1차 결과와 이어서)

저장소 루트에서 실행 (서버 없이 저장소 파일만으로 돈다):
    python3 sector/market_position.py

입력
  - tables/common/q2/q2_1_sector_daily_vw.csv  1차 Q2: 56개 업종의 일별 수익률 (시총 가중), 2024-04-15 ~ 2026-09-02
  - tables/common/q2/q2_1_sector_daily_ew.csv  〃 (동일 가중)
  - tables/common/q2/q2_2_sector_total.csv     1차 Q2: 업종별 2년 반 성과 (처음·마지막 20거래일 평균 수준 비교)
  - tables/common/q1/q1_1_end.csv              1차 Q1: 종목별 마지막 20거래일 평균 시가총액 (9/3 이후 시총 가중치의 출발점)
  - tables/common/q1/q1_4_sector_share.csv     1차 Q1: 업종의 시장 시가총액 비중 (시작 → 끝)
  - data/sector/naver_index.csv                sector/fetch_naver_index.py: 코스피·코스닥 지수
  - data/sector/naver_prices.csv               sector/fetch_naver_prices.py: 업종 종목 공식 종가 (2025-12 ~ 2026-12)
  - tables/sector/link_check.csv               sector/link_prices.py: 아카이브와 이어진 종목

출력
  - tables/sector/position_sectors.csv   56개 업종의 2년 반 성과와 순위 (1차 Q2 표에 순위를 붙인 것)
  - tables/sector/position_blocks.csv    60거래일 구간마다 업종 순위 (56개 중)
  - tables/sector/position_daily.csv     업종(시총·동일 가중)과 코스피·코스닥의 일별 누적 수익률, ~12/3
  - tables/sector/position_summary.json
  - figures/sector/market_position.png

정의
  업종 수익률   : 1차 Q2와 같다. 시총 가중 = 전일 시가총액 비중으로 가중한 종목 수익률 평균 (업종 지수처럼 '돈'의 관점),
                  동일 가중 = 그날 거래된 종목 수익률의 단순 평균 ('보통 종목'의 관점). 하루 ±30.5% 초과는 0.
  2년 반 성과   : 1차 Q2와 같다. 처음 20거래일 평균 수준 대비 마지막 20거래일 평균 수준 (2024-04-15 ~ 2026-09-02).
  시장 기준선   : 코스피 지수(시총 가중). 업종에 코스닥 종목이 많아 코스닥도 함께 그린다.
                  1차의 '업종 동일 가중 성과의 중앙값'은 업종 56개 안에서의 기준선으로 쓴다.
  9/3 ~ 12/3    : 다른 업종은 자료가 9/2 에 끝나므로 순위는 9/2 까지만 낸다. 이 업종만 네이버 API 공식 종가로 이어 그린다.
                  시총 가중치 = 종목의 마지막 20거래일 평균 시가총액(1차 Q1) × 9/2 이후 가격 변화.
                  이 근사가 맞는지는 아카이브와 API가 겹치는 기간(2025-12 ~ 9/2)에 1차의 업종 일별 수익률과 견줘 확인한다.
  베타          : 업종 일별 수익률을 코스피 일별 수익률에 회귀한 기울기 (코스피가 1% 움직일 때 업종이 몇 % 움직이나).
                  1차 자료는 휴장·수집 누락일이 있어 코스피도 1차 자료의 날짜에 맞춰 수익률을 다시 계산한다.
                  공휴일에 저장된 날(업종 수익률 0)은 뺀다.
"""
import argparse
import json
import os

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import matplotlib.font_manager as fm
import numpy as np
import pandas as pd

p = argparse.ArgumentParser()
p.add_argument('--sector', default='전자장비와기기')
p.add_argument('--common', default='tables/common')
p.add_argument('--index', default='data/sector/naver_index.csv')
p.add_argument('--prices', default='data/sector/naver_prices.csv')
p.add_argument('--link-check', default='tables/sector/link_check.csv')
p.add_argument('--end-archive', default='2026-09-02')
p.add_argument('--end', default='2026-12-03')
p.add_argument('--out', default='tables/sector')
p.add_argument('--fig', default='figures/sector')
p.add_argument('--font', default=None)
a = p.parse_args()
os.makedirs(a.out, exist_ok=True)
os.makedirs(a.fig, exist_ok=True)
SEC, LIMIT, WIN, BLOCK = a.sector, 0.305, 20, 60

for fp in [a.font, 'NanumGothic.ttf', 'NanumGothic.otf',
           '/usr/share/fonts/truetype/nanum/NanumGothic.ttf',
           'C:/Windows/Fonts/malgun.ttf', '/System/Library/Fonts/AppleSDGothicNeo.ttc']:
    if fp and os.path.exists(fp):
        fm.fontManager.addfont(fp)
        plt.rcParams['font.family'] = fm.FontProperties(fname=fp).get_name()
        break
plt.rcParams['axes.unicode_minus'] = False

rd = lambda f: pd.read_csv(f, encoding='utf-8-sig')

# =====================================================================
# 1. 1차 결과 안에서의 위치 (~9/2)
# =====================================================================
vw = rd(f'{a.common}/q2/q2_1_sector_daily_vw.csv').set_index('date')
ew = rd(f'{a.common}/q2/q2_1_sector_daily_ew.csv').set_index('date')
vw.index, ew.index = pd.to_datetime(vw.index), pd.to_datetime(ew.index)
tot = rd(f'{a.common}/q2/q2_2_sector_total.csv')
S = len(tot)
tot['rank_vw'] = tot['total_vw_pct'].rank(ascending=False).astype(int)
tot['rank_ew'] = tot['total_ew_pct'].rank(ascending=False).astype(int)
tot.to_csv(f'{a.out}/position_sectors.csv', index=False, encoding='utf-8-sig')
me = tot.set_index('sector').loc[SEC]

share = rd(f'{a.common}/q1/q1_4_sector_share.csv').set_index('sector')
share['rank_start'] = share['start'].rank(ascending=False).astype(int)
share['rank_end'] = share['end'].rank(ascending=False).astype(int)

# 60거래일 구간 (1차 Q2와 같은 나눔: 마지막 구간이 30일 미만이면 앞 구간에 붙인다)
T = len(vw)
blocks, st = [], 0
while st < T:
    en = min(st + BLOCK, T)
    if T - en < BLOCK // 2:
        en = T
    blocks.append((st, en))
    st = en
brows = []
for i, (s0, e0) in enumerate(blocks):
    bv = (1 + vw.iloc[s0:e0]).prod() - 1
    be = (1 + ew.iloc[s0:e0]).prod() - 1
    brows.append({'block': i + 1, 'start': vw.index[s0].date(), 'end': vw.index[e0 - 1].date(), 'days': e0 - s0,
                  'ret_vw_pct': round(bv[SEC] * 100, 1), 'rank_vw': int(bv.rank(ascending=False)[SEC]),
                  'ret_ew_pct': round(be[SEC] * 100, 1), 'rank_ew': int(be.rank(ascending=False)[SEC]),
                  'top_sector_vw': bv.idxmax(), 'n_sectors': len(bv)})
bl = pd.DataFrame(brows)
bl.to_csv(f'{a.out}/position_blocks.csv', index=False, encoding='utf-8-sig')

# =====================================================================
# 2. 시장 지수와 9/3 이후 잇기
# =====================================================================
ix = rd(a.index)
ix['date'] = pd.to_datetime(ix['date'])
ix = ix.pivot(index='date', columns='index', values='close').sort_index()

pr = rd(a.prices)
pr['code'] = pr['code'].astype(str).str.zfill(6)
pr['date'] = pd.to_datetime(pr['date'])
lk = rd(a.link_check)
lk['code'] = lk['code'].astype(str).str.zfill(6)
linked = set(lk.loc[lk['status'] == 'linked', 'code'])
px = pr[pr['code'].isin(linked)].pivot(index='date', columns='code', values='official_close').sort_index().loc[:a.end]
r = px.pct_change(fill_method=None)
r = r.where(r.abs() <= LIMIT, 0.0)

cap = rd(f'{a.common}/q1/q1_1_end.csv')
cap['code'] = cap['code'].astype(str).str.zfill(6)
cap = cap[cap['sector'] == SEC].set_index('code')['cap']
end_a = pd.Timestamp(a.end_archive)


def api_sector_returns(dates, anchor):
    """API 종가로 만든 업종 일별 수익률. 시총 가중치 = 9/2 무렵 평균 시총 × anchor 대비 전일 가격"""
    codes = [c for c in px.columns if c in cap.index]
    rel = px[codes].shift(1).div(px.loc[anchor, codes])          # 전일 가격 / anchor 가격
    w = rel.mul(cap[codes]).loc[dates]
    rr = r[codes].loc[dates]
    ok = rr.notna() & w.notna()
    v = (rr.where(ok, 0) * w.where(ok, 0)).sum(axis=1) / w.where(ok, 0).sum(axis=1)
    e = r.loc[dates].mean(axis=1)                                 # 동일 가중: 그날 수익률이 있는 이은 종목 전부
    return v, e


# 겹치는 기간 확인: 1차 업종 일별 수익률 vs API로 다시 만든 값 (휴장·누락 날짜가 달라 두 자료에 다 있는 연속 거래일만)
ov = [d for d in vw.index if px.index[0] < d <= end_a and d in px.index]
ov = [d for d in ov if px.index[px.index.get_loc(d) - 1] == vw.index[vw.index.get_loc(d) - 1]]
v_api, e_api = api_sector_returns(ov, end_a)
chk = pd.DataFrame({'vw_1st': vw.loc[ov, SEC], 'vw_api': v_api, 'ew_1st': ew.loc[ov, SEC], 'ew_api': e_api})
chk = chk[(chk['vw_1st'] != 0)]
check = {'days': len(chk),
         'corr_vw': round(chk['vw_1st'].corr(chk['vw_api']), 4), 'corr_ew': round(chk['ew_1st'].corr(chk['ew_api']), 4),
         'median_abs_diff_vw_pctp': round((chk['vw_1st'] - chk['vw_api']).abs().median() * 100, 3),
         'median_abs_diff_ew_pctp': round((chk['ew_1st'] - chk['ew_api']).abs().median() * 100, 3),
         'cum_vw_1st_pct': round(((1 + chk['vw_1st']).prod() - 1) * 100, 1), 'cum_vw_api_pct': round(((1 + chk['vw_api']).prod() - 1) * 100, 1),
         'cum_ew_1st_pct': round(((1 + chk['ew_1st']).prod() - 1) * 100, 1), 'cum_ew_api_pct': round(((1 + chk['ew_api']).prod() - 1) * 100, 1)}

# 9/3 ~ 12/3
post = px.index[(px.index > end_a)]
v_post, e_post = api_sector_returns(post, end_a)
sec_v = pd.concat([vw[SEC], v_post])
sec_e = pd.concat([ew[SEC], e_post])
d0 = vw.index[0]
days = sec_v.index
ixr = ix.reindex(ix.index.union(days)).ffill().loc[days]          # 1차 날짜에 맞춘 지수
daily = pd.DataFrame({
    'sector_vw': (1 + sec_v).cumprod() - 1, 'sector_ew': (1 + sec_e).cumprod() - 1,
    'KOSPI': ixr['KOSPI'] / ixr.loc[d0, 'KOSPI'] - 1, 'KOSDAQ': ixr['KOSDAQ'] / ixr.loc[d0, 'KOSDAQ'] - 1,
    'source': np.where(days <= end_a, '1차 Q2', '네이버 API')})
daily.round(5).to_csv(f'{a.out}/position_daily.csv', index_label='date', encoding='utf-8-sig')

# 1차와 같은 정의(처음·마지막 20거래일 평균 수준)의 코스피 성과
lvl = 1 + daily.loc[:end_a, ['KOSPI', 'KOSDAQ']]
def total20(s):
    return (s.iloc[-WIN:].mean() / s.iloc[:WIN].mean() - 1) * 100
kospi_tot, kosdaq_tot = total20(lvl['KOSPI']), total20(lvl['KOSDAQ'])

# 베타·상관 (~9/2, 1차 날짜 기준, 공휴일 저장일 제외)
kr = ixr['KOSPI'].pct_change()
mask = (days <= end_a) & (days > d0) & (vw[SEC].reindex(days).fillna(0) != 0) & (kr.abs() > 0)
def beta(y, x):
    return float(np.polyfit(x, y, 1)[0]), float(np.corrcoef(x, y)[0, 1])
b_v, c_v = beta(sec_v[mask].values, kr[mask].values)
b_e, c_e = beta(sec_e[mask].values, kr[mask].values)
mask2 = (days > end_a)
b_v2, c_v2 = beta(sec_v[mask2].values, kr[mask2].values)

# 9/2 → 12/3
seg = daily.loc[end_a:]
post_ret = {k: round(((1 + seg[k].iloc[-1]) / (1 + seg[k].iloc[0]) - 1) * 100, 1) for k in ['sector_vw', 'sector_ew', 'KOSPI', 'KOSDAQ']}
peak_day = daily['sector_vw'].idxmax()

summary = {
    'period_1st': f'{d0.date()} ~ {end_a.date()}', 'n_sectors': S,
    'total_vw_pct': me['total_vw_pct'], 'rank_vw': int(me['rank_vw']),
    'total_ew_pct': me['total_ew_pct'], 'rank_ew': int(me['rank_ew']),
    'sector_ew_median_pct': round(tot['total_ew_pct'].median(), 1), 'sector_vw_median_pct': round(tot['total_vw_pct'].median(), 1),
    'kospi_total_pct': round(kospi_tot, 1), 'kosdaq_total_pct': round(kosdaq_tot, 1),
    'share_start_pct': share.loc[SEC, 'start'], 'share_end_pct': share.loc[SEC, 'end'],
    'share_rank': f"{share.loc[SEC, 'rank_start']} → {share.loc[SEC, 'rank_end']} (/{len(share)})",
    'blocks_top5_vw': int((bl['rank_vw'] <= 5).sum()), 'blocks_bottom5_vw': int((bl['rank_vw'] > S - 5).sum()),
    'blocks_top5_ew': int((bl['rank_ew'] <= 5).sum()), 'blocks_bottom5_ew': int((bl['rank_ew'] > S - 5).sum()),
    'beta_vw': round(b_v, 2), 'corr_vw': round(c_v, 2), 'beta_ew': round(b_e, 2), 'corr_ew': round(c_e, 2),
    'beta_vw_after_9_2': round(b_v2, 2), 'corr_vw_after_9_2': round(c_v2, 2), 'beta_days': int(mask.sum()),
    'cum_to_9_2_pct': {k: round(daily.loc[end_a, k] * 100, 1) for k in ['sector_vw', 'sector_ew', 'KOSPI', 'KOSDAQ']},
    'cum_to_end_pct': {k: round(daily[k].iloc[-1] * 100, 1) for k in ['sector_vw', 'sector_ew', 'KOSPI', 'KOSDAQ']},
    'ret_9_2_to_end_pct': post_ret,
    'sector_vw_peak': {'date': str(peak_day.date()), 'cum_pct': round(daily.loc[peak_day, 'sector_vw'] * 100, 1)},
    'n_stocks_after_9_2': int(px.columns.isin(cap.index).sum()),
    'splice_check': check,
}
with open(f'{a.out}/position_summary.json', 'w', encoding='utf-8') as f:
    json.dump(summary, f, ensure_ascii=False, indent=2, default=lambda o: o.item() if hasattr(o, 'item') else str(o))

# =====================================================================
# 3. 그림
# =====================================================================
GREY, LGREY, BLUE, INK, SUB, ORANGE = '#B0B8C1', '#E5E8EB', '#3182F6', '#191F28', '#6B7684', '#FF9500'
fig, axes = plt.subplots(1, 3, figsize=(20, 6.6), dpi=150, gridspec_kw={'width_ratios': [1, 1.25, .9], 'wspace': .25})
for ax in axes:
    for s_ in ['top', 'right']:
        ax.spines[s_].set_visible(False)

# ① 56개 업종: 시총 가중 vs 동일 가중
ax = axes[0]
oth = tot[tot['sector'] != SEC]
ax.scatter(oth['total_vw_pct'], oth['total_ew_pct'], s=oth['n_stocks'] * 1.5 + 10, color=GREY, alpha=.8, edgecolor='white', lw=.5)
ax.scatter(me['total_vw_pct'], me['total_ew_pct'], s=me['n_stocks'] * 1.5 + 10, color=BLUE, edgecolor='white', lw=1, zorder=3)
ax.axvline(kospi_tot, color=INK, lw=1, ls='--')
ax.text(kospi_tot - 3, tot['total_ew_pct'].max() * .9, f'코스피 {kospi_tot:+.0f}%\n(같은 정의)', fontsize=9, color=INK, va='top', ha='right')
medE = tot['total_ew_pct'].median()
ax.axhline(medE, color=SUB, lw=1, ls=':')
ax.text(tot['total_vw_pct'].min() - 5, medE + 1.5, f'업종 중앙값 {medE:+.0f}%', fontsize=8.5, color=SUB, va='bottom', ha='left')
ax.annotate(f"{SEC}\n시총 가중 {me['total_vw_pct']:+.0f}% ({int(me['rank_vw'])}위)\n동일 가중 {me['total_ew_pct']:+.0f}% ({int(me['rank_ew'])}위)",
            (me['total_vw_pct'], me['total_ew_pct']), xytext=(0, -48), textcoords='offset points', ha='center',
            fontsize=10, color=BLUE, fontweight='bold', arrowprops=dict(arrowstyle='-', color=BLUE, lw=.8))
for _, rr in oth.nlargest(3, 'total_vw_pct').iterrows():
    ax.annotate(rr['sector'].replace('와반도체장비', ''), (rr['total_vw_pct'], rr['total_ew_pct']), xytext=(0, 9),
                textcoords='offset points', ha='center', fontsize=8.5, color=SUB)
ax.set_xlabel('시총 가중 2년 반 성과 (%)')
ax.set_ylabel('동일 가중 2년 반 성과 (%)')
ax.set_title(f'① 1차 Q2의 {S}개 업종 안에서 (~9/2)', loc='left', fontsize=13, fontweight='bold', color=INK, pad=20)
ax.text(0, 1.01, '점 크기 = 업종 종목 수 · 성과 = 처음·마지막 20거래일 평균 수준 비교', transform=ax.transAxes, fontsize=9, color=SUB)

# ② 누적 수익률: 업종 vs 코스피·코스닥, ~12/3
ax = axes[1]
ax.axvspan(end_a, days[-1], color=LGREY, alpha=.6, lw=0)
ax.text(end_a, .97, ' 9/3~ 업종만 네이버 API로 이음', transform=ax.get_xaxis_transform(), fontsize=8.5, color=SUB, va='top')
lines = [('sector_vw', f'{SEC} 시총 가중', BLUE, '-', 2.2), ('sector_ew', f'{SEC} 동일 가중', BLUE, '--', 1.6),
         ('KOSPI', '코스피', INK, '-', 1.6), ('KOSDAQ', '코스닥', GREY, '-', 1.6)]
for k, lab, col, ls, lw in lines:
    ax.plot(days, 1 + daily[k], color=col, ls=ls, lw=lw, label=lab)
    v = daily[k].iloc[-1]
    ax.annotate(f'{v * 100:+.0f}%', (days[-1], 1 + v), xytext=(4, 0), textcoords='offset points', fontsize=9, color=col, va='center')
ax.set_yscale('log')
tk = [.75, 1, 1.5, 2, 3, 4, 5]
ax.set_yticks(tk)
ax.set_yticklabels(['0%' if t == 1 else f'{(t - 1) * 100:+.0f}%' for t in tk])
ax.minorticks_off()
ax.axhline(1, color=GREY, lw=.8)
ax.xaxis.set_major_formatter(mdates.DateFormatter('%y.%m'))
ax.legend(loc='upper left', fontsize=9, frameon=False)
ax.set_ylabel(f'{d0:%Y-%m-%d} 대비 누적 수익률 (로그)')
ax.set_title('② 시장 지수와 견준 누적 수익률', loc='left', fontsize=13, fontweight='bold', color=INK, pad=20)
ax.text(0, 1.01, f'베타(~9/2, 시총 가중) {b_v:.2f} · 상관 {c_v:.2f}  |  9/2 → 12/3: 업종 {post_ret["sector_vw"]:+.0f}%, 코스피 {post_ret["KOSPI"]:+.0f}%',
        transform=ax.transAxes, fontsize=9, color=SUB)

# ③ 60거래일 구간별 순위
ax = axes[2]
x = np.arange(len(bl))
ax.axhspan(.5, 5.5, color='#E8F3FF', lw=0)
ax.axhspan(S - 4.5, S + .5, color='#FFEEEE', lw=0)
ax.plot(x, bl['rank_vw'], color=BLUE, marker='o', lw=2, label='시총 가중')
ax.plot(x, bl['rank_ew'], color=BLUE, marker='o', ls='--', lw=1.4, mfc='white', label='동일 가중')
for i, rr in bl.iterrows():
    ax.annotate(f"{rr['ret_vw_pct']:+.0f}%", (i, rr['rank_vw']), xytext=(0, -13 if rr['rank_vw'] < 50 else 9),
                textcoords='offset points', ha='center', fontsize=7.5, color=BLUE)
ax.set_ylim(S + 1, 0)
ax.set_yticks([1, 5, 10, 20, 30, 40, 50, S])
ax.text(len(bl) - .5, 3, '상위 5', fontsize=8.5, color=BLUE, ha='right', va='center')
ax.text(4.5, S - 2, '하위 5', fontsize=8.5, color='#F04452', ha='right', va='center')
ax.set_xticks(x)
ax.set_xticklabels([f"{pd.Timestamp(s):%y.%m}" for s in bl['start']], fontsize=8.5, rotation=45)
ax.set_xlabel('60거래일 구간 시작 (숫자 = 그 구간 시총 가중 수익률)')
ax.set_ylabel(f'{S}개 업종 중 순위')
ax.legend(loc='center left', fontsize=9, frameon=False, bbox_to_anchor=(0, .62))
ax.set_title('③ 구간마다의 순위 (~9/2)', loc='left', fontsize=13, fontweight='bold', color=INK, pad=20)
ax.text(0, 1.01, f"시총 가중 상위 5에 {summary['blocks_top5_vw']}번, 하위 5에 {summary['blocks_bottom5_vw']}번 (구간 {len(bl)}개)",
        transform=ax.transAxes, fontsize=9, color=SUB)

fig.text(.01, -.03, f"1차 Q2 자료(2024-04-15 ~ 2026-09-02, 업종 {S}개, 하루 ±30.5% 초과 제외)에 9/3 ~ 12/3 은 이 업종만 네이버 API 공식 종가로 이었다 "
         f"(이은 종목 {summary['n_stocks_after_9_2']}개, 시총 가중치 = 9/2 무렵 평균 시총 × 그 뒤 가격 변화). 코스피·코스닥은 네이버 지수 종가.",
         fontsize=9, color=SUB)
fig.savefig(f'{a.fig}/market_position.png', bbox_inches='tight', facecolor='white')
print(bl.to_string(index=False))
print(json.dumps(summary, ensure_ascii=False, indent=1, default=lambda o: o.item() if hasattr(o, 'item') else str(o)))
