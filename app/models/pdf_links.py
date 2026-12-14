"""What a PDF link does for a person, kept on the account so it follows them
to every browser: "open" (the default) shows the PDF in a new tab, in the
browser's own viewer; "download" saves it, as every link did before.

Only a choice someone made is stored: an empty value is open."""
from __future__ import annotations

from typing import Any

from app.core.db import BUCKET_USERS, Record, Store

OPEN = "open"
DOWNLOAD = "download"
CHOICES = (OPEN, DOWNLOAD)


class PdfLinksError(ValueError):
    """What is wrong with a choice, worded for the caller."""


def effective(stored: str) -> str:
    return stored if stored in CHOICES else OPEN


def set_pdf_links(store: Store, user_id: int, choice: str) -> bool:
    """Stores the choice; the default (open) is stored as nothing. False if
    there is no such account."""
    if choice not in CHOICES:
        raise PdfLinksError(f"pdf_links must be one of {', '.join(CHOICES)}")

    def mutate(record: Record) -> None:
        if choice == OPEN:
            record.pop("pdf_links", None)
        else:
            record["pdf_links"] = choice

    return store.update_value(BUCKET_USERS, user_id, mutate) is not None


# Copying an account (app/models/user_data.py): the source's choice, only
# when the target has kept the default. A setting, so never mirrored.
from app.core.db import Transaction  # noqa: E402
from app.models.transfer import BadBundleError  # noqa: E402
from app.models.user_data import SETTINGS_NOT_MIRRORED, CopyOptions, IDMap, PartReport, register_user_data  # noqa: E402
from app.models.users import User  # noqa: E402


def copy_pdf_links(tx: Transaction, from_user: User, to_user: User, ids: IDMap, options: CopyOptions) -> PartReport:
    report = PartReport()
    theirs = (tx.get(BUCKET_USERS, from_user.id) or {}).get("pdf_links", "")
    if not theirs:
        return report
    record = tx.get(BUCKET_USERS, to_user.id)
    if record.get("pdf_links"):
        report.skipped = 1
        return report
    record["pdf_links"] = theirs
    tx.put(BUCKET_USERS, to_user.id, record)
    report.copied = 1
    return report


def export_pdf_links(tx: Transaction, user: User, out: Any) -> None:
    """One line, {pdf_links}, when the account chose something other than the
    default."""
    chosen = (tx.get(BUCKET_USERS, user.id) or {}).get("pdf_links", "")
    if chosen:
        out.write({"pdf_links": chosen})


def import_pdf_links(tx: Transaction, user: User, reader: Any, ids: IDMap, options: CopyOptions) -> PartReport:
    """export_pdf_links' line given to the account, only when it has kept the
    default, as copy_pdf_links does."""
    report = PartReport()
    for line in reader:
        choice = line.get("pdf_links")
        if choice not in CHOICES or choice == OPEN:
            raise BadBundleError("pdf_links: not a choice")
        record = tx.get(BUCKET_USERS, user.id)
        if record.get("pdf_links"):
            report.skipped += 1
            continue
        record["pdf_links"] = choice
        tx.put(BUCKET_USERS, user.id, record)
        report.copied += 1
    return report


# No left: the choice is a field of the account's record, which the delete removes.
register_user_data(
    "pdf_links", copy_pdf_links, export=export_pdf_links, import_=import_pdf_links, not_mirrored=SETTINGS_NOT_MIRRORED
)
