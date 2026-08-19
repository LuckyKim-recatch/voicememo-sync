# 🎙️ VoiceMemoSync — 음성메모 자동 전사·요약 → 마크다운 노트

Mac **음성 메모**로 녹음만 하면, 녹음이 끝난 뒤 자동으로

1. 로컬 **Whisper**가 음성을 한국어로 전사하고
2. **claude**(Claude API)가 요약·정리한 뒤
3. 지정한 **폴더**에 `.md` 노트로 저장합니다.

**복붙 없음. 클릭 없음. Claude 앱/브라우저 안 켜도 됨.** 녹음하고 몇 분 있으면 노트가 생깁니다.

> 📁 **Obsidian은 필수가 아닙니다.** 결과물은 어디서든 열리는 순수 마크다운(.md)이라, Obsidian 볼트·문서 폴더·iCloud 등 **아무 폴더나** 저장 위치로 쓸 수 있어요. Obsidian을 쓰면 볼트 안 폴더를 지정해 앱에서 바로 보면 됩니다.

> ⚙️ **오디오 원본은 로컬에서만 처리됩니다.** Whisper 전사가 완전히 내 맥 안에서 돌아가 오디오 파일은 외부로 전송되지 않습니다.
> 다만 **요약 단계에서는 전사된 텍스트가 Claude(Anthropic) API로 전송**됩니다 — `claude` CLI(클로드코드)의 기본 동작 방식이라 이 부분까지 로컬로 처리할 수는 없습니다. 건당 추가 API 과금은 없지만(기존 클로드코드 구독 사용량 안에서 처리), **전사 텍스트 자체는 외부(Anthropic 서버)로 나간다는 점을 인지**하고 사용하세요.
>
> ⚠️ 고객사명·매출·계약조건 등 민감한 내용이 담긴 미팅을 녹음해 사용할 경우, 이 데이터가 Anthropic으로 전송되는 것이 소속 조직의 보안·데이터 처리 정책에 부합하는지 사전에 확인한 뒤 사용하시길 권장합니다.

---

## 📦 준비물 (팀원 환경 체크)

| 필요한 것 | 확인/설치 |
|---|---|
| **Mac** (Apple Silicon 권장) | 필수. 인텔맥도 되지만 전사가 느립니다 |
| **Homebrew** | `brew --version` — 없으면 [brew.sh](https://brew.sh) |
| **Claude Code (`claude` CLI)** | `claude --version` — 없으면 아래 설치. **로그인 필수** |
| **저장할 폴더** (Obsidian은 선택) | 아무 폴더나 OK. Obsidian 볼트로 지정하면 앱에 바로 보임 |

> whisper·ffmpeg·모델은 설치 스크립트가 알아서 깔아줍니다.

### claude CLI가 없다면
Claude Code를 설치하고( [docs.claude.com/claude-code](https://docs.claude.com/claude-code) 참고 ), 터미널에서 **`claude`** 를 한 번 실행해 로그인(`/login`)하세요. 로그인 정보는 맥 키체인에 저장돼, 이후 백그라운드에서 앱 없이도 요약이 동작합니다.

---

## 🚀 설치

### 방법 A. Claude Code에게 맡기기 (추천)

터미널이 낯설거나, 설치 중 뭔가 막힐까 걱정되면 이 방법이 훨씬 편합니다.
**Claude Code**를 열고 아래 문장을 그대로 붙여넣으세요.

> 이 저장소를 클론해서 설치해줘: https://github.com/LuckyKim-recatch/voicememo-sync
> `setup.sh`를 실행하면서 중간에 나오는 안내(전체 디스크 접근 권한, claude 로그인 등)를 같이 확인해주고,
> 오류가 나면 원인을 찾아서 고쳐줘. 설치 후엔 테스트 녹음 하나로 실제 동작까지 확인해줘.

Claude Code는 스크립트를 실행하면서 나오는 메시지를 실시간으로 읽고, 막히는 부분(권한 설정 타이밍, brew 경로 차이, claude 로그인 누락 등)을 그때그때 진단해서 고쳐줍니다. 이 저장소도 실제로 이런 방식(클로드코드와 대화하며 문제를 하나씩 해결)으로 만들어졌습니다.

> Claude Code가 없다면 [docs.claude.com/claude-code](https://docs.claude.com/claude-code)에서 먼저 설치하세요.

### 방법 B. 직접 실행

```bash
git clone https://github.com/LuckyKim-recatch/voicememo-sync.git
cd voicememo-sync
bash setup.sh
```

스크립트가 순서대로:
1. whisper-cpp · ffmpeg · node 설치
2. claude CLI 확인
3. Whisper 한국어 모델(~1.5GB) 다운로드
4. **저장 폴더 입력** (아무 폴더나 OK — Obsidian 쓰면 볼트 안 경로)
5. 자동 실행(launchd) 등록
6. **[수동] 전체 디스크 접근 권한** — 설정 창이 열리면 안내대로 `python3` 추가
7. 기준선 설정 + 검증

> ### ⚠️ 딱 하나 수동: 전체 디스크 접근 권한
> macOS는 음성메모 저장 폴더를 보호합니다. 백그라운드 자동화가 쓰는
> **`/usr/bin/python3`** 에 권한을 줘야 폴더를 읽을 수 있어요.
>
> **시스템 설정 → 개인정보 보호 및 보안 → 전체 디스크 접근 → `+`**
> → 파일창에서 **⌘⇧G** → `/usr/bin/python3` 붙여넣기 → 추가 후 토글 ON
>
> (이 권한이 없으면 폴더가 "비어 있는 것처럼" 보여서 아무 일도 안 일어납니다.)

---

## 🔄 어떻게 동작하나

```
음성메모 녹음 종료
   → launchd가 감지 (새 파일 생성 시 + 5분마다 백업 점검)
   → 녹음이 "완료"됐는지 120초 안정화 대기
   → python이 오디오를 작업폴더로 복사 (권한 필요한 유일한 단계)
   → Whisper로 전사 (Metal 가속)
   → claude가 요약 + 전사문 정리
   → 지정한 폴더에 .md 저장 (Obsidian 볼트든 아무 폴더든)
```

생성되는 노트 구성: `핵심 요약 · 주요 논의 · 결정 사항 · 액션 아이템 · 정리된 전사문 전문` + 프론트매터(날짜/길이/태그).

---

## 🛠️ 사용법

```bash
# (아래 명령은 클론한 저장소 폴더 안에서 실행한다고 가정합니다. cd voicememo-sync 먼저 하세요)

# 실시간 로그 보기
tail -f logs/run.log

# 과거(이미 녹음된) 것 처리하기 — 자동화는 '새 녹음'만 처리하므로
python3 backfill.py list           # 최근 녹음 목록
python3 backfill.py 20260814        # 특정 날짜 전부
python3 backfill.py recent 3        # 최근 3개
#  ※ backfill은 터미널에서 직접 실행 → '터미널 앱'에도 전체 디스크 접근 권한이 있어야 합니다.

# 자동화 끄기 / 켜기
launchctl bootout   gui/$(id -u)/com.voicememosync.agent
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.voicememosync.agent.plist

# 지금 바로 한 번 강제 실행
launchctl kickstart -k gui/$(id -u)/com.voicememosync.agent
```

### 설정 바꾸기 — `config.json`
```json
{
  "output_dir": "~/Documents/Transcript",            // 저장 폴더 (아무 폴더나)
  "lang": "ko",                                      // 전사 언어
  "stability_seconds": 120,                          // 녹음완료 판정 대기(초)
  "min_duration_sec": 15,                            // 이보다 짧으면 건너뜀
  "whisper_threads": "8"
}
```

---

## ❓ 트러블슈팅

| 증상 | 원인 / 해결 |
|---|---|
| 노트가 안 생김 | 로그(`logs/run.log`) 확인. `PermissionError`면 → **python3에 전체 디스크 접근** 재확인 |
| 제목에 `[요약실패]` | claude 로그인 만료. 터미널에서 `claude` 실행해 재로그인 |
| `duration:` 비어있음 | 방금 만든 따끈한 녹음이라 길이정보 미기록. 기능엔 영향 없음 |
| 전사가 느림 | 인텔맥이거나 아주 긴 녹음. 백그라운드로 계속 돕니다 |
| 화자 구분이 없음 | Whisper 한계로 "누가 말했는지"는 표시 안 됨 |

---

## 🧠 알아두면 좋은 것

- **파일명은 내용 기반으로 자동 생성**됩니다. 음성메모에 붙인 이름은 macOS가 암호화해서 못 읽기 때문에, claude가 전사 내용을 보고 제목을 만듭니다.
- **기존 녹음은 자동 처리 대상에서 제외**됩니다(설치 시 "기준선"으로 표시). 과거 걸 처리하려면 `backfill.py` 사용.
- **잠자기(sleep)는 OK** — 깨어날 때 밀린 걸 처리합니다. 완전 종료/로그아웃 상태에선 안 돕니다.

---

## 📁 폴더 구성
```
VoiceMemoSync/
├── setup.sh              # 설치 스크립트
├── process.py            # 메인: 전사→요약→저장
├── backfill.py           # 과거 녹음 수동 처리
├── config.json           # 내 설정 (setup이 생성)
├── config.example.json   # 설정 템플릿
├── models/               # Whisper 모델 (~1.5GB)
├── logs/                 # 실행 로그
└── state.json            # 처리 이력 (중복 방지)
```
