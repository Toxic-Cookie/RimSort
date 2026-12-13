"""Tests for WindowManager missing publishedfileid filtering and BaseModsPanel checks."""

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from PySide6.QtGui import QStandardItem, QStandardItemModel

from app.models.metadata.metadata_structure import (
    AboutXmlMod,
    CaseInsensitiveStr,
    ListedMod,
    ModType,
)
from app.services.window_manager import WindowManager
from app.utils.mod_info import LOCAL, STEAM, STEAM_CMD
from app.windows.base_mods_panel import BaseModsPanel, ColumnIndex


def _make_about_mod(
    package_id: str,
    mod_type: ModType,
    pfid: int | None = None,
) -> AboutXmlMod:
    mod = AboutXmlMod(
        name=package_id,
        package_id=CaseInsensitiveStr(package_id),
        _mod_type=mod_type,
        _mod_path=Path(f"/mods/{package_id}"),
    )
    if pfid is not None:
        mod.__dict__["published_file_id"] = pfid
    else:
        mod.__dict__["published_file_id"] = None
    return mod


class TestWindowManagerMissingPublishFieldId:
    def test_only_flags_workshop_and_steamcmd_mods_without_pfid(
        self, mock_metadata_controller: MagicMock
    ) -> None:
        mock_metadata_controller.mods_metadata = {
            "/ws/missing": _make_about_mod("ws.missing", ModType.STEAM_WORKSHOP, None),
            "/ws/present": _make_about_mod(
                "ws.present", ModType.STEAM_WORKSHOP, 123456
            ),
            "/steamcmd/missing": _make_about_mod(
                "steamcmd.missing", ModType.STEAM_CMD, None
            ),
            "/local/mod": _make_about_mod("local.mod", ModType.LOCAL, None),
            "/git/mod": _make_about_mod("git.mod", ModType.GIT, None),
            "/ludeon/core": _make_about_mod(
                "ludeon.rimworld", ModType.LUDEON, None
            ),
            "/unknown/mod": _make_about_mod("unknown.mod", ModType.UNKNOWN, None),
            "/local/invalid": ListedMod(
                name="invalid",
                _mod_type=ModType.LOCAL,
                _mod_path=Path("/local/invalid"),
            ),
            "/ws/ignored": _make_about_mod("ws.ignored", ModType.STEAM_WORKSHOP, None),
        }
        mock_metadata_controller.mods_metadata["/local/invalid"].__dict__[
            "published_file_id"
        ] = None

        wm = WindowManager(mock_metadata_controller)
        with patch(
            "app.services.window_manager.IgnoreManager.load_ignored_mods",
            return_value={"ws.ignored"},
        ):
            result = wm.get_missing_publishfieldid_paths()

        assert result == ["/ws/missing", "/steamcmd/missing"]


class TestBaseModsPanelRowHasMissingPfid:
    @pytest.mark.parametrize(
        ("source", "pfid", "expected"),
        [
            (STEAM, "", True),
            (STEAM_CMD, "", True),
            (STEAM, "12345", False),
            (STEAM_CMD, "12345", False),
            (LOCAL, "", False),
            ("git", "", False),
            ("expansion", "", False),
        ],
    )
    def test_non_explicit_mode_checks_source_column(
        self,
        source: str,
        pfid: str,
        expected: bool,
    ) -> None:
        model = QStandardItemModel(1, ColumnIndex.SOURCE.value + 1)
        model.setItem(0, ColumnIndex.PUBLISHED_FILE_ID.value, QStandardItem(pfid))
        model.setItem(0, ColumnIndex.SOURCE.value, QStandardItem(source))

        stub = MagicMock()
        stub.editor_model = model

        assert (
            BaseModsPanel._row_has_missing_pfid(stub, 0, None, False) is expected
        )

    def test_non_explicit_mode_returns_false_without_source_column(self) -> None:
        model = QStandardItemModel(1, ColumnIndex.PUBLISHED_FILE_ID.value + 1)
        model.setItem(0, ColumnIndex.PUBLISHED_FILE_ID.value, QStandardItem(""))

        stub = MagicMock()
        stub.editor_model = model

        assert BaseModsPanel._row_has_missing_pfid(stub, 0, None, False) is False
