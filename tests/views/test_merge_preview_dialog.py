from pathlib import Path
from unittest.mock import MagicMock

import pytest
from PySide6.QtCore import QCoreApplication
from PySide6.QtWidgets import QApplication

from app.models.metadata.metadata_structure import AboutXmlMod, CaseInsensitiveStr
from app.views.merge_preview_dialog import MergePreviewDialog


def _make_mod(name: str, package_id: str, uuid: str) -> AboutXmlMod:
    return AboutXmlMod(
        name=name,
        package_id=CaseInsensitiveStr(package_id),
        _mod_path=Path(f"/mods/{uuid}"),
    )


@pytest.fixture
def metadata_controller(mock_metadata_controller: MagicMock) -> MagicMock:
    """Provide a mock MetadataController with test mod data."""
    mods = {
        "uuid-a": _make_mod("Mod A", "author.moda", "uuid-a"),
        "uuid-b": _make_mod("Mod B", "author.modb", "uuid-b"),
        "uuid-c": _make_mod("Mod C", "author.modc", "uuid-c"),
    }
    mock_metadata_controller.mods_metadata = mods
    mock_metadata_controller.get_mod.side_effect = mods.get
    return mock_metadata_controller


class TestMergePreviewDialogCategorization:
    def test_mixed_categories(
        self,
        metadata_controller: MagicMock,
        qapp: QApplication | QCoreApplication,
    ) -> None:
        dialog = MergePreviewDialog(
            new_mods=["uuid-a"],
            already_present=["uuid-b"],
            missing_packageids=["removed.mod", "private.mod"],
            metadata_controller=metadata_controller,
        )
        assert dialog.new_mod_count == 1
        assert dialog.already_present_count == 1
        assert dialog.missing_count == 2


class TestMergePreviewDialogButtonState:
    def test_merge_button_disabled_when_no_new_mods(
        self,
        metadata_controller: MagicMock,
        qapp: QApplication | QCoreApplication,
    ) -> None:
        dialog = MergePreviewDialog(
            new_mods=[],
            already_present=["uuid-a"],
            missing_packageids=[],
            metadata_controller=metadata_controller,
        )
        assert not dialog.merge_button.isEnabled()
        assert dialog.merge_button.toolTip() == "No new mods to add."


class TestMergePreviewDialogSections:
    def test_missing_section_visible_when_non_empty(
        self,
        metadata_controller: MagicMock,
        qapp: QApplication | QCoreApplication,
    ) -> None:
        dialog = MergePreviewDialog(
            new_mods=["uuid-a"],
            already_present=[],
            missing_packageids=["missing.mod"],
            metadata_controller=metadata_controller,
        )
        assert not dialog.missing_section.isHidden()

    def test_missing_section_hidden_when_empty(
        self,
        metadata_controller: MagicMock,
        qapp: QApplication | QCoreApplication,
    ) -> None:
        dialog = MergePreviewDialog(
            new_mods=["uuid-a"],
            already_present=[],
            missing_packageids=[],
            metadata_controller=metadata_controller,
        )
        assert dialog.missing_section.isHidden()

    def test_new_section_shows_mod_entries(
        self,
        metadata_controller: MagicMock,
        qapp: QApplication | QCoreApplication,
    ) -> None:
        dialog = MergePreviewDialog(
            new_mods=["uuid-a", "uuid-b"],
            already_present=[],
            missing_packageids=[],
            metadata_controller=metadata_controller,
        )
        assert dialog.new_section.list_widget.count() == 2
        assert dialog.new_section.list_widget.item(0).text() == "Mod A  (author.moda)"

    def test_already_present_section_shows_mod_entries(
        self,
        metadata_controller: MagicMock,
        qapp: QApplication | QCoreApplication,
    ) -> None:
        dialog = MergePreviewDialog(
            new_mods=[],
            already_present=["uuid-a", "uuid-c"],
            missing_packageids=[],
            metadata_controller=metadata_controller,
        )
        assert dialog.already_present_section.list_widget.count() == 2
