"""Tests for mod-anchored divider codec, XML comment round-trip, and placement."""

from pathlib import Path
from typing import Any

from app.models.divider import (
    encode_dividers_xml_comment,
    extract_dividers_from_xml_text,
    inject_dividers_comment_into_xml,
    normalize_dividers,
    resolve_divider_insertion_plan,
)
from app.models.instance import Instance
from app.models.settings import Settings
from app.services.mod_list_parser import parse_mod_list_file
from app.utils.schema import ModsConfigStatus, read_mods_config


def _apply_plan(mods: list[str], dividers: list[dict[str, Any]]) -> list[str]:
    result = list(mods)
    for row, div in resolve_divider_insertion_plan(dividers, mods):
        result.insert(row, f"[{div['name']}]")
    return result


class TestDividerXmlCommentCodec:
    def test_xml_comment_roundtrip_and_rimworld_compatibility(
        self, tmp_path: Path
    ) -> None:
        dividers = [
            {
                "uuid": "__divider__1",
                "name": "--- Core -- Libs ---",
                "collapsed": True,
                "index": 0,
                "anchor_package_ids": ["ludeon.rimworld", "brrainz.harmony"],
            },
            {
                "uuid": "__divider__2",
                "name": "Combat",
                "collapsed": False,
                "index": 3,
                "anchor_package_ids": ["ceteam.combatextended"],
                "after_package_id": "brrainz.harmony",
            },
        ]
        base_xml = (
            '<?xml version="1.0" ?>\n'
            "<ModsConfigData>\n"
            "  <version>1.6.4543</version>\n"
            "  <activeMods>\n"
            "    <li>ludeon.rimworld</li>\n"
            "    <li>brrainz.harmony</li>\n"
            "    <li>ceteam.combatextended</li>\n"
            "  </activeMods>\n"
            "</ModsConfigData>\n"
        )

        comment = encode_dividers_xml_comment(dividers)
        assert comment.startswith("<!-- rimsort:dividers ")
        assert comment.endswith(" -->")
        # Inner comment body must not contain raw "--" (W3C XML 1.0 §2.5)
        inner = comment[4:-3]
        assert "--" not in inner

        embedded = inject_dividers_comment_into_xml(base_xml, dividers)
        out_file = tmp_path / "exported.xml"
        out_file.write_text(embedded, encoding="utf-8")

        # Strict RimWorld ModsConfig reader still validates cleanly
        strict_read = read_mods_config(out_file)
        assert strict_read.status is ModsConfigStatus.VALID
        assert strict_read.package_ids == (
            "ludeon.rimworld",
            "brrainz.harmony",
            "ceteam.combatextended",
        )

        # RimSort parser extracts the exact dividers back out
        parsed = parse_mod_list_file(out_file)
        assert parsed.package_ids == [
            "ludeon.rimworld",
            "brrainz.harmony",
            "ceteam.combatextended",
        ]
        assert len(parsed.dividers) == 2
        assert parsed.dividers[0]["name"] == "--- Core -- Libs ---"
        assert parsed.dividers[0]["collapsed"] is True
        assert parsed.dividers[1]["name"] == "Combat"
        assert parsed.dividers[1]["anchor_package_ids"] == ["ceteam.combatextended"]

    def test_malformed_xml_comment_returns_empty_without_raising(self) -> None:
        bad_xml = "<ModsConfigData><!-- rimsort:dividers {not-json --></ModsConfigData>"
        assert extract_dividers_from_xml_text(bad_xml) == []


class TestDividerAnchoringResolution:
    def test_reanchors_dividers_above_earliest_surviving_mod_after_sort(self) -> None:
        dividers = [
            {
                "uuid": "__divider__a",
                "name": "Frameworks",
                "collapsed": False,
                "index": 0,
                "anchor_package_ids": ["mod.fw1", "mod.fw2"],
            },
            {
                "uuid": "__divider__b",
                "name": "Combat",
                "collapsed": True,
                "index": 3,
                "anchor_package_ids": ["mod.ce", "mod.ce.guns"],
                "after_package_id": "mod.fw2",
            },
        ]
        # After sort, mod.ce moved before mod.fw2 and mod.fw1 was removed
        sorted_mods = ["mod.core", "mod.ce.guns", "mod.ce", "mod.fw2"]
        laid_out = _apply_plan(sorted_mods, dividers)
        assert laid_out == [
            "mod.core",
            "[Combat]",
            "mod.ce.guns",
            "mod.ce",
            "[Frameworks]",
            "mod.fw2",
        ]

    def test_falls_back_to_next_and_after_package_ids_for_empty_sections(self) -> None:
        dividers = [
            {
                "uuid": "__divider__empty1",
                "name": "Header A",
                "collapsed": False,
                "index": 0,
                "next_package_id": "mod.x",
            },
            {
                "uuid": "__divider__empty2",
                "name": "Header B",
                "collapsed": False,
                "index": 1,
                "anchor_package_ids": ["mod.x"],
                "next_package_id": "mod.x",
            },
            {
                "uuid": "__divider__tail",
                "name": "Removed Section",
                "collapsed": False,
                "index": 4,
                "anchor_package_ids": ["mod.uninstalled"],
                "after_package_id": "mod.x",
            },
        ]
        laid_out = _apply_plan(["mod.core", "mod.x", "mod.y"], dividers)
        assert laid_out == [
            "mod.core",
            "[Header A]",
            "[Header B]",
            "mod.x",
            "[Removed Section]",
            "mod.y",
        ]

    def test_matches_steam_suffixed_package_ids_case_insensitively(self) -> None:
        dividers = [
            {
                "uuid": "__divider__1",
                "name": "Workshop",
                "collapsed": False,
                "index": 0,
                "anchor_package_ids": ["Author.Mod_steam"],
            }
        ]
        assert _apply_plan(["ludeon.rimworld", "author.mod"], dividers) == [
            "ludeon.rimworld",
            "[Workshop]",
            "author.mod",
        ]

    def test_legacy_index_only_dividers_keep_exact_rows(self) -> None:
        legacy = normalize_dividers(
            [
                {"uuid": "__divider__1", "name": "Top", "collapsed": False, "index": 0},
                {"uuid": "__divider__2", "name": "Mid", "collapsed": False, "index": 3},
            ]
        )
        assert _apply_plan(["m0", "m1", "m2", "m3"], legacy) == [
            "[Top]",
            "m0",
            "m1",
            "[Mid]",
            "m2",
            "m3",
        ]


class TestPerInstanceDividerSettings:
    def test_settings_stores_dividers_per_instance_and_migrates_legacy(self) -> None:
        settings = Settings()
        settings.instances = {
            "Default": Instance(name="Default"),
            "Medieval": Instance(name="Medieval"),
        }
        settings.current_instance = "Default"
        settings.active_mods_dividers = [
            {
                "uuid": "__divider__d",
                "name": "DefaultCat",
                "collapsed": False,
                "index": 0,
            }
        ]

        settings.current_instance = "Medieval"
        assert settings.active_mods_dividers == []
        settings.active_mods_dividers = [
            {
                "uuid": "__divider__m",
                "name": "MedievalCat",
                "collapsed": True,
                "index": 1,
            }
        ]

        serialized = settings._to_dict()
        assert "active_mods_dividers" not in serialized
        restored = Settings()
        restored._from_dict(serialized)
        restored.current_instance = "Default"
        assert restored.active_mods_dividers[0]["name"] == "DefaultCat"
        restored.current_instance = "Medieval"
        assert restored.active_mods_dividers[0]["name"] == "MedievalCat"

        # Legacy top-level active_mods_dividers migrates onto current instance
        legacy_settings = Settings()
        legacy_settings._from_dict(
            {
                "current_instance": "Default",
                "instances": {"Default": {"name": "Default"}},
                "active_mods_dividers": [
                    {
                        "uuid": "__divider__old",
                        "name": "Legacy",
                        "collapsed": False,
                        "index": 0,
                    }
                ],
            }
        )
        assert legacy_settings.active_mods_dividers[0]["name"] == "Legacy"
