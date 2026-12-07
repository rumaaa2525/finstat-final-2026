"""업종 종목의 현재 분기 실적 표(매출액·영업이익)를 네이버 증권 모바일 API에서 받는다.

교수 아카이브의 기업실적분석 표는 2026-09-02 에서 끝나 2026년 3분기 확정치가 없다.
질문 1을 '최근 4개 분기'(2025.12 ~ 2026.09) 영업이익률로 다시 보기 위해 받는다 (sector/q1_ttm_check.py).

저장소 루트에서 실행:
    python sector/fetch_naver_quarter.py

입력
  - tables/sector/q1_stock_table.csv  질문 1 분석 종목 (code)
출력
  - data/sector/naver_quarter.csv     종목 × 분기: period, is_consensus, revenue, op_profit (억원), fetched_at

API
  https://m.stock.naver.com/api/stock/{code}/finance/quarter
  - 최근 확정 5개 분기 + 컨센서스 1개 분기. 값은 '1,234' 형태의 억원, 없으면 '-'.
"""
import csv
import json
import os
import time
import urllib.request
from datetime import datetime

SRC = 'tables/sector/q1_stock_table.csv'
OUT = 'data/sector/naver_quarter.csv'
API = 'https://m.stock.naver.com/api/stock/{code}/finance/quarter'
HEADERS = {'User-Agent': 'Mozilla/5.0', 'Referer': 'https://m.stock.naver.com/'}


def num(s):
    s = str(s or '').replace(',', '').strip()
    try:
        return float(s)
    except ValueError:
        return None


with open(SRC, encoding='utf-8-sig') as f:
    codes = [(r['code'].zfill(6), r['name']) for r in csv.DictReader(f)]

rows = []
for code, name in codes:
    for attempt in range(3):
        try:
            req = urllib.request.Request(API.format(code=code), headers=HEADERS)
            js = json.load(urllib.request.urlopen(req, timeout=20))
            break
        except Exception as e:
            print(f'{code} {name}: {e} (재시도 {attempt + 1})')
            time.sleep(2)
    else:
        continue
    info = js.get('financeInfo') or {}
    cols = {t['key']: t['isConsensus'] == 'Y' for t in info.get('trTitleList', [])}
    by_title = {r['title']: r['columns'] for r in info.get('rowList', [])}
    now = datetime.now().isoformat(timespec='seconds')
    for k, cons in cols.items():
        rows.append({'code': code, 'name': name, 'period': f'{k[:4]}.{k[4:]}', 'is_consensus': int(cons),
                     'revenue': num(by_title.get('매출액', {}).get(k, {}).get('value')),
                     'op_profit': num(by_title.get('영업이익', {}).get(k, {}).get('value')),
                     'fetched_at': now})
    time.sleep(0.4)

os.makedirs(os.path.dirname(OUT), exist_ok=True)
with open(OUT, 'w', newline='', encoding='utf-8-sig') as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0]))
    w.writeheader()
    w.writerows(rows)
print(f'{len(codes)}종목 중 {len({r["code"] for r in rows})}종목, {len(rows)}행 → {OUT}')
