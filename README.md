# AI 의견충돌 감지기

**AI 의견충돌 감지기**는 주말 밤 처음 데이팅 앱을 깔아 보려는 30대 직장인처럼 "데이팅 앱 추천해 줘" 같은 질문을 6개 AI에 똑같이 물으면 1위가 서로 갈린다는 사실을 모른 채 ChatGPT에게 한 번 물어본 답만 믿고 앱을 고르는 사람이, 3분 안에 6개 AI의 '최다 언급 1위'가 어떻게 갈리는지와 각 AI가 무엇을 근거(출처)로 말했는지 한 화면에서 비교해 결정을 내리게 해 주는 모바일 우선 웹앱입니다. 지금은 AI 하나에 한 번 묻고 그 답을 그대로 믿어야 하고 어떤 AI가 어떤 출처를 보고 말했는지 비교할 방법이 없지만, 이 서비스는 GenRank.com이 매주 6개 AI 서비스(GPT-6 Luna·Naver AI Briefing·Claude Haiku 5.5·Gemini 3.5 Flash-Lite·Google AI Overviews·Naver AI Tab — 2026-52 방법론 v7.2 기준)에 같은 질문을 던져 모은 데이터를 엮어 **1위가 갈린 카테고리만 모아 충돌지수로 줄 세우고, AI별 최다 언급 브랜드·합산 순위 변화·AI별 인용 출처를 한 화면에 보여 주어** 하나의 답을 믿기 전에 무엇을 확인해야 하는지 알게 합니다.

- GenRank.com 개발·영상 공모전 2027 **개발 트랙** 출품작 (출품자: 전건우)
- 데이터 출처 표기: 화면 곳곳에 **`출처: GenRank.com`** 과 **측정 주**(예: `2026-52 · 2026-12-20 에디션`)가 항상 표시됩니다.
- 서비스 주소: **https://genrank-ai-conflict-detector.onrender.com** (Render.com 무료 Web Service · Free 플랜)
- GitHub: **https://github.com/rportgusjace-maker/genrank-ai-conflict-detector** (공개 저장소)

---

## 1. 무엇을 하는 서비스인가

| 화면 | 경로 | 내용 |
| --- | --- | --- |
| 홈 (의견충돌 TOP) | `/` | 이번 주 **의견충돌 TOP** 카드 — 카테고리별 충돌지수·AI별 최다 언급 브랜드 6개·합산 1위. 아래에 **6곳이 한목소리로 꼽은 카테고리** 목록. 카테고리 검색(자동완성). |
| 카테고리 리포트 | `/c/<category_key>` | ① 갈린 1위 개수와 충돌지수 ② AI별 최다 언급 브랜드 6장(가중치·공동 최다 표시) ③ 합산 1위와 순위 변화(▲▼) ④ **왜 갈렸나 — AI별 인용 출처** 비교 ⑤ AI별 언급 히트맵 ⑥ 데이터 읽는 법·원본 링크·공유 |
| 카테고리 찾기 | `/search?q=` | GenRank.com 한국어 지수 카테고리 검색(이름·영문명·key) |
| 소개 | `/about` | 사용자·상황, 산식, 캐싱·한도, 한계, 제작 정보(AI 도구 공개) |
| JSON API | `/api/collisions`, `/api/category/<key>`, `/api/categories?q=`, `/api/health`, `POST /api/refresh` | 화면과 같은 계산 결과를 JSON 으로 제공 |

첫 화면만 봐도 "6개 AI가 같은 질문에 다른 1위를 꼽은 카테고리만 모아 보여 주는 서비스"임을 알 수 있게 제목·설명·카드가 구성되어 있습니다.

## 2. GenRank.com API v2 활용

모든 수치와 순위는 **GenRank.com API v2**(`https://www.genrank.com/api/v2`) 응답에서 나오며, 브라우저가 아니라 Flask 서버에서만 호출합니다.

| 엔드포인트 | 쓰는 곳 | 호출 시점 / 캐시 |
| --- | --- | --- |
| `GET /categories?language=ko` | 카테고리 목록·검색·이름·리더 | 주 1회 (측정 주가 바뀔 때까지 캐시) |
| `GET /categories/{key}/matrix?language=ko&limit=15` | AI 서비스별 언급 수(히트맵·AI별 1위·충돌지수) | 카테고리당 주 1회. **의견충돌 탐지 인덱스**는 후보 카테고리마다 이 응답 하나로 계산 |
| `GET /categories/{key}/rankings?language=ko&limit=15` | 합산 순위·점수·지난 에디션 대비 변동 | 상세 첫 방문 시 1회, 주 1회 캐시 |
| `GET /categories/{key}/citations?language=ko&limit=20&urls=0` | AI별 인용 출처·출처 유형 | 상세 첫 방문 시 1회, 주 1회 캐시 |
| `GET /models?language=ko` | (스크립트·확인용) 패널 가중치 | 필요할 때 |
| `GET /runs?language=ko` | (선택) 측정 완료 상태 확인 | 60초 캐시 |

### "AI별 1위"의 정의 (정확성을 위해 화면·README에 같은 문장)

> 각 AI 서비스가 최근 4주(한국어 지수 기준 `window.from_week`~`to_week`) 동안 받은 답변 중 그 브랜드를 **언급한 답변 수(mentions)** 가 가장 많은 브랜드를 그 AI의 '1위'로 봅니다. GenRank.com 공식 'AI별 순위'가 아니며 **품질·판매 순위가 아닙니다.** 최다 언급 수가 같으면 모두 '공동 최다'로 표시하고, 대표 1위는 합산 순위가 높은 브랜드로 정합니다.

### 충돌지수

```
충돌지수 = 1 − (가장 많이 모인 대표 1위를 꼽은 AI 수 ÷ 참여 AI 수)   → 0~100 정수
```

- 예: 6곳이 4·1·1 로 갈리면 33, 3·3 이면 50, 2·2·1·1 이면 67, 모두 같으면 0(의견 일치).
- 라벨: 60 이상 `심한 충돌`, 30 이상 `엇갈림`, 1 이상 `약한 엇갈림`, 0 `의견 일치`.
- 홈의 "의견충돌 TOP"은 **서로 다른 대표 1위가 2가지 이상인 카테고리만** 모아 충돌지수 → 서로 다른 1위 수 → 질문 수 순으로 정렬합니다.

### 측정 주 표기

- 한국어 지수 한 주는 일요일 00:00 KST 시작(`week_start`, 예 `2026-12-20`). 화면에는 `측정 주 2026-52 · 2026-12-20 에디션 · 방법론 v7.2`처럼 주차·에디션·방법론을 함께 표시합니다.
- 주차 표기는 "1월 1일이 든 주가 1주"인 GenRank.com 표기(`2026-12-13` → `2026-51`)를 따릅니다.

### 출처·이용 조건

- GenRank.com 데이터 이용 조건(Terms §3)에 따라 **`출처: GenRank.com`** 을 화면 모든 페이지 하단·측정 주 바·리포트 본문에 표시하고, 카테고리 리포트에서 원본 카테고리 페이지로 링크합니다.
- 데이터를 변형·재가중하거나 "GenRank.com의 공식 발표"처럼 보이게 하지 않습니다. 지수 전체를 다시 배포하지 않으며, 비교에 필요한 15개 상위 브랜드만 화면에 보여 줍니다.
- GenRank.com과 이 서비스는 무관한 공모전 출품작입니다.

## 3. 아키텍처

```
[모바일 브라우저]
      │  (HTML + 작은 JS: 검색 제안, 공유, 자동 새로고침)
      ▼
[Flask 서버  app.py]  ← API 키는 이 프로세스의 환경 변수에만 존재
      │
      ├─ genrank/client.py      GenRankClient: 인증·캐시(디스크+ETag)·한도·오류 매핑
      ├─ genrank/service.py     Service: 인덱스 빌드/로드, 상세 조회, 검색, health
      ├─ genrank/analysis.py    순수 계산: AI별 1위, 충돌지수, 히트맵, 출처 비교
      ├─ genrank/fixture_client.py  API 키 발급 전 오프라인 스냅샷(개발·테스트용)
      ▼
[GenRank.com API v2]  (서버 → GenRank.com, HTTPS)
```

```
app/
├── app.py                    Flask 라우트·에러 페이지
├── genrank/
│   ├── client.py             GenRank API v2 클라이언트 (캐시·ETag·한도 보호·오류)
│   ├── fixture_client.py     오프라인 스냅샷 클라이언트 (키 없을 때)
│   ├── service.py            카테고리·충돌 인덱스·상세·health
│   ├── analysis.py           AI별 1위·충돌지수·히트맵·출처 비교 계산
│   └── errors.py             오류 → 화면 메시지 매핑용 예외
├── templates/                base / index / category / search / about / error
├── static/                   styles.css(모바일 우선 다크 테마) · app.js · favicon.svg
├── config/candidates.json    의견충돌 탐지 후보 카테고리 34개(큐레이션)
├── data/fixtures/snapshot-ko-2026-51.json   API 키 발급 전 샘플(2026-51 · 4개 카테고리)
├── data/cache/               API 응답 캐시(런타임 생성, 저장소에 올리지 않음)
├── scripts/build_collision_index.py   첫 인덱스 빌드 / 키·한도 확인(--check)
├── screenshots/              검수용 렌더링 스크린샷(390×844: home·dating·video·youtube·courier·search·about·검색제안)
├── demo_video.mp4            개발 트랙 시연 영상 (1080×1920 · 56.8초 · 라이브 API 데이터 · 실제 조작 화면)
├── demo_video_540p.mp4       시연 영상 540p 미리보기
├── tests/                    단위·화면 테스트 33개 (unittest)
├── requirements.txt · Procfile · Dockerfile · render.yaml · .env.example
```

## 4. API 키 분리와 캐싱 구조 (기술 품질)

### 키 분리

- 키는 환경 변수 `GENRANK_API_KEY` 로만 받습니다. 코드·템플릿·정적 파일·저장소 어디에도 키를 쓰지 않으며, `.env` 는 `.gitignore` 에 있습니다.
- 브라우저는 GenRank.com API 를 직접 부르지 못합니다(CORS 없음). 이 앱의 브라우저는 같은 출처의 `/api/*` 만 부르고, GenRank.com 호출은 전부 서버에서 일어납니다.
- `/api/health` 는 키 값 대신 모드·측정 주·남은 한도 헤더 값만 보여 줍니다. API 호출 로그(`data/cache/_api-calls.jsonl`)에도 키는 기록하지 않습니다.

### 캐싱 (`genrank/client.py`)

- 응답은 `data/cache/<sha1>.json` 에 `{body, etag, fetched_at, refresh_after, week_start}` 로 저장합니다.
- **신선도**: 한국어 지수 측정 주가 끝나는 **다음 일요일 06:00 KST** 까지 재사용(`refresh_after`). 그 뒤에는 `If-None-Match`(ETag)로 재검증해서 **304면 본문을 그대로** 쓰고, 200이면 새 본문으로 바꿉니다. `/runs` 는 60초 TTL.
- **장애 대비**: 네트워크 오류·5xx 면 마지막으로 받아 둔 응답을 `stale` 표시와 함께 보여 주고 화면에 배너를 띄웁니다. 캐시도 없으면 503 안내 페이지.
- **한도 보호**: 모든 응답의 `X-RateLimit-*`, `X-Quota-*` 헤더를 `data/cache/_quota.json` 에 기록하고, 남은 일일/월간 한도가 예약분(기본 하루 2건·한 달 5건)에 닿으면 **호출하기 전에** 멈추고 "오늘 API 호출 한도를 다 썼어요" 화면을 보여 줍니다. 429 `RATE_LIMITED` 는 `Retry-After` 를 따릅니다.
- **호출 예산**: 첫 탐지 = `/categories` 1 + 후보 34개 `matrix` 34 = **35건** (최대 40건). 카테고리 상세 1개 = `rankings` + `citations` 2건(이미 받은 `matrix` 재사용). 주 1회만 갱신되므로 일반 키(분당 10·하루 100·한 달 1,000건) 안에서 충분히 돌고, 공모전 개발 트랙 키(대회 기간 분당 30·하루 1,000·한 달 10,000건)에는 여유가 큽니다. 첫 탐지는 34건을 연달아 부르므로 분당 한도에 걸리면 `Retry-After` 초만큼 쉬고 그 카테고리부터 다시 시도합니다(거절된 호출은 일·월 한도를 쓰지 않음). 일요일(KST)에는 대회 키도 기본 한도라는 안내가 있어 그날 자동 갱신이 한도에 걸리면 예약분 보호로 멈추고 다음 날 다시 시도합니다.
- **동시성**: 인덱스 빌드는 잠금으로 한 번에 하나만 돕니다. gunicorn 은 `--workers 1 --threads 4` 로 돌려 캐시 파일을 공유합니다. 여러 인스턴스로 늘리려면 `GENRANK_CACHE_DIR` 를 공유 볼륨으로 두세요.
- **인덱스 파일**: `data/collision-index.json` — `/` 첫 요청 때 없거나 지난주 것이면 백그라운드 빌드를 시작하고 화면은 "찾는 중" 상태로 자동 새로고침합니다. `scripts/build_collision_index.py` 로 배포 전에 미리 만들 수 있고, `POST /api/refresh`(선택: `GENRANK_REFRESH_TOKEN`)로도 다시 돌릴 수 있습니다.

## 5. 오류·빈 상태 처리

| 상황 | 사용자에게 보이는 것 |
| --- | --- |
| API 키 미설정 (지금 단계) | 상단 **샘플 스냅샷 모드** 배너 + 2026-51 공개 페이지에서 옮긴 4개 카테고리로 동작 |
| 라이브 첫 방문, 인덱스 없음 | 스피너 + "이번 주 의견충돌을 찾는 중이에요" → 자동 새로고침 |
| 인덱스가 지난주 것 | "지난주 기준 데이터예요. 새로 불러오는 중" 배너 + 백그라운드 갱신 |
| 없는 카테고리 / 샘플에 없는 카테고리 | 404 페이지 "카테고리를 찾지 못했어요" / "아직 샘플에 없는 카테고리예요" + 이동 버튼 |
| `429 RATE_LIMITED` | "잠깐만요, 요청이 몰렸어요" + 몇 초 뒤 재시도 안내 |
| `429 QUOTA_EXCEEDED`·로컬 예산 | "오늘 API 호출 한도를 다 썼어요" + 자정(KST) 안내, 캐시된 다른 카테고리는 계속 |
| `401/403` | "GenRank API 키가 거부됐어요" + 환경 변수 확인 안내 |
| `503`·네트워크 오류 | 받아 둔 응답이 있으면 `stale` 배너와 함께 표시, 없으면 503 안내 |
| 상세에서 `citations` 만 실패 | "일부 데이터를 불러오지 못했어요(citations …)" 배너 + "이 카테고리의 AI별 출처 데이터는 아직 없어요" 카드 |
| 검색 결과 없음 | "찾지 못했어요" + 예시 검색어 링크 |
| 충돌 카테고리 0개 / 출처 0개 | 각각 빈 상태 카드(다음 행동 안내) |

모든 페이지는 360~430px 휴대폰 폭에서 글자가 읽히고 버튼이 44px 이상이며, 1280px 데스크톱에서도 가운데 정렬로 읽기 좋게 표시됩니다(Playwright 로 390×844·1280×900 렌더링 검수).

## 6. 로컬 실행과 테스트

```bash
cd documents/genrank-2026/app        # (저장소 루트가 app 폴더라면 생략)
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# 1) 키 없이: 샘플 스냅샷 모드 (2026-51, 4개 카테고리)
python app.py                         # http://localhost:8000

# 2) 발급 후: 라이브 모드
export GENRANK_API_KEY=grk_...        # 2026-12-21 이후 https://www.genrank.com/api-key
python app.py
python scripts/build_collision_index.py --check   # 패널·카테고리 수·남은 한도 확인
python scripts/build_collision_index.py           # 첫 인덱스 빌드(약 35회 호출) → data/collision-index.json

# 3) 테스트
python -m unittest discover -s tests -v           # 33 tests
```

`GENRANK_MODE=fixture` 로 강제하면 키가 있어도 스냅샷으로만 돌릴 수 있습니다.

### 테스트가 덮는 것 (`tests/`, 33개)

- `test_analysis.py`: 주차 표기, 조사(을/를·은/는), 충돌지수·공동 최다·동점 처리, 히트맵 `is_top`, AI별 출처 정렬, 스냅샷 인덱스·상세 계산(유튜브 67 > 영상 스트리밍 50 > 데이팅 33, 택배 의견 일치), 없는 카테고리 예외, 라이브 패널 영문 이름·퍼센트 가중치·점수 반올림.
- `test_client_cache.py`: 첫 호출→캐시 적중(HTTP 0회), 주가 바뀌면 `If-None-Match`→304 재검증, 200으로 교체, 남은 한도 2건 이하일 때 호출 전 차단, 401/404/429/503 오류 매핑, 네트워크 오류 시 `stale` 캐시 제공, `/runs` 60초 TTL.
- `test_app.py`: 홈·상세·검색·소개·404·JSON API, 샘플 모드 배너와 출처·측정 주 표기, 라이브 모드 백그라운드 인덱스 빌드→파일 생성→홈 반영, `citations` 부분 실패 배너와 빈 상태, 한도 초과 429 화면.

## 7. 배포

- **Render** (현재 배포: https://genrank-ai-conflict-detector.onrender.com): 공개 저장소 `rportgusjace-maker/genrank-ai-conflict-detector` 의 `main` 브랜치를 Render Web Service(Free, Python 3)로 연결. Build Command `pip install -r requirements.txt`, Start Command `gunicorn app:app --bind 0.0.0.0:$PORT --workers 1 --threads 4 --timeout 60`, 환경 변수 `GENRANK_API_KEY` 만 대시보드에서 입력(저장소에 올리지 않음). 무료 인스턴스는 비활성 상태가 길면 잠들어 첫 요청이 50초 이상 걸릴 수 있음. `render.yaml` Blueprint 로도 같은 설정을 재현할 수 있음(`healthCheckPath: /api/health`).
- **Docker / Cloud Run / Fly.io / Railway** 등: `Dockerfile` 빌드 후 `PORT` 환경 변수와 `GENRANK_API_KEY` 전달. 캐시를 유지하려면 `GENRANK_CACHE_DIR` 를 영속 볼륨으로 연결.
- 배포 후 첫 접속(또는 `scripts/build_collision_index.py`) 때 인덱스가 만들어집니다. `/api/health` 로 `mode: live`, `week_label`, `api_calls_today`, `quota` 를 확인하세요.
- 배포 직후 README 상단의 "서비스 주소" 를 실제 주소로 바꿔 주세요.

## 7.1 시연 영상 (`demo_video.mp4`)

- 2026-12-21 라이브 API(측정 주 **2026-52** · 방법론 v7.2)로 구동 중인 이 앱을 Playwright(390×700, DPR 2)로 실제 조작해 캡처한 화면으로 만들었습니다. 홈 → 충돌지수 TOP 카드 클릭(동네 및 주거 지역, 83) → AI별 최다 언급 브랜드(6개 AI가 모두 다른 1위) → 합산 1위·AI별 인용 출처 비교 스크롤 → 카테고리 검색('데이팅' 자동완성 → 데이팅 앱 리포트, 충돌지수 33) 순서입니다.
- 1080×1920 · 30fps · H.264 + AAC 48kHz · **56.8초** · 한국어 내레이션 + 자막 + BGM. 모든 장면에 `출처: GenRank.com` 과 측정 주·방법론을 표시합니다. 540p 미리보기는 `demo_video_540p.mp4` 입니다.
- 제작 스크립트와 캡처 원본은 `documents/genrank-2026/demo_build/` 에 있습니다(저장소 밖 작업 폴더).

## 8. 2026-12-21 등록 오픈 후 체크리스트 (사용자 확인 후 진행)

1. `https://www.genrank.com/ko-kr/contest` → Google 로그인 → **개발 트랙** 참가 등록(이름·휴대전화 문자 인증) → 참가 번호·API 키 발급. *(문자 인증은 사용자가 직접)*
2. 배포 서비스(Render 등) 환경 변수에 `GENRANK_API_KEY` 입력 → 재배포.
3. `python scripts/build_collision_index.py` 로 첫 인덱스 빌드(또는 배포 주소 첫 접속). `/api/health` 에서 `mode: live`, `week_label` 확인.
4. GitHub **공개** 저장소 생성·푸시(대회 기간 안에 커밋 기록이 쌓이도록). 저장소에 키가 없는지 확인(`git grep grk_` 결과 없음).
5. 배포 주소·휴대폰 화면·오류 상태 점검 후, 공모전 페이지에 **배포 주소 / GitHub 커밋 주소 / 작품 이름·설명 / AI 도구 사용 범위** 를 제출. (마감 2027-01-11 23:59)
6. 주 1회(일요일 낮 이후) `/api/refresh` 또는 스크립트로 새 측정 주 반영 → 새 커밋.

## 9. 정확성·한계·공개

- AI가 추천한 순위는 **품질·판매 순위가 아닙니다.** 특정 브랜드를 높이거나 깎아내리지 않습니다. GenRank.com은 브랜드로부터 순위 대가를 받지 않습니다.
- 'AI별 1위'는 4주 언급 수 기준의 **감지기 자체 정의**이며 GenRank.com 공식 발표가 아닙니다. 공동 최다는 표시하고 대표만 합산 순위로 정합니다.
- AI마다 받은 답변 수가 달라 절대 수 비교에는 한계가 있어 칸의 비율과 `mentions/trials` 를 함께 보여 줍니다.
- 출처 비교는 GenRank.com이 답변마다 기록한 인용 사이트를 AI별로 다시 묶은 것이며, 인용이 없는 주에는 비어 있을 수 있습니다.
- **AI 코딩 도구 공개**: Pickle(도팀장) — 기획·설계, 서버·화면 구현, 테스트, 문서 작성을 보조했습니다. 모든 데이터는 GenRank.com API v2 응답입니다.
- **오프라인 스냅샷**(`data/fixtures/snapshot-ko-2026-51.json`)은 API 키 발급 전 로컬 개발·테스트용으로, 2026-12-19 공개 페이지에서 손으로 옮긴 2026-51주 4개 카테고리(영상 스트리밍 앱·데이팅 앱·유튜브 채널·택배 및 퀵서비스)와, 영상 스트리밍 앱의 대표 질문 1개에서 AI별 출처 목록만 담은 샘플입니다. 라이브 모드에서는 사용하지 않으며, 샘플 모드에서는 화면에 항상 배지가 붙습니다.
- 데이터 이용 조건: 출처 표기(`출처: GenRank.com`), 지수 전체 재배포 금지, API 키 공유·다중 계정 금지. 사이트 화면 스크래핑 없이 API 만 사용합니다.
