"""코스피·코스닥 지수의 일별 종가를 네이버 증권 모바일 API에서 받는다 (업종 위치 그림의 시장 기준선).

저장소 루트에서 실행 (인터넷이 되는 곳):
    python3 sector/fetch_naver_index.py

출력
  - data/sector/naver_index.csv  index, date, close, change, official_close, fetched_at

API
  https://m.stock.naver.com/api/index/{KOSPI|KOSDAQ}/price?pageSize=60&page=N  (page 를 늘리면 과거로 간다)
  종목 시세와 같은 방법으로 official_close = 다음 거래일의 (closePrice − compareToPreviousClosePrice) 도 함께 저장하고,
  close 와 다른 날이 있는지 출력한다 (지수는 장 마감 뒤 거래가 없으므로 같아야 한다).
"""
import argparse
import csv
import json
import os
import time
import urllib.request
from datetime import datetime

p = argparse.ArgumentParser()
p.add_argument('--since', default='2024-04-01')
p.add_argument('--out', default='data/sector/naver_index.csv')
p.add_argument('--sleep', type=float, default=0.5)
a = p.parse_args()

API = 'https://m.stock.naver.com/api/index/{idx}/price?pageSize=60&page={page}'
HEADERS = {'User-Agent': 'Mozilla/5.0', 'Referer': 'https://m.stock.naver.com/'}
num = lambda s: float(str(s).replace(',', ''))


def fetch(idx, page, tries=4):
    for t in range(tries):
        try:
            req = urllib.request.Request(API.format(idx=idx, page=page), headers=HEADERS)
            with urllib.request.urlopen(req, timeout=20) as r:
                return json.loads(r.read().decode('utf-8'))
        except Exception:
            time.sleep(2 ** t)
    raise RuntimeError(f'{idx} page {page} 받기 실패')


rows = []
for idx in ['KOSPI', 'KOSDAQ']:
    got, fetched_at = {}, datetime.now().isoformat(timespec='seconds')
    for page in range(1, 40):
        chunk = fetch(idx, page)
        time.sleep(a.sleep)
        if not chunk:
            break
        for r in chunk:
            got[r['localTradedAt']] = r
        if min(got) < a.since:
            break
    days = sorted(d for d in got if d >= a.since)
    diff = 0
    for j, d in enumerate(days):
        r = got[d]
        nxt = got[days[j + 1]] if j + 1 < len(days) else None
        off = round(num(nxt['closePrice']) - num(nxt['compareToPreviousClosePrice']), 2) if nxt else None
        if off is not None and abs(off - num(r['closePrice'])) > 0.011:
            diff += 1
        rows.append([idx, d, num(r['closePrice']), num(r['compareToPreviousClosePrice']), off, fetched_at])
    print(f'{idx}: {days[0]} ~ {days[-1]} {len(days)}일, 종가와 다음 날 기준가가 다른 날 {diff}일')

os.makedirs(os.path.dirname(a.out), exist_ok=True)
with open(a.out, 'w', encoding='utf-8-sig', newline='') as f:
    w = csv.writer(f)
    w.writerow(['index', 'date', 'close', 'change', 'official_close', 'fetched_at'])
    w.writerows(rows)
print(f'저장: {a.out} ({len(rows)}행)')
