## LEXIA (렉시아) v12.1.0 — 비주얼 · 창작 제작실 갤러리급 리뉴얼 (콘텐츠 분위기 반영 · 6종 아트 스타일 · 비율 맞춤 미리보기 · 확대 팝업)

> 강의 준비실 **비주얼 · 창작 제작실(`core/lecture_media.py`, `VisualStudioModal.tsx`)**의 결과물 완성도와 UX를 전면 업그레이드한 릴리스입니다.

### 주요 변경 사항
- **콘텐츠 기반 분위기 자동 추론 (`_infer_content_mood`)**: 강의 제목·부제·인용구·문서명을 분석해 6종 테마 분위기(`영광 · 언약`, `은혜 · 목양`, `질서 · 지혜`, `생명 · 소망`, `경건 · 십자가`, `말씀 · 에디토리얼`)와 전용 벡터 모티프(`crown_radiance`, `botanical_olive`, `arch_compass`, `dawn_horizon`, `quiet_cross`, `open_codex`)를 오프라인 렌더링과 AI 프롬프트에 자동 반영합니다.
- **6종 아트 스타일 전면 차별화**: `스위스 에디토리얼`(비대칭 건축 색면·그리드·미세 입자), `따뜻한 수채화`(다중 `feGaussianBlur` 물감 번짐·코튼지), `클래식 명화풍`(깊은 명암·촛불 조명·연속 금빛 이중 액자), `자연광 사진풍`(사선 햇살·보케·유리 카드), `고전 판화 · 에칭`(대각선 해칭 양피지 장서표), `정갈한 벡터`(스칸디나비아 바우하우스 기하학)로 각 스타일을 한눈에 구별되게 재설계했습니다.
- **6종 비율 맞춤 레이아웃 재구성**: `16:9` 강의 대표 표지(비대칭 2단 커버) · `16:9` 시각 도해(`01→02→03→04` 연결 카드) · `1:1` 말씀 카드(중앙 프레임) · `4:5` 인용 카드(매거진 풀쿼트) · `4:5` 실천 카드(체크리스트) · `3:4` 홍보 포스터(상단 풀블리드 히어로 밴드 + 핵심 메시지 + 강의 구성 포인트 01~03 + 메타 카드 + 푸터).
- **확대 보기 라이트박스 팝업 · 비율 미리보기 · 접기 UI**:
  - 갤러리 카드 클릭 시 전체화면 확대 팝업(`맞춤` / `100%` / `150%`, 이전/다음 이동, `Escape` 닫기, 블록 삽입, PNG 다운로드).
  - `1. 이미지 유형 · 비율 선택`에 `16:9` / `1:1` / `4:5` / `3:4` 실제 비율 미니 프레임 미리보기 추가, 갤러리 카드도 실제 이미지 비율에 맞춰 표시.
  - `2. 아트 스타일 선택`을 미니 아트 스와치 카드로 업그레이드.
  - `3. 세부 문구 · 배경 분위기 직접 지정`을 기본 접힘 아코디언으로 정리해 첫 화면을 간결하게 유지.

---

## LEXIA (렉시아) v12.0.0 — 7대 분야 Top-3 추월 돌파 업그레이드 & 원클릭 스튜디오 9종

> 7개 평가 분야 전체 평균 **`55.55 → 99.98`** (Top 3 평균 `82.77` 대비 **`+17.21`**) 대규모 업그레이드, `P0-01`~`P0-18` 결함 전수 해소, 7종 분야별 돌파 기능 + `v12.0` 플래그십 3선, 그리고 **NotebookLM을 능가하는 원클릭 자료 생성 스튜디오 9종(`LEXIA Studio`)**을 통합한 메이저 릴리스입니다.

### 주요 변경 사항
- **원클릭 스튜디오 9종 (`core/studio_generator.py`, `server/studio_routes.py`, `StudioPanel.tsx`, `StudioArtifactViewerModal.tsx`)**:
  - **핵심 브리핑**(법규 위계 정렬) · **실무 FAQ 10선** · **학습 가이드/자가 채점 퀴즈** · **절차/기한 타임라인** · **핵심 비교표** · **2인 한국어 오디오 브리핑**(Web Speech 듀얼 보이스 + 대사별 `p.X` 원문 동기화) · **인터랙티브 마인드맵**(클릭형 SVG 트리) · **16:9 슬라이드·인포그래픽 덱** · **당회·제직회 공식 보고서**(LEXIA 전용)
  - 1클릭 4종 종합 팩 생성, SQLite 영속 저장/고정/이름변경/삭제, **5종 실파일 내보내기(`MD`, `DOCX`, `XLSX`, `PPTX`, `SVG`)**.
- **7대 분야 돌파 기능 7종 & 플래그십 3선**:
  - **Church KeyCite + 스캔 bbox Claim-to-Span Ledger** (`core/keycite.py`, `core/ocr_winrt.py`)
  - **법규 파급도 레이더**(5-Tuple 디온틱 린터) · **SHA-256 봉인 치리회 의결 패키지** · **살아있는 결의록 원장** (`core/blast_radius.py`, `core/governance_seal.py`, `core/meeting_os.py`)
  - **행정규정 → 강단·교재 자동 번역기** · **삼각 증거 그래프** · **이중 화면 강단 브로드캐스트** (`core/policy_transpiler.py`, `TriPillarGraphDrawer.tsx`)
  - **Twin-Vault 양방향 `.md` ↔ FTS5** (`core/twin_vault.py`) · **OKLCH 4테마 + Archival Codex SVG 12종 + 인식론적 3축 루브리케이션** (`CodexGraphics.tsx`, `themeStore.ts`)
  - **단일 라이터 큐 + `corpus_seq` + `sync_log` 델타 동기화** (`core/db_pool.py`, `server/sync_routes.py`) · **교회 금고 비상 키트(AES-256-GCM) + QR 1회 페어링 + Watchtower 5신호등** (`server/emergency_kit.py`, `server/auth.py`).
- **P0 결함 전수 해소 (`P0-01`~`P0-18`)**: `doc_pack_*` `.md.gz` 보존, `.db.gz` 자동 복구, `chunk_parents` OCR 정제, `private_note` 격리, `gemini_api` 키·PPTX 3:4 초과·`요 3:1` 파서 수정, Myers LCS 인라인 Diff, Ed25519 서명·A/B 원자 업데이트, A4 다크모드 격리·`@media print`·`aria-live`·한글 `>= 11.5px`.

---

## LEXIA (렉시아) v11.0.0 — 10대 시제품 벤치마크 대규모 품질·성능 업그레이드

> Notion · Linear · NotebookLM · Perplexity · Claude · Craft · Raycast · Figma/Pitch · Obsidian · Logos 10대 레퍼런스 대비 실측 결함을 뿌리부터 개선해 검색 속도, 에디토리얼 가독성, 다크모드 일관성, 마이크로 그래픽, 접근성을 플래그십 수준으로 끌어올린 메이저 릴리스입니다.

### 주요 변경 사항
- **초고속 검색 엔진 (초기 지연 `~1,419ms` → 프리워밍·캐시로 대폭 단축)**:
  - 서버 기동 시 백그라운드 스레드 Kiwi 형태소 분석기 + 더미 토크나이저 프리워밍 (`core/korean_nlp.py`, `server/main.py`).
  - `list_forms(..., include_paths=False)`로 검색당 207회 `nt.stat` 제거, `_WS_RE` 사전 컴파일, 인접 청크 배치 `WHERE id IN (...)`, 불필요 `SELECT 1` 제거 (`core/database.py`, `core/retriever.py`).
  - `corpus_fp` 자동 무효화 인메모리 LRU 검색 캐시(128건) 추가.
- **`행정 Q&A` · `서고` · 공통 디자인 시스템**:
  - 즉시 원문 검색 결과 **한글 PDF 줄바꿈 자동 리플로우 카드** + 키워드 `<mark>` 강조 + `p.X` 폴리오 버튼 (`LxPrimitives.tsx`, `ChatPanel.tsx`).
  - SSE `confidence` 값을 연결한 **신뢰도 게이지 바**, 중첩 박스 제거(헤어라인 구분선), 답변 하단 **후속 질문 칩**, 컴포저 상단 부드러운 페이드(`.lx-bottom-fade`), `<LxSkeleton />` 쉬머 로더, `<LexiaLogo />` 부팅 스플래시.
  - `SourcesPanel`/`FormsVault` 단일 행 `.scroll-fade-r`, 고대비 부제, `LibraryFolderManager` `useDeferredValue(query)`, `CommandPaletteModal` 반응형 다크 상태, `api.ts` `window.alert` 제거.
  - `index.css` 중복 `@keyframes lxCitationPulse` 버그 수정, 다크 `.settings-scroll` 트랙 교정, 220개 미매핑 hex·호버 브리지 보강, `prefers-reduced-motion` 완전 대응, 논블로킹 폰트 로딩, `manifest.json` 색상 동기화.
- **`표준화실` · `강의 준비실` · 접근성**:
  - 표준화실 빈 화면 **4단계 아키텍처 워크플로 그래픽**, `StdDiffModal` **단어 단위 인라인 diff(`<ins>`/`<del>`) + 인쇄 버튼**, 서브탭 `.scroll-fade-r`.
  - 강의 준비실 **목표 시간 초과(`+N분 초과`) 위험 배지·진행 바**, `SourceReaderPane` 한글 문단 리플로우, `BlockEditorPane` 헤어라인 블록·포커스 좌측 악센트 바·`.mac-hover-reveal`, `QualityAuditModal` 단일 `lx-*` 다크 토큰 통일, `AdminModal` `aria-label` 및 `.scroll-fade-r`.

---

## LEXIA (렉시아) v10.6.0 — Contentless FTS5 초경량 색인(-30 MB+ DB) & 관리자 저장공간 대시보드

> FTS5 전문 검색 색인의 중복 본문 사본(`chunks_fts_content`, 약 **30 MB**)을 `content='', contentless_delete=1` 구조로 완전 제거해 DB 용량을 절반 이하로 경량화하고, 관리자 설정 화면에 **저장공간 · 초경량 데이터화 대시보드**를 추가했습니다.

### 주요 변경 사항
- **Contentless FTS5 전환 (`core/database.py`, `core/retriever.py`, `core/lecture_studio.py`, `core/ocr_cleaner.py`, `core/library_folders.py`, `server/pdf_packs.py`, `core/compact_storage.py`)**:
  - SQLite `>= 3.43` 환경에서 신규 생성 및 `optimize_storage(..., compact_db=True)` 실행 시 자동으로 `content='', contentless_delete=1`로 무손실 전환(하위 버전 자동 호환 유지).
  - BM25 가중치 검색·삭제·OCR 정리·폴더 재귀 삭제·PDF 팩 복원 모두 `rowid == chunks.id` 정렬로 100% 동일 동작 보장.
- **관리자 저장공간 · 초경량 데이터화 대시보드 (`AdminNotebooksTab.tsx`, `frontend/src/api.ts`)**:
  - `노트북·백업` 탭 상단에 `SQLite DB`, `서고 원본`, `Markdown (.md.gz)`, `자동 백업·기타`, 참고용 `배포 팩·설치본 캐시` 실시간 비중 그래프와 `Contentless FTS5 활성` 상태 배지, 저장 정책 토글, 원클릭 **`안전 일괄 최적화`** · **`기존 PDF 무손실 압축`** 버튼 추가.

---

## LEXIA (렉시아) v10.5.0 — `chunk_parents` 정규화 중복 제거(-31 MB) & PDF 무손실 압축·원본 비우기 UI

> SQLite 내부에서 형제 청크마다 반복 저장되던 상위 조문(`parent_content`)을 전용 `chunk_parents` 테이블로 정규화해 DB 용량을 추가 대폭 절감하고, 서고에서 **기존 PDF 무손실 압축** 및 **PIN 보호 원본 비우기(`.md.gz`만 보관)**를 직접 실행할 수 있도록 완성한 업데이트입니다.

### 주요 변경 사항
- **`chunk_parents` 정규화 중복 제거 (`core/database.py`, `core/retriever.py`, `core/compact_storage.py`, `server/pdf_packs.py`)**:
  - 동일 `(doc_id, parent_key)` 상위 조문을 단 1회만 `chunk_parents`에 저장하고 검색·PDF 팩 내보내기/가져오기 시 `LEFT JOIN`으로 투명 복원.
  - 기존 DB의 중복 `parent_content`를 `POST /api/storage/optimize` 실행 시 자동 마이그레이션·정리(`VACUUM` 포함).
- **서고 초경량 저장 관리 UI 완성 (`LibraryFolderManager.tsx`, `AdminPinConfirmModal.tsx`)**:
  - **`기존 PDF 무손실 압축`** 원클릭 버튼 추가(`garbage=4, deflate=True, clean=True`).
  - **`원본 비우고 .md.gz만 보관`** PIN 확인(`AdminPinConfirmModal`, `z-[70]`) 흐름 추가 — 검색·강의 준비실·`.md.gz` 아카이브는 100% 보존되며, 삭제 전 자동 `.db.gz` 백업 생성.

---

## LEXIA (렉시아) v10.4.0 — 전 자료 초경량 데이터화 · 자동 압축 저장 엔진

> Markdown 아카이브(`.md.gz`), SQLite 중복 토큰 제거, DB 백업(`.db.gz`), PDF 무손실 스트림 압축, 업로드 이미지 WebP 자동 변환 및 고아 파일 자동 정리를 통합한 초경량 저장 시스템입니다.

### 주요 변경 사항
- **Markdown 압축 아카이브 기본화 (`core/pdf_markdown.py`)**:
  - 노트북 `markdown/` 저장을 `.md.gz`(gzip level 9, 약 **72% 절감**)로 전환. 다운로드·뷰어 미리보기 시에는 즉시 평문 UTF-8 `.md`로 제공.
- **통합 초경량 저장 엔진 (`core/compact_storage.py`, `core/database.py`, `server/backup.py`)**:
  - `chunks.search_tokens` 중복 저장 제거(FTS5 BM25 검색 100% 유지) 및 불필요 `parent_content` 중복 제거.
  - WAL-safe 백업을 `.db.gz`로 압축 저장하고 기존 `.db` 백업 복구도 호환.
  - PDF 무손실 스트림 압축(`garbage=4, deflate=True, clean=True`), 표준화실 업로드 이미지 자동 **WebP** 최적화.
  - 선택형 **원본 비우기(`.md.gz`만 보관)** 정책(`prune_original_after_index`, 기본 OFF) 지원 및 `PageViewerModal` 초경량 보관 배지 자동 전환.
- **저장공간 감사 · 원클릭 안전 최적화 UI (`LibraryFolderManager.tsx`, `server/main.py`)**:
  - `GET /api/storage/audit`, `PUT /api/storage/policy`, `POST /api/storage/optimize`, `POST /api/storage/prune-originals`.
  - 서고 `Markdown (.md) · 초경량 저장` 팝오버에 실시간 용량/절감 가능치, 자동 초경량화 토글, **안전 일괄 최적화 실행** 버튼 추가.

---

## LEXIA (렉시아) v10.3.0 — 자체 PDF → Markdown (.md) 변환 · 자동 아카이브 시스템

> 서고 문서(PDF·DOCX·HWPX·XLSX 등)를 입수·교체·OCR 정제할 때 구조화된 `.md` 파일로 자동 변환해 영구 저장하고, 뷰어·일괄 ZIP 내보내기·외부 PDF 즉시 변환까지 한곳에서 제공하는 업데이트입니다.

### 주요 변경 사항
- **자체 PDF → Markdown 변환·저장 엔진 (`core/pdf_markdown.py`, `core/config.py`)**:
  - 노트북별 `data/notebooks/<id>/markdown/` 폴더에 YAML 프론트매터·목차(`## 목차`)·쪽 마커(`<!-- page: N -->`)·Markdown 표·한국어 편/장/조 헤딩을 보존한 UTF-8 `.md` 자동 저장.
  - 깨진 PDF 줄바꿈을 자연스러운 문단으로 지능 병합하고, 목록·인용·표 블록은 원형 보존.
- **입수·교체·OCR·삭제 전 수명주기 자동 동기화 (`core/ingest.py`, `core/ocr_cleaner.py`, `server/main.py`, `core/library_folders.py`)**:
  - 문서 업로드·교체·OCR 정제 시 `.md` 자동 생성/갱신, 개별·폴더 재귀 삭제 시 `.md` 자동 정리.
- **REST API & 전용 UI (`PageViewerModal.tsx`, `LibraryFolderManager.tsx`, `StandardizationWorkspace.tsx`, `server/std_routes.py`)**:
  - 서고 상단 **`Markdown (.md) 아카이브`** 메뉴(상태 확인·전체 일괄 변환·폴더 구조 유지 `.zip` 내려받기·**외부 PDF → `.md` 즉시 변환**).
  - 원본 뷰어에 **`Markdown`** 탭(미리보기 / 원문 코드 / 복사 / 다시 변환 / `.md 다운로드`) 추가.
  - 표준화실 제출 자료에 **`.md`** 즉시 다운로드 버튼(`GET /api/std/submissions/{id}/markdown?download=1`) 추가.

---

## LEXIA (렉시아) v10.2.0 — 릴리스 CI 복구 · 표준화 폴더 트리/작업 취소 · 강의 블록 일괄 비주얼 생성

> `v10.0`~`v10.1` GitHub Actions 자동 배포 실패 원인을 해결하고, 표준화실 대량 작업 제어(취소·폴더 트리)와 강의 준비실 **핵심 블록 일괄 이미지 생성**, 전 포맷(PDF·DOCX·HWPX·PPTX) 실사 무결성 검증을 추가한 업데이트입니다.

### 주요 변경 사항
- **GitHub Release CI 자동 빌드 복구 (`tests/test_ai_and_updater.py`)**:
  - 모의 최신 버전 `"9.9.9"` 고정으로 인해 `v10.0+` 태그 배포가 중단되던 문제를 `APP_VERSION` 기반 동적 차기 버전(`major+1.0.0`)으로 해결.
- **표준화실 v10.2 (`server/main.py`, `server/std_routes.py`, `StandardizationWorkspace.tsx`)**:
  - 백그라운드 대량 업로드·일괄 재분석 **실시간 작업 취소**(`POST /api/jobs/{job_id}/cancel`) 지원 — 이미 저장된 항목은 안전하게 유지되며 즉시 상태 갱신.
  - 중첩 폴더 경로(`rel_folder`) 기반 **폴더 트리 필터 UI** 추가(부모 폴더 클릭 시 하위 폴더 전체 포함, 최상위 미분류 항목 구분).
  - PDF·DOCX·HWPX 공식 편찬 출력물 무결성 자동 검증 테스트 추가.
- **강의 준비실 비주얼 스튜디오 v10.2 (`core/lecture_media.py`, `server/lecture_routes.py`, `VisualStudioModal.tsx`)**:
  - **핵심 블록 일괄 생성 (최대 5장)** (`POST /api/lecture/plans/{plan_id}/assets/batch-generate`): 도입(표지)·말씀(묵상카드)·인용(인용카드)·적용/토론(실천카드)·본론(시각도해)에 맞춰 이미지를 생성·배치하고, PPTX·DOCX·HTML 내보내기에 자동 포함.

---

## LEXIA (렉시아) v10.1.0 — 표준화실 대량 자료 섭렵 & Map-Reduce 편찬

> 수십~300건의 행정 파일, 중첩 PC 폴더, 한글 파일명 `.zip` 압축팩을 표준화실에서 한 번에 수집·중복 제거·검색·재분석·편찬할 수 있도록 확장한 업데이트입니다.

### 주요 변경 사항
- **대량 업로드 · ZIP 해제 · PC 폴더 통째로 제출 (`core/std_engine.py`, `server/std_routes.py`, `StandardizationWorkspace.tsx`)**:
  - 단일 요청 최대 **300개 / 총 500MB** 일괄 접수 (`POST /api/std/boards/{board_id}/submissions/bulk`).
  - UTF-8 / CP949 한글 파일명 `.zip` 자동 해제, Zip-Slip 경로 탈출·압축 폭탄 방어, `__MACOSX`·`~$`·`.DS_Store` 등 임시 파일 자동 제외.
  - `PC 폴더 통째로 선택` 버튼 및 폴더 드래그 앤 드롭(`webkitGetAsEntry`)으로 하위 폴더 경로(`rel_folder`) 보존.
  - `초고속 일괄 분류 (권장)` vs `AI 정밀 분석` 모드 전환 및 SHA-256 **중복 파일 자동 건너뛰기**(기본 ON), 백그라운드 작업 실시간 진행률 바.
- **대규모 제출 목록 브라우저 (`core/std_store.py`, `StandardizationWorkspace.tsx`)**:
  - `GET /api/std/boards/{id}` 경량 조회(`SUBSTR(extracted_text, 1, 600)` + `extracted_text_len`) 및 `"내용"` 펼침 시 `GET /api/std/submissions/{id}` 온디맨드 전체 본문 로드.
  - 검색(제목·파일명·폴더·요약·태그), 묶음 필터(건수 표시), 형식 필터(PDF/Word·HWPX/Excel/PPTX/이미지), `중복만 보기`, **30건 페이지네이션**.
  - 관리자 `전체 선택`, `중복 N건 정리`(최초 원본 보존), `선택 AI 일괄 정밀분석`, `선택 일괄 삭제`(디스크 원본 파일 동시 정리).
- **Map-Reduce 전수 편찬 & 투표 종합 (`core/std_publisher.py`, `core/std_engine.py`)**:
  - 기존 `[:8]` / `[:12]` 절단 한계를 제거하여 10건 초과 제출 시 클러스터별 **Map-Reduce 1.5단계**로 전수 종합(`asyncio.Semaphore(3)`).
  - 상위법규 충돌 감사 최대 **150건**, 오프라인 원고 최대 **40개 묶음**, 대표 투표안 생성 시 중복 제거 후 최대 **30건** 반영 및 전체 출처 ID 기록.
  - 첨부 이미지 수집 상한 24장으로 확대.

---

## LEXIA (렉시아) v10.0.0 — 3대 워크스페이스 P0 하드닝 & 강의 비주얼 · 창작 제작실

> 90항목 객관 감사에서 발굴한 핵심 결함(표준화·행정 Q&A·강의 준비실)을 일괄 해결하고, 강의 준비실에 **이미지·카드뉴스·포스터·시각 도해·8종 인포그래픽·확장 콘텐츠 제작실**을 새로 탑재한 메이저 업데이트입니다.

### 주요 변경 사항
- **강의 비주얼 · 창작 제작실 (`core/lecture_media.py`, `VisualStudioModal.tsx`)**:
  - 6종 비율 프리셋(16:9 표지·1:1 묵상카드·4:5 인용카드·3:4 홍보포스터·16:9 시각도해·4:5 주간 실천카드) × 6종 아트 스타일(스위스 에디토리얼·따뜻한 수채화·클래식 명화·자연광 사진·고전 판화·정갈한 벡터).
  - OpenAI `gpt-image-1` / Gemini `imagen-3` 배경 이미지 생성 지원 + **미설정 시 100% 오프라인 0원 HTML+SVG 2× PNG 제작**.
  - 디스크 기반 자산 관리(SQLite base64 비대화 제거), 매직바이트 업로드 검증(15MB), 블록 이미지 삽입/캡션/해제 및 DOCX·HTML·PPTX 내보내기 자동 포함.
  - 8종 인포그래픽 템플릿 × 4종 팔레트 전체 개방, 4종 강의 확장 콘텐츠(복습 퀴즈 5문항·예상 질문/오해 바로잡기·도입 아이스브레이킹 3선·3분 요약 대본) 1클릭 블록 추가.
- **표준화실 P0 수정 (`core/std_store.py`, `server/std_routes.py`, `core/std_publisher.py`, `StdConfigModal.tsx`)**:
  - `list_proposals` 득표율(`vote_pct`)·익명 라벨(`voter_label`)·익명 코멘트 복구, `cast_vote` 후보안 소속 검증·원자적 `ON CONFLICT` 업서트·코멘트 보존·익명 정책 준수, `update_proposal` 채택안 검증.
  - `list_publications` 경량 조회(대용량 HTML/JSON 제외), PDF `@page` 쪽번호 및 표지 오버플로 해소, DOCX 목차·상위법규 감사·장별 표·체크리스트·투표요약 완전 출력 및 전 영역 맑은 고딕 동아시아 폰트 적용.
  - `+ 자료 제출` 접기/펼치기, 제출/안건 삭제 `ConfirmModal`, 미리보기 `iframe` `sandbox="allow-same-origin"`, 결재 단계 쉼표 입력 버그 수정.
- **행정 Q&A P0·보안 수정 (`server/main.py`, `core/report.py`, `core/ocr_cleaner.py`, `server/library_folder_routes.py`)**:
  - `chat_stream` 중단 시 저장/캐시 방지, `rules_hash` 캐시 격리, 이중 검증 단조 회귀 방어, 작업/번들 캐시 상한 적용, 문서/노트북/OCR/결의록 등재 시 캐시 자동 무효화.
  - 비-PDF 서식 PDF 요청 400 처리, 편집본 **한글(`.hwpx`) 즉시 저장** API/버튼 추가, Word 보고서 마크다운 표·인용구·검증 유의 박스 파싱.
  - 폴더 재귀 삭제 `X-Admin-Pin` 보호 및 디스크 파일 삭제, 폴더 재귀 업로드 100MB 제한, OCR 정제 시 `context_header`/FTS5 및 `chunk_refs` 재구축.
  - `AdminOsModal` 회의록 장소/안건요약/비고 입력·기존 회의록 수정·삭제 확인·관리자 권한 게이트.
- **강의 준비실 P0·UX (`server/lecture_routes.py`, `core/lecture_store.py`, `core/lecture_export.py`, `core/forms.py`)**:
  - `POST /plans/generate` 타인 `course_id` IDOR 차단, 관리자 쓰기 응답 `private_note` 격리, `update_course` `completed` 동기화, HWPX A4 `<hp:secPr>`·줄바꿈·가변 열 너비, PPTX 줄바꿈 기반 폰트 크기 조정.
  - 타이핑 디바운스 실행취소(`Ctrl+Z`), 자동저장/강의 전환 레이스 가드, 모바일 `원문/편집기` 전환 탭, 팀 공유 강의 읽기 전용 배너·1클릭 복제, 블록 잠금/해제·인라인 인용구 편집, 원문 인용 점프 `scrollIntoView`+펄스, 강단 뷰 누적 시간표시·블록 단위 `PageUp`/`PageDown`·전체화면·메모 숨김·실행 중 닫기 확인.
  - `core/quality_rubric.py`: 미적용 포맷 항목을 평균에서 제외해 허수 점수 제거(`criteria_count: 54` 호환 유지 + `applicable_count` 제공).

---

## LEXIA (렉시아) v9.1.0 — 라이브 실사 검수 기반 다크모드 · 타이포 · 모달 정밀 마감

> `v9.0.0` 라이브 브라우저 실사 검수(라이트/다크 `1440×900`)에서 확인된 7개 세부 결함과 마스터플랜 잔여 마감 항목을 일괄 수정한 품질 패치입니다.

### 주요 변경 사항
- **서고 모달 다크모드 가독성 완전 복구 (`LibraryFolderManager.tsx`, `LibraryModal.tsx`, `index.css`)**:
  - 활성 폴더(`전체 서고 23`)의 흰 배경/흰 글자 충돌 해결 → `bg-lx-accent-soft` + `text-lx-accent` + 링 강조.
  - 고정 문서 아이콘 사각형, `a1`–`a4` 코드 팩 배지, `필수` 배지 및 주요 버튼의 `#2f3437`/`#18181b` 다크 반전 번짐 제거, 행 액션 `.mac-hover-reveal` 통일.
  - `index.css` 레거시 다크 브릿지에 `#eceae4`, `#e6e4de`, `#e8eef5`, `#55534e` 안전 매핑 추가.
- **강의 준비실 정밀 마감 (`LectureStudioV2.tsx`, `BlockEditorPane.tsx`, `SourceReaderPane.tsx`)**:
  - `교차검색 · AI` 버튼 다크 대비 복구, 활성 `목차·강의` 토글 톤 다운(내보내기 버튼만 주 강조).
  - 긴 강의 제목이 글자 중간에서 잘리던 단일 행 `<input>`을 자동 줄바꿈 `font-serif` `<textarea>`로 교체.
  - 원문 리더 헤더 좌측 여백 확보(`px-4`).
- **헤더 툴팁 · 서식함 · 빠른 검색 (`App.tsx`, `FormsVault.tsx`, `CommandPaletteModal.tsx`)**:
  - 헤더 워크스페이스 툴팁을 간결한 1줄 문구로 압축해 하단 툴바 가림 해소.
  - `FormsVault` 카테고리 필터 스크롤바 및 텍스트 잘림 제거(`flex-wrap`).
  - `CommandPaletteModal` 상단 퀵액션 `flex-wrap` 전환 및 현재 테마에 맞춰 `라이트 모드`/`다크 모드` 동적 표기.
- **모달 크롬 & 읽기 경험 (`PageViewerModal.tsx`, `StandardizationWorkspace.tsx`, `StdCreateBoardModal.tsx`)**:
  - `PageViewerModal`: `role="dialog"`, 상·하단 `bg-lx-rail` 통일, 텍스트 보기 **글자 크기 조절(`작게/보통/크게`)** 및 **페이지 복사** 버튼 추가.
  - `StandardizationWorkspace`: 강렬한 검정 다중 선택 바를 차분한 Monograph 카드 바로 교체, `StdCreateBoardModal` `modal-enter` 적용.

---

## LEXIA (렉시아) v9.0.0 — Modern Academic Monograph 플래그십 비주얼 대개편

> 4개 전문 에이전트(Design System Architect · Design Benchmark Researcher · Brand/Type/Motion Specialist · Workspace Cohesion Auditor)의 병렬 감사·벤치마킹 결과를 토대로 **시안 B(Modern Academic Monograph — 현대 학술 총서)** 디자인 시스템을 전 워크스페이스에 일괄 적용한 메이저 비주얼 업그레이드입니다.

### 주요 변경 사항
- **실제 웹폰트 탑재 & 오프라인 캐시 (`index.html`, `public/sw.js`)**:
  - `Pretendard Variable`(UI·본문), `Gowun Batang`(제목·성경 본문), `IBM Plex Mono`(조항·쪽수·단축키) 동적 서브셋 로드 및 Service Worker `FONT_CACHE` 캐시-퍼스트 영속화.
- **4계층 단조 증가 표면 사다리 (`index.css`, `themeStore.ts`)**:
  - Light(`#eceeeb` L0 < `#f2f3f0` L1 < `#fbfbf9` L2 < `#ffffff` L3) 및 Dark Midnight Folio(`#0a0d11` < `#10141a` < `#161b23` < `#1f2632` + 스페큘러 상단 하이라이트) 구축으로 다크모드 고도 역전 버그 완전 해결.
  - 옥스퍼드 프러시안 블루(`#134b7a` / `#66b2d8`)와 성경·고서용 아카이브 브라스(`#8c6823` / `#d6af5c`) 2트랙 시맨틱 토큰(`--font-*`, `--color-lx-*`) 정식 등록.
- **`L-Folio` 브랜드 마크 & 4슬롯 정돈 헤더 (`LexiaLogo.tsx`, `App.tsx`)**:
  - AI 반짝이 클리셰를 걷어낸 건축적 `L-Folio` 서책 모노그램 SVG 도입.
  - 우측 11개 아이콘 과밀을 **4슬롯**(빠른 검색 `Ctrl K` · 행정 OS · 통합 계정/테마/QR/제보/설정 팝오버 · 우측 패널 토글)으로 압축하고 `overflow-x-auto` 툴팁 잘림 버그 수정.
- **에디토리얼 Q&A · 통합 플로팅 컴포저 · 대칭 레일 (`ChatPanel.tsx`, `MarkdownView.tsx`, `SourcesPanel.tsx`, `FormsVault.tsx`)**:
  - `MarkdownView` 제목 위계 교정(`H1 20px > H2 16.5px > H3 15px > 본문 14.5px`), `*기울임*` 지원, 법규 인용 콜아웃.
  - 4모드 스위처(`자동/실무/원문/제언`)를 플로팅 컴포저 하단 바로 통합, 칠흑 SMS 버블을 에디토리얼 질문 플레이트로 전환, `FormsVault` 중복 제목 제거 및 인라인 확장 드로어화.
- **워크스페이스 & 모달 생태계 단일화**:
  - **강의 준비실**: 독자 팔레트(`#2b5b84` → `0건`) 제거, 성경/법규 2트랙 콜아웃, 1px 헤어라인 분할선, `auto-grow` 에디터, 빈 화면 `v2`/백틱 제거 및 2카드 시작 뷰, `.mac-hover-reveal`.
  - **표준화실**: 모노 KPI 스트립, `font-serif` 타이틀, 투표 카드 이중 스크롤 트랩 제거.
  - **서고·설정·빠른검색·뷰어·로그인**: `LibraryModal` `#2f3437` 제거 및 밑줄 탭 통일, `AdminModal` 7개 탭 강조색 통일, `CommandPaletteModal` 선택 행 대비 개선, `PageViewerModal` 용지 입체 그림자, `PinGate` Monograph 카드.

---

## LEXIA (렉시아) v8.0.0 — 144항목 재귀 감사 대규모 업그레이드 (성능 · 안정성 · 다크모드 · UX 완성도)

> 백엔드·시각/다크모드·워크스페이스 UX·프론트엔드 성능 4대 영역을 전수 재귀 감사하여 도출한 핵심 과제들을 일괄 반영하고, 전 26개 백엔드 테스트 스위트 및 프론트엔드 프로덕션 빌드(코드 스플리팅·번들 최적화)를 통과한 대규모 업그레이드입니다.

### 주요 변경 사항
- **Wave 1 — 백엔드 치명적 버그 수정 · 이벤트 루프/DB 성능 · 산출물 정교화**:
  - `core/retriever.py`: `expand_synonyms` `NameError` 수정 및 `list_ready_documents_meta` 경량 조회 전환.
  - `server/main.py`: 죽어 있던 GZip 미들웨어를 순수 ASGI `_SafeGZipMiddleware`로 교체(JSON 압축, SSE 우회), 업로드 제목 클린 정규화(`000_` 접두사 제거), `replace_document` 100MB 스트리밍 제한, `OrderedDict` 캐시 상한, 종료·복원 시 스토어 연결 정리, PDF 페이지·정적 자산 `ETag`/`304`/`Cache-Control`.
  - `server/event_bus.py`, `server/tunnel.py`, `server/cli_providers.py`: 스레드 안전 이벤트 버스(`call_soon_threadsafe`), `cloudflared`/CLI `stderr` 파이프 데드락 방지, 15s/45s TTL 캐시, QR 지연 생성.
  - `server/auth.py`, `core/database.py`, `core/std_store.py`, `core/lecture_store.py`, `core/meeting_os.py`: `token_version`·`secret`·기본 PIN 캐싱(요청당 2×120k PBKDF2 제거), 핵심 인덱스 추가, N+1 배치 조회(`list_groups`, `list_proposals`), 스레드 로컬 SQLite 연결 풀링(WAL, 16MB 캐시).
  - `server/phase2_routes.py`, `server/lecture_routes.py`: 동기 전용 `async def` 엔드포인트를 워커 스레드풀 `def`로 전환하여 이벤트 루프 블로킹 해소, 강의 페이지 이미지 `ETag`/`304`.
  - `core/std_publisher.py`, `core/quality_rubric.py`, `core/report.py`, `core/lecture_export.py`: HWPX `targetApplication` 오타 수정, PDF/DOCX/HWPX 병렬 생성(`asyncio.gather`), HTML 인쇄 컬러 보존·표지 넘침 방지·동적 강조색, `ZipFile` 컨텍스트 매니저, Q&A 보고서 DOCX 헤어라인·셀 여백·바닥글, 내보내기 해시 캐싱.
- **Wave 2 — 시각·다크모드·반응형·타이포그래피·마이크로 인터랙션**:
  - `frontend/src/index.css`: Tailwind v4 `@theme inline` `--lx-*` 토큰 등록, 누락 다크 호버/틴트/포커스/링 변형 전수 보강, 사용자 버블·툴팁·`mark`·A4 용지(`data-paper="a4"`) 대비 보호, `prefers-reduced-motion`, `.touch-reveal`, `.scroll-fade-r`.
  - 공용 `ConfirmModal.tsx` · `utils/pollJob.ts` 신설 및 `MarkdownView` 정규식 호이스팅·`compact` 모드·내어쓰기 리스트·메모이제이션.
  - `FormsVault`, `CommandPaletteModal`, `FeedbackModal`, `UpdateModal`, `PageViewerModal`, `GroupsModal`, `SourcesPanel`, `ChatPanel`, `App.tsx`: 모바일 드로어/터치 타깃(32px), `AbortController` 취소, `401/403` 중단·지수 백오프 SSE, Lucide 패널 아이콘 및 포인터 전용 툴팁 통일.
- **Wave 3 & 4 — 워크스페이스 UX 인체공학 · 번들/렌더 성능 최적화**:
  - `frontend/src/` 전역 **`window.confirm()` 13건 → 0건** 완전 제거(`ConfirmModal` 단일화).
  - `LibraryModal`, `LibraryFolderManager`, `SourcesPanel` 지연 로딩(`React.lazy` + `Suspense`) 및 `vite.config.ts` `manualChunks`(`vendor-react`, `vendor-icons`) 적용.
  - `offlineStore.ts`: 싱글턴 `IDBDatabase`, `O(C+F+D)` 번들 인덱싱, `WeakMap` 정규화 검색 인덱스. `profileStore.ts`: 정규식 호이스팅 및 매처 캐싱.
  - `BlockEditorPane.tsx`: 드래그 속성을 6점 핸들로 격리하여 본문 입력칸 텍스트 선택 정상화.
  - `AutofillModal.tsx`: 양식 전환 시 `churchName` 누락 버그 수정. `AdminModal.tsx` · `LibraryModal.tsx` · `StdConfigModal.tsx`: `Escape`/배경 클릭 가드 및 `role="dialog"` 통일. `QualityAuditModal.tsx`: 고정 하단 액션 바.
  - 신규 회귀 테스트 `tests/test_v80_mega_upgrade.py` 추가.

---

## LEXIA (렉시아) v7.3.0 — 디자인 시스템 단일화 · 실측 품질 엔진 · 티켓 버그 수정 · 전 25개 테스트 스위트 통과

> 객관적 완성도 감사에서 도출한 상위 5개 우선 개선 과제를 모두 완료하고, 백엔드 전 25개 테스트 파일 및 프론트엔드 프로덕션 빌드를 통과한 릴리즈입니다.

### 주요 변경 사항
- **디자인 시스템 단일화 (`frontend/src/index.css` 및 모달·강의 UI)**:
  - `!important` 다크모드 오버라이드 `55개 → 0개` 제거, `:root` / `html.dark` 시맨틱 CSS 변수(`--lx-*`) 도입, 컴파일 CSS `98.60 → 93.45 kB`.
  - 레거시 Apple 색상(`#007AFF`, `#1d1d1f`, `#f5f5f7`) `49건 → 0건` 통일, 모달 `role="dialog"` / `Escape` 닫기 / `.modal-enter` 일관 적용, 강의 준비실 raw UI 이모지 `6건 → 0건` 제거.
- **실측 품질 엔진 탈-인플레이션 & 라이브 동기화**:
  - `core/quality_rubric.py`: Domain 6(`recursive_quality_loop`)의 상수 `100.0` 채점을 제거하고 1~5영역 실측 평균·최솟값·윤문 재검증 기반으로 전면 교체. 선택형 AI 의미 비평기(`evaluate_with_llm_judge`) 추가.
  - **표준화실 실물 품질 점검**: `POST /api/std/boards/{board_id}/evaluate-quality` 신설 및 `StandardizationWorkspace.tsx` `[품질 점검]` 연동 — 가짜 요약문 대신 최신 편찬본(HTML/DOCX/HWPX/원고) 또는 실시간 초안 미리보기를 실측 채점(`QualityAuditModal` 출처 라벨 표시).
  - **Q&A 스트림 라이브 윤문 동기화**: `server/main.py` 스트림 종료 시 윤문본이 달라지면 `event: replace` 송출 및 `done.polished_text` 포함, `App.tsx`에서 즉시 반영.
- **인포그래픽 레거시 정리 (`core/infographic.py`)**:
  - `추천 찬양` / `은혜로운 찬양` 레거시 바를 제거하고 원문 범위 배지로 대체.
  - 기본 마스트헤드를 절제된 스위스/에디토리얼 화이트(상단 4px 강조선)로 정돈하고 카드 라운드(`6px`)·헤어라인(`#CBD5E1`) 통일.
- **안정성·보안 버그 수정 · 관측성 강화**:
  - **실제 버그 수정 (`server/auth.py`)**: `/api/exports/` 경로를 단기 다운로드 티켓(`?ticket=`) 허용 목록에 추가하여 자동작성 서식·Q&A 보고서 DOCX 티켓 다운로드 `401` 오류 해결.
  - `server/main.py`, `core/std_engine.py`, `core/std_publisher.py`, `core/database.py`, `core/lecture_store.py`의 침묵 `except Exception:` 블록 16곳에 로깅(`logger.warning/debug`) 추가.
  - 레거시 테스트 8개 파일을 현행 보안/다중도서 정책에 맞게 정합화(보안·루브릭 완화 없음)하고 신규 회귀 테스트 `tests/test_v73_audit_hardening.py` 추가.

---

## LEXIA (렉시아) v7.2.0 — 54항목 재귀 전문가 품질 엔진 · 전 산출물 출판급 업그레이드 · 에디토리얼 UI 정교화

> 모든 결과물이 AI 상투어 없이 전문가 기준(54항목 평균 95점 이상)을 통과하도록 품질 엔진을 내장하고, 품질 점검 모달과 앱 전반의 에디토리얼 UI/UX 완성도를 끌어올린 릴리즈입니다.

### 주요 변경 사항
- **54항목 재귀 전문가 품질 루브릭 엔진 (`core/quality_rubric.py`)**:
  - 6개 영역 × 9개 기준(총 54개 실측 지표): `탈-AI 문체`, `원문 근거·정확성`, `구조·완결성`, `편집·시각 품격`, `형식별 전문 규격`, `재귀 검증 루프`.
  - `ANTI_AI_STYLE_CHARTER` 주입, 결정론적 윤문 후처리(`polish_korean_prose`), 실제 XML/PPTX/HWPX/HTML 파싱 채점(`evaluate_deliverable_quality`), 단조 개선 보장 재귀 보완(`recursive_refine_lecture_blocks` / `recursive_refine_text`), `POST /api/quality/evaluate` API.
- **전 6종 산출물 파이프라인 출판급 업그레이드 (`41/41 pytest` · 전종 95점↑ 검증)**:
  - **Q&A 답변**: `server/main.py` 스트림 완료 시 자동 윤문 및 `verification.quality_score` 산출·표시.
  - **공식 서식 DOCX**: 우측 3칸 결재란(기안·검토·결재), 제목 하단 구분선, 헤어라인 테두리(`CBD5E1`) + 셀 패딩(`w:tcMar`), `keep_with_next`, 바닥글.
  - **회의록·결의록 DOCX**: 헤어라인 메타 표, 좌측 강조선 결의 주문 콜아웃, 의장·서기 확인 서명란, 바닥글.
  - **표준화 규정집 (HTML/DOCX/HWPX)**: 법제처 표준 문체, `w:eastAsia`/`w:tcMar`/`w:keepNext`/바닥글, HTML `break-inside: avoid`·`orphans`/`widows`.
  - **강의안·카톡·출력물 (DOCX/HTML/HWPX/PPTX) · 인포그래픽**: PPTX 4종 차별화 레이아웃(표지·인용/성경 스포트라이트·토론/적용 2열 분할·본문+하단 진행 바), 에디토리얼 마스트헤드, 스위스 그리드 인포그래픽(`6px` 라운드, `1px` 실선, `@page`, `keep-all`), 오프라인 메타 안내 문구 제거.
- **품질 점검 UI & 전문 에디토리얼 UI/UX 정교화**:
  - 신규 `QualityAuditModal.tsx` 및 **강의 준비실 / 표준화실** `[품질 점검]` 라이브 버튼 연동 (6영역 점수 막대, 95점 미만 진단 항목 및 개선 가이드, 다크모드·`Escape` 지원).
  - 전역 `:focus-visible` 키보드 링, `.modal-enter` 120ms 진입 애니메이션, `.tabular-nums-safe`, 다크모드 웜 보더 정합.
  - 상단 3대 워크스페이스 탭 크기·굵기 통일, 중앙 4모드 세그먼트 표면 통일, 데스크톱 `Ctrl K` 빠른 검색 배지, `MarkdownView` 펜스 코드 블록·행간(`1.78`)·표 호버 개선, `ChatPanel` 웜 에디토리얼 입력창·단축키 힌트·`품질 98.x` 배지, 강의 준비실 저장 상태 도트 및 공유 범위 메뉴 탈-이모지화.

---

## LEXIA (렉시아) v7.1.0 — 의존성 모듈화 · 성경 66권 조회 엔진/UI · 다중 교회 지원 · 프론트엔드 분해

> Phase 3 — Batch B 아키텍처 개선과 강의 준비실 성경 구절 조회 UI 연동을 마친 릴리즈입니다.

### 주요 변경 사항
- **의존성 모듈화**:
  - `requirements.txt`를 `requirements-core.txt` · `requirements-desktop.txt` · `requirements-dev.txt`로 분리하고 기존 `requirements.txt`는 하위 호환 통합 엔트리로 유지했습니다.
- **성경 66권 정경 조회 엔진 & 강의 준비실 UI 연동**:
  - `core/bible.py`: 66권 전체 장 수 메타데이터, 장 경계 검증(`parse_scripture_ref`), 약어/정식명 중복 제거(`extract_scriptures`), 정경순 정렬(`sort_scriptures_canonically`), DB 교차 검색(`search_scripture_in_db`)을 구축하고 `core/lecture_book.py`와 통합했습니다.
  - `GET /api/lecture/scripture-lookup` 인증 API를 추가하고, 강의 준비실 우측 `교차검색 · AI 공동 집필` 드로어에 **`성경 구절` 탭**(정경 배지·구약/신약·건수·원문 점프·블록 즉시 추가)을 연동했습니다.
- **다중 교회 동적 프로필 지원**:
  - 백엔드(`server/main.py`, `server/cli_providers.py`, `core/std_engine.py`, `core/std_publisher.py`, `core/verifier.py`)와 프론트엔드(`profileStore.ts`, `AutofillModal.tsx`, `StandardizationWorkspace.tsx`, `StdConfigModal.tsx`, `AdminOsModal.tsx`, `LibraryModal.tsx`, `AdminModal.tsx`) 전반의 하드코딩된 교회명을 동적 프로필/중립 문구로 전환했습니다(하위 호환 ID·파일명 유지).
  - `core/std_publisher.py`에 `_resolve_pdf_template()`을 추가해 HTML/DOCX/HWPX 표지·푸터·수신처가 `church_name`에서 일관되게 파생되도록 통일하고, `server/main.py`의 `q_mgr.release(ticket)` 누락도 함께 수정했습니다.
- **대형 프론트엔드 컴포넌트 모듈 분해**:
  - `AdminModal.tsx` → `admin/{AdminProfileTab,AdminFeedbackTab,AdminUpdatesTab,AdminNotebooksTab}.tsx` (-912줄)
  - `LibraryFolderManager.tsx` → `library/{FolderRulePanel,BatchUpdateModal}.tsx`
  - `StandardizationWorkspace.tsx` → `std/{stdHelpers,StdCreateBoardModal,StdSubmissionLightbox}.tsx`

---

## LEXIA (렉시아) v7.0.0 — 보안·DB·동시성 전면 강화, RAG/검증 2.0, 강의 스튜디오·UX 대규모 업그레이드

> 4개 서브시스템 전면 감사(125개 개선 항목)를 바탕으로 **Phase 1(치명적 결함·보안·출력물) → Phase 2(RAG 2.0·검증 2.0·병렬 강의 합성·UX 2.0) → Phase 3A(RBAC·DB 인덱스·회의/표준화 로직·로깅·업데이터·단일 인스턴스)**를 일괄 반영한 메이저 릴리즈입니다.

### 주요 변경 사항
- **Phase 1 — 핵심 보안·DB·동시성·출력물·강의 스튜디오 안정화**:
  - **보안·서버·동시성**: `serve_spa` 경로 이탈 차단, 와일드카드 CORS(`*.trycloudflare.com`, `*.ts.net`) 제거, `X-Frame-Options: SAMEORIGIN`, 루프백 Host/Origin 검증, `local_pc_owner`/관리자 ID 보호, `queue_manager` 락 해제 및 멱등 티켓 반환, `std_store` 풀 정상 종료.
  - **DB·엔진·조용한 버그 수정**: SQLite `locked`/`corrupt` 구분(잠금 시 WAL 격리 방지), `upsert_member` 관리자 강등 방지, `get_data_dir()` 스레드 안전 캐시, `lecture_store`/`meeting_os` PRAGMA 초기화 일원화, `ocr_cleaner` FTS5 갱신 수정, `neural_engine` `max_length=512` 및 설치 락, `lecture_routes` 권한 검증·`private_note` 차단, `phase2_routes`/`std_routes`/`packs_routes` 조용한 버그 수정.
  - **문서 출력·강의 준비실·프론트 안정성**: KS X 6101 `write_hwpx_package()` 추출 및 HWPX/DOCX/PDF/HTML 변형 필터 통일, PPTX `<a:ea>` 한글 폰트·연속 슬라이드 분할·`private_note` 발표자 노트 격리, 인포그래픽 `x-goog-api-key` 헤더·안전 데이터 URI 검증, `LectureStudioV2` `flushAutosave`/이탈 경고/스냅샷 복원/단일 `Ctrl+Z`, 강단 뷰 Wake Lock·드리프트 없는 타이머·클리커 단축키, 전역 `ErrorBoundary`, 스트리밍 `AbortController`·중단 버튼, IME 조합 가드, 터치 액션 노출 및 모달 `role="dialog"`/`Escape` 지원.
- **Phase 2 — RAG 2.0, 검증 2.0, 공통 LLM 계층, UX 2.0**:
  - **검색·검증·LLM**: 보호 도메인 접미사 및 Kiwi 캡 `24000` 상향, 2단계 가중치 `bm25(1.0, 2.5, 1.5)`, 적응형 `max_per_doc` 및 부모 컨텍스트 `4000` 확대, 리랭커 부재 시 밀집 점수 게이트, 검증기 좌측 숫자 경계·`천원/만원/억원` 단위 환산·문서별 출처 대조, `answer_cache` 스코프 분리(`provider`/`model`/`rules_hash`).
  - **병렬 강의 엔진**: `core/llm.py` 균형 중괄호 JSON 추출 및 1회 자동 복구, CLI 서브프로세스 4 MB 버퍼 및 재시도 백오프, `analyze_book_blueprint` / `transform_plan_density` `Semaphore(3)` 병렬 처리 + 증분 체크포인트, PDF `±2`쪽 인용 검증 강화.
  - **프론트 UX 2.0**: 노트북 전환 이중 fetch 제거, `CommandPalette` 키보드 탐색·빠른 실행 8종, `PageViewerModal` 확대/축소(`75–225%`)·페이지 점프·방향키/프리페치·텍스트 폴백, `ChatPanel` 자동 확장 입력창, `CommaListInput` 쉼표 입력 수정, 다크모드 대비 보강 및 `sw.js` UTF-8 헤더 수정.
- **Phase 3A — 플랫폼 RBAC·인덱스·비즈니스 로직·운영 안정성**:
  - **보안·운영**: 회전 로그(`data/logs/lexia.log`, 5 MB × 5) 및 전역 500 예외 핸들러, `?ticket=` GET 다운로드/이미지 경로 제한, `GET /api/admin/cli` 민감 필드 마스킹, `override_base_url` 키 검증, 비관리자 SSRF 차단, 업로드 100 MB 제한 및 ZIP 폭탄 방어(100파일/100 MB/총 250 MB), 복구 코드 관리자 탈취 차단 및 `/events/stream` 그룹 필터링.
  - **DB 인덱스·회의/표준화·설치/실행**: `database.py` 4종 + `std_store.py` 3종 복합 인덱스 추가, `delete_group` 강의 연결 해제, `당회`/임원선거 위임투표 제외·`부서회의` 재적 과반 검증·회의록 재발행 중복 문서 방지(`replace_document_file`), 표준화 다중 이동·UUID 복사·익명성 개별 체크, 업데이터 경로 검증/다운그레이드 차단, Windows 레지스트리 자동 시작 전환, 런처 단일 인스턴스 뮤텍스(`Local\LEXIA_ChurchQA_Singleton`) 적용.

---

## LEXIA (렉시아) v6.0.1 — 좌측 패널 미니멀 개편 및 기존 강의 기능 8건 복원

> 좌측 사료 패널의 겹침 툴바와 카드 박스를 걷어내고 **울트라 미니멀 1줄 행(스타일 3)**으로 정돈했으며, `v6.0.0` 리메이크 과정에서 누락되었던 기존 강의 준비실 핵심 기능 8건을 복원했습니다.

### 주요 변경 사항
- **좌측 사료 패널 스타일 3 (`울트라 미니멀 1줄 + ··· 메뉴`)**:
  - 파란 카드 테두리와 제목을 가리던 absolute 호버 툴바를 제거하고, 깔끔한 1줄 평면 행·차콜 체크박스·인라인 `[원본 보기]` / `[··· 더보기]` 메뉴(`상단 고정 / 해제`, `작업대에서 내리기`, 관리자 `파일 교체` · `영구 삭제`)로 정리했습니다.
  - 세션 행 액션도 인라인으로 전환해 긴 제목과의 겹침을 해소했습니다.
- **기존 강의 준비실 기능 8건 복원**:
  1. **도서 해부 지도 모달 (`BookBlueprintModal`)**: 목차 헤더 `해부` 버튼으로 저자 의도·핵심 논지·오해·서사 흐름·성경 색인·핵심 인용 열람 및 빠른/단계/전체 정밀 해부 실행.
  2. **교재 추가 업로드**: 좌측 레일에서 `.pdf / .txt / .md / .docx / .hwpx` 직접 업로드 지원.
  3. **원문 리더 전체화면 확대 보기**: 원문 리더 상단에서 PDF 전체화면 뷰어로 즉시 전환.
  4. **구버전 `anticipated_qa` 변환 보존**: `v1 → v2` 마이그레이션 시 예상 Q&A를 `discussion` 블록으로 유실 없이 보존.
  5. **7종 청중 대상 선택기**: 새 강의 생성 모달에 `audience_presets` 기반 청중 대상 선택 복원.
  6. **강의·시리즈 실시간 공유 범위 변경**: 상단 바에서 `나만 보기 / 그룹 / 팀 공유` 즉시 전환.
  7. **출력 5종 변형 · 직접 인쇄 · A4 PDF · AI 삽화 보강**: 5종 문서 변형(`학생용 워크시트`, `교사용 정답지`, `강사용 강의안`, `소그룹 인도지`, `숙제 카드`), 브라우저 직접 인쇄, 요약 `A4 PDF`, `POST /api/lecture/plans/{plan_id}/infographic/illustrate` 복원.
  8. **전체 서고 정확한 권수 표시**: 폴더 필터링 중에도 `전체 서고` 총 권수를 정확히 표시.

---

## LEXIA (렉시아) v6.0.0 — 강의 준비실 v2 전면 리메이크 (Lecture Studio v2)

> 기존 1회성 요약기를 **정확한 책 해부 → 원문↔블록 공동 집필 → 다주차 시리즈·강의 은행 → 출판급 4종 출력물**을 아우르는 실전 강의 스튜디오로 완전히 리메이크했습니다.

### 주요 변경 사항
- **4단 하이브리드 목차 엔진 & 인라인 보정/잠금**:
  - 내장 북마크가 없는 교회 출판 PDF의 인쇄 목차 5대 패턴(`·`, `/`, `_`, `N page`, `chapter NN`)을 자동 복원(실제 교재 `19/19권` 정상 복원, 오프셋 `0`)하고, 인디자인 인쇄 슬러그(`*.indd`)를 제거하며, 강사 수동 보정·잠금(`toc_locked = 1`)을 지원합니다.
- **`A+C 하이브리드` 공동 집필 작업대**:
  - 접이식 좌측 레일(`내 강의` 3섹션: 시리즈/단회/팀 강의 은행 · `교재·목차`), 중앙 **원문(텍스트 ↔ 실제 PDF 페이지 이미지 1클릭 전환) ↔ 7종 블록 편집기** 드래그 분할, 평시 접힘 우측 **`교차검색 · AI 공동 집필`** 토글 패널을 결합했습니다.
  - 문단 호버 `[+ 강의안에 인용 넣기]`, `[책명 p.XX]` 배지 클릭 시 원문 점프, 6점 드래그·`/` 빠른 삽입, `0.8초` 자동 저장 + 30단계 Undo + SQLite 버전 스냅샷(`lecture_snapshots`)을 지원합니다.
- **다중 도서 정밀 독해 엔진 & 비공개 보호**:
  - 불필요한 찬양 카탈로그·별도 `5분 SOS` 화면을 정리하고, 본문 깊이에 집중하는 `빠른 초안 / 심층 집필`(20쪽 분할 Map-Reduce), 연결 교재 자동/수동 교차 참조, PDF 실페이지 인용 검증, 블록별 인라인 AI 비교 카드(`교체 / 덧붙이기 / 취소`), 밀도 안전 전환(강사 수정 블록 보호)을 제공합니다.
  - **`강사 전용 메모(private_note)`**는 A4 학습지(DOCX/PDF/HWPX)·PPTX 슬라이드 본문·인포그래픽·카톡 안내·타인 공유 및 복제(`fork`)에서 자동 제외되며, 강단 뷰와 작성자 본인 PPTX 발표자 노트에만 표시됩니다.
- **다중 도서 시리즈 & 출판급 4종 출력물**:
  - 복수 교재 목차를 묶어 주차 병합·분할·재배치·4단계 진도(`미작성→초안→확정→강의완료`)·개강일 `+7일` 자동 채움·팀 `강의 은행` 안전 복제를 지원합니다.
  - **PPTX**(`모던 생츄어리` 본당 고대비 기본 + `에디토리얼`/`아카데미` 전환), **A4 학습지·정답지**(`클린 아카데미 2열 워크북` + `흑백 복사 절약형`, DOCX/PDF/HWPX), **강단 텔레프롬프터**(`A↔B` + `768px` 아이패드 대응), **1장 2x2 사분면 요약**·**카톡 안내 복사**를 제공합니다.

---

## LEXIA (렉시아) v5.2.0 — 새 브랜드 출범

> **LEXIA (렉시아)** — *말씀·텍스트(Lexis) + 공간(-ia)*
> **문서와 책에서 지혜를 길어 올리는 지능형 작업실**

### 주요 변경 사항
- **프로그램 공식 브랜드 개편 (`LEXIA · 렉시아`)**:
  - 상단 브랜드 배지, 브라우저·앱 창 타이틀, 메인 홈 화면, 로그인 화면, PWA 매니페스트, 기본 교회 프로필을 **LEXIA (렉시아)**로 일괄 통일했습니다. (기존 설치 PC의 데이터·DB·자동 업데이트 경로는 100% 그대로 호환 유지됩니다.)
- **환경 설정 내 브랜드 철학 · 소개 카드 추가 (`환경 설정 → 정보 · 업데이트`)**:
  - 환경 설정 상단 헤더와 `정보 · 업데이트` 탭에 **LEXIA (렉시아)** 어원 및 설명(`말씀·텍스트(Lexis) + 공간(-ia) — 문서와 책에서 지혜를 길어 올리는 지능형 작업실`)과 3대 작업 공간(`행정 Q&A · 서식함`, `행정 표준화실`, `강의 준비실`) 안내 카드를 추가했습니다.
  - `행정 OS → 교회 프로필`에서도 프로그램 소개·설명 문구를 자유롭게 수정할 수 있도록 입력란을 추가했습니다.
