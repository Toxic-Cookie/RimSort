import gzip
import json
from collections.abc import Generator
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, Mock

import pytest
from PySide6.QtCore import QObject

from app.models.divider import inject_dividers_comment_into_xml
from app.services.modlist_history_service import ModlistHistoryService
from app.views import dialogue
from app.views.main_content_panel import MainContent


@pytest.fixture
def main_content(
    monkeypatch: pytest.MonkeyPatch,
    qapp: Any,
    mock_settings_controller: MagicMock,
    mock_metadata_controller: MagicMock,
    mock_steamcmd_interface: MagicMock,
) -> Generator[MainContent]:
    QObject.__setattr__(
        mock_settings_controller.settings,
        "active_mods_dividers",
        [
            {
                "uuid": "__divider__combat",
                "name": "Combat mods",
                "collapsed": False,
                "index": 2,
            }
        ],
    )
    save_mock = MagicMock()
    mock_settings_controller.settings.save = save_mock
    mc = MainContent(
        mock_settings_controller.settings,
        metadata_controller=mock_metadata_controller,
    )
    mc._test_save_mock = save_mock  # type: ignore[attr-defined]
    # Patch the mangled names the class actually invokes; PySide6 6.12 no
    # longer resolves the literal "__duplicate_mods_prompt" through
    # QObject attribute lookup, and patching the mangled name is what
    # actually intercepts the call.
    monkeypatch.setattr(mc, "_MainContent__duplicate_mods_prompt", Mock())
    monkeypatch.setattr(mc, "_MainContent__missing_mods_prompt", Mock())
    monkeypatch.setattr(mc, "_insert_data_into_lists", Mock())
    yield mc
    mc.deleteLater()
    qapp.processEvents()
    MainContent._instance = None


def test_importing_xml_mod_list_clears_stale_dividers(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    main_content: MainContent,
    mock_metadata_controller: MagicMock,
) -> None:
    """Loading a normal RimWorld XML list cannot preserve RimSort-only dividers.

    If stale divider state survives the import, dividers from the previous list are
    reinserted at old numeric positions in the newly imported list. That is the
    behavior reported in RimSort/RimSort#2284.
    """
    imported_list = tmp_path / "different-list.xml"
    imported_list.write_text("<ModsConfigData></ModsConfigData>")
    monkeypatch.setattr(
        dialogue, "show_dialogue_file", Mock(return_value=str(imported_list))
    )
    mock_metadata_controller.get_mods_from_list.return_value = (
        ["uuid.mod.a", "uuid.mod.b"],
        ["uuid.mod.c"],
        {},
        {},
    )

    main_content._do_import_list_file_xml()

    assert main_content.settings.active_mods_dividers == []
    main_content._test_save_mock.assert_called()  # type: ignore[attr-defined]


def test_appending_xml_mod_list_appends_only_new_mods(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    main_content: MainContent,
    mock_metadata_controller: MagicMock,
) -> None:
    """Test that appending an XML mod list only adds new active mods and removes them from inactive."""
    imported_list = tmp_path / "ModsConfig.xml"
    imported_list.write_text(
        "<savedModList><meta><modIds><li>existing.mod.a</li>"
        "<li>appended.mod.c</li><li>new.mod.e</li></modIds></meta></savedModList>",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        dialogue, "show_dialogue_file", Mock(return_value=str(imported_list))
    )

    # Set initial lists
    main_content.mods_panel.active_mods_list.paths = [
        "existing.mod.a",
        "existing.mod.b",
    ]
    main_content.mods_panel.inactive_mods_list.paths = [
        "appended.mod.c",
        "inactive.mod.d",
    ]

    # Mock get_mods_from_list output: active has a duplicate (a), a moved mod (c), and a new mod (e)
    mock_metadata_controller.get_mods_from_list.return_value = (
        ["existing.mod.a", "appended.mod.c", "new.mod.e"],
        ["inactive.mod.d"],
        {},
        {},
    )

    main_content._do_append_list_file_xml()

    mock_metadata_controller.get_mods_from_list.assert_called_once_with(
        mod_list=["existing.mod.a", "appended.mod.c", "new.mod.e"]
    )
    main_content._insert_data_into_lists.assert_called_once_with(  # type: ignore[attr-defined]
        ["existing.mod.a", "existing.mod.b", "appended.mod.c", "new.mod.e"],
        ["inactive.mod.d"],
    )


def test_import_save_resolves_ids_from_a_compressed_single_mod_save(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    main_content: MainContent,
    mock_metadata_controller: MagicMock,
) -> None:
    save = tmp_path / "colony.rws"
    save.write_bytes(
        gzip.compress(
            b"<savegame><meta><modIds><li>a.mod</li></modIds></meta></savegame>"
        )
    )
    monkeypatch.setattr(dialogue, "show_dialogue_file", Mock(return_value=str(save)))
    mock_metadata_controller.get_mods_from_list.return_value = (
        ["active"],
        ["inactive"],
        {},
        [],
    )

    main_content._do_import_list_from_save_file()

    mock_metadata_controller.get_mods_from_list.assert_called_once_with(
        mod_list=["a.mod"]
    )
    main_content._insert_data_into_lists.assert_called_once_with(  # type: ignore[attr-defined]
        ["active"], ["inactive"]
    )


def _run_import_file(
    monkeypatch: pytest.MonkeyPatch,
    file_path: Path,
    main_content: MainContent,
    mock_metadata_controller: MagicMock,
) -> None:
    monkeypatch.setattr(
        dialogue, "show_dialogue_file", Mock(return_value=str(file_path))
    )
    mock_metadata_controller.get_mods_from_list.return_value = (
        ["uuid.mod.a", "uuid.mod.b"],
        [],
        {},
        [],
    )
    main_content._do_import_list_file_xml()


def test_importing_xml_with_embedded_dividers_restores_them(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    main_content: MainContent,
    mock_metadata_controller: MagicMock,
) -> None:
    """Exported RimSort XML files carry dividers in a comment and restore them on import."""
    embedded_dividers = [
        {
            "uuid": "__divider__qol",
            "name": "QoL",
            "collapsed": True,
            "index": 1,
            "anchor_package_ids": ["mod.b"],
        }
    ]
    xml_body = inject_dividers_comment_into_xml(
        "<ModsConfigData><version>1.6</version>"
        "<activeMods><li>mod.a</li><li>mod.b</li></activeMods></ModsConfigData>",
        embedded_dividers,
    )
    imported_list = tmp_path / "with-dividers.xml"
    imported_list.write_text(xml_body, encoding="utf-8")
    _run_import_file(monkeypatch, imported_list, main_content, mock_metadata_controller)

    assert len(main_content.settings.active_mods_dividers) == 1
    assert main_content.settings.active_mods_dividers[0]["name"] == "QoL"
    assert main_content.settings.active_mods_dividers[0]["collapsed"] is True
    assert main_content.settings.active_mods_dividers[0]["anchor_package_ids"] == [
        "mod.b"
    ]


def test_importing_json_modlist_restores_dividers(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    main_content: MainContent,
    mock_metadata_controller: MagicMock,
) -> None:
    json_list = tmp_path / "snapshot.json"
    json_list.write_text(
        json.dumps(
            {
                "version": "1.6",
                "activeMods": ["mod.a", "mod.b"],
                "knownExpansions": [],
                "dividers": [
                    {
                        "uuid": "__divider__core",
                        "name": "Core",
                        "collapsed": False,
                        "index": 0,
                        "anchor_package_ids": ["mod.a"],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    _run_import_file(monkeypatch, json_list, main_content, mock_metadata_controller)

    assert len(main_content.settings.active_mods_dividers) == 1
    assert main_content.settings.active_mods_dividers[0]["name"] == "Core"


def test_export_xml_embeds_dividers_comment(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    main_content: MainContent,
) -> None:
    exported = tmp_path / "saved-list.xml"
    monkeypatch.setattr(
        dialogue, "show_dialogue_file", Mock(return_value=str(exported))
    )
    dividers = [
        {
            "uuid": "__divider__1",
            "name": "Combat",
            "collapsed": False,
            "index": 1,
            "anchor_package_ids": ["mod.combat"],
        }
    ]
    monkeypatch.setattr(
        main_content.mods_panel.active_mods_list,
        "get_dividers_data",
        Mock(return_value=dividers),
    )
    export_spy = Mock()
    monkeypatch.setattr(
        main_content._import_export_service, "export_to_xml", export_spy
    )

    main_content._do_export_list_file_xml()

    export_spy.assert_called_once()
    assert export_spy.call_args.kwargs["dividers"] == dividers


def test_history_snapshot_persists_and_loads_dividers(
    tmp_path: Path,
    mock_app_info: None,
    mock_settings_controller: MagicMock,
    mock_metadata_controller: MagicMock,
) -> None:
    mock_metadata_controller.game_version = "1.6"
    mock_metadata_controller.get_mod.return_value = None
    settings = mock_settings_controller.settings
    settings.active_mods_dividers = [
        {
            "uuid": "__divider__h",
            "name": "HistorySection",
            "collapsed": True,
            "index": 0,
            "anchor_package_ids": ["a.mod"],
        }
    ]
    service = ModlistHistoryService(mock_metadata_controller, settings)

    written = service.write_snapshot(["a.mod", "b.mod"], ["c.mod"])
    assert written is not None
    assert len(written.dividers) == 1
    assert written.dividers[0]["name"] == "HistorySection"

    loaded = service.load_snapshot(written.path)
    assert loaded.dividers == written.dividers
