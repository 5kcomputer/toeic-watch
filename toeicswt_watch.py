#!/usr/bin/env python3
"""토익스피킹 고양시 취소표 텔레그램 알림
  python3 toeicswt_watch.py --list    # 시험일 코드 자동 탐색 결과 확인
  python3 toeicswt_watch.py --test    # 텔레그램 테스트
  python3 toeicswt_watch.py --once    # 한 번만 확인 (GitHub Actions용)
  python3 toeicswt_watch.py           # 계속 감시 (맥북용)
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time

import requests

# ===== 설정 =====
TELEGRAM_TOKEN = os.environ.get("TG_TOKEN", "여기에_봇_토큰")
TELEGRAM_CHAT_ID = os.environ.get("TG_CHAT_ID", "여기에_채팅_ID")

BASE = "https://m.toeicswt.co.kr/receipt/"
PAGE = BASE + "centerMap.php"
PROC = BASE + "centerMapProc.php"
AREA = "경기"
CITY = "고양시"
DATE_FROM, DATE_TO = "2026-12-12", "2026-12-31"

# 감시할 시험일 코드 (이름: 코드). 12/12~12/29 사이 시험일 6개
MANUAL_CODES = {
    "12/12": "TOS_1791",
    "12/13": "TOS_1792",
    "시험일3": "TOS_1793",
    "시험일4": "TOS_1794",
    "시험일5": "TOS_1795",
    "12/29": "TOS_1796",
}
INTERVAL = 60  # 맥북 연속 감시 주기(초)
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
        "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1"
    )
}


def notify(title, message):
    try:
        requests.post(
            f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage",
            data={"chat_id": TELEGRAM_CHAT_ID, "text": f"{title}\n{message}\n{PAGE}"},
            timeout=10,
        )
    except Exception as e:
        print("텔레그램 전송 실패:", e)
    if sys.platform == "darwin":
        script = f'display notification "{message}" with title "{title}" sound name "Glass"'
        subprocess.run(["osascript", "-e", script], check=False)


def new_session():
    s = requests.Session()
    s.headers.update(HEADERS)
    return s


def discover_codes(s):
    """페이지 HTML의 <option>에서 시험일 코드를 찾음. 날짜 범위 안만 반환."""
    if MANUAL_CODES:  # 직접 입력한 코드가 있으면 그것만 사용
        return dict(MANUAL_CODES)
    codes = {}
    try:
        html = s.get(PAGE, timeout=15).text
    except Exception as e:
        print("페이지 접속 실패:", e)
        html = ""
    for code, label in re.findall(r'<option[^>]*value="(TOS_\d+)"[^>]*>([^<]+)<', html):
        m = re.search(r"(\d{4})\.(\d{2})\.(\d{2})", label)
        if m:
            codes["-".join(m.groups())] = code
    codes.update(MANUAL_CODES)
    return {d: c for d, c in sorted(codes.items()) if DATE_FROM <= d <= DATE_TO}


def query(s, code):
    r = s.post(
        PROC,
        data={
            "proc": "getExamAreaInfo", "examCate": "TOS", "examCode": code,
            "sbGoodsType1": "TOS", "bigArea": AREA, "centerCode": "", "centerName": "",
        },
        headers={"Referer": PAGE, "X-Requested-With": "XMLHttpRequest"},
        timeout=15,
    )
    return json.loads(r.text.lstrip("\ufeff"))


def goyang_available(data):
    """고양시 센터 중 접수 가능한 곳 이름 목록 (can_receipt가 X가 아니거나 잔여석>0)"""
    centers = [c for c in data[2] if c.get("area") == CITY or c.get("SB_value") == CITY]
    seats = sum(x.get("use_seat", 0) for x in data[1] if x.get("SB_value") == CITY)
    open_centers = [c["center_name"] for c in centers if c.get("can_receipt") != "X"]
    if not open_centers and seats > 0:
        open_centers = [f"{CITY} 잔여석 {seats}"]
    return open_centers, len(centers)


def check_all(s, codes, alerted=None):
    for date, code in codes.items():
        try:
            data = query(s, code)
            open_centers, n = goyang_available(data)
        except Exception as e:
            print(date, code, "오류:", e)
            continue
        stamp = time.strftime("%H:%M:%S")
        if open_centers:
            key = (code, tuple(open_centers))
            print(stamp, date, "자리 발견:", open_centers)
            if alerted is None or key not in alerted:
                notify("토익스피킹 자리 발견!", f"{date} {', '.join(open_centers)}")
                if alerted is not None:
                    alerted.add(key)
        else:
            print(stamp, date, f"마감 (고양시 센터 {n}곳)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--once", action="store_true")
    args = ap.parse_args()

    if args.test:
        notify("테스트 알림", "텔레그램이 잘 오면 성공!")
        return

    s = new_session()
    codes = discover_codes(s)
    if args.list:
        print("감시할 시험일:", codes or "없음 → MANUAL_CODES에 직접 입력하세요")
        return
    if not codes:
        print("시험일 코드를 못 찾았어요. MANUAL_CODES에 입력하세요.")
        sys.exit(1)
    print("감시 대상:", codes)

    if args.once:
        check_all(s, codes)
        return

    alerted = set()
    while True:
        check_all(s, codes, alerted)
        time.sleep(INTERVAL)


if __name__ == "__main__":
    main()
