"""Where a person's tools run, kept per account so the choice follows them to
every browser: in the page, with qpdf compiled to WebAssembly ("device"), on
the server ("server"), or wherever the device is up to it ("auto", the
default, worked out by static/js/local.js on each device).

"*" holds the person's own default; a tool id (app.actions.TOOL_IDS) holds an
override for that tool alone. A missing "*" is auto, and a tool with no entry
follows the default, so only choices someone made are stored."""
from __future__ import annotations

from typing import Any

from app.actions import TOOL_IDS
from app.core.db import BUCKET_USERS, Record, Store

DEFAULT_KEY = "*"
MODES = ("auto", "device", "server")


class ToolModesError(ValueError):
    """What is wrong with a set of run modes, worded for the caller."""


def check(modes: object) -> dict[str, str]:
    """The set, checked before it replaces the stored one."""
    if not isinstance(modes, dict):
        raise ToolModesError("tool_modes must be an object")
    for key, mode in modes.items():
        if key != DEFAULT_KEY and key not in TOOL_IDS:
            raise ToolModesError(f"unknown tool {key!r}")
        if mode not in MODES:
            raise ToolModesError(f"{key}: mode must be one of {', '.join(MODES)}")
    # Stored in catalog order, the default first, so a set reads the same
    # however it was sent.
    order = (DEFAULT_KEY, *TOOL_IDS)
    return {key: modes[key] for key in order if key in modes}


def set_tool_modes(store: Store, user_id: int, modes: dict[str, str]) -> bool:
    """Replaces the account's run modes. An empty dict puts every tool back to
    auto. False if there is no such account."""
    checked = check(modes)

    def mutate(record: Record) -> None:
        if checked:
            record["tool_modes"] = checked
        else:
            record.pop("tool_modes", None)

    return store.update_value(BUCKET_USERS, user_id, mutate) is not None


# Copying an account (app/models/user_data.py): the source's choices, only
# when the target has made none of its own. A setting, so never mirrored.
from app.core.db import Transaction  # noqa: E402
from app.models.transfer import BadBundleError  # noqa: E402
from app.models.user_data import SETTINGS_NOT_MIRRORED, CopyOptions, IDMap, PartReport, register_user_data  # noqa: E402
from app.models.users import User  # noqa: E402


def copy_tool_modes(tx: Transaction, from_user: User, to_user: User, ids: IDMap, options: CopyOptions) -> PartReport:
    """Counted by choice."""
    report = PartReport()
    theirs = (tx.get(BUCKET_USERS, from_user.id) or {}).get("tool_modes") or {}
    if not theirs:
        return report
    record = tx.get(BUCKET_USERS, to_user.id)
    if record.get("tool_modes"):
        report.skipped = len(theirs)
        return report
    record["tool_modes"] = dict(theirs)
    tx.put(BUCKET_USERS, to_user.id, record)
    report.copied = len(theirs)
    return report


def export_tool_modes(tx: Transaction, user: User, out: Any) -> None:
    """One line, {tool_modes}, when the account made any choice."""
    chosen = (tx.get(BUCKET_USERS, user.id) or {}).get("tool_modes") or {}
    if chosen:
        out.write({"tool_modes": dict(chosen)})


def import_tool_modes(tx: Transaction, user: User, reader: Any, ids: IDMap, options: CopyOptions) -> PartReport:
    """export_tool_modes' line given to the account, only when it has made no
    choice of its own, as copy_tool_modes does. Counted by choice."""
    report = PartReport()
    for line in reader:
        try:
            modes = check(line.get("tool_modes"))
        except ToolModesError as fault:
            raise BadBundleError(f"tool_modes: {fault}") from None
        if not modes:
            raise BadBundleError("tool_modes: no choices")
        record = tx.get(BUCKET_USERS, user.id)
        if record.get("tool_modes"):
            report.skipped += len(modes)
            continue
        record["tool_modes"] = modes
        tx.put(BUCKET_USERS, user.id, record)
        report.copied += len(modes)
    return report


# No left: the choices are a field of the account's record, which the delete removes.
register_user_data(
    "tool_modes", copy_tool_modes, export=export_tool_modes, import_=import_tool_modes, not_mirrored=SETTINGS_NOT_MIRRORED
)
