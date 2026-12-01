"""Q1. 시가총액 순위는 2년 반 동안 얼마나 바뀌었는가 (공통질문 풀이 구조를 따른 개정판)

실행 (JupyterLab 터미널):
    python3 q1_market_cap_rank.py
  - data_processed/clean_q.pkl 을 현재 폴더 → 홈 폴더 아래 순서로 자동으로 찾는다.
  - 결과는 clean_q.pkl 이 있는 프로젝트 폴더 아래에 저장한다.

정의 (계산 전에 정한 것)
  - 유니버스: 업종명이 있는 보통주 (스팩·우선주·ETF 제외, data_prep/run_q12.py 와 동일)
  - 시가총액: 종가 × 상장주식수 (억원). 네이버 시가총액 문자열은 1조 원 이상에서 억 단위가 잘리는
    파싱 오류가 있어 대신 쓴다. 종가·주식수가 없는 행만 문자열 값을 쓴다.
  - "2년 반 전"과 "지금": 하루가 아니라 처음 20거래일 / 마지막 20거래일의 평균 시가총액.
    하루로 잡으면 그날 주가가 튄 것에 순위가 흔들린다. (1·60일은 민감도 표에서 확인)
  - 두 시점은 outer join 으로 붙인다. 한쪽에만 있는 종목(신규 상장·상장폐지)이 사라지지 않게.
  - 업종별 순위 이동: log2(시작 순위 / 끝 순위). +1 이면 순위가 2배로 올라간 것(예: 40위 → 20위).
    1위→2위와 100위→101위를 같은 '1칸'으로 보지 않기 위해 로그를 쓴다.
    시작이나 끝에 300위 안이었던 종목만, 업종 안 5종목 이상인 업종만 본다. 요약은 중앙값과 오른 종목 비율.
  - 기준선: "종목들이 아무 이유 없이 움직였다면 상위 30 중 몇 개가 남았을까".
    매일의 종목별 수익률을 그날 안에서 종목끼리 무작위로 섞어(종목 고유의 추세를 없앰)
    시작 시가총액에서 다시 굴리는 것을 N_SIM 번 반복해 잔존 수의 분포를 만든다.

출력
  data_processed/q1_0_daily.csv.gz          일별 표 (종목의 하루, 행이 많아 압축, 저장소에는 올리지 않음)
  tables/common/q1/q1_1_start.csv, q1_1_end.csv   구간 평균 시가총액과 순위 (한 행 = 종목)
  tables/common/q1/q1_2_both.csv            시작·끝 outer join (status: 양쪽/시작에만/끝에만)
  tables/common/q1/q1_3a_new.csv, q1_3a_out.csv   상위 30에 들어온 / 밀려난 종목
  tables/common/q1/q1_3b_sector_moves.csv   업종별 log 순위 이동 중앙값, 오른 비율
  tables/common/q1/q1_4_sector_share.csv    업종별 시가총액 비중 시작 → 끝
  tables/common/q1/q1_5_sensitivity.csv     구간(1·20·60일) × 상위 N(10·30·50) 잔존 수
  tables/common/q1/q1_6_concentration.csv   상위 1·10·30 시가총액 비중
  tables/common/q1/q1_7_baseline.csv        무작위 기준선 시뮬레이션 잔존 수 (N_SIM 개)
  tables/common/q1/q1_8_processing_log.csv  단계별 남은 행, 한 행의 뜻
  figures/common/q1_fig1_slope.png          그림 1: 상위 30 시작 순위 → 끝 순위
  figures/common/q1_fig2_sector_moves.png   그림 2: 업종별 순위 이동 (점 = 종목, 막대 = 중앙값)
  figures/common/q1_fig3_sector_share.png   그림 3: 업종 시가총액 비중 변화 (덤벨)
  figures/common/q1_fig4_baseline.png       보조: 무작위 기준선 분포와 실제 잔존 수
"""
import os
import glob
import time
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.font_manager as fm
from matplotlib.lines import Line2D

WIN = 20            # 기본 구간 길이 (거래일)
TOP = 30            # 기본 상위 N
RANK_CUT = 300      # 업종별 순위 이동에 쓰는 범위
MIN_SEC = 5         # 업종별 최소 종목 수
N_SIM = 500         # 기준선 시뮬레이션 횟수
SEED = 2026
t0 = time.time()

# ---------- 0. 입력 찾기, 폰트 ----------
pkl = 'data_processed/clean_q.pkl'
if not os.path.exists(pkl):
    found = sorted(glob.glob(os.path.expanduser('~/**/data_processed/clean_q.pkl'), recursive=True),
                   key=os.path.getmtime, reverse=True)
    if not found:
        raise FileNotFoundError('clean_q.pkl 을 찾지 못했습니다. data_prep/run_q12.py 를 먼저 실행하세요.')
    pkl = found[0]
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(pkl)))
TAB = os.path.join(ROOT, 'tables/common/q1')
FIG = os.path.join(ROOT, 'figures/common')
os.makedirs(TAB, exist_ok=True)
os.makedirs(FIG, exist_ok=True)
print('입력 파일:', os.path.abspath(pkl))

cands = [os.path.join(ROOT, 'NanumGothic.ttf'), '/usr/share/fonts/truetype/nanum/NanumGothic.ttf',
         'C:/Windows/Fonts/malgun.ttf', '/System/Library/Fonts/AppleSDGothicNeo.ttc']
for fp in cands:
    if os.path.exists(fp):
        fm.fontManager.addfont(fp)
        plt.rcParams['font.family'] = fm.FontProperties(fname=fp).get_name()
        break
plt.rcParams['axes.unicode_minus'] = False

def save(df, name, index=False):
    df.to_csv(os.path.join(TAB, name), index=index, encoding='utf-8-sig')

log_rows = []
def plog(stage, rows, meaning, note=''):
    log_rows.append(dict(stage=stage, rows=int(rows), one_row=meaning, note=note))

# ---------- 1. 일별 표 ----------
raw = pd.read_pickle(pkl)
plog('0. clean_q.pkl', len(raw), '종목의 하루', '2024-04-15 이후, 업종명 있는 보통주 (스팩·우선주 제외)')
df = raw[['date', 'code', 'name', 'sec', 'close', 'shares', 'market_cap', 'ret']].copy()
df['date'] = pd.to_datetime(df['date'])
calc = df['close'] * df['shares'] / 1e8
df['mcap'] = calc.where(calc > 0).fillna(df['market_cap'])
n_calc = float(calc.where(calc > 0).notna().mean() * 100)
df = df.dropna(subset=['mcap'])
df = df[df['mcap'] > 0]
plog('1. 시가총액 계산', len(df), '종목의 하루', f'종가×주식수 {n_calc:.1f}%, 나머지는 문자열 값. 시가총액 결측 제외')
names = df.sort_values('date').groupby('code')['name'].last()
secs = df.sort_values('date').groupby('code')['sec'].last()
dates = np.array(sorted(df['date'].unique()))
df[['date', 'code', 'name', 'sec', 'mcap']].rename(columns={'sec': 'sector', 'mcap': 'mktcap_100mn'}) \
    .to_csv(os.path.join(ROOT, 'data_processed/q1_0_daily.csv.gz'), index=False, encoding='utf-8-sig')

# ---------- 2. 구간 평균과 순위 ----------
def window_rank(days, where):
    ds = dates[:days] if where == 'start' else dates[-days:]
    w = df[df['date'].isin(ds)]
    g = w.groupby('code').agg(cap=('mcap', 'mean'), days=('mcap', 'size'))
    g = g[g['days'] >= max(1, days // 4)]          # 구간의 1/4 이상 관측된 종목만 순위에 넣음
    g['rank'] = g['cap'].rank(ascending=False, method='first').astype(int)
    g.insert(0, 'name', names.reindex(g.index))
    g.insert(1, 'sector', secs.reindex(g.index))
    return g.sort_values('rank'), ds

s, ds_s = window_rank(WIN, 'start')
e, ds_e = window_rank(WIN, 'end')
plog('2a. 시작 구간 평균', len(s), '종목 (구간 평균 시총, 순위)', f'{pd.Timestamp(ds_s[0]):%Y-%m-%d} ~ {pd.Timestamp(ds_s[-1]):%Y-%m-%d} ({WIN}거래일)')
plog('2b. 끝 구간 평균', len(e), '종목 (구간 평균 시총, 순위)', f'{pd.Timestamp(ds_e[0]):%Y-%m-%d} ~ {pd.Timestamp(ds_e[-1]):%Y-%m-%d} ({WIN}거래일)')
s.index.name = e.index.name = 'code'
save(s.reset_index(), 'q1_1_start.csv')
save(e.reset_index(), 'q1_1_end.csv')

both = s[['cap', 'days', 'rank']].add_suffix('_s').join(e[['cap', 'days', 'rank']].add_suffix('_e'), how='outer')
both.insert(0, 'name', names.reindex(both.index))
both.insert(1, 'sector', secs.reindex(both.index))
both['status'] = np.select([both['rank_s'].notna() & both['rank_e'].notna(), both['rank_s'].notna()],
                           ['양쪽', '시작에만'], '끝에만')
plog('3. 시작·끝 outer join', len(both), '종목 (시작 순위, 끝 순위)',
     f"양쪽 {int((both['status'] == '양쪽').sum())} · 시작에만 {int((both['status'] == '시작에만').sum())} · 끝에만 {int((both['status'] == '끝에만').sum())}")
save(both.reset_index(), 'q1_2_both.csv')

# ---------- 3a. 상위 30 비교 ----------
top_s = set(s.index[s['rank'] <= TOP])
top_e = set(e.index[e['rank'] <= TOP])
stayed = len(top_s & top_e)

def path_s(r):
    if pd.isna(r):
        return '신규 상장(시작 구간에 없음)'
    return '31~50위' if r <= 50 else ('51~100위' if r <= 100 else '100위 밖')

def path_e(r):
    if pd.isna(r):
        return '상장폐지·결측(끝 구간에 없음)'
    return '31~50위' if r <= 50 else ('51~100위' if r <= 100 else '100위 밖')

new = both.loc[sorted(top_e - top_s)].copy()
new['from'] = new['rank_s'].map(path_s)
new = new.sort_values('rank_e')
out = both.loc[sorted(top_s - top_e)].copy()
out['to'] = out['rank_e'].map(path_e)
out = out.sort_values('rank_s')
for t in (new, out):
    t['cap_s_jo'] = (t['cap_s'] / 1e4).round(2)
    t['cap_e_jo'] = (t['cap_e'] / 1e4).round(2)
keep_cols = ['name', 'sector', 'rank_s', 'rank_e', 'cap_s_jo', 'cap_e_jo']
save(new[keep_cols + ['from']].reset_index(), 'q1_3a_new.csv')
save(out[keep_cols + ['to']].reset_index(), 'q1_3a_out.csv')
plog('4a. 상위 30 비교', len(new) + len(out), '들어온 / 밀려난 종목', f'잔존 {stayed} · 진입 {len(new)} · 탈락 {len(out)}')

# ---------- 3b. 업종별 순위 이동 ----------
mv = both[(both['status'] == '양쪽') & ((both['rank_s'] <= RANK_CUT) | (both['rank_e'] <= RANK_CUT))].copy()
mv['lm'] = np.log2(mv['rank_s'] / mv['rank_e'])                     # + 면 순위 상승
g = mv.groupby('sector').agg(n=('lm', 'size'), med=('lm', 'median'), up=('lm', lambda x: (x > 0).mean() * 100))
g = g[g['n'] >= MIN_SEC].sort_values('med', ascending=False).round(3)
save(g.reset_index(), 'q1_3b_sector_moves.csv')
plog('4b. 업종별 순위 이동', len(mv), f'종목 (시작이나 끝에 {RANK_CUT}위 안, 양쪽에 있음)', f'업종 {len(g)}개 ({MIN_SEC}종목 이상)')

# ---------- 4. 업종 시가총액 비중 ----------
sh = pd.DataFrame({'start': s.groupby('sector')['cap'].sum() / s['cap'].sum() * 100,
                   'end': e.groupby('sector')['cap'].sum() / e['cap'].sum() * 100}).fillna(0)
sh['change'] = sh['end'] - sh['start']
sh = sh.sort_values('end', ascending=False).round(2)
sh.index.name = 'sector'
save(sh.reset_index(), 'q1_4_sector_share.csv')

# ---------- 5. 민감도 ----------
sens = []
for w in (1, 20, 60):
    ss, _ = window_rank(w, 'start')
    ee, _ = window_rank(w, 'end')
    for n in (10, 30, 50):
        sens.append(dict(window_days=w, top=n,
                         stayed=len(set(ss.index[ss['rank'] <= n]) & set(ee.index[ee['rank'] <= n]))))
sens = pd.DataFrame(sens)
save(sens, 'q1_5_sensitivity.csv')

# ---------- 6. 상위권 집중도 ----------
def conc(t):
    c = t.sort_values('rank')['cap']
    tot = c.sum()
    return {f'top{k}': round(c.iloc[:k].sum() / tot * 100, 2) for k in (1, 2, 10, 30)}
cc = pd.DataFrame([dict(when='start', **conc(s)), dict(when='end', **conc(e))])
save(cc, 'q1_6_concentration.csv')

# ---------- 7. 무작위 기준선 ----------
# 시작 구간 평균 시총에서 출발, 시작 구간 다음 날 ~ 끝 구간 마지막 날의 일별 수익률을
# 그날 안에서 종목끼리 섞어 굴린다. 시장 전체의 날마다의 움직임(분포)은 남고, 종목 고유의 추세는 사라진다.
sim_dates = dates[(dates > ds_s[-1]) & (dates <= ds_e[-1])]
codes0 = s.index.values
R = df[df['date'].isin(sim_dates) & df['code'].isin(codes0)].pivot_table(index='date', columns='code', values='ret')
R = R.reindex(index=sim_dates, columns=codes0).fillna(0.0).values          # 거래정지·상장폐지 후는 0
L = np.log1p(R)
cap0 = s['cap'].values
rank0_top = s['rank'].values <= TOP
rng = np.random.default_rng(SEED)
sim = np.empty(N_SIM, dtype=int)
for k in range(N_SIM):
    Lp = rng.permuted(L, axis=1)                                     # 날짜마다 종목끼리 섞기
    cap_end = cap0 * np.exp(Lp.sum(axis=0))
    top_end = np.argsort(-cap_end)[:TOP]
    sim[k] = rank0_top[top_end].sum()
save(pd.DataFrame({'sim': np.arange(1, N_SIM + 1), 'stayed': sim}), 'q1_7_baseline.csv')
p_low = float((sim <= stayed).mean())
plog('5. 기준선 시뮬레이션', N_SIM, '시뮬레이션 한 번 (잔존 수)',
     f'종목 {len(codes0)}개 × 거래일 {len(sim_dates)}일, 날짜마다 종목끼리 수익률을 섞음')

logdf = pd.DataFrame(log_rows)
save(logdf, 'q1_8_processing_log.csv')

# ---------- 그림 1: 기울기 그림 ----------
C_KEEP, C_NEW, C_OUT = '#9a9a9a', '#1f6fb4', '#d9661f'
OUT_Y = TOP + 2.5
def yv(r):
    return r if pd.notna(r) and r <= TOP else OUT_Y
fig, ax = plt.subplots(figsize=(12, 13), dpi=150)
rows = both.loc[sorted(top_s | top_e)]
for code, r in rows.iterrows():
    st = '유지' if code in top_s and code in top_e else ('진입' if code in top_e else '탈락')
    c = {'유지': C_KEEP, '진입': C_NEW, '탈락': C_OUT}[st]
    y0, y1 = yv(r['rank_s']), yv(r['rank_e'])
    ax.plot([0, 1], [y0, y1], color=c, lw=1.4 if st == '유지' else 2.2, alpha=0.9)
    ax.scatter([0, 1], [y0, y1], color=c, s=26, zorder=3)
    if pd.notna(r['rank_s']) and r['rank_s'] <= TOP:
        extra = ''
        if st == '탈락':
            extra = f"  → {int(r['rank_e'])}위" if pd.notna(r['rank_e']) else '  → 상장폐지'
        ax.text(-0.03, y0, f"{int(r['rank_s'])}. {r['name']}{extra}", ha='right', va='center', fontsize=9.5, color=c if st != '유지' else '#555555')
    if pd.notna(r['rank_e']) and r['rank_e'] <= TOP:
        extra = ''
        if st == '진입':
            extra = f"  (← {int(r['rank_s'])}위)" if pd.notna(r['rank_s']) else '  (신규 상장)'
        ax.text(1.03, y1, f"{int(r['rank_e'])}. {r['name']}{extra}", ha='left', va='center', fontsize=9.5,
                color=c if st != '유지' else '#555555', fontweight='bold' if st == '진입' else 'normal')
ax.plot([0, 1], [TOP + 1.25] * 2, color='#cccccc', lw=1, ls='--')
ax.text(0.5, OUT_Y + 0.15, f'{TOP}위 밖', ha='center', va='top', fontsize=10, color='#777777')
ax.set_xlim(-0.75, 1.75)
ax.set_ylim(OUT_Y + 1.2, -0.5)
ax.xaxis.tick_top()
ax.set_xticks([0, 1])
ax.set_xticklabels([f'시작 {pd.Timestamp(ds_s[0]):%Y-%m-%d}~{pd.Timestamp(ds_s[-1]):%m-%d} 평균',
                    f'끝 {pd.Timestamp(ds_e[0]):%Y-%m-%d}~{pd.Timestamp(ds_e[-1]):%m-%d} 평균'], fontsize=12, fontweight='bold')
ax.set_yticks([])
ax.tick_params(axis='x', length=0)
for sp_ in ax.spines.values():
    sp_.set_visible(False)
ax.set_title(f'그림 1. 시가총액 상위 {TOP}의 순위 변화 ({WIN}거래일 평균)  유지 {stayed} · 진입 {len(new)} · 탈락 {len(out)}',
             fontsize=14, fontweight='bold', pad=34)
ax.legend(handles=[Line2D([0], [0], color=c, lw=3, label=l) for l, c in [('유지', C_KEEP), ('진입', C_NEW), ('탈락', C_OUT)]],
          loc='upper center', ncol=3, frameon=False, bbox_to_anchor=(0.5, -0.005), fontsize=11)
plt.tight_layout()
plt.savefig(os.path.join(FIG, 'q1_fig1_slope.png'), bbox_inches='tight')
plt.close()

# ---------- 그림 2: 업종별 순위 이동 ----------
order = list(g.index)
fig, ax = plt.subplots(figsize=(11, max(5, 0.36 * len(order) + 1.5)), dpi=150)
rng2 = np.random.default_rng(1)
for i, sec in enumerate(order):
    v = mv.loc[mv['sector'] == sec, 'lm'].values
    ax.scatter(v, i + rng2.uniform(-0.18, 0.18, len(v)), s=10, color='#9a9a9a', alpha=0.6, zorder=2)
    m = g.loc[sec, 'med']
    ax.plot([m, m], [i - 0.32, i + 0.32], color='#1f6fb4' if m >= 0 else '#d9661f', lw=4, zorder=3)
ax.axvline(0, color='black', lw=0.8)
ax.set_yticks(range(len(order)))
ax.set_yticklabels([f"{sec} (n={int(g.loc[sec, 'n'])}, 오름 {g.loc[sec, 'up']:.0f}%)" for sec in order], fontsize=9)
ax.invert_yaxis()
ax.set_xlabel('log2(시작 순위 / 끝 순위)   +1 = 순위 2배 상승 (예: 40위 → 20위),  -1 = 2배 하락')
ax.set_title(f'그림 2. 업종별 순위 이동 (점 = 종목, 막대 = 중앙값, 시작이나 끝에 {RANK_CUT}위 안)', fontsize=13, fontweight='bold')
ax.grid(axis='x', alpha=0.3)
plt.tight_layout()
plt.savefig(os.path.join(FIG, 'q1_fig2_sector_moves.png'), bbox_inches='tight')
plt.close()

# ---------- 그림 3: 업종 시가총액 비중 (덤벨) ----------
top_sh = sh.assign(mx=sh[['start', 'end']].max(axis=1)).sort_values('mx', ascending=False).head(15).sort_values('end')
fig, ax = plt.subplots(figsize=(11, 7), dpi=150)
for i, (sec, r) in enumerate(top_sh.iterrows()):
    c = '#1f6fb4' if r['change'] >= 0 else '#d9661f'
    ax.plot([r['start'], r['end']], [i, i], color=c, lw=2.5, zorder=1)
    ax.scatter(r['start'], i, s=70, facecolors='white', edgecolors=c, linewidths=2, zorder=2)
    ax.scatter(r['end'], i, s=70, color=c, zorder=3)
    ax.text(max(r['start'], r['end']) + 0.6, i, f"{r['change']:+.1f}%p", va='center', fontsize=9.5, color=c)
ax.set_yticks(range(len(top_sh)))
ax.set_yticklabels(top_sh.index, fontsize=10)
ax.set_xlim(right=top_sh[['start', 'end']].values.max() * 1.12)
ax.set_xlabel('전체 시가총액 중 업종 비중 (%)   ○ 시작 → ● 끝')
ax.set_title('그림 3. 업종별 시가총액 비중 변화 (상위 15개 업종)', fontsize=13, fontweight='bold')
ax.grid(axis='x', alpha=0.3)
plt.tight_layout()
plt.savefig(os.path.join(FIG, 'q1_fig3_sector_share.png'), bbox_inches='tight')
plt.close()

# ---------- 보조 그림: 기준선 ----------
fig, ax = plt.subplots(figsize=(9, 4.5), dpi=150)
bins = np.arange(sim.min() - 0.5, max(sim.max(), stayed) + 1.5, 1)
ax.hist(sim, bins=bins, color='#c9d6e3', edgecolor='white')
ax.axvline(stayed, color='#d9661f', lw=3)
ax.text(stayed, ax.get_ylim()[1] * 0.92, f'  실제 {stayed}개', color='#d9661f', fontsize=11, fontweight='bold')
ax.set_xlabel(f'상위 {TOP} 중 남은 종목 수')
ax.set_ylabel('시뮬레이션 횟수')
ax.set_title(f'보조. 무작위로 움직였다면 몇 개가 남았을까 ({N_SIM}회, 평균 {sim.mean():.1f}개)', fontsize=12, fontweight='bold')
plt.tight_layout()
plt.savefig(os.path.join(FIG, 'q1_fig4_baseline.png'), bbox_inches='tight')
plt.close()

# ---------- 화면 출력 (복사해서 전달) ----------
pd.set_option('display.width', 200)
pd.set_option('display.max_rows', 200)
pd.set_option('display.max_columns', 20)
print(f"\n===== Q1 결과 ({time.time() - t0:.0f}초) =====")
print(f"시작 구간 {pd.Timestamp(ds_s[0]):%Y-%m-%d}~{pd.Timestamp(ds_s[-1]):%Y-%m-%d}, 끝 구간 {pd.Timestamp(ds_e[0]):%Y-%m-%d}~{pd.Timestamp(ds_e[-1]):%Y-%m-%d} ({WIN}거래일 평균)")
print(f"상위 {TOP} 잔존 {stayed} · 진입 {len(new)} · 탈락 {len(out)}")
print(f"\n[기준선] 무작위 {N_SIM}회 잔존 수: 평균 {sim.mean():.2f}, 중앙값 {np.median(sim):.0f}, "
      f"2.5~97.5% {np.percentile(sim, 2.5):.0f}~{np.percentile(sim, 97.5):.0f}, 최소 {sim.min()}, 최대 {sim.max()}")
print(f"[기준선] 무작위에서 실제({stayed}개) 이하가 나온 비율 = {p_low:.3f}")
print('\n[들어온 종목]')
print(new[keep_cols + ['from']].to_string())
print('\n[밀려난 종목]')
print(out[keep_cols + ['to']].to_string())
print('\n[진입 경로]', new['from'].value_counts().to_dict())
print('[탈락 경로]', out['to'].value_counts().to_dict())
print('[진입 업종]', new['sector'].value_counts().to_dict())
print('\n[민감도: 잔존 수]')
print(sens.pivot(index='window_days', columns='top', values='stayed').to_string())
print('\n[상위권 집중도: 전체 시총 중 비중 %]')
print(cc.to_string(index=False))
print('\n[업종 시총 비중 변화 상위·하위 5 (%p)]')
print(sh.sort_values('change', ascending=False).head(5).to_string())
print(sh.sort_values('change').head(5).to_string())
print(f'\n[업종별 순위 이동 상위·하위 5 (log2 중앙값, 오른 비율 %)]')
print(g.head(5).to_string())
print(g.tail(5).to_string())
print('\n[처리 기록]')
print(logdf.to_string(index=False))
print('\n[점검] 신규 상장·상장폐지로 잡힌 상위권 종목 (합병·분할로 코드가 바뀐 것인지 확인):')
chk = both[((both['status'] == '끝에만') & (both['rank_e'] <= 50)) | ((both['status'] == '시작에만') & (both['rank_s'] <= 50))]
print(chk[['name', 'sector', 'rank_s', 'rank_e', 'status']].to_string() if len(chk) else '  없음')
print('\n저장: ', TAB)
print('그림: ', FIG, '(q1_fig1~4)')
