from __future__ import annotations

"""
Build and publish code-locked encrypted PDF packs (.qapack + pdf-catalog.json) to a server or GitHub Release.

Usage:
  # 1) Build & publish all 4 official Mokpo Sarang Church books to GitHub Release `pdf-packs`:
  python scripts/publish_pdf_packs.py --publish-github

  # 2) Add a brand-new 5th PDF anytime (no installer rebuild needed!):
  python scripts/publish_pdf_packs.py --add-pdf "path/to/new_manual.pdf" --pack-id a5 --code "a5-목포사랑의교회-새규정2026" --title "2026 새 행정 매뉴얼" --publish-github
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.config import DEFAULT_PACK_RELEASE_TAG, DEFAULT_UPDATE_REPO, get_data_dir, get_packs_dir
from core.database import Database
from server.pdf_packs import (
    DEFAULT_CHURCH_PACKS,
    create_encrypted_pack_from_pdf,
    export_document_to_encrypted_pack,
)


def _load_pack_codes(codes_file: str = "") -> dict[str, str]:
    """Load private unlock codes from gitignored local JSON file or PACK_CODE_<ID> env vars."""
    codes: dict[str, str] = {}
    candidate = Path(codes_file).resolve() if codes_file else (get_data_dir() / "pdf_pack_codes.local.json")
    if candidate.exists():
        raw = json.loads(candidate.read_text(encoding="utf-8-sig"))
        if isinstance(raw, dict):
            for k, v in raw.items():
                if str(v or "").strip():
                    codes[str(k).strip().lower()] = str(v).strip()
    for spec in DEFAULT_CHURCH_PACKS:
        pid = spec["pack_id"].lower()
        env_val = os.getenv(f"PACK_CODE_{pid.upper()}", "").strip()
        if env_val:
            codes[pid] = env_val
    return codes


def publish_packs_to_github(packs_dir: Path, repo: str = DEFAULT_UPDATE_REPO, tag: str = DEFAULT_PACK_RELEASE_TAG) -> None:
    gh = shutil.which("gh")
    if not gh:
        raise FileNotFoundError("GitHub CLI (gh) 가 설치되어 있지 않습니다.")

    files = [packs_dir / "pdf-catalog.json"] + sorted(packs_dir.glob("*.qapack"))
    files = [f for f in files if f.exists()]
    if not files:
        raise RuntimeError(f"발행할 팩 파일이 없습니다: {packs_dir}")

    notes = (
        "### 목포사랑의교회 행정Q&A — 코드 잠금 암호화 PDF 자료 팩 서버\n\n"
        "- 이 릴리즈의 `.qapack` 파일들은 각 문서의 전용 코드(`a1-...`, `a2-...`, `a3-...`, `a4-...`)로 "
        "PBKDF2-HMAC-SHA256 + SHAKE256-CTR + HMAC-SHA256 암호화되어 있습니다.\n"
        "- 정확한 코드 없이는 복호화할 수 없으며, 앱 설치 시 또는 `[자료 라이브러리 → 서버 자료 코드 다운로드]`에서 "
        "원하는 자료만 선택해 코드를 입력해 안전하게 내려받을 수 있습니다.\n"
    )
    notes_file = ROOT / "build" / "pdf_packs_release_notes.md"
    notes_file.parent.mkdir(parents=True, exist_ok=True)
    notes_file.write_text(notes, encoding="utf-8")

    check = subprocess.run([gh, "release", "view", tag, "--repo", repo], capture_output=True, text=True)
    if check.returncode == 0:
        print(f"[pdf-packs] Updating GitHub Release {tag} on {repo}...", flush=True)
        subprocess.run(
            [gh, "release", "edit", tag, "--repo", repo, "--title", "암호화 PDF 자료 팩 서버 (pdf-packs)", "--notes-file", str(notes_file)],
            check=True,
        )
        subprocess.run(
            [gh, "release", "upload", tag, "--repo", repo, "--clobber", *[str(f) for f in files]],
            check=True,
        )
    else:
        print(f"[pdf-packs] Creating GitHub Release {tag} on {repo}...", flush=True)
        subprocess.run(
            [
                gh,
                "release",
                "create",
                tag,
                "--repo",
                repo,
                "--title",
                "암호화 PDF 자료 팩 서버 (pdf-packs)",
                "--notes-file",
                str(notes_file),
                "--prerelease",
                *[str(f) for f in files],
            ],
            check=True,
        )
    print(f"[pdf-packs] Published {len(files)} assets to https://github.com/{repo}/releases/tag/{tag}", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="Build & publish code-locked encrypted PDF packs")
    parser.add_argument("--repo", default=DEFAULT_UPDATE_REPO)
    parser.add_argument("--tag", default=DEFAULT_PACK_RELEASE_TAG)
    parser.add_argument("--out-dir", default="")
    parser.add_argument("--base-url", default="", help="Override public download base URL")
    parser.add_argument("--add-pdf", default="", help="Optional single new PDF file to pack & add")
    parser.add_argument("--pack-id", default="", help="Pack ID for --add-pdf (e.g., a5)")
    parser.add_argument("--code", default="", help="Unlock code for --add-pdf (e.g., a5-목포사랑의교회-새규정)")
    parser.add_argument("--title", default="", help="Display title for --add-pdf")
    parser.add_argument("--category", default="일반 자료")
    parser.add_argument("--priority", type=int, default=60)
    parser.add_argument("--description", default="")
    parser.add_argument("--codes-file", default="", help="Path to local JSON mapping {a1: code1, ...}")
    parser.add_argument("--publish-github", action="store_true")
    args = parser.parse_args()

    out_dir = Path(args.out_dir).resolve() if args.out_dir else get_packs_dir()
    base_url = (
        args.base_url.strip()
        or f"https://github.com/{args.repo}/releases/download/{args.tag}"
    )

    if args.add_pdf:
        if not args.pack_id or not args.code:
            raise SystemExit("--add-pdf 사용 시 --pack-id 와 --code 를 함께 입력해야 합니다.")
        entry = create_encrypted_pack_from_pdf(
            Path(args.add_pdf).resolve(),
            pack_id=args.pack_id,
            code=args.code,
            title=args.title,
            category=args.category,
            priority=args.priority,
            description=args.description,
            out_dir=out_dir,
            download_base_url=base_url,
        )
        print(
            f"[pdf-packs] Built {entry['filename']} ({entry['size_bytes'] / (1024*1024):.2f} MB) "
            f"| code={args.code} | title={entry['title']}",
            flush=True,
        )
    else:
        codes_map = _load_pack_codes(args.codes_file)
        db = Database()
        docs = db.list_documents("mokpo-sarang-church")
        for spec in DEFAULT_CHURCH_PACKS:
            pid = spec["pack_id"].lower()
            code = codes_map.get(pid, "").strip()
            if not code:
                raise SystemExit(
                    f"[ERROR] '{pid}' 의 암호화 코드가 없습니다. "
                    f"data/pdf_pack_codes.local.json 또는 PACK_CODE_{pid.upper()} 환경변수를 설정해 주세요."
                )
            matched = next((d for d in docs if spec["match_title"] in d["title"]), None)
            if not matched:
                print(f"[WARN] Skipping {spec['pack_id']} (not found in DB): {spec['match_title']}", flush=True)
                continue
            entry = export_document_to_encrypted_pack(
                db,
                doc_id=matched["id"],
                pack_id=spec["pack_id"],
                code=code,
                title=spec["title"],
                category=spec["category"],
                priority=spec["priority"],
                description=spec["description"],
                out_dir=out_dir,
                download_base_url=base_url,
                optimize_scanned=True,
            )
            print(
                f"[pdf-packs] Built {entry['filename']} ({entry['size_bytes'] / (1024*1024):.2f} MB, "
                f"{entry['page_count']}p, forms={entry['form_count']}) | pack_id={pid}",
                flush=True,
            )

    if args.publish_github:
        publish_packs_to_github(out_dir, repo=args.repo, tag=args.tag)


if __name__ == "__main__":
    main()
