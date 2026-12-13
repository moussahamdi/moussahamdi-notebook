"""Modal dialogs package."""

from notebook_app.ui.dialogs.about_dialog import AboutDialog
from notebook_app.ui.dialogs.calendar_dialog import CalendarDialog
from notebook_app.ui.dialogs.command_palette import CommandPaletteDialog, PaletteCommand
from notebook_app.ui.dialogs.currency_dialog import CurrencyRatesDialog
from notebook_app.ui.dialogs.map_picker_dialog import SatelliteMapPickerDialog
from notebook_app.ui.dialogs.note_dialog import (
    DescriptionEditorDialog,
    ImageDescriptorDialog,
    NoteEditorDialog,
    SectionEditorDialog,
)
from notebook_app.ui.dialogs.search_dialog import SearchEngineDialog
from notebook_app.ui.dialogs.statistics_dialog import StatisticsDialog
from notebook_app.ui.dialogs.unit_converter_dialog import UnitConverterDialog

__all__ = [
    "AboutDialog", "CalendarDialog", "CommandPaletteDialog", "PaletteCommand",
    "CurrencyRatesDialog", "SatelliteMapPickerDialog",
    "DescriptionEditorDialog", "ImageDescriptorDialog", "NoteEditorDialog", "SectionEditorDialog",
    "SearchEngineDialog", "StatisticsDialog", "UnitConverterDialog",
]
