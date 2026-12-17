"""End-to-end automated tests for Offline Wireless Note Exchange & Two-Way Sync."""

from __future__ import annotations

import tempfile
import unittest
import urllib.error
import wave
from pathlib import Path

from notebook_app.core.database import DatabaseManager
from notebook_app.services.note_service import NoteService
from notebook_app.services.wireless_share_service import (
    WirelessShareServer,
    ping_wireless_peer,
    send_notes_wirelessly,
    sync_wirelessly,
)


def _make_wav(path: Path) -> Path:
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(8000)
        wf.writeframes(b"\x00\x00" * 1600)
    return path


class TestWirelessShare(unittest.TestCase):
    def test_selective_voice_note_transfer_and_pin_guard(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            db_a = DatabaseManager(root / "dev_a" / "notebook.db")
            db_b = DatabaseManager(root / "dev_b" / "notebook.db")
            srv_b = WirelessShareServer(
                db_b.db_path,
                db_b.data_dir,
                port=0,  # OS-assigned ephemeral free port
                pin="4321",
                device_name="Tablet-B",
                enable_udp=False,
            )
            try:
                port_b = srv_b.start()
                svc_a = NoteService(db_a)
                svc_b = NoteService(db_b)

                sec = svc_a.create_section("الحقل", accepts_notes=True, icon="🌱")
                wav = _make_wav(root / "field_voice.wav")
                sent_res = svc_a.create_quick_voice_note(
                    wav,
                    duration_ms=200,
                    section_id=sec["id"],
                    title="ري المضخة",
                    icon="🚜",
                )
                # Unrelated private note that must NOT be sent during selective transfer
                svc_a.create_note(body="ملاحظة خاصة لا ينبغي إرسالها", section_id=sec["id"])

                # Ping succeeds without PIN and reports pin_required=True
                pong = ping_wireless_peer("127.0.0.1", port_b)
                self.assertTrue(pong["ok"])
                self.assertTrue(pong["pin_required"])

                # Wrong PIN rejected with HTTP 403
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    send_notes_wirelessly(
                        db_a.db_path,
                        db_a.data_dir,
                        [sent_res["note"]["id"]],
                        "127.0.0.1",
                        port_b,
                        pin="9999",
                    )
                self.assertEqual(ctx.exception.code, 403)

                # Correct PIN transfers ONLY the selected voice note + its icon + WAV audio
                res = send_notes_wirelessly(
                    db_a.db_path,
                    db_a.data_dir,
                    [sent_res["note"]["id"]],
                    "127.0.0.1",
                    port_b,
                    pin="4321",
                )
                self.assertTrue(res["ok"])
                self.assertEqual(res["notes_sent"], 1)
                self.assertEqual(res["media_sent"], 1)
                self.assertEqual(res["notes_added"], 1)
                self.assertEqual(res["audio_added"], 1)

                b_notes = svc_b.list_notes(limit=50)
                self.assertEqual(len(b_notes), 1)
                self.assertEqual(b_notes[0]["icon"], "🚜")
                b_feed = svc_b.get_audio_radio_feed(limit=10)
                self.assertEqual(len(b_feed), 1)
                self.assertEqual(b_feed[0]["icon"], "🚜")
                self.assertTrue(Path(b_feed[0]["path"]).is_file())
            finally:
                srv_b.stop()
                db_a.dispose()
                db_b.dispose()

    def test_full_bidirectional_wireless_sync(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            db_a = DatabaseManager(root / "a" / "notebook.db")
            db_b = DatabaseManager(root / "b" / "notebook.db")
            srv_b = WirelessShareServer(
                db_b.db_path,
                db_b.data_dir,
                port=0,
                device_name="Phone-B",
                enable_udp=False,
            )
            try:
                port_b = srv_b.start()
                svc_a = NoteService(db_a)
                svc_b = NoteService(db_b)

                sec_a = svc_a.create_section("قسم أ", accepts_notes=True)
                svc_a.create_note(body="ملاحظة من الجهاز الأول للمزامنة اللاسلكية", section_id=sec_a["id"])

                sec_b = svc_b.create_section("قسم ب", accepts_notes=True)
                wav_b = _make_wav(root / "b_voice.wav")
                svc_b.create_quick_voice_note(wav_b, duration_ms=200, section_id=sec_b["id"], title="صوت ب", icon="🌻")

                rep = sync_wirelessly(db_a.db_path, db_a.data_dir, "127.0.0.1", port_b)
                self.assertEqual(rep.notes_added, 1)
                self.assertEqual(rep.media_pulled, 1)

                self.assertEqual(len(svc_a.list_notes(limit=50)), 2)
                self.assertEqual(len(svc_b.list_notes(limit=50)), 2)
                a_feed = svc_a.get_audio_radio_feed(limit=10)
                self.assertEqual(len(a_feed), 1)
                self.assertEqual(a_feed[0]["icon"], "🌻")
                self.assertTrue(Path(a_feed[0]["path"]).is_file())
            finally:
                srv_b.stop()
                db_a.dispose()
                db_b.dispose()


if __name__ == "__main__":
    unittest.main()
