#!/bin/bash
# ============================================================================
#  VoiceMemoSync 설치 스크립트
#  Mac 음성메모 녹음 → 자동 전사 → claude 요약 → Obsidian 저장
#
#  사용법:  cd ~/VoiceMemoSync && bash setup.sh
# ============================================================================
set -uo pipefail

BASE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LABEL="com.voicememosync.agent"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
MODEL_URL="https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-large-v3-turbo.bin"
MODEL_PATH="$BASE/models/ggml-large-v3-turbo.bin"
UID_NUM="$(id -u)"
PY="/usr/bin/python3"

c_ok(){ printf "\033[32m✔\033[0m %s\n" "$1"; }
c_no(){ printf "\033[31m✗\033[0m %s\n" "$1"; }
c_hd(){ printf "\n\033[1m== %s ==\033[0m\n" "$1"; }
c_wr(){ printf "\033[33m⚠\033[0m %s\n" "$1"; }

# ---------------------------------------------------------------------------
c_hd "0. 환경 점검"
[ "$(uname)" = "Darwin" ] || { c_no "macOS 전용입니다."; exit 1; }
c_ok "macOS ($(uname -m))"

# Homebrew
if ! command -v brew >/dev/null 2>&1; then
  c_no "Homebrew가 없습니다. 먼저 설치하세요:"
  echo '   /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"'
  echo "   설치 후 이 스크립트를 다시 실행하세요."
  exit 1
fi
c_ok "Homebrew"
BREW_PREFIX="$(brew --prefix)"

# ---------------------------------------------------------------------------
c_hd "1. 필수 도구 설치 (whisper-cpp, ffmpeg, node)"
for pkg in whisper-cpp ffmpeg node; do
  if brew list --formula 2>/dev/null | grep -qx "$pkg"; then
    c_ok "$pkg 이미 설치됨"
  else
    echo "→ $pkg 설치 중..."
    brew install "$pkg" && c_ok "$pkg 설치 완료" || { c_no "$pkg 설치 실패"; exit 1; }
  fi
done

# ---------------------------------------------------------------------------
c_hd "2. claude CLI 확인"
if command -v claude >/dev/null 2>&1; then
  c_ok "claude CLI 발견: $(command -v claude)"
  c_wr "로그인이 되어 있어야 요약이 동작합니다. 안 했다면 터미널에서 'claude' 한 번 실행해 /login 하세요."
else
  c_no "claude CLI가 없습니다. 요약 기능에 필요합니다."
  echo "   설치: Claude Code 공식 안내(https://docs.claude.com/claude-code) 참고"
  echo "   설치 후 터미널에서 'claude' 를 한 번 실행해 로그인(/login)하세요."
  c_wr "claude 없이도 계속 진행은 됩니다(전사문만 저장). 나중에 설치·로그인하면 요약이 붙습니다."
fi

# ---------------------------------------------------------------------------
c_hd "3. Whisper 한국어 모델 다운로드 (~1.5GB)"
mkdir -p "$BASE/models" "$BASE/logs" "$BASE/work"
if [ -f "$MODEL_PATH" ] && [ "$(stat -f%z "$MODEL_PATH")" -gt 1000000000 ]; then
  c_ok "모델 이미 있음 ($(du -h "$MODEL_PATH" | cut -f1))"
else
  echo "→ 다운로드 중... (네트워크에 따라 수 분)"
  curl -L -C - --fail -o "$MODEL_PATH" "$MODEL_URL" && c_ok "모델 다운로드 완료" \
    || { c_no "모델 다운로드 실패"; exit 1; }
fi

# ---------------------------------------------------------------------------
c_hd "4. 저장 폴더 설정 (요약 노트 .md 가 저장될 곳)"
echo "저장 위치는 아무 폴더나 됩니다 — 결과물은 어디서든 열리는 마크다운(.md)입니다."
echo "  · Obsidian 쓰면 → 볼트 안 경로를 지정하면 앱에 바로 보임"
echo "  · Obsidian 안 써도 OK → 그냥 메모/문서 폴더 지정 (VS Code·메모장 등으로 열람)"
# 기존 config.json 이 있으면 유지 (구버전 obsidian_out 키도 호환)
CUR=""
[ -f "$BASE/config.json" ] && CUR="$($PY -c "import json;d=json.load(open('$BASE/config.json'));print(d.get('output_dir') or d.get('obsidian_out') or '')" 2>/dev/null)"
# Obsidian 볼트 자동 탐색 (있으면 참고용으로만 표시)
VAULTS="$($PY - <<PY 2>/dev/null
import json,os
p=os.path.expanduser("~/Library/Application Support/obsidian/obsidian.json")
if os.path.exists(p):
    for v in json.load(open(p)).get("vaults",{}).values():
        print("   -", v.get("path"))
PY
)"
[ -n "$VAULTS" ] && { echo; echo "(참고) 감지된 Obsidian 볼트:"; echo "$VAULTS"; }
echo
if [ -n "$CUR" ]; then
  echo "현재 설정: $CUR"
  read -r -p "그대로 쓸까요? 바꾸려면 새 경로 입력, 유지하려면 Enter: " NEWP
  OUT="${NEWP:-$CUR}"
else
  echo "예:  ~/Documents/Transcript   또는   ~/Obsidian/내볼트/Transcript"
  read -r -p "저장 폴더: " OUT
fi
[ -n "$OUT" ] || { c_no "저장 폴더가 비었습니다."; exit 1; }
$PY - <<PY
import json
cfg={"output_dir":"$OUT","lang":"ko","stability_seconds":120,"min_duration_sec":15,"whisper_threads":"8"}
json.dump(cfg,open("$BASE/config.json","w"),ensure_ascii=False,indent=2)
PY
mkdir -p "$(eval echo "$OUT")" 2>/dev/null || true
c_ok "저장 폴더: $OUT"

# ---------------------------------------------------------------------------
c_hd "5. 자동 실행(launchd) 등록"
mkdir -p "$HOME/Library/LaunchAgents"
cat > "$PLIST" <<PLISTEOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key><string>$LABEL</string>
    <key>ProgramArguments</key>
    <array>
        <string>$PY</string>
        <string>$BASE/process.py</string>
    </array>
    <key>WatchPaths</key>
    <array>
        <string>$HOME/Library/Group Containers/group.com.apple.VoiceMemos.shared/Recordings</string>
    </array>
    <key>StartInterval</key><integer>300</integer>
    <key>RunAtLoad</key><false/>
    <key>EnvironmentVariables</key>
    <dict>
        <key>PATH</key><string>$BREW_PREFIX/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin:$HOME/.local/bin</string>
        <key>HOME</key><string>$HOME</string>
    </dict>
    <key>ProcessType</key><string>Background</string>
    <key>LowPriorityIO</key><true/>
    <key>Nice</key><integer>5</integer>
    <key>StandardOutPath</key><string>$BASE/logs/launchd.out.log</string>
    <key>StandardErrorPath</key><string>$BASE/logs/launchd.err.log</string>
</dict>
</plist>
PLISTEOF
plutil -lint "$PLIST" >/dev/null && c_ok "plist 생성: $PLIST"
launchctl bootout "gui/$UID_NUM/$LABEL" 2>/dev/null || true
launchctl bootstrap "gui/$UID_NUM" "$PLIST" && c_ok "launchd 등록 완료" || c_no "launchd 등록 실패"

# ---------------------------------------------------------------------------
c_hd "6. 【중요·수동】 전체 디스크 접근 권한 부여"
cat <<EOF
launchd가 쓰는 python3( $PY )에 '전체 디스크 접근'을 줘야
음성메모 폴더를 읽을 수 있습니다. (이것만 수동입니다)

  1) 아래 명령으로 설정 창을 엽니다 (자동으로 열립니다)
  2) '+' 버튼 클릭
  3) 파일창에서  ⌘ + ⇧ + G  → 다음 경로 붙여넣기 → Enter:
         $PY
  4) python3 선택 → '열기' → 토글이 켜졌는지 확인

EOF
open "x-apple.systempreferences:com.apple.preference.security?Privacy_AllFiles" 2>/dev/null || true
read -r -p "▶ 권한을 켰으면 Enter를 누르세요 (검증을 진행합니다)... " _

# ---------------------------------------------------------------------------
c_hd "7. 기준선 설정 + 검증"
touch "$BASE/.do_baseline"
launchctl kickstart -k "gui/$UID_NUM/$LABEL"
sleep 3
if [ -f "$BASE/.do_baseline" ]; then
  c_no "기준선 설정이 아직 안 됐습니다 → 권한(6번)이 적용되지 않았을 수 있어요."
  echo "   권한 다시 확인 후:  launchctl kickstart -k gui/$UID_NUM/$LABEL"
else
  c_ok "기준선 설정 완료 — 자동화가 정상 작동합니다!"
fi

c_hd "설치 끝 🎉"
cat <<EOF
이제 음성메모로 녹음만 하면, 녹음 종료 ~수 분 뒤
'$OUT' 폴더에 요약 노트(.md)가 자동으로 생깁니다.

• 로그 보기:        tail -f "$BASE/logs/run.log"
• 과거 녹음 처리:   $PY "$BASE/backfill.py" list
• 자동화 끄기:      launchctl bootout gui/$UID_NUM/$LABEL
• 자동화 켜기:      launchctl bootstrap gui/$UID_NUM "$PLIST"
EOF
