"""Milestone 5 (M5) Frontend Static Guard & Contract Tests."""
from __future__ import annotations

import pathlib
import re

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
FRONTEND_SRC = REPO_ROOT / "frontend" / "src"

KOREAN_RE = re.compile(r"[\uac00-\ud7a3]")
SUB_11PX_RE = re.compile(
    r"text-\[(?:[0-9]|10)(?:\.[0-9]+)?px\]|font-size:\s*(?:[0-9]|10)(?:\.[0-9]+)?px"
)
TEXT_11PX_RE = re.compile(r"text-\[11px\]")


def _iter_src_files(exts: tuple[str, ...] = (".ts", ".tsx", ".css")) -> list[pathlib.Path]:
    return sorted(
        p for p in FRONTEND_SRC.rglob("*") if p.is_file() and p.suffix in exts
    )


def test_zero_important_and_zero_native_dialogs() -> None:
    important_hits: list[str] = []
    dialog_hits: list[str] = []
    for p in _iter_src_files():
        txt = p.read_text(encoding="utf-8")
        if "!important" in txt:
            important_hits.append(str(p.relative_to(REPO_ROOT)))
        if re.search(r"window\.(confirm|alert)\(", txt):
            dialog_hits.append(str(p.relative_to(REPO_ROOT)))

    assert important_hits == [], f"Found forbidden !important in: {important_hits}"
    assert dialog_hits == [], f"Found forbidden window.confirm/alert in: {dialog_hits}"


def test_typography_minimum_sizes_and_korean_11_5px_floor() -> None:
    sub11_hits: list[str] = []
    kor_11px_hits: list[str] = []

    for p in _iter_src_files():
        for lineno, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
            if SUB_11PX_RE.search(line):
                sub11_hits.append(f"{p.relative_to(REPO_ROOT)}:{lineno}: {line.strip()}")
            if TEXT_11PX_RE.search(line) and KOREAN_RE.search(line):
                kor_11px_hits.append(f"{p.relative_to(REPO_ROOT)}:{lineno}: {line.strip()}")

    assert sub11_hits == [], f"Sub-11px classes found: {sub11_hits[:10]}"
    assert kor_11px_hits == [], f"text-[11px] used with Korean text: {kor_11px_hits[:10]}"


def test_a11y_focus_ring_live_region_and_print_rules() -> None:
    bare_outline_hits: list[str] = []
    aria_live_count = 0

    for p in _iter_src_files((".ts", ".tsx")):
        txt = p.read_text(encoding="utf-8")
        if re.search(r"\boutline-none\b", txt):
            bare_outline_hits.append(str(p.relative_to(REPO_ROOT)))
        aria_live_count += txt.count("aria-live")

    assert bare_outline_hits == [], f"Bare outline-none found in TSX/TS: {bare_outline_hits}"
    assert aria_live_count >= 1, "Global aria-live region missing"

    css = (FRONTEND_SRC / "index.css").read_text(encoding="utf-8")
    assert "@media print" in css
    assert "prefers-reduced-motion: reduce" in css
    assert ".animate-spin" in css
    assert ".lx-focus-ring" in css
    assert '[data-paper="a4"]' in css
    # Ensure dark-mode bridge guards A4 papers even on .bg-[#ecece9] and .text-white
    assert re.search(r"\.bg-\\\[\\#ecece9\\\][^{]*:not\(\[data-paper=\"a4\"\]", css)
    assert re.search(r"\.text-white:not\(\[data-paper=\"a4\"\]", css)


def test_four_oklch_themes_and_codex_graphics() -> None:
    css = (FRONTEND_SRC / "index.css").read_text(encoding="utf-8")
    theme_store = (FRONTEND_SRC / "themeStore.ts").read_text(encoding="utf-8")

    for theme_id in ("ivory", "midnight", "parchment", "high-contrast"):
        assert f'[data-theme="{theme_id}"]' in css, f"Missing CSS theme block: {theme_id}"
        assert f"'{theme_id}'" in theme_store, f"Missing ThemeId in themeStore.ts: {theme_id}"
    assert "oklch(" in css

    codex = (FRONTEND_SRC / "components" / "ui" / "CodexGraphics.tsx").read_text(encoding="utf-8")
    svg_exports = re.findall(r"export const (Codex\w+)", codex)
    assert len(svg_exports) >= 12, f"Expected >= 12 Codex SVG components, got {len(svg_exports)}"


def test_p0_05_no_localstorage_token_and_offline_purge() -> None:
    api_ts = (FRONTEND_SRC / "api.ts").read_text(encoding="utf-8")
    offline_ts = (FRONTEND_SRC / "offlineStore.ts").read_text(encoding="utf-8")

    assert "localStorage.getItem('church_search_auth_token')" not in api_ts
    assert "localStorage.setItem('church_search_auth_token'" not in api_ts
    assert "localStorage.getItem(TOKEN_STORAGE_KEY)" not in api_ts
    assert "localStorage.setItem(TOKEN_STORAGE_KEY" not in api_ts

    assert "purgeAllOfflineData" in api_ts
    assert "X-Lexia-Wipe-Offline" in api_ts
    assert "res.status === 401" in api_ts

    assert "export async function purgeAllOfflineData" in offline_ts
    assert "indexedDB.deleteDatabase(DB_NAME)" in offline_ts
    assert "caches.delete(OFFLINE_PDF_CACHE)" in offline_ts
    assert "church_search_offline_etag_" in offline_ts


def test_p0_08_p0_10_p0_11_p0_12_frontend_contracts() -> None:
    app_tsx = (FRONTEND_SRC / "App.tsx").read_text(encoding="utf-8")
    chat_tsx = (FRONTEND_SRC / "components" / "ChatPanel.tsx").read_text(encoding="utf-8")
    std_diff_tsx = (FRONTEND_SRC / "components" / "StdManuscriptEditorModal.tsx").read_text(encoding="utf-8")
    clause_diff_tsx = (FRONTEND_SRC / "components" / "std" / "ClauseDiffWorkbench.tsx").read_text(encoding="utf-8")
    std_cmp_tsx = (FRONTEND_SRC / "components" / "StdProposalCompareModal.tsx").read_text(encoding="utf-8")
    lcs_ts = (FRONTEND_SRC / "utils" / "lcsDiff.ts").read_text(encoding="utf-8")

    # P0-08: Memoized MessageRow & stabilized callbacks in App.tsx
    assert "const MessageRow = memo" in chat_tsx
    assert "onStableSend" in app_tsx
    assert "onStableOpenViewer" in app_tsx
    assert "useCallback" in app_tsx

    # P0-10: Follow-up chips start with backend trigger words
    assert "그럼 예외 사항이나 제한 조건도 정리해줘" in chat_tsx
    assert "절차는 어떻게 되며 필요 서식은 무엇인가요?" in chat_tsx
    assert "그럼 상위 규정(헌법·정관)과 비교하면 어떤가요?" in chat_tsx

    # P0-11: Honest cache badge differentiation
    assert "즉시 캐시 검증" in chat_tsx
    assert "캐시됨 · 원문 확인 권장" in chat_tsx

    # P0-12: Myers/LCS diff replaces Set() diffing
    assert "diffTokensLcs" in lcs_ts and "diffLinesLcs" in lcs_ts
    assert "diffTokensLcs" in (std_diff_tsx + clause_diff_tsx)
    assert "diffLinesLcs" in std_cmp_tsx
    assert "new Set(rLines" not in std_cmp_tsx
    assert "new Set(bTokens" not in std_diff_tsx


def test_v12_feature_uis_wired() -> None:
    assert (FRONTEND_SRC / "components" / "std" / "StdBlastRadiusModal.tsx").is_file()
    assert (FRONTEND_SRC / "components" / "lecture" / "PolicyTranspilerModal.tsx").is_file()
    assert (FRONTEND_SRC / "components" / "lecture" / "TriPillarGraphDrawer.tsx").is_file()

    lectern_tsx = (FRONTEND_SRC / "components" / "lecture" / "LecternAndExportModals.tsx").read_text(encoding="utf-8")
    assert "LecternClock = memo" in lectern_tsx
    assert "BroadcastChannel" in lectern_tsx
    assert "b.type !== 'private_note' && !b.private" in lectern_tsx

    admin_modal = (FRONTEND_SRC / "components" / "AdminModal.tsx").read_text(encoding="utf-8")
    assert "getWatchtowerStatus" in admin_modal
    assert "createQrPair" in admin_modal
    assert "exportEmergencyKit" in admin_modal

    admin_os = (FRONTEND_SRC / "components" / "AdminOsModal.tsx").read_text(encoding="utf-8")
    assert "listResolutionLedger" in admin_os

    lib_mgr = (FRONTEND_SRC / "components" / "LibraryFolderManager.tsx").read_text(encoding="utf-8")
    assert "syncTwinVault" in lib_mgr
    assert "getLibraryGraph" in lib_mgr
    assert "cv-auto" in lib_mgr


def test_d5_token_purity_viewport_and_ergonomics_guards() -> None:
    arb_hex_re = re.compile(r"(?:bg|text|border|ring|fill|stroke)-\[#[0-9a-fA-F]{3,8}")
    lx_tok_re = re.compile(r"(?:--lx-|(?:-lx-))")
    arb_cnt = 0
    lx_cnt = 0
    spin_cnt = 0
    h_screen_hits: list[str] = []

    for p in _iter_src_files((".ts", ".tsx")):
        txt = p.read_text(encoding="utf-8")
        arb_cnt += len(arb_hex_re.findall(txt))
        lx_cnt += len(lx_tok_re.findall(txt))
        spin_cnt += txt.count("animate-spin")
        if re.search(r"\b(?:min-h-screen|h-screen|max-h-screen)\b", txt):
            h_screen_hits.append(str(p.relative_to(REPO_ROOT)))

    purity = lx_cnt / max(1, lx_cnt + arb_cnt) * 100.0
    assert purity >= 85.0, f"Token purity {purity:.1f}% < 85% (lx={lx_cnt}, hex={arb_cnt})"
    assert spin_cnt <= 55, f"animate-spin count {spin_cnt} > 55"
    assert h_screen_hits == [], f"Found forbidden h-screen/min-h-screen in: {h_screen_hits}"

    css = (FRONTEND_SRC / "index.css").read_text(encoding="utf-8")
    assert "safe-area-inset-left" in css and "safe-area-inset-right" in css

    app_tsx = (FRONTEND_SRC / "App.tsx").read_text(encoding="utf-8")
    assert "startViewTransition" in app_tsx

    chat_tsx = (FRONTEND_SRC / "components" / "ChatPanel.tsx").read_text(encoding="utf-8")
    assert "exportThread" in chat_tsx and "text/markdown" in chat_tsx

    std_edit = (FRONTEND_SRC / "components" / "StdManuscriptEditorModal.tsx").read_text(encoding="utf-8")
    assert "isDirty" in std_edit and "Escape" in std_edit

    std_ws = (FRONTEND_SRC / "components" / "StandardizationWorkspace.tsx").read_text(encoding="utf-8")
    assert "ArrowDown" in std_ws and "ArrowUp" in std_ws

    series_view = (FRONTEND_SRC / "components" / "lecture" / "SeriesCurriculumView.tsx").read_text(encoding="utf-8")
    assert "isReadOnly" in series_view

    left_rail = (FRONTEND_SRC / "components" / "lecture" / "LectureLeftRail.tsx").read_text(encoding="utf-8")
    ai_drawer = (FRONTEND_SRC / "components" / "lecture" / "CrossSearchAiDrawer.tsx").read_text(encoding="utf-8")
    assert "lg:static" in left_rail
    assert "lg:static" in ai_drawer


def test_gate2_shard_b_parity_and_wcag_fixes() -> None:
    types_ts = (FRONTEND_SRC / "types.ts").read_text(encoding="utf-8")
    viewer_tsx = (FRONTEND_SRC / "components" / "PageViewerModal.tsx").read_text(encoding="utf-8")
    assert "bbox?: [number, number, number, number]" in types_ts
    assert "Array.isArray(b.bbox)" in viewer_tsx
    assert "Number.isFinite(x)" in viewer_tsx

    admin_tsx = (FRONTEND_SRC / "components" / "AdminModal.tsx").read_text(encoding="utf-8")
    assert "recovery_key" in admin_tsx
    assert "recovery_card_html" in admin_tsx
    assert "showRecoveryCardModal" in admin_tsx

    block_ed = (FRONTEND_SRC / "components" / "lecture" / "BlockEditorPane.tsx").read_text(encoding="utf-8")
    studio_tsx = (FRONTEND_SRC / "components" / "lecture" / "LectureStudioV2.tsx").read_text(encoding="utf-8")
    assert "readOnly={readOnly}" in block_ed
    assert "disabled={readOnly}" in block_ed
    assert "{!readOnly && (" in block_ed
    assert studio_tsx.count("if (isReadOnlyBankPlan) return;") >= 6

    css = (FRONTEND_SRC / "index.css").read_text(encoding="utf-8")
    assert "--lx-ink-faint: oklch(0.495 0.015 258)" in css
    assert "--lx-ink-faint: oklch(0.495 0.018 66)" in css


def test_no_sparkles_icon_anywhere_in_frontend() -> None:
    banned = re.compile(r"\b(?:Sparkles|Wand2|WandSparkles)\b|✨")
    hits: list[str] = []
    for p in _iter_src_files((".ts", ".tsx")):
        txt = p.read_text(encoding="utf-8")
        if banned.search(txt):
            hits.append(str(p.relative_to(REPO_ROOT)))
    assert hits == [], f"Forbidden sparkle/wand icon found in: {hits}"
