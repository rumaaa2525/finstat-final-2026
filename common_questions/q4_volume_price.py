"""Q4. 거래량은 가격을 앞서는가, 뒤따르는가 (공통질문 풀이 구조를 따른 개정판)

실행 (JupyterLab 터미널):
    python3 q4_volume_price.py
  - data_processed/clean_q.pkl 을 현재 폴더 → 홈 폴더 아래 순서로 자동으로 찾는다.
  - 결과는 clean_q.pkl 이 있는 프로젝트 폴더 아래에 저장한다.

정의 (계산 전에 정한 것)
  - 거래일: 공휴일인데 저장된 날(거의 모든 종목의 수익률이 0)은 빼고, 실제로 거래가 있었던 날만 센다.
    공휴일에는 거래량이 전날 값 그대로 남아 20일 평균과 "며칠 뒤"가 어긋나기 때문이다.
  - 거래량 급증일(t0): 거래대금(종가 × 거래량) 100억 원 이상이고,
    그날 거래량이 직전 20거래일 평균의 5배 이상인 날 (평균은 15일 이상 관측될 때만 계산).
    같은 종목에서 20거래일 안에 급증이 다시 나오면 첫 번째만 사건으로 센다 (겹치는 사건이 결과를 부풀리지 않게).
  - 사건별 수익률: 그 종목의 t-1 종가 대비 / t0 종가 대비 누적 수익률 (일별 수익률을 곱해서 계산).
    ±30.5% 를 넘는 날의 수익률은 0 (run_q12.py 와 동일). 사건마다 구한 뒤 평균(중앙값도 함께).
  - 시장 조정: 같은 기간 시장(그날 거래된 전 종목의 단순 평균)의 누적 수익률을 뺀 값.
  - 기준선: 같은 조건(거래대금 100억 이상)을 만족하는 아무 날을 사건 수만큼 무작위로 뽑아
    같은 계산을 N_SIM 번 반복. "거래량 급증과 상관없는 보통 날이었다면"의 범위.
  - 앞서나 뒤따르나: 사건 전후의 거래량(사건 전 25~6거래일 평균 대비 배수, 중앙값)과 가격 경로를 같은 축에서 본다.

출력
  tables/common/q4/q4_1_events.csv          사건 목록 (종목, 날짜, 거래량 배수, 거래대금, 당일·직전·이후 수익률)
  tables/common/q4/q4_2_paths.csv           상대 거래일별 평균 누적 수익률 (t-1 기준, t0 기준, 시장 조정, 기준선)
  tables/common/q4/q4_3_volume_path.csv     상대 거래일별 거래량 배수(중앙값)와 가격
  tables/common/q4/q4_4_sensitivity.csv     배수 3·5·10, 거래대금 50·100·300억, 평균 20·60일, 겹치는 사건 포함, 상승·하락
  tables/common/q4/q4_5_baseline.csv        기준선 시뮬레이션별 요약
  tables/common/q4/q4_6_processing_log.csv  단계별 남은 행, 한 행의 뜻
  figures/common/q4_fig1_path_tminus1.png   그림 1: 급증 전후 주가 (t-1 종가 = 0)와 기준선
  figures/common/q4_fig2_path_t0.png        그림 2: 급증 이후 주가 (t0 종가 = 0) — 급증을 보고 샀다면
  figures/common/q4_fig3_volume_vs_price.png 그림 3: 거래량과 가격 중 무엇이 먼저 움직였나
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

MULT = 5.0            # 거래량 배수
TV_MIN = 100.0        # 거래대금 (억 원)
AVG_N = 20            # 평균 거래량 기간
MIN_OBS = 15
GAP = 20              # 같은 종목 사건 사이 최소 간격 (거래일)
PRE, POST = 5, 20     # 사건 창
N_SIM = 300
SEED = 2026
t_start = time.time()

# ---------- 0. 입력, 폰트 ----------
pkl = 'data_processed/clean_q.pkl'
if not os.path.exists(pkl):
    found = sorted(glob.glob(os.path.expanduser('~/**/data_processed/clean_q.pkl'), recursive=True),
                   key=os.path.getmtime, reverse=True)
    if not found:
        raise FileNotFoundError('clean_q.pkl 을 찾지 못했습니다. data_prep/run_q12.py 를 먼저 실행하세요.')
    pkl = found[0]
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(pkl)))
TAB = os.path.join(ROOT, 'tables/common/q4')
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

# ---------- 1. 행렬 (거래일만) ----------
raw = pd.read_pickle(pkl)
plog('0. clean_q.pkl', len(raw), '종목의 하루', '2024-04-15 이후, 업종명 있는 보통주')
df = raw[['date', 'code', 'name', 'close', 'volume', 'ret']].copy()
df['date'] = pd.to_datetime(df['date'])
names = df.sort_values('date').groupby('code')['name'].last()
all_dates = np.array(sorted(df['date'].unique()))
codes = np.array(sorted(df['code'].unique()))
P = df.pivot_table(index='date', columns='code', values='close').reindex(index=all_dates, columns=codes)
V = df.pivot_table(index='date', columns='code', values='volume').reindex(index=all_dates, columns=codes)
Rr = df.pivot_table(index='date', columns='code', values='ret').reindex(index=all_dates, columns=codes)
moving = ((Rr.fillna(0) != 0) & P.notna()).sum(axis=1) / P.notna().sum(axis=1)
trade_day = (moving >= 0.2).values                       # 종목 20% 이상이 움직인 날만 거래일
holidays = all_dates[~trade_day]
P, V, Rr = P[trade_day], V[trade_day], Rr[trade_day]
dates = all_dates[trade_day]
T, N = len(dates), len(codes)
plog('1. 거래일만 남김', int(P.notna().values.sum()), '종목의 하루',
     f'저장된 날 {len(all_dates)}일 중 거래일 {T}일 (제외 {len(holidays)}일: 첫날·공휴일)')

Pv, Vv = P.values, V.values
present = ~np.isnan(Pv)
R = np.where(present, Rr.fillna(0.0).values, 0.0)        # ±30.5% 초과·결측 = 0
TV = Pv * Vv / 1e8
mkt = np.nanmean(np.where(present, R, np.nan), axis=1)   # 시장 = 그날 거래된 종목 수익률 평균

def avg_prev(Vm, n, min_obs):
    """직전 n 거래일 평균 (오늘 제외), 관측 min_obs 일 이상일 때만"""
    Vf = np.where(np.isnan(Vm), 0.0, Vm)
    cnt = (~np.isnan(Vm)).astype(float)
    cs, cc = np.cumsum(np.vstack([np.zeros((1, Vm.shape[1])), Vf]), axis=0), np.cumsum(np.vstack([np.zeros((1, Vm.shape[1])), cnt]), axis=0)
    out = np.full(Vm.shape, np.nan)
    for t in range(n, Vm.shape[0]):
        s_, c_ = cs[t] - cs[t - n], cc[t] - cc[t - n]
        out[t] = np.where(c_ >= min_obs, s_ / np.maximum(c_, 1), np.nan)
    return out

# 창 전체(t-5 ~ t+20)에 그 종목이 있어야 사건으로 인정
win_ok = np.zeros((T, N), dtype=bool)
pres_cnt = np.cumsum(np.vstack([np.zeros((1, N)), present.astype(int)]), axis=0)
for t in range(PRE, T - POST):
    win_ok[t] = (pres_cnt[t + POST + 1] - pres_cnt[t - PRE]) == (PRE + POST + 1)

def find_events(mult=MULT, tv_min=TV_MIN, avg_n=AVG_N, dedupe=True):
    avg = avg_prev(Vv, avg_n, int(avg_n * 0.75))
    with np.errstate(invalid='ignore', divide='ignore'):
        vr = Vv / avg
    cond = (vr >= mult) & (TV >= tv_min) & win_ok & (np.abs(Rr.values) <= 0.305)
    tt, jj = np.where(cond)
    order = np.lexsort((tt, jj))
    tt, jj = tt[order], jj[order]
    if dedupe and len(tt):
        keep = np.ones(len(tt), dtype=bool)
        last_t, last_j = -10**9, -1
        for i in range(len(tt)):
            if jj[i] == last_j and tt[i] - last_t <= GAP:
                keep[i] = False
            else:
                last_t, last_j = tt[i], jj[i]
        tt, jj = tt[keep], jj[keep]
    return tt, jj, vr

K = np.arange(-PRE, POST + 1)                            # 상대 거래일
def paths(tt, jj):
    """사건마다 t-1 기준·t0 기준 누적 수익률과 시장 조정 값 (사건 × 상대 거래일)"""
    r = R[tt[:, None] + K[None, :], jj[:, None]]
    m = mkt[tt[:, None] + K[None, :]]
    I, Im = np.cumprod(1 + r, axis=1), np.cumprod(1 + m, axis=1)
    i_m1, i_0 = PRE - 1, PRE                             # K 에서 -1, 0 의 위치
    cr1 = I / I[:, [i_m1]] - 1
    cr0 = I / I[:, [i_0]] - 1
    ex1 = cr1 - (Im / Im[:, [i_m1]] - 1)
    ex0 = cr0 - (Im / Im[:, [i_0]] - 1)
    return cr1, cr0, ex1, ex0

def key_numbers(cr1, cr0, ex0):
    i = lambda k: PRE + k
    pre4 = (1 + cr1[:, i(-1)]) / (1 + cr1[:, i(-5)]) - 1           # t-5 종가 → t-1 종가
    return dict(n=len(cr1), day0=cr1[:, i(0)].mean(), pre4=pre4.mean(),
                post5_t1=cr1[:, i(5)].mean(), post20_t1=cr1[:, i(20)].mean(),
                post5_t0=cr0[:, i(5)].mean(), post10_t0=cr0[:, i(10)].mean(), post20_t0=cr0[:, i(20)].mean(),
                post20_t0_med=np.median(cr0[:, i(20)]), excess20_t0=ex0[:, i(20)].mean(),
                share_down20_t0=(cr0[:, i(20)] < 0).mean())

# ---------- 2. 사건 ----------
tt, jj, vr = find_events()
cr1, cr0, ex1, ex0 = paths(tt, jj)
r0 = R[tt, jj]
up, dn = r0 > 0, r0 < 0
base = key_numbers(cr1, cr0, ex0)
tt_all, jj_all, _ = find_events(dedupe=False)
plog('2. 거래량 급증 사건', len(tt), '사건 (종목 × 급증일)',
     f'거래량 {MULT:g}배 이상, 거래대금 {TV_MIN:g}억 이상. 20거래일 안 반복 급증 제외 전 {len(tt_all)}건')

ev = pd.DataFrame({'code': codes[jj], 'name': names.reindex(codes[jj]).values, 'date': dates[tt],
                   'vol_ratio': np.round(vr[tt, jj], 2), 'trade_value_100mn': np.round(TV[tt, jj], 1),
                   'ret_day0_pct': np.round(r0 * 100, 2),
                   'pre4_pct': np.round(((1 + cr1[:, PRE - 1]) / (1 + cr1[:, 0]) - 1) * 100, 2),
                   'post5_t0_pct': np.round(cr0[:, PRE + 5] * 100, 2), 'post20_t0_pct': np.round(cr0[:, PRE + 20] * 100, 2),
                   'excess20_t0_pct': np.round(ex0[:, PRE + 20] * 100, 2)})
save(ev, 'q4_1_events.csv')

# ---------- 3. 기준선: 같은 조건의 아무 날 ----------
avg_base = avg_prev(Vv, AVG_N, MIN_OBS)
pool_t, pool_j = np.where(win_ok & (TV >= TV_MIN) & ~np.isnan(avg_base) & (np.abs(Rr.values) <= 0.305))
rng = np.random.default_rng(SEED)
B1, B0, Bk = [], [], []
for s in range(N_SIM):
    pick = rng.choice(len(pool_t), size=len(tt), replace=False)
    b1, b0, _, bx0 = paths(pool_t[pick], pool_j[pick])
    B1.append(b1.mean(axis=0)); B0.append(b0.mean(axis=0)); Bk.append(key_numbers(b1, b0, bx0))
B1, B0 = np.array(B1), np.array(B0)
plog('3. 기준선', N_SIM, '시뮬레이션 한 번', f'거래대금 {TV_MIN:g}억 이상인 (종목, 날) {len(pool_t)}개 중 사건 수만큼 무작위 추출')

def bstat(key):
    v = np.array([b[key] for b in Bk])
    return v.mean(), np.percentile(v, 2.5), np.percentile(v, 97.5)

# ---------- 4. 표 ----------
cr1_10 = paths(*find_events(mult=10)[:2])[0]
pth = pd.DataFrame({'k': K,
                    'cr_t1_base_pct': cr1.mean(axis=0) * 100, 'cr_t1_base_median_pct': np.median(cr1, axis=0) * 100,
                    'cr_t1_10x_pct': cr1_10.mean(axis=0) * 100,
                    'cr_t1_up_pct': cr1[up].mean(axis=0) * 100, 'cr_t1_down_pct': cr1[dn].mean(axis=0) * 100,
                    'excess_t1_base_pct': ex1.mean(axis=0) * 100,
                    'base_t1_mean': B1.mean(axis=0) * 100, 'base_t1_p2_5': np.percentile(B1, 2.5, axis=0) * 100,
                    'base_t1_p97_5': np.percentile(B1, 97.5, axis=0) * 100,
                    'cr_t0_base_pct': cr0.mean(axis=0) * 100, 'cr_t0_up_pct': cr0[up].mean(axis=0) * 100,
                    'cr_t0_down_pct': cr0[dn].mean(axis=0) * 100, 'excess_t0_base_pct': ex0.mean(axis=0) * 100,
                    'base_t0_mean': B0.mean(axis=0) * 100, 'base_t0_p2_5': np.percentile(B0, 2.5, axis=0) * 100,
                    'base_t0_p97_5': np.percentile(B0, 97.5, axis=0) * 100}).round(3)
save(pth, 'q4_2_paths.csv')

# 거래량 경로: 사건 전 25~6 거래일 평균 대비 배수 (사건 창에 섞이지 않는 기준)
ok_v = tt - (PRE + 20) >= 0
tv_, jv_ = tt[ok_v], jj[ok_v]
base_vol = np.nanmean(np.stack([Vv[tv_ - PRE - 20 + i, jv_] for i in range(20)], axis=1), axis=1)
vol_path = np.stack([Vv[tv_ + k, jv_] for k in K], axis=1) / base_vol[:, None]
vp = pd.DataFrame({'k': K, 'vol_ratio_median': np.nanmedian(vol_path, axis=0).round(2),
                   'vol_ratio_mean': np.nanmean(vol_path, axis=0).round(2),
                   'cr_t1_pct': (cr1[ok_v].mean(axis=0) * 100).round(3),
                   'daily_ret_mean_pct': (R[tv_[:, None] + K[None, :], jv_[:, None]].mean(axis=0) * 100).round(3)})
save(vp, 'q4_3_volume_path.csv')

sens = []
def srow(label, ttx, jjx):
    if len(ttx) == 0:
        sens.append(dict(variant=label, n=0)); return
    a1, a0, _, ax0 = paths(ttx, jjx); kn = key_numbers(a1, a0, ax0)
    sens.append(dict(variant=label, n=kn['n'], day0_pct=round(kn['day0'] * 100, 2), pre4_pct=round(kn['pre4'] * 100, 2),
                     post5_t0_pct=round(kn['post5_t0'] * 100, 2), post20_t0_pct=round(kn['post20_t0'] * 100, 2),
                     excess20_t0_pct=round(kn['excess20_t0'] * 100, 2), share_down20_pct=round(kn['share_down20_t0'] * 100, 1)))
srow(f'기본: {MULT:g}배, {TV_MIN:g}억, {AVG_N}일 평균, 반복 제외', tt, jj)
srow('급증일 상승만', tt[up], jj[up])
srow('급증일 하락만', tt[dn], jj[dn])
for m_ in (3, 10):
    srow(f'배수 {m_}배', *find_events(mult=m_)[:2])
for tv_m in (50, 300):
    srow(f'거래대금 {tv_m}억 이상', *find_events(tv_min=tv_m)[:2])
srow('평균 거래량 60일', *find_events(avg_n=60)[:2])
srow('반복 급증도 모두 포함', tt_all, jj_all)
sens = pd.DataFrame(sens)
b_mean = {k: bstat(k) for k in ['day0', 'pre4', 'post5_t0', 'post20_t0', 'excess20_t0', 'share_down20_t0']}
sens.loc[len(sens)] = dict(variant='기준선: 같은 조건의 아무 날 (평균)', n=len(tt), day0_pct=round(b_mean['day0'][0] * 100, 2),
                           pre4_pct=round(b_mean['pre4'][0] * 100, 2), post5_t0_pct=round(b_mean['post5_t0'][0] * 100, 2),
                           post20_t0_pct=round(b_mean['post20_t0'][0] * 100, 2), excess20_t0_pct=round(b_mean['excess20_t0'][0] * 100, 2),
                           share_down20_pct=round(b_mean['share_down20_t0'][0] * 100, 1))
save(sens, 'q4_4_sensitivity.csv')
save(pd.DataFrame([{k: round(v * 100, 3) if k != 'n' else v for k, v in b.items()} for b in Bk]), 'q4_5_baseline.csv')
logdf = pd.DataFrame(log_rows)
save(logdf, 'q4_6_processing_log.csv')

# ---------- 그림 1: t-1 기준 ----------
fig, ax = plt.subplots(figsize=(12, 5), dpi=150)
ax.fill_between(K, pth['base_t1_p2_5'], pth['base_t1_p97_5'], color='#d9d9d9', alpha=0.9, label='기준선 95% 범위 (같은 조건의 아무 날)')
ax.plot(K, pth['cr_t1_base_pct'], '-o', color='#1f4e78', lw=2.4, ms=3.5, label=f'기본 {MULT:g}배 급증 (n={len(tt):,})')
ax.plot(K, pth['cr_t1_10x_pct'], '-s', color='#ed7d31', lw=1.6, ms=3, label=f'10배 급증 (n={len(cr1_10):,})')
ax.plot(K, pth['cr_t1_up_pct'], '--', color='#2e75b6', lw=1.5, label=f'급증일 상승 (n={int(up.sum()):,})')
ax.plot(K, pth['cr_t1_down_pct'], '--', color='#c00000', lw=1.5, label=f'급증일 하락 (n={int(dn.sum()):,})')
ax.axvline(0, color='gray', ls=':'); ax.axhline(0, color='black', lw=0.8)
ax.set_xlabel('거래량 급증일(0) 기준 거래일')
ax.set_ylabel('t-1 종가 대비 누적 수익률 (%)')
ax.set_title('그림 1. 거래량 급증 전후의 주가 (t-1 종가 = 0, 사건마다 계산해 평균)', fontsize=12, fontweight='bold')
ax.legend(fontsize=9, loc='upper center', bbox_to_anchor=(0.5, -0.13), ncol=3, frameon=False)
ax.grid(alpha=0.3)
plt.tight_layout()
plt.savefig(os.path.join(FIG, 'q4_fig1_path_tminus1.png'), bbox_inches='tight')
plt.close()

# ---------- 그림 2: t0 기준 (급증 이후) ----------
kk = K >= 0
fig, ax = plt.subplots(figsize=(12, 5), dpi=150)
ax.fill_between(K[kk], pth['base_t0_p2_5'][kk], pth['base_t0_p97_5'][kk], color='#d9d9d9', alpha=0.9, label='기준선 95% 범위 (같은 조건의 아무 날)')
ax.plot(K[kk], pth['cr_t0_base_pct'][kk], '-o', color='#1f4e78', lw=2.4, ms=3.5, label='기본 급증')
ax.plot(K[kk], pth['excess_t0_base_pct'][kk], ':', color='#1f4e78', lw=2, label='기본 급증 - 시장 (시장 조정)')
ax.plot(K[kk], pth['cr_t0_up_pct'][kk], '--', color='#2e75b6', lw=1.5, label='급증일 상승')
ax.plot(K[kk], pth['cr_t0_down_pct'][kk], '--', color='#c00000', lw=1.5, label='급증일 하락')
ax.axhline(0, color='black', lw=0.8)
ax.set_xticks(range(0, POST + 1, 2))
ax.set_xlabel('거래량 급증일(0) 이후 거래일')
ax.set_ylabel('t0 종가 대비 누적 수익률 (%)')
ax.set_title('그림 2. 급증을 확인하고 그날 종가에 샀다면 (t0 종가 = 0)', fontsize=12, fontweight='bold')
ax.legend(fontsize=9, loc='upper center', bbox_to_anchor=(0.5, -0.13), ncol=3, frameon=False)
ax.grid(alpha=0.3)
plt.tight_layout()
plt.savefig(os.path.join(FIG, 'q4_fig2_path_t0.png'), bbox_inches='tight')
plt.close()

# ---------- 그림 3: 거래량 vs 가격 ----------
fig, ax = plt.subplots(figsize=(12, 5), dpi=150)
ax.bar(K, vp['vol_ratio_median'], color='#c9d6e3', width=0.7, label='거래량 (사건 전 25~6일 평균 대비 배수, 중앙값)')
ax.axhline(1, color='#8a8a8a', lw=0.8, ls='--')
ax.set_ylabel('거래량 배수 (배)')
ax.set_xlabel('거래량 급증일(0) 기준 거래일')
ax2 = ax.twinx()
ax2.plot(K, vp['cr_t1_pct'], '-o', color='#1f4e78', lw=2.2, ms=3.5, label='주가 (t-1 종가 대비 누적 %)')
ax2.axhline(0, color='black', lw=0.6)
ax2.set_ylabel('누적 수익률 (%)')
h1, l1 = ax.get_legend_handles_labels(); h2, l2 = ax2.get_legend_handles_labels()
ax.legend(h1 + h2, l1 + l2, fontsize=9, loc='upper center', bbox_to_anchor=(0.5, -0.13), ncol=2, frameon=False)
ax.set_title('그림 3. 거래량과 주가 중 무엇이 먼저 움직였나', fontsize=12, fontweight='bold')
ax.grid(axis='y', alpha=0.3)
plt.tight_layout()
plt.savefig(os.path.join(FIG, 'q4_fig3_volume_vs_price.png'), bbox_inches='tight')
plt.close()

# ---------- 화면 출력 ----------
pd.set_option('display.width', 220)
pd.set_option('display.max_columns', 20)
pd.set_option('display.max_rows', 60)
print(f"\n===== Q4 결과 ({time.time() - t_start:.0f}초) =====")
print(f"거래일 {T}일 (저장된 날 {len(all_dates)}일 중 첫날·공휴일 {len(holidays)}일 제외), 종목 {N}개")
print(f"사건 {len(tt):,}건 (반복 급증 포함 시 {len(tt_all):,}건), 급증일 상승 {int(up.sum()):,} / 하락 {int(dn.sum()):,}")
def pct(x): return f'{x * 100:+.2f}%'
print(f"\n[핵심] 직전 4거래일(t-5→t-1) {pct(base['pre4'])} | 급증 당일 {pct(base['day0'])} | "
      f"t0 이후 5·10·20일 {pct(base['post5_t0'])} · {pct(base['post10_t0'])} · {pct(base['post20_t0'])} (20일 중앙값 {pct(base['post20_t0_med'])})")
print(f"[핵심] t-1 기준 5·20일 {pct(base['post5_t1'])} · {pct(base['post20_t1'])} | t0 이후 20일 시장 조정 {pct(base['excess20_t0'])} | "
      f"20일 뒤 t0보다 내린 사건 비율 {base['share_down20_t0'] * 100:.1f}%")
for key, lab_ in [('pre4', '직전 4거래일'), ('day0', '당일'), ('post20_t0', 't0 이후 20일'), ('excess20_t0', 't0 이후 20일 시장 조정')]:
    m_, lo, hi = bstat(key)
    print(f"[기준선] {lab_}: 아무 날 평균 {m_ * 100:+.2f}% (95% {lo * 100:+.2f}~{hi * 100:+.2f}%) vs 급증 {base[key] * 100:+.2f}%")
print('\n[거래량과 주가 경로 (t-5 ~ t+5)]')
print(vp[(vp['k'] >= -5) & (vp['k'] <= 5)].to_string(index=False))
print('\n[민감도]')
print(sens.to_string(index=False))
print('\n[처리 기록]')
print(logdf.to_string(index=False))
print('\n저장: ', TAB)
print('그림: ', FIG, '(q4_fig1~3)')
