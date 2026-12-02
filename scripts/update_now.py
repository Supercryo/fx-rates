#!/usr/bin/env python3
"""
rates.json 의 현재 기준금리(now / nowL)를 공식 데이터에서 갱신한다.
기대금리(exp / expL)와 설명(note)은 건드리지 않는다 (Claude 예약 작업 담당).

출처
  USD : FRED DFEDTARL / DFEDTARU (연방기금 목표 범위)   - FRED_API_KEY 필요
  AED : FRED IORB (UAE 기준금리는 IORB에 고정)           - FRED_API_KEY 필요
  KRW : 한국은행 홈페이지 기준금리 변동 표 (당일 반영)
        실패 시 ECOS 722Y001/0101000 일별 값 (ECOS_API_KEY)
  RUB : 러시아 중앙은행 key rate 페이지
  CHF : SNB 데이터 포털 snbgwdzid (LZ = SNB policy rate)
  JPY : 일본은행 연도별 발표문 목록 → 최신 "Statement on Monetary Policy"(PDF/HTML)의 "at around X percent"

실패한 항목은 이전 값을 유지하고, 마지막에 종료코드 1로 끝나 GitHub이 실패 메일을 보낸다.
표준 라이브러리 + pypdf(일본은행 PDF 발표문용).
"""
import csv
import io
import json
import os
import re
import sys
import urllib.request
from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
UA = {"User-Agent": "Mozilla/5.0 (fx-rates updater; +https://github.com/Supercryo/fx-rates)"}
PATH = os.path.join(os.path.dirname(__file__), "..", "rates.json")


def get_bytes(url, timeout=30):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def get(url, timeout=30):
    return get_bytes(url, timeout).decode("utf-8", errors="replace")


def sane(v, lo=-1.0, hi=40.0):
    if v is None or not (lo <= v <= hi):
        raise ValueError(f"비정상 값: {v}")
    return round(v, 4)


# ---------------- 파서 (네트워크와 분리해 테스트 가능) ----------------
def parse_fred(text):
    obs = json.loads(text)["observations"]
    for o in obs:  # sort_order=desc
        if o["value"] not in (".", ""):
            return float(o["value"])
    raise ValueError("FRED 값 없음")


def parse_ecos(text):
    rows = json.loads(text)["StatisticSearch"]["row"]
    rows = sorted(rows, key=lambda r: r["TIME"])
    return float(rows[-1]["DATA_VALUE"])


def parse_cbr(html):
    pairs = re.findall(r"<td>\s*(\d{2}\.\d{2}\.\d{4})\s*</td>\s*<td>\s*([\d]+[,.]\d+)\s*</td>", html)
    if not pairs:
        raise ValueError("CBR 표 없음")
    best = max(pairs, key=lambda p: datetime.strptime(p[0], "%d.%m.%Y"))
    return float(best[1].replace(",", "."))


def parse_snb(text):
    latest = None
    reader = csv.reader(io.StringIO(text), delimiter=";")
    for row in reader:
        if len(row) < 3:
            continue
        date, dim, val = (c.strip().strip('"') for c in row[:3])
        if dim != "LZ" or not val:
            continue
        try:
            v = float(val)
        except ValueError:
            continue
        if latest is None or date > latest[0]:
            latest = (date, v)
    if latest is None:
        raise ValueError("SNB LZ 값 없음")
    return latest[1]


def parse_bok(html):
    rows = re.findall(
        r"<td[^>]*>\s*(\d{4})\s*</td>\s*<td[^>]*>\s*(\d{1,2})월\s*(\d{1,2})일\s*</td>\s*<td[^>]*>\s*([\d.]+)\s*</td>",
        html)
    if not rows:
        raise ValueError("한국은행 표 없음")
    best = max(rows, key=lambda r: (int(r[0]), int(r[1]), int(r[2])))
    return float(best[3])


def find_boj_statements(index_html):
    """연도별 목록의 결정문 후보(kYYMMDDa.pdf/htm)를 최신순으로"""
    links = re.findall(
        r'href="([^"]*?/mopo/mpmdeci/(?:mpr|state)_\d{4}/k(\d{6})a\.(?:pdf|htm))"', index_html)
    if not links:
        raise ValueError("BOJ 발표문 링크 없음")
    out = []
    for href, d in sorted(set(links), key=lambda x: x[1], reverse=True):
        out.append("https://www.boj.or.jp" + href if href.startswith("/") else href)
    return out


def parse_boj(text):
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text)
    if "call rate" not in text:
        raise ValueError("BOJ 결정문 아님")
    m = re.search(r"at around ([\d.]+) percent", text)
    if not m:
        raise ValueError("BOJ 금리 문구 없음")
    return float(m.group(1))


# ---------------- 출처별 조회 ----------------
def fred(series, key):
    url = ("https://api.stlouisfed.org/fred/series/observations"
           f"?series_id={series}&api_key={key}&file_type=json&sort_order=desc&limit=10")
    return parse_fred(get(url))


def bok():
    return parse_bok(get("https://www.bok.or.kr/portal/singl/baseRate/list.do?dataSeCd=01&menuNo=200643"))


def ecos(key):
    # 일별 값만 사용 (월별 평균은 인상 직후 이전 금리가 나와서 제외)
    today = datetime.now(KST)
    start = (today - timedelta(days=60)).strftime("%Y%m%d")
    base = f"https://ecos.bok.or.kr/api/StatisticSearch/{key}/json/kr/1/100/722Y001"
    return parse_ecos(get(f"{base}/D/{start}/{today:%Y%m%d}/0101000"))


def cbr():
    today = datetime.now(KST)
    frm = (today - timedelta(days=60)).strftime("%d.%m.%Y")
    url = ("https://www.cbr.ru/eng/hd_base/KeyRate/?UniDbQuery.Posted=True"
           f"&UniDbQuery.From={frm}&UniDbQuery.To={today:%d.%m.%Y}")
    return parse_cbr(get(url))


def snb():
    frm = (datetime.now(KST) - timedelta(days=60)).strftime("%Y-%m-%d")
    return parse_snb(get(f"https://data.snb.ch/api/cube/snbgwdzid/data/csv/en?fromDate={frm}"))


def pdf_text(raw):
    from pypdf import PdfReader
    return " ".join((pg.extract_text() or "") for pg in PdfReader(io.BytesIO(raw)).pages[:2])


def boj():
    year = datetime.now(KST).year
    last_err = None
    for y in (year, year - 1):  # 1월엔 아직 올해 발표문이 없을 수 있음
        try:
            urls = find_boj_statements(get(f"https://www.boj.or.jp/en/mopo/mpmdeci/state_{y}/index.htm"))
        except Exception as e:
            last_err = e
            continue
        for url in urls[:5]:
            try:
                raw = get_bytes(url)
                text = pdf_text(raw) if url.endswith(".pdf") else raw.decode("utf-8", "replace")
                return parse_boj(text)
            except Exception as e:
                last_err = e
    raise last_err or ValueError("BOJ 조회 실패")


def fmt(v):
    return f"{v:.2f}"


def main():
    with open(PATH, encoding="utf-8") as f:
        data = json.load(f)
    rates = data["rates"]
    fred_key = os.environ.get("FRED_API_KEY", "").strip()
    ecos_key = os.environ.get("ECOS_API_KEY", "").strip()
    errors, changes = {}, []

    def setnow(cur, now, nowL=None):
        r = rates.setdefault(cur, {})
        old = r.get("now")
        r["now"] = now
        if nowL is not None:
            r["nowL"] = nowL
        if old != now:
            changes.append(f"{cur} {old} -> {now}")

    def run(cur, fn):
        try:
            fn()
        except Exception as e:
            errors[cur] = f"{type(e).__name__}: {e}"[:200]

    def do_usd():
        if not fred_key:
            raise RuntimeError("FRED_API_KEY 없음")
        lo = sane(fred("DFEDTARL", fred_key))
        hi = sane(fred("DFEDTARU", fred_key))
        setnow("USD", hi, f"{fmt(lo)}–{fmt(hi)}")

    def do_aed():
        if not fred_key:
            raise RuntimeError("FRED_API_KEY 없음")
        setnow("AED", sane(fred("IORB", fred_key)))

    def do_krw():
        try:
            setnow("KRW", sane(bok()))
        except Exception as e:
            if not ecos_key:
                raise
            print("한국은행 표 실패, ECOS 사용:", e)
            setnow("KRW", sane(ecos(ecos_key)))

    run("USD", do_usd)
    run("AED", do_aed)
    run("KRW", do_krw)
    run("RUB", lambda: setnow("RUB", sane(cbr())))
    run("CHF", lambda: setnow("CHF", sane(snb())))
    run("JPY", lambda: setnow("JPY", sane(boj())))

    data["nowAsOf"] = datetime.now(KST).strftime("%Y-%m-%d %H:%M KST")
    data["nowErrors"] = errors
    with open(PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")

    print("변경:", ", ".join(changes) or "없음")
    if errors:
        print("실패 (이전 값 유지):")
        for k, v in errors.items():
            print(f"  {k}: {v}")
        # 파일은 저장한 뒤 실패로 끝내서 GitHub 알림 메일이 가도록
        with open(os.environ.get("GITHUB_OUTPUT", os.devnull), "a") as gh:
            gh.write("failed=true\n")


if __name__ == "__main__":
    main()
