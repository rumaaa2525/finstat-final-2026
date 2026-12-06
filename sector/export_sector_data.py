"""발표 조건 5: 서버에만 있는 자료에서 업종 부분을 뽑아 저장소에 올린다.

학교 서버에서 저장소 루트 기준으로 한 번 실행한다 (먼저 sector/link_prices.py):
    python3 sector/export_sector_data.py --clean ~/finstat_final_project/data_processed/clean_q.pkl --fund ~/fundamentals_events.csv

입력 (서버에만 있음)
  - clean_q.pkl                       1차 정제 자료 (아카이브 일별 시세, 시장 전체)
  - ~/fundamentals_events.csv         financial_statements/extract_fundamentals.py 결과 (실적 표가 바뀐 날만 저장, 시장 전체)
  - data_processed/sector_prices.pkl  sector/link_prices.py 결과 (아카이브 + 네이버 API 를 이은 업종 일별 종가)

출력 (저장소에 올린다)
  - data/sector/archive_sector.csv.gz       clean_q 중 업종 종목의 모든 행·열 (link_prices.py, q1, q5 가 읽음)
  - data/sector/fundamentals_sector.csv.gz  실적 표 중 업종 종목(sector/sector_codes.csv)의 모든 행·열 (q1~q5 가 읽음)
  - data/sector/sector_prices.csv.gz        이은 업종 일별 종가 (q1~q5 가 읽음)
  - data/sector/market_pbr_snapshot.csv     시장 전체 종목의 시작·끝 PBR 과 누적 수익률 (q5 의 시장 비교, 1차 Q9 과 같은 정의)
  - data/sector/export_manifest.json        행 수, 종목 수, 기간, 파일 크기, 원본과 같은지 확인한 결과

추출본은 원본의 행을 고르기만 하고 값은 바꾸지 않는다. 실행 뒤 원본과 다시 읽은 추출본이 같은지 확인해 manifest 에 적는다.
"""
import argparse
import html
import json
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sector_io import EXTRACT, market_pbr_snapshot, read_table  # noqa: E402

p = argparse.ArgumentParser()
p.add_argument('--clean', required=True)
p.add_argument('--fund', default=os.path.expanduser('~/fundamentals_events.csv'))
p.add_argument('--prices', default='data_processed/sector_prices.pkl')
p.add_argument('--codes', default='sector/sector_codes.csv')
p.add_argument('--sector', default='전자장비와기기')
p.add_argument('--start', default='2024-04-15')
p.add_argument('--end-archive', default='2026-09-02')
a = p.parse_args()
os.makedirs('data/sector', exist_ok=True)
MAX_MB = 90          # GitHub 한 파일 한도 100MB

codes = pd.read_csv(a.codes, dtype={'code': str}, encoding='utf-8-sig')
codes = set(codes['code'].str.zfill(6))
man = {'sector': a.sector, 'n_sector_codes': len(codes), 'files': {}}


def save(df, path, compare_cols=None):
    df.to_csv(path, index=False, encoding='utf-8-sig')
    mb = os.path.getsize(path) / 1e6
    back = read_table(path)
    info = dict(rows=len(df), cols=list(df.columns), size_mb=round(mb, 2), reread_rows_match=len(back) == len(df))
    if compare_cols:
        # 다시 읽은 값이 원본과 같은지 (숫자는 소수 6자리까지)
        x = df[compare_cols].reset_index(drop=True)
        y = back[compare_cols].reset_index(drop=True)
        same = True
        for c in compare_cols:
            if pd.api.types.is_numeric_dtype(x[c]):
                same &= bool(np.allclose(x[c].astype(float), y[c].astype(float), rtol=0, atol=1e-6, equal_nan=True))
            elif c in ('date', 'Date'):
                same &= bool((pd.to_datetime(x[c]).values == pd.to_datetime(y[c]).values).all())
            else:
                same &= bool((x[c].astype(str).values == y[c].astype(str).values).all())
        info['reread_values_match'] = same
    if mb > MAX_MB:
        info['warning'] = f'{mb:.0f}MB: GitHub 한도에 가깝다'
    man['files'][path] = info
    print(path, info)


# 1. clean_q 의 업종 부분
cq = read_table(a.clean)
sec = cq[cq['sec'] == a.sector].sort_values(['code', 'date']).copy()
man['archive_codes_not_in_list'] = sorted(set(sec['code']) - codes)
man['archive_date_range'] = [str(sec['date'].min().date()), str(sec['date'].max().date())]
sec_out = sec.copy()
sec_out['date'] = sec_out['date'].dt.strftime('%Y-%m-%d')
num = [c for c in ['close', 'market_cap', 'ret', 'pbr'] if c in sec_out.columns]
save(sec_out, EXTRACT['clean'], ['code', 'date'] + num)

# 2. 시장 전체 PBR 요약 (질문 5)
mk = market_pbr_snapshot(cq, a.start, a.end_archive)          # ROE 를 붙여 아래 3에서 저장한다
print(EXTRACT['market'], len(mk))
del cq

# 3. 실적 표의 업종 부분 (덩어리로 읽어 메모리를 아낀다)
parts, roe_rows = [], []
for ch in pd.read_csv(a.fund, dtype={'Code': str, 'FiscalPeriod': str}, chunksize=500_000, low_memory=False):
    ch['Code'] = ch['Code'].str.zfill(6)
    parts.append(ch[ch['Code'].isin(codes)])
    # 시장 전체 종목의 연간 확정 ROE (질문 5 의 시장 비교, '(E)' 표시는 질문 2~5 와 같이 바로잡는다)
    y = ch[(ch['PeriodType'] == 'Y') & ch['roe'].notna() & (ch['Date'].astype(str) <= a.end_archive)].copy()
    fp_ = y['FiscalPeriod'].astype(str).map(html.unescape)
    y = y[(y['IsEstimate'] == 0) & ~fp_.str.contains('(E)', regex=False)]
    y['fy'] = fp_[y.index].str[:4]
    roe_rows.append(y[y['fy'].isin(['2023', '2024', '2025'])][['Date', 'Code', 'fy', 'roe']])
fd = pd.concat(parts, ignore_index=True)
ry = pd.concat(roe_rows).sort_values('Date')
for fy in ['2023', '2024', '2025']:
    mk[f'roe_fy{fy}'] = ry[ry['fy'] == fy].groupby('Code')['roe'].last().reindex(mk.index)
mk.to_csv(EXTRACT['market'], index_label='code', encoding='utf-8-sig')
man['files'][EXTRACT['market']] = dict(rows=len(mk), with_start_pbr=int(mk['pbr_start'].notna().sum()),
                                       with_roe_fy2023=int(mk['roe_fy2023'].notna().sum()),
                                       size_mb=round(os.path.getsize(EXTRACT['market']) / 1e6, 2))
man['fund_codes'] = int(fd['Code'].nunique())
man['fund_codes_missing'] = sorted(codes - set(fd['Code']))
man['fund_date_range'] = [str(fd['Date'].min()), str(fd['Date'].max())]
fnum = [c for c in ['revenue', 'op_profit', 'roe', 'debt_ratio', 'bps', 'pbr'] if c in fd.columns]
save(fd, EXTRACT['fund'], ['Date', 'Code', 'PeriodType', 'FiscalPeriod', 'IsEstimate'] + fnum)

# 4. 이은 업종 종가
px = read_table(a.prices)
px_out = px.sort_values(['code', 'date']).copy()
px_out['date'] = px_out['date'].dt.strftime('%Y-%m-%d')
save(px_out, EXTRACT['prices'], ['code', 'date', 'close'])
man['prices_date_range'] = [px_out['date'].min(), px_out['date'].max()]
man['prices_codes'] = int(px_out['code'].nunique())

with open('data/sector/export_manifest.json', 'w', encoding='utf-8') as f:
    json.dump(man, f, ensure_ascii=False, indent=2)
print(json.dumps({k: v for k, v in man.items() if k != 'files'}, ensure_ascii=False, indent=1))
