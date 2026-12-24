"""Actions: what can be done to an imported PDF. Each is one module here,
registered in ACTIONS below, and run by the runner (app/core/runner.py) in a
worker thread, one run per file (or one for several files it joins).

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

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

import msgspec


class ActionError(Exception):
    """A failure worth showing as it is: the message is a language.yaml code
    under actions.errors, or plain words."""


class Cancelled(Exception):
    """Raised by context.check() once the run has been cancelled."""


@dataclass(frozen=True)
class Source:
    """One file a run works on: a readable path to it, and its own name."""

    path: Path
    name: str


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
    # Every file of the run, in the order given, for an action that takes
    # several (Action.several); source is the first of them.
    sources: list[Source] = field(default_factory=list)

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
    # The fewest and the most files one run joins. None: one file a run.
    several: tuple[int, int] | None = None
    # Which failed first looks (File.pdf_error) do not stop it: repair takes
    # a damaged file, unprotect one that needs a password.
    accepts: tuple[str, ...] = ()
    # Options that are passwords. They are kept off the run's record, sealed
    # beside it only until it ends (app/models/runs.py), and never answered.
    secrets: tuple[str, ...] = ()
    # Whether what it makes is a PDF, so a chain can go on from it.
    makes_pdf: bool = True

    def takes(self, pdf_state: str, pdf_error: str) -> bool:
        """Whether a file whose first look ended like this can be its source."""
        return pdf_state == "ok" or (pdf_state == "invalid" and pdf_error in self.accepts)


def _registry() -> dict[str, Action]:
    from app.actions import (
        add_blank_pages, add_bookmarks, add_watermark, alternate_mix, booklet, clean, compress, crop, delete_pages,
        edit_metadata, extract_attachments, extract_images, extract_pages, extract_text, flatten, grayscale,
        images_to_pdf, linearize, merge, n_up, page_numbers, pdf_to_images, protect, remove_blank_pages,
        remove_watermarks, repair, resize_pages, reverse_pages, rotate, split_bookmarks, split_pages, split_size,
        split_spreads, split_text, unprotect, visual_combine,
    )

    modules = (
        extract_pages, delete_pages, split_bookmarks, split_pages, split_size, split_text,
        alternate_mix, visual_combine, merge,
        rotate, crop, resize_pages, reverse_pages, add_blank_pages, remove_blank_pages, split_spreads, n_up, booklet,
        page_numbers, add_watermark, remove_watermarks,
        extract_text, extract_images, pdf_to_images, images_to_pdf, grayscale,
        edit_metadata, add_bookmarks, flatten, extract_attachments,
        protect, unprotect, clean,
        compress, linearize, repair,
    )
    return {module.ACTION.name: module.ACTION for module in modules}


ACTIONS: dict[str, Action] = _registry()

# Every tool the Tools page lists, built or still to come, in the same order
# as static/js/tools.js (chain is the chain screen, several actions in a row) (the catalog with their sections and icons). Only these
# ids can carry a run-mode override (app/models/tool_modes.py), so an id here
# is never renamed once shipped, the same as an action's name.
TOOL_IDS: tuple[str, ...] = (
    "chain",
    "extract_pages", "delete_pages", "split_bookmarks", "split_pages", "split_size", "split_text",
    "alternate_mix", "visual_combine", "merge",
    "rotate", "crop", "resize_pages", "reverse_pages", "add_blank_pages", "remove_blank_pages", "split_spreads", "n_up", "booklet",
    "page_numbers", "add_watermark", "remove_watermarks",
    "extract_text", "extract_images", "pdf_to_images", "images_to_pdf", "grayscale",
    "edit_metadata", "add_bookmarks", "flatten", "extract_attachments",
    "protect", "unprotect", "clean",
    "compress", "linearize", "repair",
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


def split_secrets(action: Action, options: msgspec.Struct) -> tuple[dict[str, Any], dict[str, Any]]:
    """The options as a run's record keeps them, with every password blank,
    and the passwords by themselves."""
    record = options_record(options)
    secrets = {name: record[name] for name in action.secrets if record[name]}
    return {**record, **{name: "" for name in action.secrets}}, secrets
