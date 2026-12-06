"""업종 종목의 일별 시세를 네이버 증권 모바일 API에서 받는다 (교수 아카이브 이후 구간을 잇기 위해).

저장소 루트에서 실행:
    # 서버(아카이브가 있는 곳)에서 인터넷이 되면 한 번에
    python sector/fetch_naver_prices.py
    # 서버에서 인터넷이 안 되면: 서버에서 종목 목록만 뽑고, 인터넷 되는 곳에서 받는다
    python sector/fetch_naver_prices.py --export-codes-only        # -> sector/sector_codes.csv
    python sector/fetch_naver_prices.py --codes sector/sector_codes.csv

입력
  - data_processed/clean_q.pkl   (기본) 종료일 기준 업종이 SECTOR 인 보통주 목록을 여기서 뽑는다
  - 또는 --codes CSV             code,name 두 열
출력
  - sector/sector_codes.csv      받은 종목 목록 (업종 정의를 고정해 두기 위해 저장소에 올린다)
  - data/sector/naver_prices.csv 종목 × 거래일: api_close, change, official_close, volume, fetched_at

API
  https://m.stock.naver.com/api/stock/{code}/price?pageSize=60&page=N
  - 한 쪽에 최대 60거래일(pageSize 100 이상은 400 오류), page 를 늘리면 과거로 간다.
  - closePrice 는 2026-09-14 부터 공식(정규장) 종가가 아니다. 장 마감 뒤 거래가 섞인 값으로 보인다.
    그래서 공식 종가는 '다음 거래일의 closePrice − compareToPreviousClosePrice'(= 다음 날의 기준가)로 되살린다.
    9/11 까지는 두 값이 모든 날 같고, 되살린 값은 직접 수집한 CSV 의 '전일' 열과 21종목 × 33일 모두 같았다.
  - 마지막 거래일은 다음 날이 없으므로 official_close 가 비어 있다.
"""
import argparse
import csv
import json
import os
import time
import urllib.error
import urllib.request
from datetime import datetime

p = argparse.ArgumentParser()
p.add_argument('--clean', default='data_processed/clean_q.pkl')
p.add_argument('--codes', default=None, help='code,name CSV (주면 clean_q.pkl 대신 사용)')
p.add_argument('--sector', default='전자장비와기기')
p.add_argument('--since', default='2026-03-01', help='이 날짜보다 과거에 닿을 때까지 page 를 넘긴다')
p.add_argument('--out', default='data/sector/naver_prices.csv')
p.add_argument('--codes-out', default='sector/sector_codes.csv')
p.add_argument('--export-codes-only', action='store_true')
p.add_argument('--sleep', type=float, default=0.5, help='요청 사이 쉬는 시간(초)')
a = p.parse_args()

API = 'https://m.stock.naver.com/api/stock/{code}/price?pageSize=60&page={page}'
HEADERS = {'User-Agent': 'Mozilla/5.0', 'Referer': 'https://m.stock.naver.com/'}
num = lambda s: float(str(s).replace(',', '')) if s not in (None, '') else None

# ---------- 1. 종목 목록 ----------
if a.codes:
    with open(a.codes, encoding='utf-8-sig') as f:
        codes = [(r['code'].zfill(6), r['name']) for r in csv.DictReader(f)]
else:
    import pandas as pd
    df = pd.read_pickle(a.clean)
    df['code'] = df['code'].astype(str).str.zfill(6)
    last = df.sort_values('date').groupby('code')[['sec', 'name']].last()
    last = last[last['sec'] == a.sector]
    codes = sorted(zip(last.index, last['name']))
    os.makedirs(os.path.dirname(a.codes_out), exist_ok=True)
    with open(a.codes_out, 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(['code', 'name'])
        w.writerows(codes)
    print(f'{a.sector} 보통주 {len(codes)}개 -> {a.codes_out}')
if a.export_codes_only:
    raise SystemExit

# ---------- 2. 받기 ----------
def fetch(code, page, tries=4):
    url = API.format(code=code, page=page)
    for t in range(tries):
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=20) as r:
                return json.loads(r.read().decode('utf-8'))
        except urllib.error.HTTPError as e:
            if e.code in (400, 404):      # 없는 종목(상장폐지 등)
                return []
            time.sleep(2 ** t)
        except Exception:
            time.sleep(2 ** t)
    raise RuntimeError(f'{code} page {page} 받기 실패')


rows, failed = [], []
for i, (code, name) in enumerate(codes, 1):
    got = {}
    fetched_at = datetime.now().isoformat(timespec='seconds')
    try:
        for page in range(1, 20):
            chunk = fetch(code, page)
            time.sleep(a.sleep)
            if not chunk:
                break
            for r in chunk:
                got[r['localTradedAt']] = r
            if min(got) < a.since:
                break
    except RuntimeError as e:
        failed.append((code, name, str(e)))
        continue
    if not got:
        failed.append((code, name, '시세 없음(상장폐지·코드 변경 가능)'))
        continue
    days = sorted(got)
    for j, d in enumerate(days):
        r = got[d]
        nxt = got[days[j + 1]] if j + 1 < len(days) else None
        official = (num(nxt['closePrice']) - num(nxt['compareToPreviousClosePrice'])) if nxt else None
        rows.append([code, name, d, num(r['closePrice']), num(r['compareToPreviousClosePrice']), official,
                     r.get('accumulatedTradingVolume'), fetched_at])
    if i % 10 == 0 or i == len(codes):
        print(f'{i}/{len(codes)} 종목 받음 (실패 {len(failed)})', flush=True)

os.makedirs(os.path.dirname(a.out), exist_ok=True)
with open(a.out, 'w', encoding='utf-8-sig', newline='') as f:
    w = csv.writer(f)
    w.writerow(['code', 'name', 'date', 'api_close', 'change', 'official_close', 'volume', 'fetched_at'])
    w.writerows(rows)
print(f'저장: {a.out} ({len(rows):,}행, {len(codes) - len(failed)}종목)')
for c, n, why in failed:
    print(f'  받지 못함: {n}({c}) - {why}')
