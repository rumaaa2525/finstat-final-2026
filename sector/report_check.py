"""보고서와 데이터 비교 (재무제표 질문 1에 붙이는 부분)

질문 1은 "영업이익률이 높거나 오른 종목이 주가도 올랐나"를 과거 데이터로 본다.
중간고사 때 읽은 보고서는 같은 질문을 미래 쪽에서 답한다: "2026년 이익률이 크게 오를 테니 주가가 오른다".
이 스크립트는 보고서의 숫자와 주장을 데이터와 맞춰 본다.

  ① 출발점이 같은가   보고서의 현재가 = 데이터의 직전 거래일 공식 종가?
                       보고서의 FY2025 이익률 = 질문 1이 쓴 실적 표의 FY2025 이익률?
  ② 전망대로 됐는가   산업보고서 2(대신증권, 6/18) 표 3의 2026년 전망 이익률로 '예상 개선폭'을 만들고,
                       보고서 뒤 수익률(직전 거래일 ~ 12/3)과 나란히 놓는다. 출처·날짜를 하나로 맞추려고 한 보고서만 쓴다.
  ③ 보고서 뒤 주가     보고서마다 직전 거래일 ~ 12/3 수익률, 업종 중앙값 대비, 업종 내 순위, 그 뒤 최고가, 목표주가 도달일

저장소 루트에서 실행 (서버 없이 저장소 파일만으로 돈다):
    python3 sector/report_check.py

입력
  - sector/report_claims.csv          보고서 PDF에서 손으로 옮긴 값 (발행일, 현재가, 목표주가, 이익률, 선호 여부)
  - data/sector/naver_prices.csv      sector/fetch_naver_prices.py 결과: 업종 종목 공식 종가 (2025-12 ~ 2026-12)
  - tables/sector/q1_stock_table.csv  sector/q1_opm_vs_return.py 결과: 실적 표의 FY2025 이익률, 분석 대상 종목
  - sector/pcb_codes.csv              그림에서 강조할 PCB 종목

출력
  - tables/sector/report_check.csv    보고서 × 종목별 비교 표
  - tables/sector/report_summary.json 요약 수치 (슬라이드용)
  - figures/sector/report_vs_price.png

정의
  기준일      : 발행일 직전 거래일 (보고서의 '현재가'가 이 날 종가다. 장 시작 전에 나온 보고서를 읽고 살 수 있는 첫 가격은
                발행일 시가지만, 시가는 자료에 없어서 직전 종가를 쓴다)
  수익률      : 기준일 ~ 12/3 일별 공식 종가 수익률의 복리 누적. |하루 수익률| > 30.5% 인 날은 0 (질문 1과 같은 규칙)
  업종 비교   : 같은 기간 업종 종목(기준일과 12/3 모두 종가가 있는 종목) 수익률의 중앙값, 그 안에서의 순위
  예상 개선폭 : 보고서의 2026년 전망 이익률 − 실적 표의 FY2025 확정 이익률 (%p)
  4~5종목뿐이라 상관계수·검정은 내지 않고 표와 그림으로 서술한다.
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
p.add_argument('--claims', default='sector/report_claims.csv')
p.add_argument('--prices', default='data/sector/naver_prices.csv')
p.add_argument('--q1', default='tables/sector/q1_stock_table.csv')
p.add_argument('--pcb', default='sector/pcb_codes.csv')
p.add_argument('--end', default='2026-12-03')
p.add_argument('--forecast-report', default='I2', help='② 예상 개선폭에 쓸 보고서 id')
p.add_argument('--out', default='tables/sector')
p.add_argument('--fig', default='figures/sector')
p.add_argument('--font', default=None, help='한글 폰트 파일 경로 (없으면 흔한 위치를 찾는다)')
a = p.parse_args()
os.makedirs(a.out, exist_ok=True)
os.makedirs(a.fig, exist_ok=True)
LIMIT = 0.305

for fp in [a.font, 'NanumGothic.ttf', 'NanumGothic.otf',
           '/usr/share/fonts/truetype/nanum/NanumGothic.ttf',
           'C:/Windows/Fonts/malgun.ttf', '/System/Library/Fonts/AppleSDGothicNeo.ttc']:
    if fp and os.path.exists(fp):
        fm.fontManager.addfont(fp)
        plt.rcParams['font.family'] = fm.FontProperties(fname=fp).get_name()
        break
plt.rcParams['axes.unicode_minus'] = False

# ---------- 자료 ----------
cl = pd.read_csv(a.claims, dtype={'code': str}, encoding='utf-8-sig')
cl['code'] = cl['code'].str.zfill(6)
cl['published'] = pd.to_datetime(cl['published'])

pr = pd.read_csv(a.prices, dtype={'code': str}, encoding='utf-8-sig')
pr['code'] = pr['code'].str.zfill(6)
pr['date'] = pd.to_datetime(pr['date'])
px = pr.pivot(index='date', columns='code', values='official_close').sort_index().loc[:a.end]
names = pr.drop_duplicates('code').set_index('code')['name']
ret = px.pct_change(fill_method=None)
ret = ret.where(ret.abs() <= LIMIT, 0.0)          # 분할·병합 같은 가격 단위 변화는 0
end = px.index[-1]

q1 = pd.read_csv(a.q1, dtype={'code': str}, encoding='utf-8-sig')
q1['code'] = q1['code'].str.zfill(6)
q1 = q1.set_index('code')
pcb = pd.read_csv(a.pcb, dtype={'code': str}, encoding='utf-8-sig')
pcb['code'] = pcb['code'].str.zfill(6)
pcb_codes = list(pcb['code'])


def cum_from(base):
    """base 다음 날부터 end 까지 복리 누적 수익률(%) — 기준일과 end 에 종가가 있는 종목만"""
    ok = px.loc[base].notna() & px.loc[end].notna()
    r = (1 + ret.loc[ret.index > base, ok[ok].index].fillna(0)).prod() - 1
    return r * 100


def path_from(base, code):
    r = ret.loc[ret.index > base, code].fillna(0)
    return pd.concat([pd.Series([1.0], index=[base]), (1 + r).cumprod()])


# ---------- 보고서 × 종목 ----------
rows = []
for _, c in cl.iterrows():
    base = px.index[px.index < c['published']][-1]
    sec = cum_from(base)
    code = c['code']
    r = sec.get(code, np.nan)
    after = px.loc[px.index >= c['published'], code]
    tp = c['target_price']
    hit = after[after >= tp].index.min() if pd.notna(tp) else pd.NaT
    fy25 = q1['opm_end'].get(code, np.nan)
    rows.append({
        'report_id': c['report_id'], 'report_type': c['report_type'], 'broker': c['broker'],
        'published': c['published'].date(), 'code': code, 'name': c['name'], 'pick': c['pick'] if pd.notna(c['pick']) else '',
        'base_date': base.date(), 'base_close': px.loc[base, code],
        'report_price': c['report_price'],
        'price_match': (abs(px.loc[base, code] - c['report_price']) < 1) if pd.notna(c['report_price']) else None,
        'opm_fy25_report': c['opm_fy25_report'], 'opm_fy25_data': round(fy25, 2) if pd.notna(fy25) else np.nan,
        'opm_fy25_match': (abs(round(fy25, 1) - c['opm_fy25_report']) <= 0.1) if pd.notna(c['opm_fy25_report']) and pd.notna(fy25) else None,
        'opm_2026e_report': c['opm_2026e_report'],
        'opm_expected_chg': round(c['opm_2026e_report'] - fy25, 2) if pd.notna(c['opm_2026e_report']) and pd.notna(fy25) else np.nan,
        'target_price': tp,
        'target_upside': round((tp / px.loc[base, code] - 1) * 100, 1) if pd.notna(tp) else np.nan,
        'target_hit_date': hit.date() if pd.notna(hit) else '',
        'max_after_pct': round((after.max() / px.loc[base, code] - 1) * 100, 1),
        'ret_to_end': round(r, 1),
        'sector_median': round(sec.median(), 1),
        'excess': round(r - sec.median(), 1),
        'rank': int(sec.rank(ascending=False)[code]), 'n_sector': int(sec.notna().sum()),
        'note': c['note'] if pd.notna(c['note']) else '',
    })
t = pd.DataFrame(rows)
t.to_csv(f'{a.out}/report_check.csv', index=False, encoding='utf-8-sig')

# ---------- 요약 ----------
fc = t[t['report_id'] == a.forecast_report].dropna(subset=['opm_expected_chg'])
stock = t[t['report_type'] == '종목']
picks = t[t['pick'] != '']
summary = {
    'end': str(end.date()),
    'price_match': f"{int(t['price_match'].eq(True).sum())}/{int(t['price_match'].notna().sum())}",
    'opm_fy25_match': f"{int(t['opm_fy25_match'].eq(True).sum())}/{int(t['opm_fy25_match'].notna().sum())}",
    'opm_fy25_mismatch': t.loc[t['opm_fy25_match'].eq(False), ['report_id', 'name', 'opm_fy25_report', 'opm_fy25_data']].to_dict('records'),
    'forecast': {
        'report': a.forecast_report, 'base_date': str(fc['base_date'].iloc[0]) if len(fc) else None,
        'sector_median': float(fc['sector_median'].iloc[0]) if len(fc) else None,
        'stocks': fc[['name', 'opm_fy25_data', 'opm_2026e_report', 'opm_expected_chg', 'ret_to_end', 'rank']].to_dict('records'),
        'largest_expected_chg': fc.sort_values('opm_expected_chg').iloc[-1]['name'] if len(fc) else None,
        'best_return': fc.sort_values('ret_to_end').iloc[-1]['name'] if len(fc) else None,
    },
    'stock_reports': stock[['name', 'published', 'target_price', 'target_hit_date', 'ret_to_end', 'sector_median', 'excess']].astype(str).to_dict('records'),
    'picks_beat_sector': f"{int((picks['excess'] > 0).sum())}/{len(picks)}",
    'all_beat_sector': f"{int((t['excess'] > 0).sum())}/{len(t)}",
}
with open(f'{a.out}/report_summary.json', 'w', encoding='utf-8') as f:
    json.dump(summary, f, ensure_ascii=False, indent=2, default=str)

# =====================================================================
# 그림: 위 = 주가 흐름과 보고서 시점, 아래 왼쪽 = ② 예상 개선폭 vs 보고서 뒤 수익률, 아래 오른쪽 = ③ 업종 대비
# =====================================================================
GREY, LGREY, BLUE, RED, INK, SUB = '#B0B8C1', '#E5E8EB', '#3182F6', '#F04452', '#191F28', '#6B7684'
LABEL_POS = {'090460': (0, 22, 'center')}   # 이름표가 겹치는 점만 자리 지정
COLORS = {'007810': '#3182F6', '353200': '#F04452', '222800': '#00B386', '090460': '#FF9500'}

fig = plt.figure(figsize=(17, 11), dpi=150)
gs = fig.add_gridspec(2, 2, height_ratios=[1.1, 1], width_ratios=[1, 1.15], hspace=.38, wspace=.5)

# --- 위: 2025-12 ~ 12/3, 업종 중앙값 대비 ---
ax = fig.add_subplot(gs[0, :])
start = px.index[0]
full = px.columns[px.loc[start].notna() & px.loc[end].notna()]
idx_all = (1 + ret.loc[ret.index > start, full].fillna(0)).cumprod()
idx_all = pd.concat([pd.DataFrame(1.0, index=[start], columns=full), idx_all])
med = idx_all.median(axis=1)
ax.plot(med.index, med.values, color=INK, lw=2.2, ls='--', label=f'업종 중앙값 ({len(full)}종목)', zorder=4)
for code in pcb_codes:
    s = path_from(start, code)
    ax.plot(s.index, s.values, color=COLORS.get(code, BLUE), lw=1.8, label=names.get(code, code), zorder=3)
    # 종목보고서 시점: 그 종목 선 위에 점
    for _, r in t[(t['report_type'] == '종목') & (t['code'] == code)].iterrows():
        d = pd.Timestamp(r['base_date'])
        ax.scatter([d], [s.loc[d]], s=90, color=COLORS.get(code, BLUE), edgecolor='white', lw=1.5, zorder=5)
        ax.annotate(f"{r['broker']}\n목표 {r['target_price']:,.0f}", (d, s.loc[d]), xytext=(0, 14),
                    textcoords='offset points', ha='center', fontsize=8.5, color=COLORS.get(code, BLUE),
                    bbox=dict(fc='white', ec='none', alpha=.85, pad=1), zorder=6)
# 산업보고서 시점: 세로선
for rid, g in t[t['report_type'] == '산업'].groupby('report_id', sort=False):
    d = pd.Timestamp(g['base_date'].iloc[0])
    ax.axvline(d, color=SUB, lw=1, ls=':')
    pk = ', '.join(f"{n}({k})" for n, k in zip(g['name'], g['pick']) if k)
    ax.text(d, .98, f" {g['broker'].iloc[0]} 산업보고서 {g['published'].iloc[0]:%m/%d}\n 선호: {pk}",
            transform=ax.get_xaxis_transform(), va='top', fontsize=9, color=SUB)
ax.set_yscale('log')
ticks = [.5, .75, 1, 1.5, 2, 3, 4, 5]
ax.set_yticks(ticks)
ax.set_yticklabels([f'{(v - 1) * 100:+.0f}%' if v != 1 else '0%' for v in ticks])
ax.minorticks_off()
ax.axhline(1, color=GREY, lw=.8)
ax.xaxis.set_major_formatter(mdates.DateFormatter('%y.%m'))
ax.set_ylabel(f'{start:%Y-%m-%d} 대비 누적 수익률 (로그)')
ax.legend(loc='upper left', bbox_to_anchor=(0, .86), fontsize=9.5, frameon=False)
ax.set_title('PCB 4종목 주가와 보고서 시점 (점 = 종목보고서, 점선 = 산업보고서)', loc='left', fontsize=13, fontweight='bold', color=INK)
for s_ in ['top', 'right']:
    ax.spines[s_].set_visible(False)

# --- 아래 왼쪽: ② ---
ax = fig.add_subplot(gs[1, 0])
if len(fc):
    m = fc['sector_median'].iloc[0]
    ax.axhline(m, color=INK, lw=1.2, ls='--')
    ax.text(fc['opm_expected_chg'].min() - .6, m, f' 업종 중앙값 {m:+.1f}%', va='bottom', fontsize=9, color=INK)
    for _, r in fc.iterrows():
        col = COLORS.get(r['code'], GREY)
        ax.scatter(r['opm_expected_chg'], r['ret_to_end'], s=140, color=col, edgecolor='white', lw=1.5, zorder=3)
        lab = f"{r['name']}{' (' + r['pick'] + ')' if r['pick'] else ''}\n{r['opm_fy25_data']:.1f}% → {r['opm_2026e_report']:.1f}%"
        dx, dy, ha = LABEL_POS.get(r['code'], (9, -4, 'left'))
        ax.annotate(lab, (r['opm_expected_chg'], r['ret_to_end']), xytext=(dx, dy), textcoords='offset points',
                    fontsize=9, color=col if r['code'] in COLORS else SUB, va='center', ha=ha)
    ax.set_xlim(fc['opm_expected_chg'].min() - 1, fc['opm_expected_chg'].max() + 4)
    lo, hi = min(fc['ret_to_end'].min(), m), max(fc['ret_to_end'].max(), m)
    ax.set_ylim(lo - 10, hi + 10)
    rid = fc.iloc[0]
    ax.set_xlabel(f"예상 개선폭 (%p) = {rid['broker']} 2026 전망 이익률 - FY2025 실적")
    ax.set_ylabel(f"보고서 뒤 수익률 ({pd.Timestamp(rid['base_date']):%m/%d} → {end:%m/%d}, %)")
    ax.set_title(f"② 이익률이 크게 오른다던 종목이 올랐나\n{rid['broker']} 산업보고서 {rid['published']:%Y-%m-%d}",
                 loc='left', fontsize=12, fontweight='bold', color=INK)
for s_ in ['top', 'right']:
    ax.spines[s_].set_visible(False)

# --- 아래 오른쪽: ③ 보고서별 업종 대비 ---
ax = fig.add_subplot(gs[1, 1])
tt = t.iloc[::-1].reset_index(drop=True)
lab = [f"{r['broker'].replace('증권', '')} {r['report_type']} {pd.Timestamp(r['published']):%m/%d} · {r['name']}{' (' + r['pick'] + ')' if r['pick'] else ''}"
       for _, r in tt.iterrows()]
cols = [BLUE if v > 0 else RED for v in tt['excess']]
ax.barh(range(len(tt)), tt['excess'], color=cols, height=.62)
for i, r in tt.iterrows():
    ax.text(r['excess'] + (1.5 if r['excess'] >= 0 else -1.5), i,
            f"{r['ret_to_end']:+.0f}% (업종 {r['sector_median']:+.0f}%)", va='center',
            ha='left' if r['excess'] >= 0 else 'right', fontsize=8.5, color=INK)
ax.set_yticks(range(len(tt)))
ax.set_yticklabels(lab, fontsize=9)
ax.axvline(0, color=GREY, lw=.8)
span_ = max(abs(tt['excess'].min()), abs(tt['excess'].max()))
ax.set_xlim(-span_ - 45, span_ + 45)
ax.set_xlabel(f'업종 중앙값 대비 초과 수익률 (%p, 보고서 직전 거래일 → {end:%m/%d})')
ax.set_title(f"③ 보고서 뒤 주가: 업종 중앙값을 이긴 경우 {summary['all_beat_sector']}",
             loc='left', fontsize=12, fontweight='bold', color=INK)
for s_ in ['top', 'right']:
    ax.spines[s_].set_visible(False)

fig.savefig(f'{a.fig}/report_vs_price.png', bbox_inches='tight', facecolor='white')
print(t[['report_id', 'name', 'pick', 'base_date', 'price_match', 'opm_fy25_report', 'opm_fy25_data', 'opm_expected_chg',
         'target_hit_date', 'max_after_pct', 'ret_to_end', 'sector_median', 'excess', 'rank']].to_string(index=False))
print(json.dumps(summary, ensure_ascii=False, indent=1, default=str))
