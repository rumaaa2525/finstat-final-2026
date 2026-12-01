"""Q3. 업종들은 같이 움직이는가, 따로 움직이는가 (공통질문 풀이 구조를 따른 개정판)

실행 (JupyterLab 터미널):
    python3 q3_comovement.py
  - data_processed/clean_q.pkl 을 현재 폴더 → 홈 폴더 아래 순서로 자동으로 찾는다.
  - 결과는 clean_q.pkl 이 있는 프로젝트 폴더 아래에 저장한다.

정의 (계산 전에 정한 것)
  - 유니버스: 업종명이 있는 보통주, 종목 10개 이상인 업종. 하루 ±30.5% 초과 수익률은 0 (run_q12.py 와 동일).
  - 업종 하루 수익률: 업종 안 종목 수익률의 단순 평균 (기본). 시총 가중(전일 종가 × 주식수)은 확인용.
    단순 평균을 기본으로 둔 이유: 삼성전자 한 종목이 반도체 업종 전체를 대표하지 않게.
  - 시장 하루 수익률: 업종 하루 수익률의 평균 (업종 하나를 한 표로).
  - 같은 방향 비율 (핵심 지표): 그날 시장과 같은 방향(오름/내림)으로 움직인 업종의 비율.
      업종들이 서로 상관없이 움직이면 50% 근처, 다 같이 움직이면 100%.
      상관계수 대신 이 값을 쓰는 이유: "오늘 몇 %의 업종이 같이 올랐나"라서 계산과 뜻을 바로 설명할 수 있다.
  - 오른 업종 비율: 그날 수익률이 0보다 큰 업종의 비율. 날마다의 분포를 본다.
  - 시장이 크게 움직인 날: 시장 하루 수익률의 크기(절댓값)가 상위 10% 인 날. 오른 날과 내린 날을 나눠서도 본다.
  - 기준선 A (업종끼리 아무 관계가 없을 때): 업종마다 수익률 순서를 통째로 무작위 날짜만큼 밀어
    (각 업종의 움직임 크기와 습관은 그대로, 같은 날의 연결만 끊음) N_SIM 번 다시 계산.
  - 기준선 B (업종이 아무 의미 없는 종목 묶음일 때): 종목의 업종 이름표를 무작위로 섞어(업종별 종목 수 유지)
    N_SIM_B 번 다시 계산. 무작위 묶음은 시장 평균에 가까워 시장을 거의 그대로 따라간다.
    실제 업종이 이보다 따로 움직이면, 업종마다 고유한 움직임이 있다는 뜻.

출력
  tables/common/q3/q3_1_daily.csv           하루마다: 시장 수익률, 오른 업종 비율, 같은 방향 비율, 큰 날 여부
  tables/common/q3/q3_2_by_move_size.csv    시장이 움직인 크기 10단계별 같은 방향 비율 (실제 / 기준선 A / 기준선 B)
  tables/common/q3/q3_3_summary.csv         보통 날 vs 큰 날 (전체·오른 날·내린 날) 실제와 기준선
  tables/common/q3/q3_4_rolling.csv         60거래일 평균 같은 방향 비율과 기준선 A 범위
  tables/common/q3/q3_5_sensitivity.csv     큰 날 기준 5·10·20%, 업종 20종목 이상, 시총 가중, 상관계수(확인용)
  tables/common/q3/q3_6_baseline.csv        기준선 시뮬레이션별 요약
  tables/common/q3/q3_7_processing_log.csv  단계별 남은 행, 한 행의 뜻
  figures/common/q3_fig1_up_share_hist.png  그림 1: 그날 오른 업종 비율의 분포 (실제 vs 기준선 A)
  figures/common/q3_fig2_by_move_size.png   그림 2: 시장이 크게 움직일수록 같은 방향 비율 (오른 날·내린 날)
  figures/common/q3_fig3_rolling.png        그림 3: 같은 방향 비율의 시간 변화 (60거래일 평균)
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

MIN_N = 10
BIG_Q = 0.90          # 시장이 크게 움직인 날: |시장 수익률| 상위 10%
ROLL = 60
N_SIM = 500           # 기준선 A
N_SIM_B = 300         # 기준선 B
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
TAB = os.path.join(ROOT, 'tables/common/q3')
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

# ---------- 1. 종목 행렬 ----------
raw = pd.read_pickle(pkl)
plog('0. clean_q.pkl', len(raw), '종목의 하루', '2024-04-15 이후, 업종명 있는 보통주')
df = raw[['date', 'code', 'sec', 'close', 'shares', 'market_cap', 'ret']].copy()
df['date'] = pd.to_datetime(df['date'])
df = df.sort_values(['code', 'date'])
calc = df['close'] * df['shares'] / 1e8
df['mcap'] = calc.where(calc > 0).fillna(df['market_cap'])
df['w'] = df.groupby('code')['mcap'].shift(1)
secs = df.groupby('code')['sec'].last()
n_by = secs.value_counts()
keep = n_by[n_by >= MIN_N].index
d = df[df['code'].map(secs).isin(keep)]
dates = np.array(sorted(df['date'].unique()))
codes = np.array(sorted(d['code'].unique()))
Rp = d.pivot_table(index='date', columns='code', values='ret').reindex(index=dates, columns=codes)   # NaN = 거래 없음 또는 ±30.5% 초과
Wp = d.pivot_table(index='date', columns='code', values='w').reindex(index=dates, columns=codes)
present = d.pivot_table(index='date', columns='code', values='close').reindex(index=dates, columns=codes).notna()
Rv = Rp.fillna(0.0).values
Av = (present & Wp.notna()).values.astype(float)            # 전날과 오늘 모두 있는 종목
Wv = Wp.where(present).fillna(0.0).values
lab = secs.reindex(codes).values
sec_names = np.array(sorted(keep))
sizes = np.array([(lab == s).sum() for s in sec_names])
S = len(sec_names)
plog('1. 10종목 이상 업종의 종목', len(d), '종목의 하루', f'종목 {len(codes)}개, 업종 {S}개, 거래일 {len(dates)}일')
AR, WR = Av * Rv, Wv * Rv

def sector_returns(order, sz, weight='ew'):
    b = np.r_[0, np.cumsum(sz)[:-1]]
    if weight == 'ew':
        num = np.add.reduceat(AR[:, order], b, axis=1); den = np.add.reduceat(Av[:, order], b, axis=1)
    else:
        num = np.add.reduceat(WR[:, order], b, axis=1); den = np.add.reduceat(Wv[:, order], b, axis=1)
    with np.errstate(invalid='ignore', divide='ignore'):
        return np.where(den > 0, num / den, np.nan)

order_obs = np.concatenate([np.where(lab == s)[0] for s in sec_names])
rs_ew = sector_returns(order_obs, sizes, 'ew')
rs_vw = sector_returns(order_obs, sizes, 'vw')
valid = (np.isfinite(rs_ew) & (rs_ew != 0)).sum(axis=1) >= S * 0.8      # 업종 80% 이상이 움직인 날만 (첫날 등 제외)
vdates = dates[valid]
plog('2. 업종 하루 수익률', valid.sum(), '하루 (업종별 수익률)', f'업종 80% 이상이 움직인 날만. 제외 {int((~valid).sum())}일 (첫날 등)')

# ---------- 2. 지표 ----------
def day_stats(rs):
    """rs: (일, 업종). 시장 = 업종 평균. 같은 방향 비율, 오른 업종 비율, 시장 수익률."""
    x = np.where(np.isfinite(rs), rs, 0.0)
    nz = x != 0
    mret = np.nanmean(np.where(nz, x, np.nan), axis=1)
    same = (np.sign(x) == np.sign(mret)[:, None]) & nz
    agree = same.sum(axis=1) / nz.sum(axis=1)
    up = (x > 0).sum(axis=1) / nz.sum(axis=1)
    return mret, agree, up

def summarize(mret, agree, q=BIG_Q):
    a = np.abs(mret)
    big = a >= np.quantile(a, q)
    upd, dnd = mret > 0, mret < 0
    dec = pd.qcut(pd.Series(a).rank(method='first'), 10, labels=False).values      # 0~9: 시장이 움직인 크기 10단계
    return dict(all=agree.mean(), normal=agree[~big].mean(), big=agree[big].mean(),
                big_up=agree[big & upd].mean(), big_down=agree[big & dnd].mean(),
                normal_up=agree[~big & upd].mean(), normal_down=agree[~big & dnd].mean(),
                n_big=int(big.sum()), n_big_up=int((big & upd).sum()), n_big_down=int((big & dnd).sum()),
                dec=np.array([agree[dec == k].mean() for k in range(10)]),
                dec_up=np.array([agree[(dec == k) & upd].mean() if ((dec == k) & upd).any() else np.nan for k in range(10)]),
                dec_dn=np.array([agree[(dec == k) & dnd].mean() if ((dec == k) & dnd).any() else np.nan for k in range(10)]),
                dec_lo=np.array([a[dec == k].min() for k in range(10)]), dec_hi=np.array([a[dec == k].max() for k in range(10)]),
                big_mask=big)

R_obs = rs_ew[valid]
mret, agree, up = day_stats(R_obs)
obs = summarize(mret, agree)

def rolling_mean(x, w=ROLL):
    c = np.cumsum(np.r_[0, x])
    return (c[w:] - c[:-w]) / w

roll_obs = rolling_mean(agree)

# ---------- 3. 기준선 A: 업종마다 날짜를 밀기 ----------
rng = np.random.default_rng(SEED)
Tv = R_obs.shape[0]
A_sum, A_up_pool, A_roll = [], [], np.empty((N_SIM, len(roll_obs)), dtype=np.float32)
for k in range(N_SIM):
    sh = rng.integers(1, Tv, S)
    Rs = np.column_stack([np.roll(R_obs[:, j], sh[j]) for j in range(S)])
    mret_s, ag_s, up_s = day_stats(Rs)
    A_sum.append(summarize(mret_s, ag_s))
    A_roll[k] = rolling_mean(ag_s)
    if k < 50:
        A_up_pool.append(up_s)
A_up_pool = np.concatenate(A_up_pool)
plog('3. 기준선 A', N_SIM, '시뮬레이션 한 번', '업종마다 수익률 순서를 무작위 날짜만큼 밀어 같은 날의 연결을 끊음')

# ---------- 4. 기준선 B: 업종 이름표 섞기 ----------
B_sum = []
for k in range(N_SIM_B):
    perm = rng.permutation(len(codes))
    Rb = sector_returns(perm, sizes, 'ew')[valid]
    mret_b, ag_b, _ = day_stats(Rb)
    B_sum.append(summarize(mret_b, ag_b))
plog('4. 기준선 B', N_SIM_B, '시뮬레이션 한 번', '종목의 업종 이름표를 무작위로 섞음 (업종별 종목 수 유지)')

def dist(lst, key):
    v = np.array([x[key] for x in lst])
    return v.mean(), np.percentile(v, 2.5), np.percentile(v, 97.5)

# ---------- 5. 표 ----------
daily = pd.DataFrame({'date': vdates, 'market_ret_pct': (mret * 100).round(3), 'up_share_pct': (up * 100).round(1),
                      'agree_pct': (agree * 100).round(1), 'big_day': obs['big_mask']})
save(daily, 'q3_1_daily.csv')

bym = pd.DataFrame({'step': np.arange(1, 11),
                    'abs_market_ret_from_pct': (obs['dec_lo'] * 100).round(2), 'abs_market_ret_to_pct': (obs['dec_hi'] * 100).round(2),
                    'agree_pct': (obs['dec'] * 100).round(1), 'agree_up_days_pct': (obs['dec_up'] * 100).round(1),
                    'agree_down_days_pct': (obs['dec_dn'] * 100).round(1),
                    'baseA_mean_pct': (np.mean([x['dec'] for x in A_sum], axis=0) * 100).round(1),
                    'baseA_p2_5': (np.percentile([x['dec'] for x in A_sum], 2.5, axis=0) * 100).round(1),
                    'baseA_p97_5': (np.percentile([x['dec'] for x in A_sum], 97.5, axis=0) * 100).round(1),
                    'baseB_mean_pct': (np.mean([x['dec'] for x in B_sum], axis=0) * 100).round(1)})
save(bym, 'q3_2_by_move_size.csv')

rows = []
for key, name in [('all', '전체'), ('normal', '보통 날 (90%)'), ('big', '크게 움직인 날 (상위 10%)'),
                  ('big_up', '크게 오른 날'), ('big_down', '크게 내린 날'), ('normal_up', '보통 날 중 오른 날'), ('normal_down', '보통 날 중 내린 날')]:
    am, a_lo, a_hi = dist(A_sum, key)
    bm, b_lo, b_hi = dist(B_sum, key)
    rows.append(dict(days=name, agree_pct=round(obs[key] * 100, 1), baseA_mean=round(am * 100, 1), baseA_p97_5=round(a_hi * 100, 1),
                     baseB_mean=round(bm * 100, 1), baseB_p2_5=round(b_lo * 100, 1)))
summ = pd.DataFrame(rows)
save(summ, 'q3_3_summary.csv')

roll = pd.DataFrame({'date': vdates[ROLL - 1:], 'agree_60d_pct': (roll_obs * 100).round(1),
                     'baseA_p2_5': (np.percentile(A_roll, 2.5, axis=0) * 100).round(1),
                     'baseA_p97_5': (np.percentile(A_roll, 97.5, axis=0) * 100).round(1)})
save(roll, 'q3_4_rolling.csv')

# 민감도
sens = []
for q in (0.95, 0.90, 0.80):
    s_ = summarize(mret, agree, q)
    sens.append(dict(variant=f'큰 날 = 상위 {int(round((1 - q) * 100))}%', normal_pct=round(s_['normal'] * 100, 1), big_pct=round(s_['big'] * 100, 1),
                     big_up_pct=round(s_['big_up'] * 100, 1), big_down_pct=round(s_['big_down'] * 100, 1)))
big20 = np.where(sizes >= 20)[0]
mret20, ag20, _ = day_stats(R_obs[:, big20]); s20 = summarize(mret20, ag20)
sens.append(dict(variant=f'업종 20종목 이상만 ({len(big20)}개)', normal_pct=round(s20['normal'] * 100, 1), big_pct=round(s20['big'] * 100, 1),
                 big_up_pct=round(s20['big_up'] * 100, 1), big_down_pct=round(s20['big_down'] * 100, 1)))
mretv, agv, _ = day_stats(rs_vw[valid]); sv = summarize(mretv, agv)
sens.append(dict(variant='업종 수익률 = 시총 가중', normal_pct=round(sv['normal'] * 100, 1), big_pct=round(sv['big'] * 100, 1),
                 big_up_pct=round(sv['big_up'] * 100, 1), big_down_pct=round(sv['big_down'] * 100, 1)))
def avg_corr(x):
    c = pd.DataFrame(x).corr().values
    return float(np.nanmean(c[np.triu_indices_from(c, k=1)]))
bm_ = obs['big_mask']
sens.append(dict(variant='확인용: 업종 쌍 상관계수 평균 (같은 방향 비율 아님)', normal_pct=round(avg_corr(R_obs[~bm_]), 3),
                 big_pct=round(avg_corr(R_obs[bm_]), 3), big_up_pct=np.nan, big_down_pct=np.nan))   # 같은 방향의 날만 모으면 상관이 왜곡되어 빈칸
sens = pd.DataFrame(sens)
save(sens, 'q3_5_sensitivity.csv')

base_tab = pd.DataFrame({'sim': np.arange(1, N_SIM + 1), 'baseA_normal': [round(x['normal'] * 100, 2) for x in A_sum],
                         'baseA_big': [round(x['big'] * 100, 2) for x in A_sum]})
base_tab = base_tab.join(pd.DataFrame({'baseB_normal': [round(x['normal'] * 100, 2) for x in B_sum],
                                       'baseB_big': [round(x['big'] * 100, 2) for x in B_sum]}))
save(base_tab, 'q3_6_baseline.csv')
logdf = pd.DataFrame(log_rows)
save(logdf, 'q3_7_processing_log.csv')

# ---------- 그림 1: 오른 업종 비율의 분포 ----------
fig, ax = plt.subplots(figsize=(11, 4.8), dpi=150)
bins = np.linspace(0, 1, 26)
ax.hist(A_up_pool, bins=bins, density=True, color='#c9d6e3', edgecolor='white', label='기준선 A: 업종끼리 아무 관계 없을 때')
ax.hist(up, bins=bins, density=True, histtype='step', lw=2.5, color='#1f6fb4', label='실제')
ax.set_xticks(np.linspace(0, 1, 11))
ax.set_xticklabels([f'{int(v * 100)}%' for v in np.linspace(0, 1, 11)])
ax.set_xlabel('그날 오른 업종의 비율')
ax.set_ylabel('날의 비율 (밀도)')
ax.set_title(f'그림 1. 그날 오른 업종 비율의 분포 ({Tv}거래일): 실제로는 "거의 다 오르거나 거의 다 내리는 날"이 많다', fontsize=12, fontweight='bold')
ax.legend(fontsize=10)
ax.grid(axis='y', alpha=0.3)
plt.tight_layout()
plt.savefig(os.path.join(FIG, 'q3_fig1_up_share_hist.png'), bbox_inches='tight')
plt.close()

# ---------- 그림 2: 시장이 움직인 크기별 같은 방향 비율 ----------
fig, ax = plt.subplots(figsize=(11, 5), dpi=150)
xs = np.arange(1, 11)
ax.fill_between(xs, bym['baseA_p2_5'], bym['baseA_p97_5'], color='#d9d9d9', alpha=0.9, label='기준선 A 95% 범위 (업종끼리 관계 없음)')
ax.plot(xs, bym['baseB_mean_pct'], color='#8a8a8a', ls='--', lw=1.5, marker='s', ms=4, label='기준선 B (업종 = 무작위 종목 묶음)')
ax.plot(xs, bym['agree_pct'], color='black', lw=2.5, marker='o', label='실제: 전체')
ax.plot(xs, bym['agree_up_days_pct'], color='#1f6fb4', lw=1.6, marker='^', label='실제: 시장이 오른 날')
ax.plot(xs, bym['agree_down_days_pct'], color='#d9661f', lw=1.6, marker='v', label='실제: 시장이 내린 날')
ax.set_xticks(xs)
ax.set_xticklabels([f'{k}\n{lo:.1f}~{hi:.1f}%' for k, lo, hi in zip(xs, bym['abs_market_ret_from_pct'], bym['abs_market_ret_to_pct'])], fontsize=8.5)
ax.set_xlabel('시장이 움직인 크기 10단계 (시장 하루 수익률의 절댓값, 1 = 가장 작음)')
ax.set_ylabel('그날 시장과 같은 방향으로 움직인 업종 비율 (%)')
ax.set_ylim(40, 101)
ax.set_title('그림 2. 시장이 크게 움직일수록 업종들은 같은 방향으로 움직인다', fontsize=12, fontweight='bold')
ax.legend(fontsize=9, loc='lower right')
ax.grid(alpha=0.3)
plt.tight_layout()
plt.savefig(os.path.join(FIG, 'q3_fig2_by_move_size.png'), bbox_inches='tight')
plt.close()

# ---------- 그림 3: 시간 변화 ----------
x = pd.to_datetime(roll['date'])
fig, ax = plt.subplots(figsize=(12, 4.6), dpi=150)
ax.fill_between(x, roll['baseA_p2_5'], roll['baseA_p97_5'], color='#d9d9d9', alpha=0.9, label='기준선 A 95% 범위')
ax.plot(x, roll['agree_60d_pct'], color='#1f6fb4', lw=2.2, label=f'실제: 같은 방향 비율 {ROLL}거래일 평균')
bm_dates = pd.to_datetime(daily.loc[daily['big_day'], 'date'])
ax.scatter(bm_dates, np.full(len(bm_dates), 46), marker='|', color='#d9661f', s=60, label='시장이 크게 움직인 날')
ax.set_ylim(44, 100)
ax.set_ylabel('같은 방향 비율 (%)')
ax.set_title(f'그림 3. 같은 방향 비율의 시간 변화 ({ROLL}거래일 평균)', fontsize=12, fontweight='bold')
ax.legend(fontsize=9, loc='upper left', ncol=3)
ax.grid(alpha=0.3)
plt.tight_layout()
plt.savefig(os.path.join(FIG, 'q3_fig3_rolling.png'), bbox_inches='tight')
plt.close()

# ---------- 화면 출력 ----------
pd.set_option('display.width', 220)
pd.set_option('display.max_columns', 20)
print(f"\n===== Q3 결과 ({time.time() - t0:.0f}초) =====")
print(f"업종 {S}개 ({MIN_N}종목 이상), 분석일 {Tv}일, 크게 움직인 날 {obs['n_big']}일 (오른 날 {obs['n_big_up']}, 내린 날 {obs['n_big_down']})")
print(f"큰 날 기준: |시장 하루 수익률| ≥ {np.quantile(np.abs(mret), BIG_Q) * 100:.2f}%")
print('\n[보통 날 vs 크게 움직인 날: 같은 방향 비율 %]')
print(summ.to_string(index=False))
print('\n[시장이 움직인 크기 10단계별 같은 방향 비율 %]')
print(bym.to_string(index=False))
print(f"\n[오른 업종 비율의 분포] 실제: 80% 이상 오른 날 {np.mean(up >= 0.8) * 100:.1f}%, 20% 이하(=80% 이상 내린 날) {np.mean(up <= 0.2) * 100:.1f}%, "
      f"40~60% 인 날 {np.mean((up > 0.4) & (up < 0.6)) * 100:.1f}%")
print(f"[오른 업종 비율의 분포] 기준선 A: 80% 이상 {np.mean(A_up_pool >= 0.8) * 100:.1f}%, 20% 이하 {np.mean(A_up_pool <= 0.2) * 100:.1f}%, "
      f"40~60% {np.mean((A_up_pool > 0.4) & (A_up_pool < 0.6)) * 100:.1f}%")
i_hi, i_lo = int(np.argmax(roll_obs)), int(np.argmin(roll_obs))
print(f"\n[시간 변화] 60일 평균 같은 방향 비율: 최고 {roll_obs[i_hi] * 100:.1f}% ({pd.Timestamp(roll['date'].iloc[i_hi]):%Y-%m-%d}), "
      f"최저 {roll_obs[i_lo] * 100:.1f}% ({pd.Timestamp(roll['date'].iloc[i_lo]):%Y-%m-%d}), 기준선 A 상단 넘은 기간 {np.mean(roll['agree_60d_pct'] > roll['baseA_p97_5']) * 100:.0f}%")
print('\n[민감도]')
print(sens.to_string(index=False))
print('\n[처리 기록]')
print(logdf.to_string(index=False))
print('\n저장: ', TAB)
print('그림: ', FIG, '(q3_fig1~3)')
