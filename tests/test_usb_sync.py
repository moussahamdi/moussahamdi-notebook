"""Automated tests for Bidirectional USB Sync Engine (Desktop <-> Mobile Protocol v1)."""

from __future__ import annotations

import json
import tempfile
import time
import unittest
from pathlib import Path

from notebook_app.core.database import DatabaseManager
from notebook_app.services.note_service import NoteService
from notebook_app.services.usb_sync_service import (
    export_snapshot,
    merge_snapshot,
    sync_with_folder,
)


class TestUsbSyncEngine(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        self.home_dir = root / "home_desktop"
        self.field_dir = root / "field_mobile"
        self.usb_folder = root / "usb_bundle"

        self.home_db = DatabaseManager(self.home_dir / "notebook.db")
        self.field_db = DatabaseManager(self.field_dir / "notebook.db")
        self.home_svc = NoteService(self.home_db)
        self.field_svc = NoteService(self.field_db)

    def tearDown(self) -> None:
        self.home_db.dispose()
        self.field_db.dispose()
        self._tmp.cleanup()

    def test_bidirectional_no_collision_and_incremental_media(self) -> None:
        # 1. Home desktop creates a section, note, comment, and image file
        home_sec = self.home_svc.create_section("قسم السكن", description="ملاحظات المكتب")
        home_note = self.home_svc.create_note(
            "ملاحظة كُتبت في السكن قبل النزول للحقل",
            section_id=home_sec["id"],
            tags="سكن,تخطيط",
        )
        self.home_svc.add_comment(home_note["id"], "تعليق من الحاسوب")
        (self.home_db.images_dir / "home_img.jpg").write_bytes(b"HOME-JPEG-BYTES")
        with self.home_db.session() as s:
            from notebook_app.models import NoteImage
            s.add(NoteImage(note_id=home_note["id"], filename="home_img.jpg", caption="صورة السكن"))

        # 2. Field mobile independently creates its OWN section #1 and note #1 (same integer IDs!)
        field_sec = self.field_svc.create_section("قسم الحقل", description="ملاحظات ميدانية")
        field_note = self.field_svc.create_note(
            "ملاحظة حقلية مسجلة في الموقع",
            section_id=field_sec["id"],
            tags="حقل,قياس",
        )
        (self.field_db.audio_dir / "field_voice.wav").write_bytes(b"RIFF-FIELD-WAV")
        with self.field_db.session() as s:
            from notebook_app.models import AudioAttachment
            s.add(AudioAttachment(note_id=field_note["id"], filename="field_voice.wav", title="تسجيل ميداني", duration_ms=4200))

        # 3. Sync Home -> USB Folder -> Field -> USB Folder -> Home
        rep1 = sync_with_folder(self.home_db.db_path, self.home_db.data_dir, self.usb_folder)
        self.assertEqual(rep1.media_pushed, 1)

        rep2 = sync_with_folder(self.field_db.db_path, self.field_db.data_dir, self.usb_folder)
        self.assertEqual(rep2.notes_added, 1)
        self.assertEqual(rep2.comments_added, 1)
        self.assertEqual(rep2.images_added, 1)
        self.assertEqual(rep2.media_pulled, 1)
        self.assertEqual(rep2.media_pushed, 1)

        rep3 = sync_with_folder(self.home_db.db_path, self.home_db.data_dir, self.usb_folder)
        self.assertEqual(rep3.notes_added, 1)
        self.assertEqual(rep3.audio_added, 1)
        self.assertEqual(rep3.media_pulled, 1)
        self.assertEqual(rep3.media_pushed, 0)

        # Verify both databases have BOTH notes, BOTH sections, and BOTH media files!
        home_notes = self.home_svc.list_notes(limit=50)
        field_notes = self.field_svc.list_notes(limit=50)
        self.assertEqual(len(home_notes), 2)
        self.assertEqual(len(field_notes), 2)
        self.assertEqual({n["body"] for n in home_notes}, {n["body"] for n in field_notes})
        self.assertTrue((self.home_db.audio_dir / "field_voice.wav").is_file())
        self.assertTrue((self.field_db.images_dir / "home_img.jpg").is_file())

        # Verify pre-sync backup was created automatically
        backups = list((self.home_db.data_dir / "backups").glob("notebook_pre_sync_*.db"))
        self.assertGreaterEqual(len(backups), 1)

        # 4. Idempotency: syncing again transfers 0 changes & 0 media
        rep4 = sync_with_folder(self.field_db.db_path, self.field_db.data_dir, self.usb_folder)
        self.assertEqual(rep4.notes_added, 0)
        self.assertEqual(rep4.notes_updated, 0)
        self.assertEqual(rep4.media_pulled, 0)
        self.assertEqual(rep4.media_pushed, 0)

    def test_update_and_delete_tombstone_propagation(self) -> None:
        sec = self.home_svc.create_section("عام")
        n1 = self.home_svc.create_note("النسخة الأولى", section_id=sec["id"])
        n2 = self.home_svc.create_note("ملاحظة ستحذف", section_id=sec["id"])

        # Initial sync Home -> Field
        snap = export_snapshot(self.home_db.db_path, self.home_db.data_dir)
        merge_snapshot(self.field_db.db_path, self.field_db.data_dir, snap, create_backup=False)
        self.assertEqual(len(self.field_svc.list_notes(limit=50)), 2)

        # Wait briefly so timestamps are strictly newer
        time.sleep(0.05)

        # Field edits n1 and deletes n2
        field_notes = {n["body"]: n for n in self.field_svc.list_notes(limit=50)}
        self.field_svc.update_note(field_notes["النسخة الأولى"]["id"], body="النسخة المعدلة من الحقل")
        self.field_svc.delete_note(field_notes["ملاحظة ستحذف"]["id"])

        # Sync Field -> Home
        snap_field = export_snapshot(self.field_db.db_path, self.field_db.data_dir)
        rep = merge_snapshot(self.home_db.db_path, self.home_db.data_dir, snap_field, create_backup=False)
        self.assertEqual(rep.notes_updated, 1)
        self.assertEqual(rep.notes_deleted, 1)

        remaining = self.home_svc.list_notes(limit=50)
        self.assertEqual(len(remaining), 1)
        self.assertEqual(remaining[0]["body"], "النسخة المعدلة من الحقل")


if __name__ == "__main__":
    unittest.main()
