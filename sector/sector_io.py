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
