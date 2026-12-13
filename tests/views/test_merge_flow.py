"""
Integration tests for the modlist merge flow.

This module tests the merge handler in MainContent:
- Merge appends new mods to active list
- Cancel makes no changes
- Sort is called after merge
"""

from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from PySide6.QtCore import QCoreApplication
from PySide6.QtWidgets import QApplication, QDialog

from app.models.metadata.metadata_structure import AboutXmlMod, CaseInsensitiveStr
from app.services.mod_list_parser import ParsedModList
from app.views.merge_preview_dialog import MergePreviewDialog


@pytest.fixture
def metadata_controller(mock_metadata_controller: MagicMock) -> MagicMock:
    """MetadataController with test mod data."""
    mods = {
        key: AboutXmlMod(
            name=f"Mod {label}",
            package_id=CaseInsensitiveStr(f"author.mod{label.lower()}"),
            _mod_path=Path(f"/mods/{key}"),
        )
        for key, label in [
            ("uuid-a", "A"),
            ("uuid-b", "B"),
            ("uuid-c", "C"),
            ("uuid-d", "D"),
        ]
    }
    mock_metadata_controller.mods_metadata = mods
    mock_metadata_controller.get_mod.side_effect = mods.get
    return mock_metadata_controller


@contextmanager
def _patch_merge_handler(
    metadata_controller: MagicMock,
    imported_active: list[str],
    dialog_result: QDialog.DialogCode = QDialog.DialogCode.Accepted,
) -> Generator[None]:
    """Patch the file dialog, mod list parser, and preview dialog for merge tests."""
    metadata_controller.get_mods_from_list.return_value = (
        imported_active,
        [],
        {},
        [],
    )
    with (
        patch(
            "app.views.main_content_panel.dialogue.show_dialogue_file",
            return_value="/fake/mods.xml",
        ),
        patch(
            "app.views.main_content_panel.parse_mod_list_file",
            return_value=ParsedModList(
                package_ids=["author.modc"],
                game_version=None,
                known_expansions=[],
                source_format="mods_config_xml",
            ),
        ),
        patch.object(MergePreviewDialog, "exec", return_value=dialog_result),
    ):
        yield


class TestMergeHandlerIntegration:
    """Integration tests for _do_merge_list_file_xml on MainContent."""

    @pytest.fixture
    def main_content(
        self,
        metadata_controller: MagicMock,
        mock_settings_controller: MagicMock,
        qapp: QApplication | QCoreApplication,
    ) -> MagicMock:
        """Mock MainContent with the attributes the merge handler accesses."""
        mc = MagicMock()
        mc.metadata_controller = metadata_controller
        mc.mods_panel.active_mods_list.paths = ["uuid-a", "uuid-b"]
        mc.settings = mock_settings_controller.settings
        mc.duplicate_mods = {}
        mc.missing_mods = []
        return mc

    def test_merge_appends_new_mods_to_active(
        self,
        main_content: MagicMock,
        metadata_controller: MagicMock,
    ) -> None:
        """After merge, _insert_data_into_lists is called with the union."""
        from app.views.main_content_panel import MainContent

        with _patch_merge_handler(
            metadata_controller,
            imported_active=["uuid-b", "uuid-c", "uuid-d"],
        ):
            MainContent._do_merge_list_file_xml(main_content)

        main_content._insert_data_into_lists.assert_called_once()
        merged_active = main_content._insert_data_into_lists.call_args[0][0]
        assert merged_active == ["uuid-a", "uuid-b", "uuid-c", "uuid-d"]

    def test_merge_cancel_makes_no_changes(
        self,
        main_content: MagicMock,
        metadata_controller: MagicMock,
    ) -> None:
        """Cancelling the preview dialog leaves the active list unchanged."""
        from app.views.main_content_panel import MainContent

        with _patch_merge_handler(
            metadata_controller,
            imported_active=["uuid-c"],
            dialog_result=QDialog.DialogCode.Rejected,
        ):
            MainContent._do_merge_list_file_xml(main_content)

        main_content._insert_data_into_lists.assert_not_called()

    def test_merge_calls_sort(
        self,
        main_content: MagicMock,
        metadata_controller: MagicMock,
    ) -> None:
        """After merge, _do_sort is called directly."""
        from app.views.main_content_panel import MainContent

        with _patch_merge_handler(metadata_controller, imported_active=["uuid-c"]):
            MainContent._do_merge_list_file_xml(main_content)

        main_content._do_sort.assert_called_once()
