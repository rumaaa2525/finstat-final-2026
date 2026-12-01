"""Q1 보완: 회사별 시가총액 순위 (시작일 vs 종료일 상위 30)

JupyterLab 노트북 셀에 이 파일 내용을 통째로 붙여넣고 실행하거나,
저장소 루트에서  python common_questions/q1_company_rank.py  로 실행한다.

입력
  - data_processed/clean_q.pkl (data_prep/run_q12.py 결과)
    현재 폴더에 없으면 홈 폴더 아래에서 자동으로 찾는다.

출력 (clean_q.pkl 이 있는 저장소 루트 기준)
  - tables/common/q1_top30_companies.csv   시작·종료 상위 30에 한 번이라도 든 회사 표
  - figures/common/q1_company_rank.png     시작 순위 → 종료 순위 연결 그림 (슬로프 차트)
  - 화면에 표 전체를 출력 (복사해서 전달하기 쉽도록)

정의
  - 유니버스: 업종명이 있는 보통주 (스팩·우선주·ETF 제외, run_q12.py 와 동일)
  - 시가총액: 종가 × 상장주식수 (억원). 네이버 시가총액 문자열을 읽은 market_cap 열은
    1조 원 이상 회사의 '억' 단위가 잘리는 파싱 버그가 있어(02c_fix_tab1.py), 이를 대신한다.
    종가나 주식수가 없는 행만 market_cap 을 쓴다.
  - 순위: 각 날짜의 전체 유니버스 시가총액 순위 (1위 = 가장 큼)
  - 시작일 = clean_q.pkl 의 첫 날(2024-04-15), 종료일 = 마지막 날(2026-09-02)
  - 상태: 유지(두 날 모두 30위 안) / 신규 진입(종료일에만) / 이탈(시작일에만)
"""
import os
import glob
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.font_manager as fm
import pandas as pd

TOP = 30

# ---------- 1. clean_q.pkl 찾기 ----------
pkl = 'data_processed/clean_q.pkl'
if not os.path.exists(pkl):
    found = sorted(glob.glob(os.path.expanduser('~/**/data_processed/clean_q.pkl'), recursive=True),
                   key=os.path.getmtime, reverse=True)
    if not found:
        raise FileNotFoundError('clean_q.pkl 을 찾지 못했습니다. data_prep/run_q12.py 를 먼저 실행하세요.')
    pkl = found[0]
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(pkl)))
print('입력 파일:', os.path.abspath(pkl))

# ---------- 2. 한글 폰트 ----------
cands = ['NanumGothic.ttf', os.path.join(ROOT, 'NanumGothic.ttf'),
         '/usr/share/fonts/truetype/nanum/NanumGothic.ttf',
         '/usr/share/fonts/truetype/nanum/NanumSquareR.ttf',
         'C:/Windows/Fonts/malgun.ttf', '/System/Library/Fonts/AppleSDGothicNeo.ttc']
if not any(os.path.exists(c) for c in cands):   # 정해진 위치에 없을 때만 홈 폴더에서 찾기
    cands += glob.glob(os.path.expanduser('~/**/*Nanum*.ttf'), recursive=True)
font_ok = False
for fp in cands:
    if os.path.exists(fp):
        fm.fontManager.addfont(fp)
        plt.rcParams['font.family'] = fm.FontProperties(fname=fp).get_name()
        font_ok = True
        print('한글 폰트:', fp)
        break
if not font_ok:
    print('주의: 한글 폰트를 찾지 못해 그림의 회사명이 네모로 보일 수 있습니다. 표(csv)는 정상입니다.')
plt.rcParams['axes.unicode_minus'] = False

# ---------- 3. 시작일·종료일 순위 ----------
df = pd.read_pickle(pkl)
df['date'] = pd.to_datetime(df['date'])
d0, d1 = df['date'].min(), df['date'].max()

# 시가총액 = 종가 × 상장주식수 (억원)
df['market_cap_raw'] = df['market_cap']
if {'close', 'shares'} <= set(df.columns):
    calc = df['close'] * df['shares'] / 1e8
    df['market_cap'] = calc.where(calc > 0).fillna(df['market_cap_raw'])
    big = df[(df['date'] == d0)].nlargest(60, 'market_cap')
    n_raw = big['market_cap_raw'].round(0).nunique()
    diff = ((big['market_cap'] - big['market_cap_raw']).abs() / big['market_cap']).median() * 100
    print(f'[점검] 시작일 상위 60개: 서로 다른 시가총액 값 {n_raw}개(네이버 문자열 기준) → 동점 {60 - n_raw}건')
    print(f'[점검] 종가×주식수 와 네이버 문자열 값의 차이 중앙값 {diff:.2f}%  (조 단위로 잘린 만큼)')
    print(f'[점검] 종가×주식수로 계산된 비율: {calc.notna().mean() * 100:.1f}%')
else:
    print('주의: close·shares 열이 없어 네이버 문자열 시가총액(market_cap)을 그대로 씁니다.')

def ranks(d):
    x = df[df['date'] == d][['code', 'name', 'sec', 'market_cap']].dropna(subset=['market_cap']).copy()
    x['rank'] = x['market_cap'].rank(ascending=False, method='first').astype(int)
    return x.set_index('code')

s, e = ranks(d0), ranks(d1)
codes = sorted(set(s.index[s['rank'] <= TOP]) | set(e.index[e['rank'] <= TOP]))
names = df.sort_values('date').groupby('code')['name'].last()
secs = df.sort_values('date').groupby('code')['sec'].last()

t = pd.DataFrame(index=pd.Index(codes, name='code'))
t['name'] = names.reindex(t.index)
t['sector'] = secs.reindex(t.index)
t['rank_start'] = s['rank'].reindex(t.index)
t['rank_end'] = e['rank'].reindex(t.index)
t['mcap_start_jo'] = (s['market_cap'].reindex(t.index) / 10000).round(2)   # 억원 → 조원
t['mcap_end_jo'] = (e['market_cap'].reindex(t.index) / 10000).round(2)
t['rank_change'] = t['rank_start'] - t['rank_end']                          # +면 순위 상승
in_s, in_e = t['rank_start'] <= TOP, t['rank_end'] <= TOP
t['status'] = ['유지' if a and b else ('신규 진입' if b else '이탈') for a, b in zip(in_s, in_e)]
t = t.sort_values(['rank_end', 'rank_start'], na_position='last')

os.makedirs(os.path.join(ROOT, 'tables/common'), exist_ok=True)
os.makedirs(os.path.join(ROOT, 'figures/common'), exist_ok=True)
csv_path = os.path.join(ROOT, 'tables/common/q1_top30_companies.csv')
t.to_csv(csv_path, encoding='utf-8-sig')

# ---------- 4. 그림: 시작 순위 → 종료 순위 ----------
OUTSIDE = TOP + 2.5        # 30위 밖은 아래쪽 한 줄에 모아 표시
def ypos(r):
    return r if pd.notna(r) and r <= TOP else OUTSIDE

fig, ax = plt.subplots(figsize=(12, 13), dpi=150)
colors = {'유지': '#1f4e78', '신규 진입': '#d9661f', '이탈': '#9a9a9a'}
for code, r in t.iterrows():
    y0, y1 = ypos(r['rank_start']), ypos(r['rank_end'])
    c = colors[r['status']]
    ax.plot([0, 1], [y0, y1], color=c, lw=2.2 if r['status'] != '유지' else 1.6, alpha=0.9)
    ax.scatter([0, 1], [y0, y1], color=c, s=28, zorder=3)
    if r['rank_start'] <= TOP:
        extra = f"  → {int(r['rank_end'])}위" if r['status'] == '이탈' and pd.notna(r['rank_end']) else ''
        ax.text(-0.03, y0, f"{int(r['rank_start'])}. {r['name']}{extra}", ha='right', va='center', fontsize=9.5, color=c)
    if r['rank_end'] <= TOP:
        extra = f"  (← {int(r['rank_start'])}위)" if r['status'] == '신규 진입' and pd.notna(r['rank_start']) else ''
        ax.text(1.03, y1, f"{int(r['rank_end'])}. {r['name']}{extra}", ha='left', va='center', fontsize=9.5, color=c,
                fontweight='bold' if r['status'] == '신규 진입' else 'normal')
ax.plot([0, 1], [TOP + 1.25] * 2, color='#cccccc', lw=1, ls='--')
ax.text(0.5, OUTSIDE + 0.15, f'{TOP}위 밖', ha='center', va='top', fontsize=10, color='#777777')
ax.set_xlim(-0.75, 1.75)
ax.set_ylim(OUTSIDE + 1.2, -0.5)
ax.xaxis.tick_top()
ax.set_xticks([0, 1])
ax.set_xticklabels([f'시작일 {d0:%Y-%m-%d}', f'종료일 {d1:%Y-%m-%d}'], fontsize=12, fontweight='bold')
ax.set_yticks([])
ax.tick_params(axis='x', length=0)
for sp in ax.spines.values():
    sp.set_visible(False)
n_keep, n_new, n_out = (t['status'] == '유지').sum(), (t['status'] == '신규 진입').sum(), (t['status'] == '이탈').sum()
ax.set_title(f'Q1. 시가총액 상위 {TOP}개 회사의 순위 변화  (유지 {n_keep} · 신규 진입 {n_new} · 이탈 {n_out})',
             fontsize=14, fontweight='bold', pad=34)
from matplotlib.lines import Line2D
ax.legend(handles=[Line2D([0], [0], color=v, lw=3, label=k) for k, v in colors.items()],
          loc='upper center', ncol=3, frameon=False, bbox_to_anchor=(0.5, -0.005), fontsize=11)
plt.tight_layout()
png_path = os.path.join(ROOT, 'figures/common/q1_company_rank.png')
plt.savefig(png_path, bbox_inches='tight')
plt.close()

# ---------- 5. 화면 출력 ----------
pd.set_option('display.width', 200)
pd.set_option('display.max_rows', 100)
print(f'\n시작일 {d0:%Y-%m-%d} / 종료일 {d1:%Y-%m-%d}')
print(f'유지 {n_keep}개 · 신규 진입 {n_new}개 · 이탈 {n_out}개\n')
print(t[['name', 'sector', 'rank_start', 'rank_end', 'rank_change', 'mcap_start_jo', 'mcap_end_jo', 'status']].to_string())
print('\n저장:', csv_path)
print('저장:', png_path)
