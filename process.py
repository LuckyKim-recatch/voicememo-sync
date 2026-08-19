#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
음성메모(.m4a) → 로컬 Whisper 전사 → claude 요약/정리 → Obsidian 저장

- Recordings 폴더에서 '새로 완료된' 녹음만 골라 처리
- FDA(전체 디스크 접근)는 이 스크립트를 실행하는 python3 인터프리터에만 필요
  (새 녹음을 work 폴더로 복사한 뒤 whisper/ffmpeg는 복사본만 다루므로 권한 불필요)
- 처리 이력은 state.json 으로 관리해 중복 방지
- 설정은 같은 폴더의 config.json 에서 읽음 (없으면 기본값)
"""
import os, sys, re, json, time, shutil, subprocess, tempfile
from datetime import datetime
from pathlib import Path

HOME = Path.home()
BASE = Path(__file__).resolve().parent   # 이 스크립트가 있는 폴더 = 프로젝트 루트

# ---- 설정 (config.json 으로 덮어쓰기 가능) -----------------------------
DEFAULTS = {
    "recordings_dir": str(HOME / "Library/Group Containers/group.com.apple.VoiceMemos.shared/Recordings"),
    "output_dir": "",            # 필수: .md 를 저장할 폴더 (Obsidian 볼트든 아무 폴더든)
    "obsidian_out": "",          # (구버전 호환) output_dir 이 없으면 이 값을 사용
    "model": str(BASE / "models/ggml-large-v3-turbo.bin"),
    "lang": "ko",
    "stability_seconds": 120,    # 마지막 수정 후 이 시간이 지나야 '녹음 완료'로 간주
    "min_duration_sec": 15,      # 이보다 짧은 녹음은 건너뜀
    "whisper_threads": "8",
}

def load_config():
    cfg = dict(DEFAULTS)
    p = BASE / "config.json"
    if p.exists():
        try:
            cfg.update(json.loads(p.read_text(encoding="utf-8")))
        except Exception:
            pass
    return cfg

CFG = load_config()
RECORDINGS = Path(os.path.expanduser(CFG["recordings_dir"]))
_out = CFG.get("output_dir") or CFG.get("obsidian_out") or ""
OUTPUT_DIR = Path(os.path.expanduser(_out)) if _out else None
MODEL = Path(os.path.expanduser(CFG["model"]))
DB_PATH = RECORDINGS / "CloudRecordings.db"
STATE = BASE / "state.json"
WORK = BASE / "work"
LOGS = BASE / "logs"
LOCK = BASE / ".lock"
LANG = CFG["lang"]
STABILITY_SECONDS = int(CFG["stability_seconds"])
MIN_DURATION_SEC = int(CFG["min_duration_sec"])
WHISPER_THREADS = str(CFG["whisper_threads"])

def _which(*names):
    for n in names:
        p = shutil.which(n)
        if p:
            return p
    return None

# 인텔맥(/usr/local)·애플실리콘(/opt/homebrew) 모두 자동 탐색
WHISPER = _which("whisper-cli", "whisper-cpp", "main") or "/opt/homebrew/bin/whisper-cli"
FFMPEG = _which("ffmpeg") or "/opt/homebrew/bin/ffmpeg"
CLAUDE = _which("claude") or str(HOME / ".local/bin/claude")
SQLITE = _which("sqlite3") or "/usr/bin/sqlite3"
# -----------------------------------------------------------------------

def log(msg, quiet=False):
    """quiet=True 면 화면에만 출력하고 파일 로그에는 남기지 않음(정기 no-op 소음 방지)."""
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{ts}] {msg}"
    print(line, flush=True)
    if quiet:
        return
    try:
        LOGS.mkdir(parents=True, exist_ok=True)
        with open(LOGS / "run.log", "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass

def load_state():
    if STATE.exists():
        try:
            return json.loads(STATE.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}

def save_state(state):
    STATE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")

def parse_dt_from_name(name):
    """'20260812 100612.m4a' 또는 '20260812 100612-2C6EBCAB.m4a' → datetime"""
    m = re.match(r"(\d{8})\s+(\d{6})", name)
    if not m:
        return None
    try:
        return datetime.strptime(m.group(1) + m.group(2), "%Y%m%d%H%M%S")
    except ValueError:
        return None

def audio_duration(path):
    """CloudRecordings.db 에서 ZDURATION 조회 (python은 FDA 있음)."""
    name = Path(path).name
    try:
        r = subprocess.run(
            [SQLITE, f"file:{DB_PATH}?immutable=1",
             f"SELECT CAST(ZDURATION AS INT) FROM ZCLOUDRECORDING WHERE ZPATH='{name}' LIMIT 1;"],
            capture_output=True, text=True,
        )
        v = r.stdout.strip()
        if v.isdigit():
            return int(v)
    except Exception:
        pass
    return None

def find_candidates(state):
    now = time.time()
    cands = []
    if not RECORDINGS.exists():
        log(f"!! Recordings 폴더 접근 불가: {RECORDINGS} (FDA 확인 필요)")
        return cands
    # FDA(권한) 진단: 권한 없으면 listdir이 PermissionError 또는 빈 목록
    try:
        all_files = os.listdir(RECORDINGS)
        m4a_count = len([f for f in all_files if f.endswith(".m4a")])
        if m4a_count == 0:
            log("!! m4a 0개 — FDA(전체 디스크 접근) 미부여로 폴더가 비어 보일 가능성 높음")
    except PermissionError:
        log("!! PermissionError — 이 스크립트를 실행하는 python3 에 FDA 필요")
        return cands
    for p in RECORDINGS.glob("*.m4a"):
        name = p.name
        try:
            st = p.stat()
        except Exception:
            continue
        if now - st.st_mtime < STABILITY_SECONDS:
            continue  # 아직 녹음 중이거나 방금 끝남
        prev = state.get(name)
        if prev and prev.get("size") == st.st_size:
            continue  # 이미 처리됨(크기 동일)
        cands.append((p, st))
    cands.sort(key=lambda x: x[1].st_mtime)
    return cands

def transcribe(m4a_src):
    """work 폴더로 복사 후 wav 변환 → whisper 전사. 전사 텍스트 반환."""
    WORK.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(dir=WORK))
    local_m4a = tmp / "audio.m4a"
    shutil.copy2(m4a_src, local_m4a)  # ← FDA 필요한 유일한 읽기(파이썬)
    wav = tmp / "audio.wav"
    log("  ffmpeg 변환 중...")
    r = subprocess.run(
        [FFMPEG, "-y", "-i", str(local_m4a), "-ar", "16000", "-ac", "1", "-c:a", "pcm_s16le", str(wav)],
        capture_output=True, text=True,
    )
    if r.returncode != 0 or not wav.exists():
        raise RuntimeError(f"ffmpeg 실패: {r.stderr[-500:]}")
    out_base = tmp / "out"
    log("  whisper 전사 중... (길이에 따라 수 분 소요)")
    r = subprocess.run(
        [WHISPER, "-m", str(MODEL), "-l", LANG, "-f", str(wav),
         "-otxt", "-of", str(out_base), "-t", WHISPER_THREADS, "-np"],
        capture_output=True, text=True,
    )
    txt_path = Path(str(out_base) + ".txt")
    if not txt_path.exists():
        raise RuntimeError(f"whisper 실패: {r.stderr[-500:]}")
    text = txt_path.read_text(encoding="utf-8").strip()
    shutil.rmtree(tmp, ignore_errors=True)
    return text

PROMPT_TEMPLATE = """당신은 회의 기록 정리 전문가입니다. 아래는 음성메모를 자동 전사(STT)한 원문입니다.
STT라서 오탈자·띄어쓰기 오류·문장 끊김·중복이 있을 수 있습니다.

다음을 수행하세요. 내용을 지어내지 말고, 원문에 있는 사실만 사용하세요.

1) 맨 첫 줄에 `TITLE:: ` 로 시작하는 한 줄 제목을 쓰세요.
   - 회의/메모의 핵심 주제를 담은 간결한 한국어 제목 (25자 이내)
   - 파일명에 쓰이니 특수문자(/ \\ : * ? " < > |)는 넣지 마세요.
2) 그다음 줄부터 아래 형식의 마크다운 노트를 작성하세요:

## 📌 핵심 요약
- (3~5개 불릿, 가장 중요한 내용)

## 🗣️ 주요 논의
- (주제별로 정리)

## ✅ 결정 사항
- (없으면 "특이사항 없음")

## 📋 액션 아이템
- [ ] (담당/기한이 언급됐으면 함께, 없으면 내용만. 없으면 "없음")

## 📝 정리된 전사문
(원문을 읽기 좋게 정리: 오탈자 교정, 문단 나누기, 불필요한 반복·필러 제거.
 단, 내용·발언 순서·수치·고유명사는 절대 바꾸지 마세요. 요약하지 말고 전문을 정리만 하세요.)

--- 전사 원문 시작 ---
{transcript}
--- 전사 원문 끝 ---
"""

def summarize(transcript):
    """텍스트 요약만 하는 순수 프롬프트라 도구(tool) 사용이 필요 없음.
    권한 우회(bypassPermissions) 없이 기본 권한 모드로 호출 — 혹시라도
    모델이 도구 호출을 시도하면 차단되는 게 안전하다."""
    prompt = PROMPT_TEMPLATE.format(transcript=transcript)
    r = subprocess.run(
        [CLAUDE, "-p"],
        input=prompt, capture_output=True, text=True,
    )
    if r.returncode != 0:
        raise RuntimeError(f"claude 실패: {r.stderr[-500:]}")
    return r.stdout.strip()

def safe_filename(s):
    s = re.sub(r'[/\\:*?"<>|]', "", s).strip()
    s = re.sub(r"\s+", " ", s)
    return s[:60] if s else "무제"

def process_one(p, st, state):
    if OUTPUT_DIR is None:
        log("!! output_dir 미설정. config.json 을 확인하세요 (setup.sh 재실행).")
        return
    name = p.name
    dt = parse_dt_from_name(name)
    dur = audio_duration(p)
    if dur is not None and dur < MIN_DURATION_SEC:
        log(f"  건너뜀(너무 짧음 {dur}s): {name}")
        state[name] = {"size": st.st_size, "skipped": "too_short", "at": datetime.now().isoformat()}
        return
    log(f"▶ 처리 시작: {name} (길이 {dur}s)")
    transcript = transcribe(p)
    if not transcript or len(transcript) < 10:
        log(f"  전사 결과 비어있음, 건너뜀: {name}")
        state[name] = {"size": st.st_size, "skipped": "empty", "at": datetime.now().isoformat()}
        return
    log(f"  전사 완료 ({len(transcript)}자). claude 요약 중...")
    summary_ok = True
    try:
        note = summarize(transcript)
    except Exception as e:
        # 요약 실패(예: claude 인증 만료)해도 전사문은 반드시 저장 → 데이터 유실 방지
        summary_ok = False
        log(f"  !! 요약 실패({e}). 전사문만 저장합니다.")
        note = (
            "> ⚠️ 자동 요약 실패(claude CLI 오류/인증 만료 가능). 전사문만 저장됨.\n"
            "> 터미널에서 `claude` 한 번 실행해 로그인 상태를 확인하세요.\n\n"
            "## 📝 전사문 (원문)\n\n" + transcript
        )

    # 제목 추출
    title = "무제"
    lines = note.splitlines()
    if lines and lines[0].startswith("TITLE::"):
        title = lines[0].replace("TITLE::", "").strip()
        note = "\n".join(lines[1:]).strip()
    if not summary_ok:
        title = f"[요약실패] {dt.strftime('%m월%d일 %H시%M분') if dt else name}"

    date_str = dt.strftime("%Y-%m-%d %H:%M") if dt else ""
    fname_date = dt.strftime("%y%m%d_%H%M") if dt else datetime.now().strftime("%y%m%d_%H%M")
    dur_str = f"{dur//60}분" if dur else ""

    frontmatter = (
        "---\n"
        f'title: "{title}"\n'
        f"date: {date_str}\n"
        "source: 음성메모(자동전사)\n"
        f"duration: {dur_str}\n"
        f'audio: "{name}"\n'
        "tags: [transcript, voicememo]\n"
        "---\n\n"
    )
    body = frontmatter + note + "\n"

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    out_name = f"{fname_date}_{safe_filename(title)}.md"
    out_path = OUTPUT_DIR / out_name
    if out_path.exists():
        out_path = OUTPUT_DIR / f"{fname_date}_{safe_filename(title)}_{int(time.time())}.md"
    out_path.write_text(body, encoding="utf-8")
    log(f"✅ 저장: {out_path}")

    state[name] = {
        "size": st.st_size,
        "title": title,
        "out": str(out_path),
        "at": datetime.now().isoformat(),
    }

def baseline():
    """기존 녹음을 모두 '처리완료'로 표시 → 자동화가 과거 녹음을 재처리하지 않게 함.
    FDA 미부여 시 폴더가 비어 보이므로, 성공했을 때만 True 반환(플래그 유지 위해)."""
    state = load_state()
    try:
        files = list(RECORDINGS.glob("*.m4a"))
    except PermissionError:
        files = []
    if not files:
        log("!! 기준선 설정 실패: 녹음 0개 (FDA 미부여 가능). 권한 부여 후 다시 시도됩니다.")
        return False
    added = 0
    for p in files:
        if p.name not in state:
            try:
                state[p.name] = {"size": p.stat().st_size, "baseline": True,
                                 "at": datetime.now().isoformat()}
                added += 1
            except Exception:
                pass
    save_state(state)
    log(f"✅ 기준선 설정 완료: 기존 {added}건 등록 (이후 새 녹음만 자동 처리)")
    return True

def main():
    LOGS.mkdir(parents=True, exist_ok=True)
    # 최초 1회 기준선 설정 플래그 (setup.sh 가 생성). launchd의 python3(FDA 있음)로 실행됨.
    flag = BASE / ".do_baseline"
    if flag.exists():
        if baseline():
            try:
                flag.unlink()
            except Exception:
                pass
        return
    if LOCK.exists():
        try:
            age = time.time() - LOCK.stat().st_mtime
            if age < 6 * 3600:
                log("다른 인스턴스 실행 중(lock). 종료.", quiet=True)
                return
        except Exception:
            pass
    LOCK.write_text(str(os.getpid()))
    try:
        state = load_state()
        cands = find_candidates(state)
        if not cands:
            log("처리할 새 녹음 없음.", quiet=True)
            return
        log(f"처리 대상 {len(cands)}건")
        for p, st in cands:
            try:
                process_one(p, st, state)
                save_state(state)
            except Exception as e:
                log(f"!! 처리 실패 {p.name}: {e}")
    finally:
        try:
            LOCK.unlink()
        except Exception:
            pass

if __name__ == "__main__":
    main()
