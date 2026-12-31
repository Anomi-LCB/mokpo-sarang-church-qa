from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import threading
import time
from collections import defaultdict
from dataclasses import dataclass
from urllib.parse import urlparse

from fastapi import HTTPException, Request, Response

from core.database import Database, now_iso

COOKIE_NAME = "church_search_session"
DEVICE_COOKIE_NAME = "lexia_device_id"
SESSION_TTL_SECONDS = 60 * 60 * 24 * 14  # 14 days
TICKET_TTL_SECONDS = 120  # Short-lived file/image download ticket
DEFAULT_MEMBER_PIN = "1234"
DEFAULT_ADMIN_PIN = "0000"


@dataclass
class AuthUser:
    role: str  # "member" | "admin"
    label: str
    owner_id: str = ""
    device_id: str = ""
    session_id: str = ""


def _hash_secret(pin: str, salt: str) -> str:
    dk = hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), salt.encode("utf-8"), 120_000)
    return f"{salt}${dk.hex()}"


def _verify_secret(pin: str, stored: str) -> bool:
    if "$" not in stored:
        return False
    salt, expected = stored.split("$", 1)
    actual = _hash_secret(pin, salt).split("$", 1)[1]
    return hmac.compare_digest(actual, expected)


class PinAuthManager:
    def __init__(self, db: Database):
        self.db = db
        self._lock = threading.Lock()
        self._failed_attempts: dict[str, list[float]] = defaultdict(list)
        self._secret_cache: bytes | None = None
        self._token_version_cache: int | None = None
        self._is_default_cache: bool | None = None
        self._ensure_defaults()

    def _invalidate_cache(self) -> None:
        with self._lock:
            self._secret_cache = None
            self._token_version_cache = None
            self._is_default_cache = None

    def _ensure_defaults(self) -> None:
        if not self.db.get_setting("auth_secret"):
            self.db.set_setting("auth_secret", secrets.token_hex(32))
        if not self.db.get_setting("token_version"):
            self.db.set_setting("token_version", "1")
        if not self.db.get_setting("pin_member_hash"):
            self.db.set_setting("pin_member_hash", _hash_secret(DEFAULT_MEMBER_PIN, secrets.token_hex(8)))
            self.db.set_setting("pin_member_is_default", "1")
        if not self.db.get_setting("pin_admin_hash"):
            self.db.set_setting("pin_admin_hash", _hash_secret(DEFAULT_ADMIN_PIN, secrets.token_hex(8)))
            self.db.set_setting("pin_admin_is_default", "1")
        with self.db.write_tx() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS logged_out_sessions (
                    session_id TEXT PRIMARY KEY,
                    logged_out_at TEXT NOT NULL
                )
                """
            )

    @property
    def _secret(self) -> bytes:
        with self._lock:
            if self._secret_cache is not None:
                return self._secret_cache
        s = self.db.get_setting("auth_secret") or "fallback"
        val = s.encode("utf-8")
        with self._lock:
            self._secret_cache = val
        return val

    @property
    def token_version(self) -> int:
        with self._lock:
            if self._token_version_cache is not None:
                return self._token_version_cache
        val = int(self.db.get_setting("token_version", "1") or "1")
        with self._lock:
            self._token_version_cache = val
        return val

    def is_using_default_pins(self) -> bool:
        with self._lock:
            if self._is_default_cache is not None:
                return self._is_default_cache
        m_flag = self.db.get_setting("pin_member_is_default")
        a_flag = self.db.get_setting("pin_admin_is_default")
        if m_flag is not None and a_flag is not None:
            val = (m_flag == "1") or (a_flag == "1")
        else:
            m_hash = self.db.get_setting("pin_member_hash", "") or ""
            a_hash = self.db.get_setting("pin_admin_hash", "") or ""
            val = _verify_secret(DEFAULT_MEMBER_PIN, m_hash) or _verify_secret(DEFAULT_ADMIN_PIN, a_hash)
            self.db.set_setting("pin_member_is_default", "1" if _verify_secret(DEFAULT_MEMBER_PIN, m_hash) else "0")
            self.db.set_setting("pin_admin_is_default", "1" if _verify_secret(DEFAULT_ADMIN_PIN, a_hash) else "0")
        with self._lock:
            self._is_default_cache = val
        return val

    def _check_rate_limit(self, client_ip: str) -> None:
        now = time.time()
        with self._lock:
            if len(self._failed_attempts) > 500:
                stale_keys = [k for k, ts_list in self._failed_attempts.items() if not any(now - t < 60.0 for t in ts_list)]
                for k in stale_keys:
                    self._failed_attempts.pop(k, None)
            recent = [t for t in self._failed_attempts[client_ip] if now - t < 60.0]
            self._failed_attempts[client_ip] = recent
            locked = len(recent) >= 5
        if locked:
            raise HTTPException(
                status_code=429,
                detail="비밀번호/PIN 입력 오류가 반복되어 1분간 잠겼습니다. 잠시 후 다시 시도하세요.",
            )

    def authenticate_pin(self, pin: str, client_ip: str, label: str = "", client_id: str = "") -> AuthUser:
        self._check_rate_limit(client_ip)
        pin_clean = pin.strip()
        admin_hash = self.db.get_setting("pin_admin_hash", "") or ""
        member_hash = self.db.get_setting("pin_member_hash", "") or ""

        clean_cid = "".join(ch for ch in (client_id or "") if ch.isalnum() or ch in "-_")[:32]

        if _verify_secret(pin_clean, admin_hash):
            self._failed_attempts.pop(client_ip, None)
            owner_id = clean_cid or f"usr_{secrets.token_hex(6)}"
            user = AuthUser(role="admin", label=label.strip() or "관리자", owner_id=owner_id)
            self.db.log_audit("login_ok", user.role, user.label, client_ip, "관리자 로그인")
            return user
        if _verify_secret(pin_clean, member_hash):
            self._failed_attempts.pop(client_ip, None)
            if clean_cid == "local_pc_owner":
                owner_id = f"usr_{secrets.token_hex(6)}"
            elif clean_cid:
                existing = self.db.get_member(clean_cid)
                if existing and (
                    existing.get("role") == "admin"
                    or int(existing.get("can_create_group") or 0) == 1
                    or bool(existing.get("recovery_code_hash"))
                ):
                    self.db.log_audit("login_impersonation_block", "member", label.strip() or "-", client_ip, f"보호 ID 사칭 차단: {clean_cid}")
                    raise HTTPException(
                        status_code=403,
                        detail="보호된 사용자 ID는 사용할 수 없습니다. 복구 코드를 통해 기기를 연결하세요.",
                    )
                owner_id = clean_cid
            else:
                owner_id = f"usr_{secrets.token_hex(6)}"
            user = AuthUser(role="member", label=label.strip() or "교역자/행정팀", owner_id=owner_id)
            self.db.log_audit("login_ok", user.role, user.label, client_ip, "팀원 로그인")
            return user

        self._failed_attempts[client_ip].append(time.time())
        self.db.log_audit("login_fail", "unknown", label.strip() or "-", client_ip, "잘못된 PIN/비밀번호 입력")
        raise HTTPException(status_code=401, detail="PIN 또는 비밀번호가 올바르지 않습니다.")

    def verify_admin_pin(self, pin: str | None, client_ip: str, actor_label: str = "관리자") -> None:
        """Strictly re-verify Admin PIN/password for destructive operations (e.g. deleting documents/notebooks)."""
        self._check_rate_limit(client_ip)
        pin_clean = (pin or "").strip()
        admin_hash = self.db.get_setting("pin_admin_hash", "") or ""
        if pin_clean and _verify_secret(pin_clean, admin_hash):
            self._failed_attempts.pop(client_ip, None)
            return
        self._failed_attempts[client_ip].append(time.time())
        self.db.log_audit("delete_pin_fail", "admin", actor_label, client_ip, "삭제 승인용 관리자 PIN 불일치")
        raise HTTPException(status_code=403, detail="삭제하려면 정확한 관리자 PIN/비밀번호를 입력해야 합니다.")

    def has_custom_creator_pin(self) -> bool:
        return bool(self.db.get_setting("pin_creator_hash", ""))

    def verify_creator_pin(self, pin: str | None, client_ip: str, actor_label: str = "제작자") -> None:
        """Strictly gate Creator-only feedback inbox behind Creator PIN (defaults to Admin PIN until customized)."""
        self._check_rate_limit(client_ip)
        pin_clean = (pin or "").strip()
        target_hash = self.db.get_setting("pin_creator_hash", "") or self.db.get_setting("pin_admin_hash", "") or ""
        if pin_clean and _verify_secret(pin_clean, target_hash):
            self._failed_attempts.pop(client_ip, None)
            return
        self._failed_attempts[client_ip].append(time.time())
        self.db.log_audit("creator_pin_fail", "admin", actor_label, client_ip, "제작자 제보함 암호 불일치")
        raise HTTPException(status_code=403, detail="제작자 전용 암호(기본값: 관리자 PIN)가 일치하지 않습니다.")

    def set_creator_pin(self, new_pin: str) -> None:
        p = new_pin.strip()
        if len(p) < 4 or len(p) > 32:
            raise HTTPException(status_code=400, detail="제작자 전용 암호는 4~32자리여야 합니다.")
        self.db.set_setting("pin_creator_hash", _hash_secret(p, secrets.token_hex(8)))

    def get_or_create_relay_token(self) -> str:
        tok = (self.db.get_setting("creator_relay_token", "") or "").strip()
        if not tok:
            tok = "cr_" + secrets.token_hex(16)
            self.db.set_setting("creator_relay_token", tok)
        return tok

    def verify_relay_token(self, token: str | None) -> bool:
        expected = self.get_or_create_relay_token()
        return bool(token) and hmac.compare_digest(token.strip(), expected)

    def revoke_all_sessions(self) -> int:
        new_ver = self.token_version + 1
        self.db.set_setting("token_version", str(new_ver))
        self._invalidate_cache()
        return new_ver

    def update_pins(self, member_pin: str | None = None, admin_pin: str | None = None, revoke_existing: bool = True) -> None:
        changed = False
        if member_pin is not None:
            p = member_pin.strip()
            if len(p) < 4 or len(p) > 32:
                raise HTTPException(status_code=400, detail="팀원 PIN/비밀번호는 4~32자리여야 합니다.")
            self.db.set_setting("pin_member_hash", _hash_secret(p, secrets.token_hex(8)))
            self.db.set_setting("pin_member_is_default", "1" if p == DEFAULT_MEMBER_PIN else "0")
            changed = True
        if admin_pin is not None:
            p = admin_pin.strip()
            if len(p) < 4 or len(p) > 32:
                raise HTTPException(status_code=400, detail="관리자 PIN/비밀번호는 4~32자리여야 합니다.")
            self.db.set_setting("pin_admin_hash", _hash_secret(p, secrets.token_hex(8)))
            self.db.set_setting("pin_admin_is_default", "1" if p == DEFAULT_ADMIN_PIN else "0")
            changed = True
        if changed:
            self._invalidate_cache()
        if changed and revoke_existing:
            self.revoke_all_sessions()

    def _sign_payload(self, payload: dict) -> str:
        raw = base64.urlsafe_b64encode(json.dumps(payload, ensure_ascii=False).encode("utf-8")).decode("ascii")
        sig = hmac.new(self._secret, raw.encode("ascii"), hashlib.sha256).hexdigest()
        return f"{raw}.{sig}"

    def _verify_signed(self, token: str | None) -> dict | None:
        if not token or "." not in token:
            return None
        raw, sig = token.rsplit(".", 1)
        expected = hmac.new(self._secret, raw.encode("ascii"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected):
            return None
        try:
            payload = json.loads(base64.urlsafe_b64decode(raw.encode("ascii")).decode("utf-8"))
        except Exception:
            return None
        if int(payload.get("exp", 0)) < int(time.time()):
            return None
        if int(payload.get("ver", 0)) != self.token_version:
            return None
        return payload

    def issue_token(self, user: AuthUser) -> str:
        return self._sign_payload(
            {
                "kind": "session",
                "ver": self.token_version,
                "role": user.role,
                "label": user.label,
                "oid": user.owner_id,
                "did": user.device_id,
                "sid": user.session_id,
                "exp": int(time.time()) + SESSION_TTL_SECONDS,
            }
        )

    def issue_file_ticket(self, user: AuthUser, ttl_seconds: int = TICKET_TTL_SECONDS) -> str:
        """Issue a short-lived scoped ticket for GET downloads/page-images so session tokens stay out of URLs."""
        return self._sign_payload(
            {
                "kind": "ticket",
                "ver": self.token_version,
                "role": user.role,
                "label": user.label,
                "oid": user.owner_id,
                "did": user.device_id,
                "sid": user.session_id,
                "exp": int(time.time()) + ttl_seconds,
            }
        )

    def verify_token(self, token: str | None, allow_ticket: bool = False) -> AuthUser | None:
        payload = self._verify_signed(token)
        if not payload:
            return None
        kind = payload.get("kind", "session")
        if kind == "ticket" and not allow_ticket:
            return None
        return AuthUser(
            role=str(payload.get("role", "member")),
            label=str(payload.get("label", "팀원")),
            owner_id=str(payload.get("oid", "")),
            device_id=str(payload.get("did", "")),
            session_id=str(payload.get("sid", "")),
        )

    def register_device_session(
        self,
        user: AuthUser,
        device_id: str = "",
        device_name: str = "",
        *,
        allow_reissue_if_revoked: bool = False,
    ) -> tuple[str, str]:
        """Create a device-scoped session in device_sessions and return (session_id, device_id)."""
        clean_dev = "".join(ch for ch in (device_id or "") if ch.isalnum() or ch in "-_")[:48]
        if clean_dev:
            with self.db.connect() as conn:
                rev_row = conn.execute(
                    "SELECT 1 FROM device_sessions WHERE device_id = ? AND (revoked_at != '' OR approved = 0) LIMIT 1",
                    (clean_dev,),
                ).fetchone()
                if rev_row:
                    if allow_reissue_if_revoked:
                        clean_dev = ""
                    else:
                        raise HTTPException(
                            status_code=401,
                            detail="관리자에 의해 접근이 해지된 기기입니다. QR 페어링으로 다시 연결하세요.",
                            headers={"X-Lexia-Wipe-Offline": "1"},
                        )
        if not clean_dev:
            clean_dev = f"dev_{secrets.token_hex(8)}"
        sid = f"ds_{secrets.token_hex(8)}"
        ts = now_iso()
        dname = (device_name or user.label or "기기").strip()[:60]
        with self.db.write_tx() as conn:
            conn.execute(
                """
                INSERT INTO device_sessions(
                    session_id, device_id, device_name, owner_id, role, approved, revoked_at, created_at, last_seen_at
                ) VALUES (?, ?, ?, ?, ?, 1, '', ?, ?)
                """,
                (sid, clean_dev, dname, user.owner_id, user.role, ts, ts),
            )
        user.device_id = clean_dev
        user.session_id = sid
        return sid, clean_dev

    def is_session_revoked(self, session_id: str, device_id: str) -> bool:
        if not session_id and not device_id:
            return False
        with self.db.connect() as conn:
            if session_id:
                lo_row = conn.execute(
                    "SELECT 1 FROM logged_out_sessions WHERE session_id = ? LIMIT 1",
                    (session_id,),
                ).fetchone()
                if lo_row is not None:
                    return True
                row = conn.execute(
                    "SELECT approved, revoked_at FROM device_sessions WHERE session_id = ?",
                    (session_id,),
                ).fetchone()
                if row is not None:
                    if int(row["approved"] or 0) == 0 or bool(str(row["revoked_at"] or "").strip()):
                        return True
            if device_id:
                revoked = conn.execute(
                    "SELECT 1 FROM device_sessions WHERE device_id = ? AND (approved = 0 OR revoked_at != '') LIMIT 1",
                    (device_id,),
                ).fetchone()
                if revoked is not None:
                    return True
        return False

    def logout_session(self, session_id: str) -> None:
        """Invalidate only the current login session while preserving device_id binding."""
        if not session_id:
            return
        with self.db.write_tx() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO logged_out_sessions(session_id, logged_out_at) VALUES (?, ?)",
                (session_id, now_iso()),
            )

    def revoke_session(self, session_id: str) -> None:
        self.logout_session(session_id)

    def revoke_device(self, device_id: str) -> int:
        if not device_id:
            return 0
        with self.db.write_tx() as conn:
            cur = conn.execute(
                "UPDATE device_sessions SET approved = 0, revoked_at = ? WHERE device_id = ? AND (revoked_at = '' OR approved = 1)",
                (now_iso(), device_id),
            )
            return cur.rowcount

    def list_devices(self) -> list[dict]:
        with self.db.connect() as conn:
            rows = conn.execute(
                """
                SELECT session_id, device_id, device_name, owner_id, role, approved, revoked_at, created_at, last_seen_at
                FROM device_sessions
                ORDER BY last_seen_at DESC, created_at DESC
                LIMIT 200
                """
            ).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["approved"] = bool(int(d.get("approved") or 0))
                d["revoked"] = bool(str(d.get("revoked_at") or "").strip()) or not d["approved"]
                out.append(d)
            return out

    def create_qr_pairing_token(
        self,
        role: str = "member",
        label: str = "",
        created_by: str = "",
        ttl_seconds: int = 300,
    ) -> dict:
        clean_role = "admin" if role == "admin" else "member"
        clean_label = (label or ("관리자 기기" if clean_role == "admin" else "모바일 팀원")).strip()[:40]
        code = "pair_" + secrets.token_urlsafe(18)
        token_hash = hashlib.sha256(code.encode("utf-8")).hexdigest()
        expires_at = time.time() + max(30, min(900, int(ttl_seconds)))
        with self.db.write_tx() as conn:
            conn.execute(
                """
                INSERT INTO qr_pairing_tokens(token_hash, role, label, expires_at, used_at, created_by)
                VALUES (?, ?, ?, ?, '', ?)
                """,
                (token_hash, clean_role, clean_label, expires_at, created_by[:40]),
            )
        return {
            "code": code,
            "role": clean_role,
            "label": clean_label,
            "expires_in": int(ttl_seconds),
            "expires_at": expires_at,
        }

    def redeem_qr_pairing_token(
        self,
        code: str,
        client_ip: str,
        device_name: str = "",
        device_id: str = "",
    ) -> tuple[AuthUser, str, str]:
        self._check_rate_limit(client_ip)
        clean_code = (code or "").strip()
        if len(clean_code) < 8:
            self._failed_attempts[client_ip].append(time.time())
            raise HTTPException(status_code=401, detail="유효하지 않은 QR 페어링 코드입니다.")
        token_hash = hashlib.sha256(clean_code.encode("utf-8")).hexdigest()
        now_ts = time.time()
        used_iso = now_iso()
        with self.db.write_tx() as conn:
            row = conn.execute(
                "SELECT role, label, expires_at, used_at FROM qr_pairing_tokens WHERE token_hash = ?",
                (token_hash,),
            ).fetchone()
            if not row:
                self._failed_attempts[client_ip].append(time.time())
                raise HTTPException(status_code=401, detail="유효하지 않은 QR 페어링 코드입니다.")
            cur = conn.execute(
                """
                UPDATE qr_pairing_tokens
                SET used_at = ?
                WHERE token_hash = ? AND used_at = '' AND expires_at > ?
                """,
                (used_iso, token_hash, now_ts),
            )
            if cur.rowcount == 0:
                self._failed_attempts[client_ip].append(time.time())
                raise HTTPException(status_code=401, detail="만료되었거나 이미 사용된 1회용 QR 페어링 코드입니다.")
            role = str(row["role"] or "member")
            label = (device_name or row["label"] or "모바일 팀원").strip()[:40]

        self._failed_attempts.pop(client_ip, None)
        owner_id = f"usr_{secrets.token_hex(6)}"
        user = AuthUser(role=role, label=label, owner_id=owner_id)
        sid, dev_id = self.register_device_session(
            user,
            device_id=device_id,
            device_name=device_name or label,
            allow_reissue_if_revoked=True,
        )
        self.db.upsert_member(user.owner_id, user.label, user.role)
        self.db.log_audit("qr_pair_redeem", user.role, user.label, client_ip, f"QR 페어링 기기 연결 ({dev_id})")
        return user, sid, dev_id

    def get_user_from_request(self, request: Request) -> AuthUser | None:
        user: AuthUser | None = None
        # 1. Explicit Authorization Bearer header (do not silently fall back to cookie if invalid)
        auth_hdr = request.headers.get("Authorization", "")
        if auth_hdr.lower().startswith("bearer "):
            user = self.verify_token(auth_hdr[7:].strip(), allow_ticket=False)
        else:
            # 2. HttpOnly session cookie
            cookie_tok = request.cookies.get(COOKIE_NAME)
            if cookie_tok:
                user = self.verify_token(cookie_tok, allow_ticket=False)
            # 3. Short-lived ?ticket=... ONLY on safe GET file/download/image routes (never admin/JSON state routes)
            if user is None and request.method == "GET":
                ticket = request.query_params.get("ticket")
                if ticket:
                    path = request.url.path
                    allowed_prefixes = (
                        "/api/documents/",
                        "/api/forms/",
                        "/api/exports/",
                        "/api/reports/",
                        "/api/studio/",
                        "/api/std/",
                        "/api/admin/backups/",
                        "/api/notebooks/",
                        "/api/lecture/plans/",
                        "/api/std/publications/",
                        "/api/admin-os/meetings/",
                        "/downloads/",
                    )
                    blocked_suffixes = ("/snapshots", "/messages")
                    if any(path.startswith(p) for p in allowed_prefixes) and not path.endswith(blocked_suffixes):
                        user = self.verify_token(ticket, allow_ticket=True)

        if user is None:
            return None

        if not user.device_id:
            hdr_dev = "".join(
                ch for ch in (request.headers.get("X-Device-Id") or request.cookies.get(DEVICE_COOKIE_NAME) or "")
                if ch.isalnum() or ch in "-_"
            )[:48]
            if hdr_dev:
                user.device_id = hdr_dev

        if self.is_session_revoked(user.session_id, user.device_id):
            request.state.wipe_offline = True
            return None
        return user

    def set_cookie(self, response: Response, token: str, is_https: bool = False) -> None:
        response.set_cookie(
            key=COOKIE_NAME,
            value=token,
            max_age=SESSION_TTL_SECONDS,
            httponly=True,
            samesite="lax",
            secure=is_https,
            path="/",
        )

    def set_device_cookie(self, response: Response, device_id: str, is_https: bool = False) -> None:
        if not device_id:
            return
        response.set_cookie(
            key=DEVICE_COOKIE_NAME,
            value=device_id,
            max_age=SESSION_TTL_SECONDS,
            httponly=True,
            samesite="lax",
            secure=is_https,
            path="/",
        )

    def clear_cookie(self, response: Response) -> None:
        response.delete_cookie(key=COOKIE_NAME, path="/")


def is_real_non_loopback_lan(request: Request) -> bool:
    """
    Return True for real non-loopback LAN/remote requests.
    Excludes loopback (`127.0.0.1`, `::1`, `localhost`) AND Starlette `TestClient` (`testclient`)
    unless reverse-proxy forwarding headers are present.
    """
    direct = ((request.client.host if request.client else "") or "").strip().lower()
    if direct == "testclient":
        return False
    if direct in ("127.0.0.1", "::1", "localhost"):
        for hdr in ("x-forwarded-for", "x-forwarded-host", "cf-connecting-ip", "true-client-ip"):
            if request.headers.get(hdr):
                return True
        hdr_host = (request.headers.get("host") or "").strip().lower()
        if hdr_host:
            parsed_host = urlparse(f"http://{hdr_host}").hostname or ""
            if parsed_host not in ("127.0.0.1", "localhost", "::1"):
                return True
        return False
    return True


def get_client_ip(request: Request) -> str:
    direct = (request.client.host if request.client else "127.0.0.1") or "127.0.0.1"
    # Trust proxy headers ONLY when the direct TCP peer is local loopback (e.g. cloudflared / local reverse proxy)
    if direct in ("127.0.0.1", "::1", "localhost"):
        cf_ip = request.headers.get("cf-connecting-ip")
        if cf_ip and cf_ip.strip():
            return cf_ip.strip()
        fwd = request.headers.get("x-forwarded-for")
        if fwd:
            return fwd.split(",")[0].strip()
    return direct


def require_user(request: Request) -> AuthUser:
    mgr: PinAuthManager = request.app.state.auth
    user = mgr.get_user_from_request(request)
    if not user:
        headers = {"X-Lexia-Wipe-Offline": "1"} if getattr(request.state, "wipe_offline", False) else None
        raise HTTPException(status_code=401, detail="PIN/비밀번호 로그인이 필요합니다.", headers=headers)
    if (
        request.method in ("POST", "PUT", "PATCH", "DELETE")
        and request.url.path != "/api/auth/logout"
        and is_real_non_loopback_lan(request)
        and mgr.is_using_default_pins()
    ):
        raise HTTPException(
            status_code=403,
            detail="기본 PIN(1234/0000)이 변경되지 않아 외부 LAN 변경 작업이 차단되었습니다. PC에서 PIN을 먼저 변경하세요.",
        )
    return user


def require_admin(request: Request) -> AuthUser:
    user = require_user(request)
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="관리자 권한이 필요합니다.")
    return user
