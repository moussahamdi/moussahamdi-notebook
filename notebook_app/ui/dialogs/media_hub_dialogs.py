"""Shared Desktop dialogs for Visual Properties / Contact Linking and Document Scanner Studio."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from notebook_app.core.i18n import I18n
from notebook_app.services.media_hub_service import DocumentScannerEngine
from notebook_app.services.note_service import NoteService


class DocumentScannerDialog(QDialog):
    """Interactive Offline Document & Handwritten Note Scanner Studio (Pure-Qt QImage)."""

    def __init__(
        self,
        source_path: str | Path,
        i18n: I18n,
        *,
        initial_mode: str = "document_color",
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.i18n = i18n
        self.is_ar = i18n.lang == "ar"
        self.source_path = Path(source_path)
        self._source_image = QImage(str(self.source_path))
        self._mode = initial_mode
        self._rotation_turns = 0
        self._crop_top = 0.0
        self._crop_bottom = 0.0
        self._crop_left = 0.0
        self._crop_right = 0.0
        self.output_path: Path | None = None

        self.setLayoutDirection(Qt.RightToLeft if i18n.is_rtl else Qt.LeftToRight)
        self.setWindowTitle(
            "📄 استوديو تحويل الصور إلى مستندات وملاحظات يدوية"
            if self.is_ar
            else "📄 Document & Handwritten Note Scanner Studio"
        )
        self.resize(860, 640)

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(10)

        # Preview area
        self.lbl_preview = QLabel()
        self.lbl_preview.setAlignment(Qt.AlignCenter)
        self.lbl_preview.setMinimumHeight(360)
        self.lbl_preview.setStyleSheet("background:#111; border-radius:12px; padding:8px;")
        root.addWidget(self.lbl_preview, 1)

        # Filter mode buttons
        mode_row = QHBoxLayout()
        mode_row.setSpacing(6)
        modes = [
            ("document_color", "📄 مستند ملون" if self.is_ar else "📄 Crisp Doc"),
            ("handwritten_boost", "✍️ خط يد واضح" if self.is_ar else "✍️ Handwritten"),
            ("black_and_white", "🖨️ أبيض وأسود" if self.is_ar else "🖨️ B&W Scan"),
            ("grayscale", "🎞️ رمادي" if self.is_ar else "🎞️ Grayscale"),
            ("original", "🖼️ الأصلي" if self.is_ar else "🖼️ Original"),
        ]
        self._mode_btns: dict[str, QPushButton] = {}
        for m_key, m_label in modes:
            btn = QPushButton(m_label)
            btn.setCheckable(True)
            btn.setChecked(m_key == self._mode)
            btn.setObjectName("ToggleChip")
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda _=False, mk=m_key: self._set_mode(mk))
            self._mode_btns[m_key] = btn
            mode_row.addWidget(btn)

        btn_rot = QPushButton("↻ تدوير 90°" if self.is_ar else "↻ Rotate 90°")
        btn_rot.setObjectName("SecondaryBtn")
        btn_rot.setCursor(Qt.PointingHandCursor)
        btn_rot.clicked.connect(self._rotate_90)
        mode_row.addWidget(btn_rot)
        mode_row.addStretch(1)
        root.addLayout(mode_row)

        # Margin trim sliders (frame textbook page / handwritten sheet cleanly)
        crop_row = QHBoxLayout()
        crop_row.setSpacing(10)
        self._sl_top = self._make_crop_slider("أعلى" if self.is_ar else "Top", crop_row)
        self._sl_bottom = self._make_crop_slider("أسفل" if self.is_ar else "Bottom", crop_row)
        self._sl_left = self._make_crop_slider("يسار" if self.is_ar else "Left", crop_row)
        self._sl_right = self._make_crop_slider("يمين" if self.is_ar else "Right", crop_row)
        root.addLayout(crop_row)

        # Footer action buttons
        foot = QHBoxLayout()
        foot.addStretch(1)
        btn_cancel = QPushButton(i18n.t("btn_cancel"))
        btn_cancel.setObjectName("SecondaryBtn")
        btn_cancel.clicked.connect(self.reject)
        foot.addWidget(btn_cancel)

        btn_apply = QPushButton("✓ اعتماد وحفظ المستند" if self.is_ar else "✓ Apply & Use Scan")
        btn_apply.setObjectName("NbPrimaryBtn")
        btn_apply.clicked.connect(self._on_apply)
        foot.addWidget(btn_apply)
        root.addLayout(foot)

        self._refresh_preview()

    def _make_crop_slider(self, label: str, parent_lay: QHBoxLayout) -> QSlider:
        col = QVBoxLayout()
        col.setSpacing(2)
        lbl = QLabel(label)
        lbl.setAlignment(Qt.AlignCenter)
        col.addWidget(lbl)
        sl = QSlider(Qt.Horizontal)
        sl.setRange(0, 35)
        sl.setValue(0)
        sl.sliderReleased.connect(self._on_crop_changed)
        sl.valueChanged.connect(self._on_crop_changed)
        col.addWidget(sl)
        parent_lay.addLayout(col, 1)
        return sl

    def _set_mode(self, mode_key: str) -> None:
        self._mode = mode_key
        for k, b in self._mode_btns.items():
            b.setChecked(k == mode_key)
        self._refresh_preview()

    def _rotate_90(self) -> None:
        self._rotation_turns = (self._rotation_turns + 1) % 4
        self._refresh_preview()

    def _on_crop_changed(self) -> None:
        self._crop_top = self._sl_top.value() / 100.0
        self._crop_bottom = self._sl_bottom.value() / 100.0
        self._crop_left = self._sl_left.value() / 100.0
        self._crop_right = self._sl_right.value() / 100.0
        self._refresh_preview()

    def _refresh_preview(self) -> None:
        if self._source_image.isNull():
            self.lbl_preview.setText("تعذر تحميل الصورة" if self.is_ar else "Could not load image")
            return
        processed = DocumentScannerEngine.process_qimage(
            self._source_image,
            mode=self._mode,
            rotation_turns=self._rotation_turns,
            crop_left=self._crop_left,
            crop_top=self._crop_top,
            crop_right=self._crop_right,
            crop_bottom=self._crop_bottom,
            max_dim=900,
        )
        pm = QPixmap.fromImage(processed)
        if not pm.isNull():
            self.lbl_preview.setPixmap(
                pm.scaled(760, 400, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            )

    def _on_apply(self) -> None:
        self.output_path = DocumentScannerEngine.process_file_to_temp(
            self.source_path,
            mode=self._mode,
            rotation_turns=self._rotation_turns,
            crop_left=self._crop_left,
            crop_top=self._crop_top,
            crop_right=self._crop_right,
            crop_bottom=self._crop_bottom,
        )
        self.accept()


class MediaMetadataDialog(QDialog):
    """Shared dialog for tagging Visual Properties (flower/carpet/wall color),
    Classifications, and Linked Contacts on both Photos and 8-second Video Reels."""

    def __init__(
        self,
        service: NoteService,
        i18n: I18n,
        *,
        is_video: bool,
        initial_caption: str = "",
        initial_media_kind: str = "photo",
        initial_category: str = "",
        initial_properties: list[dict[str, str]] | None = None,
        initial_objects: str = "",
        initial_actions: str = "",
        initial_contact_ids: list[int] | None = None,
        initial_extra_people: str = "",
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.service = service
        self.i18n = i18n
        self.is_ar = i18n.lang == "ar"
        self.is_video = is_video
        self._properties: list[dict[str, str]] = [dict(p) for p in (initial_properties or [])]
        self._selected_contact_ids: set[int] = set(int(x) for x in (initial_contact_ids or []))
        self.result_data: dict[str, Any] | None = None

        self.setLayoutDirection(Qt.RightToLeft if i18n.is_rtl else Qt.LeftToRight)
        self.setWindowTitle(
            ("🎬 خصائص وذكريات مقطع الفيديو (8 ثوانٍ)" if is_video else "🖼️ خصائص وتصنيف الصورة / المستند")
            if self.is_ar
            else ("🎬 Video Reel Properties & Memories" if is_video else "🖼️ Photo / Document Note Properties")
        )
        self.resize(660, 620)

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(10)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        body_w = QWidget()
        lay = QVBoxLayout(body_w)
        lay.setContentsMargins(2, 2, 2, 2)
        lay.setSpacing(10)
        scroll.setWidget(body_w)
        root.addWidget(scroll, 1)

        # 1. Caption
        lay.addWidget(QLabel(
            ("وصف الملاحظة المرئية (الفيديو):" if is_video else "عنوان / ملاحظة الصورة:")
            if self.is_ar
            else ("Video Note Caption:" if is_video else "Photo / Document Note Title:")
        ))
        self.ed_caption = QLineEdit(initial_caption)
        lay.addWidget(self.ed_caption)

        # 2. Kind (only for images) + Category
        kind_cat = QHBoxLayout()
        self.cmb_kind = QComboBox()
        if not is_video:
            self.cmb_kind.addItem("🖼️ صورة ملاحظة" if self.is_ar else "🖼️ Photo Note", "photo")
            self.cmb_kind.addItem("📄 مستند محوّل" if self.is_ar else "📄 Scanned Document", "document")
            self.cmb_kind.addItem("✍️ ملاحظة يدوية" if self.is_ar else "✍️ Handwritten Note", "handwritten")
            idx = max(0, self.cmb_kind.findData(initial_media_kind))
            self.cmb_kind.setCurrentIndex(idx)
            kind_cat.addWidget(self.cmb_kind, 1)

        self.ed_category = QLineEdit(initial_category)
        self.ed_category.setPlaceholderText(
            "التصنيف (مثل: محاضرات، نباتات، ذكريات...)" if self.is_ar else "Category (e.g. Lectures, Plants, Memories...)"
        )
        kind_cat.addWidget(self.ed_category, 2)
        lay.addLayout(kind_cat)

        # Quick category preset chips
        cat_presets = (
            ["ذكريات", "منزل", "نباتات", "دراسة", "عمل", "عام"] if is_video
            else ["محاضرات", "ملاحظات يدوية", "مستندات دراسية", "نباتات", "ذكريات", "عمل"]
        ) if self.is_ar else (
            ["Memories", "Home", "Plants", "Study", "Work", "General"] if is_video
            else ["Lectures", "Handwritten", "Student Docs", "Plants", "Memories", "Work"]
        )
        cat_chips = QHBoxLayout()
        cat_chips.setSpacing(4)
        for c_txt in cat_presets:
            b = QPushButton(c_txt)
            b.setObjectName("ToggleChip")
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, t=c_txt: self.ed_category.setText(t))
            cat_chips.addWidget(b)
        cat_chips.addStretch(1)
        lay.addLayout(cat_chips)

        # 3. Structured Visual Properties (flower color, carpet color, wall color...)
        lay.addWidget(QLabel(
            "🎨 الخصائص البصرية لسهولة الاسترجاع (مثل: لون الزهرة، لون السجادة، لون الحائط):"
            if self.is_ar
            else "🎨 Visual Properties for easy retrieval (e.g. Flower Color, Carpet Color, Wall Color):"
        ))
        prop_presets = (
            ["لون السجادة", "لون الحائط", "لون الزهرة", "المكان", "اللون"] if is_video
            else ["لون الزهرة", "نوع النبات", "المادة/المقرر", "لون الحائط", "المكان"]
        ) if self.is_ar else (
            ["Carpet Color", "Wall Color", "Flower Color", "Place", "Color"] if is_video
            else ["Flower Color", "Plant Type", "Subject", "Wall Color", "Place"]
        )
        preset_row = QHBoxLayout()
        preset_row.setSpacing(4)
        for pk in prop_presets:
            b = QPushButton(f"+ {pk}")
            b.setObjectName("ToggleChip")
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, k=pk: self._fill_prop_key(k))
            preset_row.addWidget(b)
        preset_row.addStretch(1)
        lay.addLayout(preset_row)

        add_prop_row = QHBoxLayout()
        self.ed_prop_key = QLineEdit()
        self.ed_prop_key.setPlaceholderText("الخاصية (مثل: لون السجادة)" if self.is_ar else "Property (e.g. Carpet Color)")
        self.ed_prop_val = QLineEdit()
        self.ed_prop_val.setPlaceholderText("القيمة (مثل: أحمر)" if self.is_ar else "Value (e.g. Red)")
        self.ed_prop_val.returnPressed.connect(self._add_property)
        btn_add_prop = QPushButton("＋ إضافة" if self.is_ar else "+ Add")
        btn_add_prop.setObjectName("SecondaryBtn")
        btn_add_prop.clicked.connect(self._add_property)
        add_prop_row.addWidget(self.ed_prop_key, 1)
        add_prop_row.addWidget(self.ed_prop_val, 1)
        add_prop_row.addWidget(btn_add_prop)
        lay.addLayout(add_prop_row)

        self.lst_props = QListWidget()
        self.lst_props.setMaximumHeight(100)
        lay.addWidget(self.lst_props)
        btn_rm_prop = QPushButton("🗑️ حذف الخاصية المحددة" if self.is_ar else "🗑️ Remove Selected Property")
        btn_rm_prop.setObjectName("SecondaryBtn")
        btn_rm_prop.clicked.connect(self._remove_selected_property)
        lay.addWidget(btn_rm_prop, alignment=Qt.AlignLeading)
        self._refresh_props_list()

        # 4. Linked Contacts (People appearing in video/photo as memories)
        contacts_hdr = QHBoxLayout()
        contacts_hdr.addWidget(QLabel(
            "👥 ربط جهات الاتصال (الأشخاص المتواجدون كذكريات):"
            if self.is_ar
            else "👥 Link Contacts (People appearing as memories):"
        ))
        contacts_hdr.addStretch(1)
        btn_new_contact = QPushButton("＋ جهة اتصال جديدة" if self.is_ar else "+ New Contact")
        btn_new_contact.setObjectName("SecondaryBtn")
        btn_new_contact.clicked.connect(self._create_quick_contact)
        contacts_hdr.addWidget(btn_new_contact)
        lay.addLayout(contacts_hdr)

        self.lst_contacts = QListWidget()
        self.lst_contacts.setMaximumHeight(110)
        lay.addWidget(self.lst_contacts)
        self._load_contacts()

        self.ed_extra_people = QLineEdit(initial_extra_people)
        self.ed_extra_people.setPlaceholderText(
            "أسماء أشخاص إضافيين (اختياري)" if self.is_ar else "Additional people names (optional)"
        )
        lay.addWidget(self.ed_extra_people)

        obj_act = QHBoxLayout()
        self.ed_objects = QLineEdit(initial_objects)
        self.ed_objects.setPlaceholderText("الأشياء الظاهرة" if self.is_ar else "Objects")
        self.ed_actions = QLineEdit(initial_actions)
        self.ed_actions.setPlaceholderText("الأحداث / الأفعال" if self.is_ar else "Actions")
        obj_act.addWidget(self.ed_objects, 1)
        obj_act.addWidget(self.ed_actions, 1)
        lay.addLayout(obj_act)

        # Footer buttons
        foot = QHBoxLayout()
        foot.addStretch(1)
        btn_cancel = QPushButton(i18n.t("btn_cancel"))
        btn_cancel.setObjectName("SecondaryBtn")
        btn_cancel.clicked.connect(self.reject)
        foot.addWidget(btn_cancel)
        btn_save = QPushButton(f"✓ {i18n.t('btn_save')}")
        btn_save.setObjectName("NbPrimaryBtn")
        btn_save.clicked.connect(self._on_save)
        foot.addWidget(btn_save)
        root.addLayout(foot)

    def _fill_prop_key(self, key: str) -> None:
        self.ed_prop_key.setText(key)
        self.ed_prop_val.setFocus()

    def _add_property(self) -> None:
        k = self.ed_prop_key.text().strip()
        v = self.ed_prop_val.text().strip()
        if not k and not v:
            return
        self._properties.append({"key": k, "value": v})
        self.ed_prop_key.clear()
        self.ed_prop_val.clear()
        self._refresh_props_list()

    def _remove_selected_property(self) -> None:
        row = self.lst_props.currentRow()
        if 0 <= row < len(self._properties):
            self._properties.pop(row)
            self._refresh_props_list()

    def _refresh_props_list(self) -> None:
        self.lst_props.clear()
        for p in self._properties:
            txt = f"{p['key']}: {p['value']}" if p["key"] else p["value"]
            self.lst_props.addItem(f"🎨 {txt}")

    def _load_contacts(self) -> None:
        self.lst_contacts.clear()
        for c in self.service.media_hub.list_contacts_for_linking():
            cid = int(c["note_id"])
            label = f"👤 {c['full_name']}" + (f" ({c['phone']})" if c["phone"] else "")
            item = QListWidgetItem(label)
            item.setData(Qt.UserRole, cid)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked if cid in self._selected_contact_ids else Qt.Unchecked)
            self.lst_contacts.addItem(item)

    def _create_quick_contact(self) -> None:
        name, ok = QInputDialog.getText(
            self,
            "إضافة جهة اتصال سريعة" if self.is_ar else "Quick Add Contact",
            "الاسم الكامل:" if self.is_ar else "Full Name:",
        )
        if not ok or not name.strip():
            return
        phone, _ = QInputDialog.getText(
            self,
            "إضافة جهة اتصال سريعة" if self.is_ar else "Quick Add Contact",
            "رقم الهاتف (اختياري):" if self.is_ar else "Phone (optional):",
        )
        try:
            created = self.service.media_hub.create_quick_contact(name.strip(), phone.strip())
            self._selected_contact_ids.add(int(created["note_id"]))
            self._load_contacts()
        except Exception as exc:
            QMessageBox.warning(self, self.i18n.t("app_title"), str(exc))

    def _on_save(self) -> None:
        if self.ed_prop_key.text().strip() or self.ed_prop_val.text().strip():
            self._add_property()
        selected_ids: list[int] = []
        for i in range(self.lst_contacts.count()):
            it = self.lst_contacts.item(i)
            if it.checkState() == Qt.Checked:
                selected_ids.append(int(it.data(Qt.UserRole)))
        self.result_data = {
            "caption": self.ed_caption.text().strip(),
            "media_kind": str(self.cmb_kind.currentData() or "photo") if not self.is_video else "video",
            "category": self.ed_category.text().strip(),
            "properties": list(self._properties),
            "objects": self.ed_objects.text().strip(),
            "actions": self.ed_actions.text().strip(),
            "contact_ids": selected_ids,
            "extra_people": self.ed_extra_people.text().strip(),
        }
        self.accept()
