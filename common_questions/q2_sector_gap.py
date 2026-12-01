"""Q2. 업종 간 수익률의 차이는 2년 반 동안 벌어졌는가, 좁혀졌는가 (공통질문 풀이 구조를 따른 개정판)

실행 (JupyterLab 터미널):
    python3 q2_sector_gap.py
  - data_processed/clean_q.pkl 을 현재 폴더 → 홈 폴더 아래 순서로 자동으로 찾는다.
  - 결과는 clean_q.pkl 이 있는 프로젝트 폴더 아래에 저장한다.

정의 (계산 전에 정한 것)
  - 유니버스: 업종명이 있는 보통주 (run_q12.py 와 동일), 종목이 10개 이상인 업종만.
  - 종목 일별 수익률: 종가 기준. 하루 ±30.5% 를 넘는 날(액면분할·감자)은 0 으로 둔다 (run_q12.py 와 동일).
  - 업종 일별 수익률:
      시총 가중(기본) = 전일 시가총액(종가 × 상장주식수) 비중으로 평균 — "업종 지수"처럼 돈의 관점
      동일 가중(비교) = 업종 안 종목 수익률의 단순 평균 — "보통 종목"의 관점
  - 업종 누적 수익률: 일별 업종 수익률을 곱해 지수를 만든 뒤, 처음 20거래일 평균 수준 대비로 잰다.
    2년 반 전체 성과 = (마지막 20거래일 평균 수준) / (처음 20거래일 평균 수준) − 1.
    하루를 기준으로 잡으면 그날의 등락에 결과가 흔들리기 때문이다.
  - 업종 간 격차: 누적 수익률 상위 5개 업종의 평균 − 하위 5개 업종의 평균 (%p).
    "잘된 업종과 안 된 업종의 차이"를 그대로 잰 값. 표준편차는 확인용으로만 함께 계산한다.
  - 기준선: 누적 수익률의 격차는 업종이 아무 의미가 없어도 시간이 지나면 저절로 커진다.
    그래서 종목의 업종 이름표를 무작위로 섞어(업종별 종목 수는 그대로) N_SIM 번 다시 계산해
    "업종이 아무 의미 없을 때의 격차" 분포를 만들고, 실제 격차와 비교한다.
  - 구간별 격차: 누적은 쌓이기만 하므로, 60거래일 구간마다 그 구간 안의 업종 수익률 격차를 따로 잰다.

출력
  tables/common/q2/q2_1_sector_daily_vw.csv, q2_1_sector_daily_ew.csv  업종 일별 수익률 (한 행 = 하루)
  tables/common/q2/q2_2_sector_total.csv    업종별 2년 반 성과 (시총·동일 가중), 구간별 상위·하위 5 횟수
  tables/common/q2/q2_3_gap_timeseries.csv  날짜별 격차 (시총·동일 가중, 표준편차), 기준선 2.5·50·97.5%
  tables/common/q2/q2_4_blocks.csv          60거래일 구간별 격차와 기준선, 그 구간의 상위·하위 업종
  tables/common/q2/q2_5_sensitivity.csv     가중 × 상위 N × 구간 길이 × 업종 최소 종목 수
  tables/common/q2/q2_6_baseline.csv        기준선 시뮬레이션별 2년 반 격차
  tables/common/q2/q2_7_processing_log.csv  단계별 남은 행, 한 행의 뜻
  figures/common/q2_fig1_sector_total.png   그림 1: 업종별 2년 반 성과 (막대 = 시총 가중, 점 = 동일 가중)
  figures/common/q2_fig2_gap_vs_baseline.png 그림 2: 격차의 시간 변화와 무작위 기준선 범위
  figures/common/q2_fig3_blocks.png         그림 3: 60거래일 구간별 격차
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

WIN = 20          # 시작·끝 구간 길이
TOPK = 5          # 상위·하위 몇 개 업종
MIN_N = 10        # 업종 최소 종목 수
BLOCK = 60        # 구간별 격차의 구간 길이
N_SIM = 500
SEED = 2026
t0 = time.time()

# ---------- 0. 입력, 폰트 ----------
pkl = 'data_processed/clean_q.pkl'
if not os.path.exists(pkl):
    found = sorted(glob.glob(os.path.expanduser('~/**/data_processed/clean_q.pkl'), recursive=True),
                   key=os.path.getmtime, reverse=True)
    if not found:
        raise FileNotFoundError('clean_q.pkl 을 찾지 못했습니다. data_prep/run_q12.py 를 먼저 실행하세요.')
    pkl = found[0]
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(pkl)))
TAB = os.path.join(ROOT, 'tables/common/q2')
FIG = os.path.join(ROOT, 'figures/common')
os.makedirs(TAB, exist_ok=True)
os.makedirs(FIG, exist_ok=True)
print('입력 파일:', os.path.abspath(pkl))
for fp in [os.path.join(ROOT, 'NanumGothic.ttf'), '/usr/share/fonts/truetype/nanum/NanumGothic.ttf',
           'C:/Windows/Fonts/malgun.ttf', '/System/Library/Fonts/AppleSDGothicNeo.ttc']:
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

# ---------- 1. 일별 표 → 행렬 ----------
raw = pd.read_pickle(pkl)
plog('0. clean_q.pkl', len(raw), '종목의 하루', '2024-04-15 이후, 업종명 있는 보통주')
df = raw[['date', 'code', 'sec', 'close', 'shares', 'market_cap', 'ret']].copy()
df['date'] = pd.to_datetime(df['date'])
df = df.sort_values(['code', 'date'])
calc = df['close'] * df['shares'] / 1e8
df['mcap'] = calc.where(calc > 0).fillna(df['market_cap'])
df['w'] = df.groupby('code')['mcap'].shift(1)            # 전일 시가총액 = 오늘의 가중치
df['r'] = df['ret'].fillna(0.0)
secs = df.groupby('code')['sec'].last()
n_by = secs.value_counts()

def build(min_n):
    keep = n_by[n_by >= min_n].index
    d = df[df['code'].map(secs).isin(keep)]
    dates = np.array(sorted(df['date'].unique()))
    codes = np.array(sorted(d['code'].unique()))
    R = d.pivot_table(index='date', columns='code', values='r').reindex(index=dates, columns=codes)
    W = d.pivot_table(index='date', columns='code', values='w').reindex(index=dates, columns=codes)
    A = R.notna() & W.notna() & (W > 0)                  # 그날 거래가 있고 전일 시총이 있는 종목
    Rv = R.fillna(0.0).values.astype(np.float64)
    Wv = W.where(A, 0.0).fillna(0.0).values.astype(np.float64)
    Av = A.values.astype(np.float64)
    lab = secs.reindex(codes).values
    sec_names = np.array(sorted(keep))
    return dates, codes, Rv, Wv, Av, lab, sec_names, len(d)

dates, codes, Rv, Wv, Av, lab, sec_names, nrow = build(MIN_N)
T, N, S = len(dates), len(codes), len(sec_names)
plog('1. 10종목 이상 업종의 종목', nrow, '종목의 하루', f'종목 {N}개, 업종 {S}개, 거래일 {T}일. 시가총액 = 종가 × 주식수')
WR, AR = Wv * Rv, Av * Rv

def sector_returns(order, sizes):
    """종목 열을 order 순서로 놓고 앞에서부터 sizes 개씩 한 업종으로 묶어 업종 일별 수익률을 만든다."""
    b = np.r_[0, np.cumsum(sizes)[:-1]]
    num_v = np.add.reduceat(WR[:, order], b, axis=1); den_v = np.add.reduceat(Wv[:, order], b, axis=1)
    num_e = np.add.reduceat(AR[:, order], b, axis=1); den_e = np.add.reduceat(Av[:, order], b, axis=1)
    with np.errstate(invalid='ignore', divide='ignore'):
        rv = np.where(den_v > 0, num_v / den_v, 0.0)
        re = np.where(den_e > 0, num_e / den_e, 0.0)
    return rv, re

order_obs = np.concatenate([np.where(lab == s)[0] for s in sec_names])
sizes = np.array([(lab == s).sum() for s in sec_names])
rv_obs, re_obs = sector_returns(order_obs, sizes)

# ---------- 2. 누적 수익률과 격차 ----------
def cum_from_start(r, win):
    idx = np.cumprod(1 + r, axis=0)
    base = idx[:win].mean(axis=0)
    return idx / base - 1                                     # 처음 win 일 평균 수준 대비

def total_return(r, win):
    idx = np.cumprod(1 + r, axis=0)
    return idx[-win:].mean(axis=0) / idx[:win].mean(axis=0) - 1

def gap_of(x, k, cols=None):
    """x 의 마지막 축(업종) 기준 상위 k 평균 − 하위 k 평균"""
    if cols is not None:
        x = x[..., cols]
    xs = np.sort(x, axis=-1)
    return xs[..., -k:].mean(axis=-1) - xs[..., :k].mean(axis=-1)

blocks = []
st = 0
while st < T:
    en = min(st + BLOCK, T)
    if T - en < BLOCK // 2:
        en = T
    blocks.append((st, en))
    st = en
def block_returns(r):
    return np.array([np.prod(1 + r[a:b], axis=0) - 1 for a, b in blocks])     # (블록, 업종)

tot_v, tot_e = total_return(rv_obs, WIN), total_return(re_obs, WIN)
cum_v, cum_e = cum_from_start(rv_obs, WIN)[WIN - 1:], cum_from_start(re_obs, WIN)[WIN - 1:]
gap_t_v, gap_t_e = gap_of(cum_v, TOPK), gap_of(cum_e, TOPK)
sd_t_v = cum_v.std(axis=1, ddof=1)
blk_v, blk_e = block_returns(rv_obs), block_returns(re_obs)
gap_b_v, gap_b_e = gap_of(blk_v, TOPK), gap_of(blk_e, TOPK)
gap_end_v, gap_end_e = gap_of(tot_v, TOPK), gap_of(tot_e, TOPK)
plog('2. 업종 일별 수익률', T, '하루 (업종별 수익률)', f'시총 가중·동일 가중 각 {S}개 업종')
plog('3. 60거래일 구간', len(blocks), '구간 (업종별 구간 수익률)', ', '.join(f'{pd.Timestamp(dates[a]):%y.%m}~{pd.Timestamp(dates[b-1]):%y.%m}' for a, b in blocks))

# ---------- 3. 기준선: 업종 이름표 섞기 ----------
rng = np.random.default_rng(SEED)
big = sizes >= 20
sim_end = {k: [] for k in ['v5', 'e5', 'v3', 'v10', 'v5w60', 'v5min20']}
sim_gap_t = np.empty((N_SIM, len(gap_t_v)), dtype=np.float32)
sim_gap_b = np.empty((N_SIM, len(blocks)), dtype=np.float32)
for k in range(N_SIM):
    perm = rng.permutation(N)
    rv, re = sector_returns(perm, sizes)
    tv, te = total_return(rv, WIN), total_return(re, WIN)
    sim_end['v5'].append(gap_of(tv, 5)); sim_end['e5'].append(gap_of(te, 5))
    sim_end['v3'].append(gap_of(tv, 3)); sim_end['v10'].append(gap_of(tv, 10))
    sim_end['v5w60'].append(gap_of(total_return(rv, 60), 5))
    sim_end['v5min20'].append(gap_of(tv, 5, np.where(big)[0]))
    sim_gap_t[k] = gap_of(cum_from_start(rv, WIN)[WIN - 1:], TOPK)
    sim_gap_b[k] = gap_of(block_returns(rv), TOPK)
sim_end = {k: np.array(v) for k, v in sim_end.items()}
plog('4. 기준선 시뮬레이션', N_SIM, '시뮬레이션 한 번', f'종목 {N}개의 업종 이름표를 무작위로 섞음 (업종별 종목 수 유지)')

def pct_above(obs, sims):
    return float((sims >= obs).mean())

# ---------- 4. 표 저장 ----------
save(pd.DataFrame(rv_obs, index=pd.Index(dates, name='date'), columns=sec_names), 'q2_1_sector_daily_vw.csv', index=True)
save(pd.DataFrame(re_obs, index=pd.Index(dates, name='date'), columns=sec_names), 'q2_1_sector_daily_ew.csv', index=True)

rank_b = np.argsort(np.argsort(-blk_v, axis=1), axis=1)        # 0 = 1위
tot = pd.DataFrame({'sector': sec_names, 'n_stocks': sizes,
                    'total_vw_pct': (tot_v * 100).round(2), 'total_ew_pct': (tot_e * 100).round(2),
                    'blocks_in_top5': (rank_b < TOPK).sum(axis=0), 'blocks_in_bottom5': (rank_b >= S - TOPK).sum(axis=0)})
tot = tot.sort_values('total_vw_pct', ascending=False)
tot['vw_minus_ew_pctp'] = (tot['total_vw_pct'] - tot['total_ew_pct']).round(2)
save(tot, 'q2_2_sector_total.csv')

ts = pd.DataFrame({'date': dates[WIN - 1:], 'gap_vw_pctp': gap_t_v * 100, 'gap_ew_pctp': gap_t_e * 100, 'sd_vw_pctp': sd_t_v * 100,
                   'null_p2_5': np.percentile(sim_gap_t, 2.5, axis=0) * 100, 'null_p50': np.percentile(sim_gap_t, 50, axis=0) * 100,
                   'null_p97_5': np.percentile(sim_gap_t, 97.5, axis=0) * 100})
ts[ts.columns[1:]] = ts[ts.columns[1:]].round(2)
save(ts, 'q2_3_gap_timeseries.csv')

blk_rows = []
for i, (a, b) in enumerate(blocks):
    o = np.argsort(-blk_v[i])
    blk_rows.append(dict(block=f'{pd.Timestamp(dates[a]):%Y.%m.%d}~{pd.Timestamp(dates[b-1]):%Y.%m.%d}', days=b - a,
                         gap_vw_pctp=round(gap_b_v[i] * 100, 2), gap_ew_pctp=round(gap_b_e[i] * 100, 2),
                         null_p2_5=round(np.percentile(sim_gap_b[:, i], 2.5) * 100, 2), null_p50=round(np.percentile(sim_gap_b[:, i], 50) * 100, 2),
                         null_p97_5=round(np.percentile(sim_gap_b[:, i], 97.5) * 100, 2),
                         share_null_above=round(pct_above(gap_b_v[i], sim_gap_b[:, i]), 3),
                         top3=' · '.join(sec_names[o[:3]]), bottom3=' · '.join(sec_names[o[-3:]][::-1])))
blk = pd.DataFrame(blk_rows)
save(blk, 'q2_4_blocks.csv')

sens = []
def srow(name, obs, sims):
    sens.append(dict(variant=name, gap_pctp=round(obs * 100, 2), null_mean_pctp=round(sims.mean() * 100, 2),
                     null_p97_5=round(np.percentile(sims, 97.5) * 100, 2), ratio_to_null=round(obs / sims.mean(), 2),
                     share_null_above=round(pct_above(obs, sims), 3)))
srow(f'기본: 시총 가중, 상위·하위 5, {WIN}일, 업종 {MIN_N}종목 이상', gap_end_v, sim_end['v5'])
srow('동일 가중', gap_end_e, sim_end['e5'])
srow('상위·하위 3', gap_of(tot_v, 3), sim_end['v3'])
srow('상위·하위 10', gap_of(tot_v, 10), sim_end['v10'])
srow('시작·끝 60일 평균', gap_of(total_return(rv_obs, 60), 5), sim_end['v5w60'])
srow('업종 20종목 이상만', gap_of(tot_v, 5, np.where(big)[0]), sim_end['v5min20'])
sens = pd.DataFrame(sens)
save(sens, 'q2_5_sensitivity.csv')
save(pd.DataFrame({'sim': np.arange(1, N_SIM + 1), 'gap_vw_pctp': (sim_end['v5'] * 100).round(2),
                   'gap_ew_pctp': (sim_end['e5'] * 100).round(2)}), 'q2_6_baseline.csv')
logdf = pd.DataFrame(log_rows)
save(logdf, 'q2_7_processing_log.csv')

# ---------- 그림 1: 업종별 2년 반 성과 ----------
tt = tot.iloc[::-1]
fig, ax = plt.subplots(figsize=(11, max(6, 0.3 * S + 1.5)), dpi=150)
cols = ['#1f6fb4' if i >= S - TOPK else ('#d9661f' if i < TOPK else '#b8c4d0') for i in range(S)]
ax.barh(range(S), tt['total_vw_pct'], color=cols, height=0.65, label='시총 가중')
ax.scatter(tt['total_ew_pct'], range(S), color='black', s=16, zorder=3, label='동일 가중')
for i, (v, e_) in enumerate(zip(tt['total_vw_pct'], tt['total_ew_pct'])):
    edge = max(v, e_) if v >= 0 else min(v, e_)
    ax.text(edge + (3 if v >= 0 else -3), i, f'{v:+.0f}%', va='center', ha='left' if v >= 0 else 'right', fontsize=8)
lo, hi = min(tt['total_vw_pct'].min(), tt['total_ew_pct'].min(), 0), max(tt['total_vw_pct'].max(), tt['total_ew_pct'].max(), 0)
ax.set_xlim(lo - (hi - lo) * 0.1, hi + (hi - lo) * 0.1)
ax.axvline(0, color='black', lw=0.8)
ax.set_yticks(range(S))
ax.set_yticklabels([f'{s} ({n})' for s, n in zip(tt['sector'], tt['n_stocks'])], fontsize=8.5)
ax.set_xlabel(f'2년 반 성과 (%) = 마지막 {WIN}거래일 평균 수준 / 처음 {WIN}거래일 평균 수준 - 1')
ax.set_title(f'그림 1. 업종별 2년 반 성과 (막대 = 시총 가중, 점 = 동일 가중, 파랑 = 상위 {TOPK}, 주황 = 하위 {TOPK})', fontsize=12, fontweight='bold')
ax.legend(loc='lower right', fontsize=9)
ax.grid(axis='x', alpha=0.3)
plt.tight_layout()
plt.savefig(os.path.join(FIG, 'q2_fig1_sector_total.png'), bbox_inches='tight')
plt.close()

# ---------- 그림 2: 격차의 시간 변화와 기준선 ----------
x = pd.to_datetime(ts['date'])
fig, ax = plt.subplots(figsize=(12, 5), dpi=150)
ax.fill_between(x, ts['null_p2_5'], ts['null_p97_5'], color='#d9d9d9', alpha=0.8, label='무작위 기준선 95% 범위 (업종 이름표 섞기)')
ax.plot(x, ts['null_p50'], color='#8a8a8a', lw=1.2, ls='--', label='무작위 기준선 중앙값')
ax.plot(x, ts['gap_vw_pctp'], color='#1f6fb4', lw=2.2, label=f'실제 격차: 시총 가중 (상위 {TOPK} - 하위 {TOPK})')
ax.plot(x, ts['gap_ew_pctp'], color='#d9661f', lw=1.6, label='실제 격차: 동일 가중')
ax.set_ylabel('누적 수익률 격차 (%p)')
ax.set_title(f'그림 2. 업종 간 격차의 시간 변화: 업종이 아무 의미 없을 때와 비교 (처음 {WIN}거래일 평균 = 0)', fontsize=12, fontweight='bold')
ax.legend(fontsize=9, loc='upper left')
ax.grid(alpha=0.3)
plt.tight_layout()
plt.savefig(os.path.join(FIG, 'q2_fig2_gap_vs_baseline.png'), bbox_inches='tight')
plt.close()

# ---------- 그림 3: 60거래일 구간별 격차 ----------
fig, ax = plt.subplots(figsize=(12, 4.8), dpi=150)
xb = np.arange(len(blocks))
ax.bar(xb - 0.18, blk['gap_vw_pctp'], 0.36, color='#1f6fb4', label='시총 가중')
ax.bar(xb + 0.18, blk['gap_ew_pctp'], 0.36, color='#d9661f', label='동일 가중')
ax.errorbar(xb - 0.18, blk['null_p50'], yerr=[blk['null_p50'] - blk['null_p2_5'], blk['null_p97_5'] - blk['null_p50']],
            fmt='_', color='black', capsize=4, lw=1.2, label='무작위 기준선 95% 범위 (시총 가중)')
ax.set_xticks(xb)
ax.set_xticklabels([f'{pd.Timestamp(dates[a]):%y.%m}~{pd.Timestamp(dates[b-1]):%y.%m}' for a, b in blocks], fontsize=9)
ax.set_ylabel(f'구간 안 수익률 격차 (%p)\n상위 {TOPK} - 하위 {TOPK}')
ax.set_title(f'그림 3. {BLOCK}거래일 구간별 업종 간 격차 (누적이 아니라 구간마다 새로 잼)', fontsize=12, fontweight='bold')
ax.legend(fontsize=9)
ax.grid(axis='y', alpha=0.3)
plt.tight_layout()
plt.savefig(os.path.join(FIG, 'q2_fig3_blocks.png'), bbox_inches='tight')
plt.close()

# ---------- 화면 출력 ----------
pd.set_option('display.width', 220)
pd.set_option('display.max_rows', 200)
pd.set_option('display.max_columns', 20)
pd.set_option('display.max_colwidth', 60)
print(f"\n===== Q2 결과 ({time.time() - t0:.0f}초) =====")
print(f"업종 {S}개 ({MIN_N}종목 이상), 종목 {N}개, 거래일 {T}일. 시작 {pd.Timestamp(dates[0]):%Y-%m-%d}~{pd.Timestamp(dates[WIN-1]):%Y-%m-%d}, 끝 {pd.Timestamp(dates[-WIN]):%Y-%m-%d}~{pd.Timestamp(dates[-1]):%Y-%m-%d}")
print(f"\n[2년 반 격차] 시총 가중 {gap_end_v*100:.1f}%p, 동일 가중 {gap_end_e*100:.1f}%p (상위 {TOPK} 평균 − 하위 {TOPK} 평균)")
print(f"[기준선] 업종 이름표를 섞었을 때 시총 가중 격차: 평균 {sim_end['v5'].mean()*100:.1f}%p, 95% 상단 {np.percentile(sim_end['v5'],97.5)*100:.1f}%p, "
      f"실제 이상이 나온 비율 {pct_above(gap_end_v, sim_end['v5']):.3f}")
print(f"[기준선] 동일 가중: 평균 {sim_end['e5'].mean()*100:.1f}%p, 95% 상단 {np.percentile(sim_end['e5'],97.5)*100:.1f}%p, 실제 이상 비율 {pct_above(gap_end_e, sim_end['e5']):.3f}")
i_peak = int(np.argmax(gap_t_v))
print(f"[시간 변화] 시총 가중 격차: 시작 구간 끝 {gap_t_v[0]*100:.1f}%p → 최고 {gap_t_v[i_peak]*100:.1f}%p ({pd.Timestamp(ts['date'].iloc[i_peak]):%Y-%m-%d}) → 마지막 날 {gap_t_v[-1]*100:.1f}%p")
print(f"[시간 변화] 기준선 97.5% 상단을 처음 넘은 날: "
      f"{pd.Timestamp(ts['date'][ts['gap_vw_pctp'] > ts['null_p97_5']].iloc[0]):%Y-%m-%d}" if (ts['gap_vw_pctp'] > ts['null_p97_5']).any() else '[시간 변화] 기준선 상단을 넘은 날 없음')
print('\n[업종별 2년 반 성과 (%)]')
print(tot.to_string(index=False))
print(f'\n[{BLOCK}거래일 구간별 격차 (%p)]')
print(blk.to_string(index=False))
print('\n[민감도]')
print(sens.to_string(index=False))
print(f'\n[확인용: 표준편차] 시총 가중 누적 수익률의 업종 간 표준편차 {sd_t_v[0]*100:.1f}%p → {sd_t_v[-1]*100:.1f}%p')
print('\n[처리 기록]')
print(logdf.to_string(index=False))
print('\n저장: ', TAB)
print('그림: ', FIG, '(q2_fig1~3)')
