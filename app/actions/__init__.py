"""Actions: what can be done to an imported PDF. Each is one module here,
registered in ACTIONS below, and run by the runner (app/core/runner.py) in a
worker thread, one run per file.

An action is:

- name: the id in URLs and on the run record, never renamed once shipped;
- options: a msgspec Struct, which checks what a person sent before anything
  runs, and whose defaults are what the page starts from;
- run(context, options): does the work, reading context.source (a readable
  path to the PDF), calling context.progress() as it goes, checking
  context.cancelled() between steps, and handing each file it makes to
  context.add_output(). It answers a few counts for the run's result, which
  the page words with language.yaml (actions.<name>.result).

Its labels and help live in language.yaml under actions.<name>.

Each action also gets a browser twin, written after the server version: the
same work done in the page with qpdf compiled to WebAssembly
(static/vendor/qpdf/, built by scripts/build_qpdf_wasm.sh), so a file can be
handled without ever being uploaded. The twin is static/js/local/<name>.js, a
port of the module here that runs in static/js/local/worker.js (the source
read lazily through WORKERFS, the results written straight to the origin's
private disk through OpfsFS), and the Library's "on this device" card
(static/js/local.js) runs it where the device is up to it, or wherever the
person chose. A check runs both on the same PDFs and compares what they make:
scripts/check_local_split.py for split_bookmarks, run by the tests.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import msgspec


class ActionError(Exception):
    """A failure worth showing as it is: the message is a language.yaml code
    under actions.errors, or plain words."""


class Cancelled(Exception):
    """Raised by context.check() once the run has been cancelled."""


@dataclass
class Context:
    """What an action gets. Built by the runner for one run."""

    run_id: str
    source: Path
    # The source's file name, for naming what is made from it.
    source_name: str
    work: Path
    source_info: dict[str, Any]
    progress: Callable[[float, str], None]
    cancelled: Callable[[], bool]
    add_output: Callable[[str, Path, dict[str, Any]], None]

    def check(self) -> None:
        if self.cancelled():
            raise Cancelled()


@dataclass(frozen=True)
class Action:
    name: str
    options: type[msgspec.Struct]
    run: Callable[[Context, Any], dict[str, Any]]
    # What it needs the source to have, checked before it is queued.
    needs_bookmarks: bool = False
    # Whether a run with these options leaves the upload for a run after
    # it, even when the upload is to go once used (remove_watermarks' check,
    # which a remove run on the same file follows).
    keeps_upload: Callable[[Any], bool] = lambda options: False


def _registry() -> dict[str, Action]:
    from app.actions import compress, delete_pages, extract_pages, remove_watermarks, rotate, split_bookmarks, split_pages

    actions = [extract_pages.ACTION, delete_pages.ACTION, split_bookmarks.ACTION, split_pages.ACTION, rotate.ACTION, compress.ACTION, remove_watermarks.ACTION]
    return {action.name: action for action in actions}


ACTIONS: dict[str, Action] = _registry()

# Every tool the Tools page lists, built or still to come, in the same order
# as static/js/tools.js (chain is the chain screen, several actions in a row) (the catalog with their sections and icons). Only these
# ids can carry a run-mode override (app/models/tool_modes.py), so an id here
# is never renamed once shipped, the same as an action's name.
TOOL_IDS: tuple[str, ...] = (
    "chain",
    "extract_pages", "delete_pages", "split_bookmarks", "split_pages", "split_size", "split_text",
    "alternate_mix", "visual_combine", "merge",
    "extract_text", "grayscale", "images_to_pdf",
    "compress", "rotate", "remove_watermarks", "crop", "protect", "unprotect", "repair",
)


def parse_options(action: Action, raw: dict[str, Any]) -> msgspec.Struct:
    """The options a person sent, checked. Raises ActionError with words to
    show when they do not fit."""
    try:
        return msgspec.convert(raw, action.options, strict=False)
    except msgspec.ValidationError as error:
        raise ActionError(str(error)) from None


def options_record(options: msgspec.Struct) -> dict[str, Any]:
    return msgspec.to_builtins(options)
