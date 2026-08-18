#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
기존(과거) 녹음을 골라서 수동 처리하는 도구.
자동화(process.py)는 앞으로 생기는 새 녹음만 처리하므로,
이미 있는 녹음을 전사·요약하고 싶을 때 이걸 쓴다.

사용법:
  # 최근 녹음 목록 보기 (번호/날짜/길이/제목여부)
  python3 backfill.py list
  python3 backfill.py list 30           # 최근 30개

  # 특정 날짜(YYYYMMDD) 또는 파일명 일부로 처리
  python3 backfill.py 20260812          # 그 날짜 녹음 모두
  python3 backfill.py "20260812 100612" # 특정 녹음 하나

  # 최근 N개 처리
  python3 backfill.py recent 3
"""
import sys, subprocess
from datetime import datetime
from pathlib import Path
import process as P

def list_recent(n=20):
    rows = subprocess.run(
        ["/usr/bin/sqlite3", "-separator", "\t",
         f"file:{P.DB_PATH}?immutable=1",
         "SELECT ZPATH, CAST(ZDURATION AS INT), "
         "datetime(ZDATE+978307200,'unixepoch','localtime') "
         "FROM ZCLOUDRECORDING WHERE ZPATH IS NOT NULL "
         f"ORDER BY ZDATE DESC LIMIT {int(n)};"],
        capture_output=True, text=True,
    ).stdout.strip().split("\n")
    state = P.load_state()
    print(f"{'파일명':38} {'길이':>6}  {'날짜':16}  처리됨")
    print("-" * 80)
    for r in rows:
        if not r.strip():
            continue
        parts = r.split("\t")
        name = parts[0]
        dur = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 0
        date = parts[2] if len(parts) > 2 else ""
        done = "✅" if name in state and "out" in state.get(name, {}) else ""
        print(f"{name:38} {dur//60:>4}분  {date:16}  {done}")

def process_matching(pattern):
    matches = sorted(P.RECORDINGS.glob(f"*{pattern}*.m4a"))
    if not matches:
        print(f"'{pattern}' 에 맞는 녹음 없음")
        return
    print(f"{len(matches)}건 처리:")
    state = P.load_state()
    for p in matches:
        st = p.stat()
        try:
            P.process_one(p, st, state)
            P.save_state(state)
        except Exception as e:
            print(f"!! 실패 {p.name}: {e}")

def process_recent(n):
    rows = subprocess.run(
        ["/usr/bin/sqlite3", f"file:{P.DB_PATH}?immutable=1",
         "SELECT ZPATH FROM ZCLOUDRECORDING WHERE ZPATH IS NOT NULL "
         f"ORDER BY ZDATE DESC LIMIT {int(n)};"],
        capture_output=True, text=True,
    ).stdout.strip().split("\n")
    state = P.load_state()
    for name in rows:
        name = name.strip()
        if not name:
            continue
        p = P.RECORDINGS / name
        if not p.exists():
            continue
        try:
            P.process_one(p, p.stat(), state)
            P.save_state(state)
        except Exception as e:
            print(f"!! 실패 {name}: {e}")

if __name__ == "__main__":
    args = sys.argv[1:]
    if not args or args[0] == "list":
        list_recent(int(args[1]) if len(args) > 1 else 20)
    elif args[0] == "recent":
        process_recent(int(args[1]) if len(args) > 1 else 1)
    else:
        process_matching(args[0])
