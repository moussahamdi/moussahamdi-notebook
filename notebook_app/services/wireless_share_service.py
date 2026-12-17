"""Offline Wireless Note Exchange & Two-Way Wi-Fi / Hotspot Sync Engine.

Enables direct peer-to-peer wireless sharing (no internet, no cloud) between:
  - Mobile ⇄ Mobile (Android / HarmonyOS)
  - Desktop ⇄ Mobile
  - Desktop ⇄ Desktop

Supports two modes over local Wi-Fi or a phone's personal Hotspot:
  1. Selective Note Transfer: send 1 or more notes (including Voice Notes with
     their random picture icons, WAV audio, images, comments & all 13 note types).
  2. Full Bidirectional Wireless Sync: complete UUID-based two-way sync without USB.

Protocol:
  - HTTP API on port 18766 (separate from USB ADB loopback port 18765)
  - UDP LAN Auto-Discovery beacons + active probes on port 18767
  - Optional pairing PIN via `X-Pair-Pin` HTTP header
"""

from __future__ import annotations

import json
import platform
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable

from notebook_app import __version__
from notebook_app.services.usb_sync_service import (
    SyncReport,
    _export_note_profile,
    _open_sqlite,
    _safe_media_path,
    build_media_manifest,
    ensure_sync_schema,
    export_snapshot,
    get_or_create_device_id,
    merge_snapshot,
    normalize_ts,
    utc_now_iso,
)

WIRELESS_HTTP_PORT = 18766
WIRELESS_DISCOVERY_PORT = 18767
WIRELESS_APP_MAGIC = "MOUSSAHAMDI_NOTEBOOK"


@dataclass
class WirelessPeer:
    device_id: str
    device_name: str
    platform: str
    host: str
    port: int = WIRELESS_HTTP_PORT
    pin_required: bool = False
    last_seen: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "device_id": self.device_id,
            "device_name": self.device_name,
            "platform": self.platform,
            "host": self.host,
            "port": self.port,
            "pin_required": self.pin_required,
        }


def get_local_ip_addresses() -> list[str]:
    """Return likely LAN / Wi-Fi / Hotspot IPv4 addresses for this computer."""
    ips: list[str] = []
    # Primary route probe (never actually sends packets)
    for target in (("192.168.43.1", 80), ("10.255.255.255", 1), ("8.8.8.8", 80)):
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.connect(target)
                ip = s.getsockname()[0]
                if ip and not ip.startswith("127.") and ip not in ips:
                    ips.append(ip)
        except OSError:
            pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = str(info[4][0])
            if ip and not ip.startswith("127.") and ip not in ips:
                ips.append(ip)
    except OSError:
        pass
    return ips or ["127.0.0.1"]


def _desktop_device_name() -> str:
    host = socket.gethostname().strip()
    return f"{host} ({platform.system()})" if host else f"Desktop ({platform.system()})"


def export_selected_notes_bundle(
    db_path: Path,
    data_dir: Path,
    note_ids: list[int],
    *,
    device_name: str = "",
) -> tuple[dict[str, Any], list[str]]:
    """Export a self-contained JSON bundle for specific `note_ids` + their media paths."""
    clean_ids = sorted({int(x) for x in note_ids if int(x) > 0})
    if not clean_ids:
        raise ValueError("No notes selected to send.")

    ensure_sync_schema(db_path)
    dev_id = get_or_create_device_id(db_path)
    dev_name = device_name or _desktop_device_name()

    conn = _open_sqlite(db_path)
    try:
        placeholders = ",".join("?" for _ in clean_ids)
        note_rows = conn.execute(
            f"SELECT * FROM notes WHERE id IN ({placeholders}) ORDER BY id",
            clean_ids,
        ).fetchall()
        if not note_rows:
            raise ValueError("Selected notes not found.")

        # Collect section chain (selected notes' sections + ancestor sections)
        all_secs = {
            int(r["id"]): r
            for r in conn.execute("SELECT * FROM forum_sections ORDER BY id").fetchall()
        }
        sec_id_to_uuid = {sid: r["sync_uuid"] for sid, r in all_secs.items()}
        needed_sec_ids: set[int] = set()
        for r in note_rows:
            sid = r["section_id"]
            seen: set[int] = set()
            while sid is not None and int(sid) in all_secs and int(sid) not in seen:
                seen.add(int(sid))
                needed_sec_ids.add(int(sid))
                sid = all_secs[int(sid)]["parent_id"]

        sections = [
            {
                "sync_uuid": all_secs[sid]["sync_uuid"],
                "name": all_secs[sid]["name"],
                "description": all_secs[sid]["description"] or "",
                "parent_sync_uuid": sec_id_to_uuid.get(all_secs[sid]["parent_id"])
                if all_secs[sid]["parent_id"]
                else None,
                "accepts_notes": bool(all_secs[sid]["accepts_notes"]),
                "icon": all_secs[sid]["icon"] or "📁",
                "sort_order": int(all_secs[sid]["sort_order"] or 0),
                "is_mandatory": bool(all_secs[sid]["is_mandatory"]),
                "created_at": normalize_ts(all_secs[sid]["created_at"]),
                "updated_at": normalize_ts(all_secs[sid]["updated_at"]),
            }
            for sid in sorted(needed_sec_ids)
        ]

        # Build note_id -> uuid map across DB for cross-note links inside specialized profiles
        all_note_uuids = {
            int(r["id"]): r["sync_uuid"]
            for r in conn.execute("SELECT id, sync_uuid FROM notes").fetchall()
        }
        notes = []
        for r in note_rows:
            nid = int(r["id"])
            ntype = (r["note_type"] or "simple").strip().lower()
            notes.append(
                {
                    "sync_uuid": r["sync_uuid"],
                    "section_sync_uuid": sec_id_to_uuid.get(r["section_id"])
                    if r["section_id"]
                    else None,
                    "note_type": ntype,
                    "icon": r["icon"] or "📝",
                    "body": r["body"] or "",
                    "tags": r["tags"] or "",
                    "is_pinned": bool(r["is_pinned"]),
                    "created_at": normalize_ts(r["created_at"]),
                    "updated_at": normalize_ts(r["updated_at"]),
                    "profile": _export_note_profile(conn, nid, ntype, all_note_uuids),
                }
            )

        comment_rows = conn.execute(
            f"SELECT * FROM note_comments WHERE note_id IN ({placeholders}) ORDER BY id",
            clean_ids,
        ).fetchall()
        comment_id_to_uuid = {int(r["id"]): r["sync_uuid"] for r in comment_rows}
        comments = [
            {
                "sync_uuid": r["sync_uuid"],
                "note_sync_uuid": all_note_uuids.get(int(r["note_id"])),
                "icon": r["icon"] or "💬",
                "body": r["body"] or "",
                "created_at": normalize_ts(r["created_at"]),
                "updated_at": normalize_ts(r["updated_at"]),
            }
            for r in comment_rows
        ]

        media_paths: list[str] = []

        image_rows = conn.execute(
            f"SELECT * FROM note_images WHERE note_id IN ({placeholders}) ORDER BY id",
            clean_ids,
        ).fetchall()
        images = []
        for r in image_rows:
            fn = str(r["filename"] or "").strip()
            if fn and (data_dir / "images" / fn).is_file():
                rel = f"images/{fn}"
                if rel not in media_paths:
                    media_paths.append(rel)
            images.append(
                {
                    "sync_uuid": r["sync_uuid"],
                    "note_sync_uuid": all_note_uuids.get(int(r["note_id"])),
                    "filename": fn,
                    "caption": r["caption"] or "",
                    "people": r["people"] or "",
                    "objects": r["objects"] or "",
                    "actions": r["actions"] or "",
                    "object_properties": r["object_properties"] or "",
                    "sort_order": int(r["sort_order"] or 0),
                    "created_at": normalize_ts(r["created_at"]),
                }
            )

        audio_rows = conn.execute(
            f"SELECT * FROM audio_attachments WHERE note_id IN ({placeholders}) ORDER BY id",
            clean_ids,
        ).fetchall()
        audio_attachments = []
        for r in audio_rows:
            fn = str(r["filename"] or "").strip()
            if fn and (data_dir / "audio" / fn).is_file():
                rel = f"audio/{fn}"
                if rel not in media_paths:
                    media_paths.append(rel)
            audio_attachments.append(
                {
                    "sync_uuid": r["sync_uuid"],
                    "note_sync_uuid": all_note_uuids.get(int(r["note_id"])),
                    "comment_sync_uuid": comment_id_to_uuid.get(int(r["comment_id"]))
                    if r["comment_id"]
                    else None,
                    "filename": fn,
                    "title": r["title"] or "",
                    "icon": (r["icon"] if "icon" in r.keys() else "") or "",
                    "duration_ms": int(r["duration_ms"] or 0),
                    "created_at": normalize_ts(r["created_at"]),
                }
            )

        bundle: dict[str, Any] = {
            "protocol_version": 1,
            "mode": "selective_share",
            "device_id": dev_id,
            "device_name": dev_name,
            "exported_at": utc_now_iso(),
            "forum_sections": sections,
            "notes": notes,
            "note_comments": comments,
            "note_images": images,
            "audio_attachments": audio_attachments,
            "compound_note_links": [],
            "favorite_lists": [],
            "currency_rates": [],
            "bio_templates": [],
            "tombstones": [],
            "media_manifest": {},
        }
        return bundle, media_paths
    finally:
        conn.close()


def _http_req_json(
    url: str,
    payload: dict[str, Any] | None = None,
    *,
    pin: str = "",
    timeout: float = 30.0,
) -> dict[str, Any]:
    headers: dict[str, str] = {}
    if pin:
        headers["X-Pair-Pin"] = pin
    data: bytes | None = None
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json; charset=utf-8"
    req = urllib.request.Request(url, data=data, headers=headers, method="POST" if data is not None else "GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _http_upload_media(url: str, src: Path, *, pin: str = "", timeout: float = 120.0) -> None:
    headers = {"Content-Type": "application/octet-stream"}
    if pin:
        headers["X-Pair-Pin"] = pin
    req = urllib.request.Request(url, data=src.read_bytes(), headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        resp.read()


def _http_download_media(url: str, dest: Path, *, pin: str = "", timeout: float = 120.0) -> None:
    headers: dict[str, str] = {}
    if pin:
        headers["X-Pair-Pin"] = pin
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".tmp")
    req = urllib.request.Request(url, headers=headers, method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp, tmp.open("wb") as out:
        while True:
            chunk = resp.read(65536)
            if not chunk:
                break
            out.write(chunk)
    tmp.replace(dest)


def _normalize_host(host: str, default_port: int = WIRELESS_HTTP_PORT) -> tuple[str, int]:
    raw = (host or "").strip()
    if raw.startswith("http://"):
        raw = raw[7:]
    elif raw.startswith("https://"):
        raw = raw[8:]
    raw = raw.split("/", 1)[0].strip()
    if ":" in raw and raw.count(":") == 1:
        h, p = raw.rsplit(":", 1)
        try:
            return h.strip(), int(p.strip())
        except ValueError:
            pass
    return raw, default_port


def ping_wireless_peer(
    host: str,
    port: int = WIRELESS_HTTP_PORT,
    *,
    timeout: float = 4.0,
) -> dict[str, Any]:
    h, p = _normalize_host(host, port)
    if not h:
        raise ValueError("Host IP address is required.")
    return _http_req_json(f"http://{h}:{p}/api/wireless/ping", timeout=timeout)


def send_notes_wirelessly(
    db_path: Path,
    data_dir: Path,
    note_ids: list[int],
    host: str,
    port: int = WIRELESS_HTTP_PORT,
    *,
    pin: str = "",
) -> dict[str, Any]:
    """Send selected notes (plus their voice clips, icons, images, comments) to a wireless peer."""
    h, p = _normalize_host(host, port)
    if not h:
        raise ValueError("Target device IP address is required.")
    base = f"http://{h}:{p}"

    bundle, media_paths = export_selected_notes_bundle(db_path, data_dir, note_ids)

    sent_media = 0
    for rel in media_paths:
        src = _safe_media_path(data_dir, rel)
        if src.is_file():
            q = urllib.parse.urlencode({"path": rel})
            _http_upload_media(f"{base}/api/wireless/media?{q}", src, pin=pin)
            sent_media += 1

    res = _http_req_json(f"{base}/api/wireless/push-notes", payload=bundle, pin=pin, timeout=60.0)
    res["media_sent"] = sent_media
    res["notes_sent"] = len(bundle["notes"])
    return res


def sync_wirelessly(
    db_path: Path,
    data_dir: Path,
    host: str,
    port: int = WIRELESS_HTTP_PORT,
    *,
    pin: str = "",
) -> SyncReport:
    """Full offline two-way wireless sync with another Mobile or Desktop device over Wi-Fi / Hotspot."""
    h, p = _normalize_host(host, port)
    if not h:
        raise ValueError("Target device IP address is required.")
    base = f"http://{h}:{p}"

    ensure_sync_schema(db_path)

    # 1. Fetch remote snapshot & pull missing media
    remote_snap = _http_req_json(f"{base}/api/wireless/snapshot", pin=pin, timeout=120.0)
    local_manifest = build_media_manifest(data_dir)
    remote_manifest = remote_snap.get("media_manifest") or {}

    media_pulled = 0
    for rel_path, meta in remote_manifest.items():
        local_meta = local_manifest.get(rel_path)
        if local_meta is None or local_meta.get("sha256") != meta.get("sha256"):
            dest = _safe_media_path(data_dir, rel_path)
            q = urllib.parse.urlencode({"path": rel_path})
            _http_download_media(f"{base}/api/wireless/media?{q}", dest, pin=pin)
            media_pulled += 1

    # 2. Merge remote snapshot locally (creates automatic pre-sync backup)
    report = merge_snapshot(db_path, data_dir, remote_snap, create_backup=True)
    report.media_pulled = media_pulled

    # 3. Export merged local snapshot & push missing media + snapshot back to peer
    local_snap = export_snapshot(db_path, data_dir)
    local_manifest_after = local_snap.get("media_manifest") or {}
    media_pushed = 0
    for rel_path, meta in local_manifest_after.items():
        rem_meta = remote_manifest.get(rel_path)
        if rem_meta is None or rem_meta.get("sha256") != meta.get("sha256"):
            src = _safe_media_path(data_dir, rel_path)
            if src.is_file():
                q = urllib.parse.urlencode({"path": rel_path})
                _http_upload_media(f"{base}/api/wireless/media?{q}", src, pin=pin)
                media_pushed += 1

    _http_req_json(f"{base}/api/wireless/merge-snapshot", payload=local_snap, pin=pin, timeout=120.0)
    report.media_pushed = media_pushed
    return report


def discover_wireless_peers(
    timeout_s: float = 2.0,
    *,
    discovery_port: int = WIRELESS_DISCOVERY_PORT,
    self_device_id: str = "",
) -> list[WirelessPeer]:
    """Listen for nearby MOUSSAHAMDI Notebook wireless receivers on local Wi-Fi / Hotspot."""
    found: dict[str, WirelessPeer] = {}
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        if hasattr(socket, "SO_REUSEPORT"):
            try:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
            except OSError:
                pass
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.settimeout(0.25)
        try:
            sock.bind(("", discovery_port))
        except OSError:
            # Port busy on this machine (e.g. own server bound it); use ephemeral port to receive replies
            sock.bind(("", 0))

        # Send active probe so listening peers answer immediately
        probe = json.dumps({"type": "DISCOVER", "app": WIRELESS_APP_MAGIC}).encode("utf-8")
        for target_ip in ("255.255.255.255", "127.0.0.1"):
            try:
                sock.sendto(probe, (target_ip, discovery_port))
            except OSError:
                pass

        deadline = time.monotonic() + max(0.3, float(timeout_s))
        while time.monotonic() < deadline:
            try:
                raw, addr = sock.recvfrom(4096)
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                msg = json.loads(raw.decode("utf-8", errors="ignore"))
            except Exception:
                continue
            if msg.get("app") != WIRELESS_APP_MAGIC or msg.get("type") == "DISCOVER":
                continue
            did = str(msg.get("device_id") or "").strip()
            if not did or (self_device_id and did == self_device_id):
                continue
            peer_host = str(addr[0] or msg.get("host") or "").strip()
            if not peer_host:
                continue
            found[did] = WirelessPeer(
                device_id=did,
                device_name=str(msg.get("device_name") or peer_host),
                platform=str(msg.get("platform") or "mobile"),
                host=peer_host,
                port=int(msg.get("port") or WIRELESS_HTTP_PORT),
                pin_required=bool(msg.get("pin_required", False)),
                last_seen=time.time(),
            )
    finally:
        sock.close()
    return sorted(found.values(), key=lambda p: p.device_name.lower())


class WirelessShareServer:
    """Background HTTP + UDP discovery server for receiving wireless notes & sync."""

    def __init__(
        self,
        db_path: Path,
        data_dir: Path,
        *,
        port: int = WIRELESS_HTTP_PORT,
        discovery_port: int = WIRELESS_DISCOVERY_PORT,
        pin: str = "",
        device_name: str = "",
        enable_udp: bool = True,
        on_received: Callable[[dict[str, Any]], None] | None = None,
    ):
        self.db_path = Path(db_path)
        self.data_dir = Path(data_dir)
        self.port = int(port)
        self.discovery_port = int(discovery_port)
        self.pin = (pin or "").strip()
        self.device_name = (device_name or "").strip() or _desktop_device_name()
        self.enable_udp = enable_udp
        self.on_received = on_received

        ensure_sync_schema(self.db_path)
        self.device_id = get_or_create_device_id(self.db_path)

        self._httpd: ThreadingHTTPServer | None = None
        self._http_thread: threading.Thread | None = None
        self._udp_thread: threading.Thread | None = None
        self._stop_evt = threading.Event()
        self._db_lock = threading.Lock()

    @property
    def is_running(self) -> bool:
        return self._httpd is not None and not self._stop_evt.is_set()

    def set_pin(self, pin: str) -> None:
        self.pin = (pin or "").strip()

    def _beacon_bytes(self) -> bytes:
        return json.dumps(
            {
                "type": "ANNOUNCE",
                "app": WIRELESS_APP_MAGIC,
                "proto": 1,
                "device_id": self.device_id,
                "device_name": self.device_name,
                "platform": "desktop",
                "port": self.port,
                "pin_required": bool(self.pin),
                "version": __version__,
            },
            ensure_ascii=False,
        ).encode("utf-8")

    def start(self) -> int:
        if self.is_running:
            return self.port
        self._stop_evt.clear()
        owner = self

        class _Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:
                return

            def _send_json(self, code: int, obj: dict[str, Any]) -> None:
                body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def _check_pin(self) -> bool:
                if not owner.pin:
                    return True
                supplied = (self.headers.get("X-Pair-Pin") or "").strip()
                if supplied != owner.pin:
                    self._send_json(403, {"ok": False, "error": "INVALID_PIN"})
                    return False
                return True

            def do_GET(self) -> None:  # noqa: N802
                parsed = urllib.parse.urlparse(self.path)
                path = parsed.path
                params = urllib.parse.parse_qs(parsed.query)

                if path == "/api/wireless/ping":
                    self._send_json(
                        200,
                        {
                            "ok": True,
                            "app": WIRELESS_APP_MAGIC,
                            "device_id": owner.device_id,
                            "device_name": owner.device_name,
                            "platform": "desktop",
                            "port": owner.port,
                            "pin_required": bool(owner.pin),
                            "version": __version__,
                        },
                    )
                    return

                if not self._check_pin():
                    return

                if path == "/api/wireless/snapshot":
                    try:
                        with owner._db_lock:
                            snap = export_snapshot(owner.db_path, owner.data_dir)
                        self._send_json(200, snap)
                    except Exception as exc:
                        self._send_json(500, {"ok": False, "error": str(exc)})
                    return

                if path == "/api/wireless/media":
                    rel = (params.get("path") or [""])[0]
                    try:
                        target = _safe_media_path(owner.data_dir, rel)
                        if not target.is_file():
                            self._send_json(404, {"ok": False, "error": "MEDIA_NOT_FOUND"})
                            return
                        data = target.read_bytes()
                        self.send_response(200)
                        self.send_header("Content-Type", "application/octet-stream")
                        self.send_header("Content-Length", str(len(data)))
                        self.end_headers()
                        self.wfile.write(data)
                    except Exception as exc:
                        self._send_json(400, {"ok": False, "error": str(exc)})
                    return

                self._send_json(404, {"ok": False, "error": "NOT_FOUND"})

            def do_POST(self) -> None:  # noqa: N802
                parsed = urllib.parse.urlparse(self.path)
                path = parsed.path
                params = urllib.parse.parse_qs(parsed.query)

                if not self._check_pin():
                    return

                length = int(self.headers.get("Content-Length") or 0)
                if path == "/api/wireless/media":
                    rel = (params.get("path") or [""])[0]
                    try:
                        dest = _safe_media_path(owner.data_dir, rel)
                        dest.parent.mkdir(parents=True, exist_ok=True)
                        tmp = dest.with_suffix(dest.suffix + ".tmp")
                        remaining = length
                        with tmp.open("wb") as out:
                            while remaining > 0:
                                chunk = self.rfile.read(min(65536, remaining))
                                if not chunk:
                                    break
                                out.write(chunk)
                                remaining -= len(chunk)
                        tmp.replace(dest)
                        self._send_json(200, {"ok": True, "path": rel})
                    except Exception as exc:
                        self._send_json(400, {"ok": False, "error": str(exc)})
                    return

                if path in ("/api/wireless/push-notes", "/api/wireless/merge-snapshot"):
                    try:
                        raw = self.rfile.read(length) if length > 0 else b"{}"
                        payload = json.loads(raw.decode("utf-8"))
                        create_backup = path == "/api/wireless/merge-snapshot"
                        with owner._db_lock:
                            rep = merge_snapshot(
                                owner.db_path,
                                owner.data_dir,
                                payload,
                                create_backup=create_backup,
                            )
                        summary = {
                            "ok": True,
                            "mode": "sync" if create_backup else "push",
                            "peer_id": rep.peer_id,
                            "peer_name": rep.peer_name,
                            "sections_added": rep.sections_added,
                            "notes_added": rep.notes_added,
                            "notes_updated": rep.notes_updated,
                            "comments_added": rep.comments_added,
                            "images_added": rep.images_added,
                            "audio_added": rep.audio_added,
                        }
                        if owner.on_received is not None:
                            try:
                                owner.on_received(summary)
                            except Exception:
                                pass
                        self._send_json(200, summary)
                    except Exception as exc:
                        self._send_json(500, {"ok": False, "error": str(exc)})
                    return

                self._send_json(404, {"ok": False, "error": "NOT_FOUND"})

        ThreadingHTTPServer.allow_reuse_address = True
        self._httpd = ThreadingHTTPServer(("0.0.0.0", self.port), _Handler)
        self.port = int(self._httpd.server_address[1])
        self._http_thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)
        self._http_thread.start()

        if self.enable_udp:
            self._udp_thread = threading.Thread(target=self._udp_loop, daemon=True)
            self._udp_thread.start()
        return self.port

    def _udp_loop(self) -> None:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            if hasattr(socket, "SO_REUSEPORT"):
                try:
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
                except OSError:
                    pass
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            sock.settimeout(0.5)
            try:
                sock.bind(("", self.discovery_port))
            except OSError:
                sock.bind(("", 0))

            last_broadcast = 0.0
            while not self._stop_evt.is_set():
                now = time.monotonic()
                if now - last_broadcast >= 2.0:
                    last_broadcast = now
                    try:
                        sock.sendto(self._beacon_bytes(), ("255.255.255.255", self.discovery_port))
                    except OSError:
                        pass
                try:
                    raw, addr = sock.recvfrom(2048)
                except socket.timeout:
                    continue
                except OSError:
                    break
                try:
                    msg = json.loads(raw.decode("utf-8", errors="ignore"))
                    if msg.get("app") == WIRELESS_APP_MAGIC and msg.get("type") == "DISCOVER":
                        sock.sendto(self._beacon_bytes(), addr)
                except Exception:
                    pass
        finally:
            sock.close()

    def stop(self) -> None:
        self._stop_evt.set()
        if self._httpd is not None:
            try:
                self._httpd.shutdown()
                self._httpd.server_close()
            except Exception:
                pass
            self._httpd = None
