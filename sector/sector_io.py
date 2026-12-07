"""2차 발표 스크립트가 함께 쓰는 입출력 도우미.

서버에만 있는 자료(1차 clean_q.pkl, ~/fundamentals_events.csv, data_processed/sector_prices.pkl)가 없으면
저장소에 올린 업종 추출본(data/sector/*.csv.gz, sector/export_sector_data.py 결과)을 대신 읽는다.
그래서 서버가 아닌 곳에서도 인자 없이 `python3 sector/q1_opm_vs_return.py` 처럼 돌릴 수 있다.
"""
import os

import numpy as np
import pandas as pd

SERVER = {
    'clean': 'data_processed/clean_q.pkl',
    'prices': 'data_processed/sector_prices.pkl',
    'fund': os.path.expanduser('~/fundamentals_events.csv'),
}
EXTRACT = {
    'clean': 'data/sector/archive_sector.csv.gz',          # clean_q 의 업종 부분
    'prices': 'data/sector/sector_prices.csv.gz',          # 이은 업종 일별 종가 (link_prices.py 결과)
    'fund': 'data/sector/fundamentals_sector.csv.gz',      # 실적 표의 업종 부분
    'market': 'data/sector/market_pbr_snapshot.csv',       # 시장 전체 종목의 시작·끝 PBR, 누적 수익률 (질문 5)
}


def default(kind):
    """서버 자료가 있으면 그 경로, 없으면 저장소의 업종 추출본 경로"""
    s = SERVER.get(kind)
    return s if s and os.path.exists(s) else EXTRACT[kind]


def read_table(path):
    """.pkl / .csv / .csv.gz 를 같은 모양으로 읽는다 (code 는 6자리 문자열)"""
    if str(path).endswith('.pkl'):
        df = pd.read_pickle(path)
    else:
        df = pd.read_csv(path, dtype={'code': str, 'Code': str, 'FiscalPeriod': str}, encoding='utf-8-sig', low_memory=False)
    for c in ['code', 'Code']:
        if c in df.columns:
            df[c] = df[c].astype(str).str.zfill(6)
    if 'date' in df.columns:
        df['date'] = pd.to_datetime(df['date'])
    return df


def market_pbr_snapshot(cq, start, end_archive, snap=5, limit=0.305):
    """1차 Q9 과 같은 정의로 종목마다 시작·끝 PBR 과 누적 수익률(~end_archive)을 잰다.
    cq: clean_q (code, date, sec, pbr, ret). 반환: code 를 인덱스로 하는 표."""
    cq = cq[(cq['date'] >= start) & (cq['date'] <= end_archive)]
    secs = cq.sort_values('date').groupby('code')['sec'].last()
    adates = np.sort(cq['date'].unique())
    first_win, last_win = adates[:snap], adates[-snap:]
    pb = cq[cq['pbr'].notna() & (cq['pbr'] > 0)].sort_values('date')
    a0 = pb[pb['date'].isin(first_win)].groupby('code')[['date', 'pbr']].first()
    a0.columns = ['start_date', 'pbr_start']
    a1 = pb[pb['date'].isin(last_win)].groupby('code')['pbr'].last().rename('pbr_end')
    mk = a0.join(a1, how='outer')        # 시작 PBR 이 없는 종목(기간 중 상장)도 끝 PBR 은 남긴다
    mk['sec'] = secs.reindex(mk.index)
    r = cq[['code', 'date', 'ret']].copy()
    r['rc'] = r['ret'].fillna(0.0)
    r.loc[r['rc'].abs() > limit, 'rc'] = 0.0
    r = r.merge(a0[['start_date']], left_on='code', right_index=True)
    r = r[r['date'] > r['start_date']]
    mk['cumret'] = (np.exp(np.log1p(r['rc']).groupby(r['code']).sum()) - 1).reindex(mk.index) * 100
    last_seen = r.groupby('code')['date'].max()
    mk.loc[last_seen.reindex(mk.index) < last_win[0], 'pbr_end'] = np.nan
    return mk


def label_stars(ax, stars, fontsize=7.5, dx=0.07, left_dy=0.0):
    """보고서 전망 별 옆에 '증권사 날짜' 이름표를 단다 (질문 4·5 그림 ④).
    stars: (x, y, color, code, text) 목록. 같은 종목에서 값이 4% 안으로 붙은 별은 이름표 하나로 합치고,
    같은 세로줄(연도)의 이름표는 겹치지 않게 위아래로 민다. 마지막 연도는 별들 오른쪽에 한 줄로 세우고,
    그 밖은 별 왼쪽에 단다 (left_dy: 왼쪽 이름표를 몇 줄 내릴지, 선을 피할 때).
    축 범위와 눈금을 다 정한 뒤에 부른다."""
    if not stars:
        return
    groups = []
    for x, y, col, code, text in sorted(stars, key=lambda s: (s[3], round(s[0]), s[1])):
        g = groups[-1] if groups else None
        if g and g['code'] == code and round(g['x']) == round(x) and y / g['ys'][-1] < 1.04:
            g['ys'].append(y); g['xs'].append(x); g['texts'].append(text)
        else:
            groups.append({'code': code, 'x': x, 'xs': [x], 'ys': [y], 'col': col, 'texts': [text]})
    ax.set_ylim(*ax.get_ylim())                      # 이름표 자리를 잡는 동안 세로 범위를 고정
    last = max(round(g['x']) for g in groups)
    lo, hi = ax.get_xlim()
    ax.set_xlim(lo, max(hi, last + 0.75))
    px = ax.figure.dpi / 72 * fontsize * 1.3          # 이름표 한 줄 높이 (픽셀)
    to_px = lambda y: ax.transData.transform((0, y))[1]
    from_px = lambda p: ax.transData.inverted().transform((0, p))[1]
    for col_x in sorted({round(g['x']) for g in groups}):
        gs = sorted([g for g in groups if round(g['x']) == col_x], key=lambda g: to_px(float(np.exp(np.mean(np.log(g['ys']))))))
        ys_px = [to_px(float(np.exp(np.mean(np.log(g['ys']))))) for g in gs]
        for i in range(1, len(ys_px)):                # 아래에서 위로 밀어 올린다
            ys_px[i] = max(ys_px[i], ys_px[i - 1] + px)
        right = col_x == last
        x_right = max(x for g in gs for x in g['xs']) + dx      # 마지막 연도: 이름표를 한 세로줄에 맞춘다
        for g, yp in zip(gs, ys_px):
            y_star = float(np.exp(np.mean(np.log(g['ys']))))
            star = (max(g['xs']) if right else min(g['xs']), y_star)
            if not right:
                yp += left_dy * px
            x0 = x_right if right else star[0] - dx
            moved = abs(yp - to_px(y_star)) > px * .4 or (right and x0 - star[0] > dx * 1.5)
            ax.annotate(' · '.join(g['texts']), star, xytext=(x0, from_px(yp)), textcoords='data', fontsize=fontsize,
                        color=g['col'], va='center', ha='left' if right else 'right',
                        arrowprops=dict(arrowstyle='-', color=g['col'], lw=.5, shrinkA=0, shrinkB=5) if moved else None)
