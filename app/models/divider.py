import json
import re
from typing import Any
from uuid import uuid4

from loguru import logger

DIVIDER_UUID_PREFIX = "__divider__"
DIVIDERS_XML_COMMENT_PREFIX = "rimsort:dividers"
_DIVIDERS_XML_COMMENT_RE = re.compile(
    r"<!--\s*rimsort:dividers\s+(.*?)\s*-->",
    re.DOTALL,
)


def is_divider_uuid(uuid: str) -> bool:
    return uuid.startswith(DIVIDER_UUID_PREFIX)


def generate_divider_uuid() -> str:
    return f"{DIVIDER_UUID_PREFIX}{uuid4().hex}"


def normalize_anchor_package_id(package_id: str) -> str:
    """Normalize a RimWorld package ID for stable divider anchoring."""
    return package_id.strip().lower().removesuffix("_steam")


def normalize_dividers(raw: Any) -> list[dict[str, Any]]:
    """Validate and normalize serialized divider records.

    Accepts both legacy ``{uuid, name, collapsed, index}`` entries and
    mod-anchored entries carrying ``anchor_package_ids``, ``next_package_id``,
    and ``after_package_id``.
    """
    if not isinstance(raw, list):
        return []

    normalized: list[dict[str, Any]] = []
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        raw_uuid = entry.get("uuid")
        uuid = (
            raw_uuid
            if isinstance(raw_uuid, str) and raw_uuid.strip()
            else generate_divider_uuid()
        )
        raw_name = entry.get("name", "")
        name = raw_name if isinstance(raw_name, str) else str(raw_name)
        collapsed = bool(entry.get("collapsed", False))

        raw_index = entry.get("index", 0)
        try:
            index = max(0, int(raw_index))
        except TypeError, ValueError:
            index = 0

        record: dict[str, Any] = {
            "uuid": uuid,
            "name": name,
            "collapsed": collapsed,
            "index": index,
        }

        raw_anchors = entry.get("anchor_package_ids")
        if isinstance(raw_anchors, list):
            seen: set[str] = set()
            anchors: list[str] = []
            for pid in raw_anchors:
                if not isinstance(pid, str):
                    continue
                norm_pid = normalize_anchor_package_id(pid)
                if norm_pid and norm_pid not in seen:
                    seen.add(norm_pid)
                    anchors.append(norm_pid)
            if anchors:
                record["anchor_package_ids"] = anchors

        for key in ("next_package_id", "after_package_id"):
            raw_val = entry.get(key)
            if isinstance(raw_val, str):
                norm_val = normalize_anchor_package_id(raw_val)
                if norm_val:
                    record[key] = norm_val

        normalized.append(record)

    return normalized


def encode_dividers_xml_comment(dividers: list[dict[str, Any]]) -> str:
    """Encode dividers as a RimWorld-safe XML comment (empty string if none)."""
    normalized = normalize_dividers(dividers)
    if not normalized:
        return ""
    payload = {"v": 1, "dividers": normalized}
    # Escape any "--" inside JSON strings so the XML comment stays strictly valid.
    encoded = json.dumps(payload, separators=(",", ":"), ensure_ascii=True).replace(
        "--", r"\u002d\u002d"
    )
    return f"<!-- {DIVIDERS_XML_COMMENT_PREFIX} {encoded} -->"


def extract_dividers_from_xml_text(xml_text: str) -> list[dict[str, Any]]:
    """Extract normalized RimSort dividers from an exported XML modlist."""
    match = _DIVIDERS_XML_COMMENT_RE.search(xml_text)
    if match is None:
        return []
    try:
        payload = json.loads(match.group(1))
    except json.JSONDecodeError as exc:
        logger.warning(f"Ignoring malformed RimSort dividers XML comment: {exc}")
        return []
    if not isinstance(payload, dict):
        return []
    return normalize_dividers(payload.get("dividers"))


def inject_dividers_comment_into_xml(
    xml_text: str, dividers: list[dict[str, Any]]
) -> str:
    """Insert an encoded dividers XML comment before ``</ModsConfigData>``."""
    comment = encode_dividers_xml_comment(dividers)
    if not comment:
        return xml_text
    closing_tag = "</ModsConfigData>"
    idx = xml_text.rfind(closing_tag)
    if idx != -1:
        return f"{xml_text[:idx]}  {comment}\n{xml_text[idx:]}"
    suffix = "" if xml_text.endswith("\n") else "\n"
    return f"{xml_text}{suffix}{comment}\n"


def resolve_divider_insertion_plan(
    dividers: list[dict[str, Any]],
    active_package_ids: list[str],
) -> list[tuple[int, dict[str, Any]]]:
    """Compute ordered ``(insert_row, divider_dict)`` pairs for active mods.

    Anchoring priority for each divider:
    1. Earliest surviving mod in ``anchor_package_ids`` (mods under this divider).
    2. ``next_package_id`` (first mod below this divider, across empty sections).
    3. Directly after ``after_package_id`` (mod immediately above this divider).
    4. Fallback to saved ``index`` adjusted for preceding dividers, clamped to
       ``len(active_package_ids)``.
    """
    normalized = normalize_dividers(dividers)
    if not normalized:
        return []

    pid_to_pos: dict[str, int] = {}
    for pos, raw_pid in enumerate(active_package_ids):
        norm_pid = normalize_anchor_package_id(raw_pid)
        if norm_pid and norm_pid not in pid_to_pos:
            pid_to_pos[norm_pid] = pos

    n_mods = len(active_package_ids)
    ordered_by_saved = sorted(
        enumerate(normalized), key=lambda pair: (pair[1]["index"], pair[0])
    )
    preceding_by_orig_idx: dict[int, int] = {
        orig_idx: rank for rank, (orig_idx, _div) in enumerate(ordered_by_saved)
    }

    planned: list[tuple[int, int, dict[str, Any]]] = []
    for orig_idx, div in enumerate(normalized):
        anchors: list[str] = div.get("anchor_package_ids", [])
        matching_positions = [pid_to_pos[pid] for pid in anchors if pid in pid_to_pos]
        if matching_positions:
            mod_slot = min(matching_positions)
        elif (
            isinstance(div.get("next_package_id"), str)
            and div["next_package_id"] in pid_to_pos
        ):
            mod_slot = pid_to_pos[div["next_package_id"]]
        elif (
            isinstance(div.get("after_package_id"), str)
            and div["after_package_id"] in pid_to_pos
        ):
            mod_slot = pid_to_pos[div["after_package_id"]] + 1
        else:
            preceding = preceding_by_orig_idx[orig_idx]
            mod_slot = min(max(0, div["index"] - preceding), n_mods)

        planned.append((mod_slot, orig_idx, div))

    planned.sort(key=lambda item: (item[0], item[1]))
    return [
        (mod_slot + inserted_count, div)
        for inserted_count, (mod_slot, _orig_idx, div) in enumerate(planned)
    ]


class DividerData:
    """Metadata for a divider item in the active mod list."""

    is_divider = True

    def __init__(self, uuid: str, name: str, collapsed: bool = False) -> None:
        self.uuid = uuid
        self.name = name
        self.collapsed = collapsed

    @property
    def path(self) -> str:
        """Alias for uuid, enabling uniform .path access on both mods and dividers."""
        return self.uuid

    def to_dict(self) -> dict[str, Any]:
        return {
            "uuid": self.uuid,
            "name": self.name,
            "collapsed": self.collapsed,
        }

    def __getitem__(self, key: str) -> Any:
        return getattr(self, key)

    def __setitem__(self, key: str, value: Any) -> None:
        setattr(self, key, value)
