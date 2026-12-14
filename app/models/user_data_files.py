"""The files part of a copy (app/models/user_data.py), for PDFTools' shared
bytes (app/models/files.py): each of the source's finished imports becomes a
new file record of the target's, with a new id, pointing at the same blob.
Content is shared inside an instance whoever holds it, so a copy writes no
bytes; deleting either record leaves the blob for the other, and the sweep
removes the blob only once no record names it. The template's version
re-seals the bytes into a file of the target's own; that does not fit files
that live in blobs.

What is copied: imports (the account's library), with their folder, what
reading them as a PDF found, their expiry and their keep choice. What is not:
- outputs, which belong to the run that made them (runs are not copied:
  app/models/runs.py);
- an upload kept only for one run (keep "run"): it goes once that run is done;
- a file that is unfinished, in the bin, or not yet moved onto shared bytes
  (adopted moments after it arrives), counted as skipped.

A name the target already has is the clash rule's; merge is suffix here, and
the suffix goes before the extension ("notes (from Alice).pdf"). The copy is
not held to the quota: an admin chose to make it.
"""
from __future__ import annotations

import os

from app.core import encryption
from app.core.db import BUCKET_FILES, Record, Transaction
from app.models import files, to_iso, utc_now
from app.models.user_data import CLASH_SKIP, CopyOptions, IDMap, PartReport, name_key, suffixed_name
from app.models.users import User


def copyable(file: files.File) -> bool:
    """A file of the account's library that the files part copies and mirrors."""
    return file.state == files.READY and file.kind == files.KIND_IMPORT and file.keep != files.KEEP_RUN


def copy_files(tx: Transaction, from_user: User, to_user: User, ids: IDMap, options: CopyOptions) -> PartReport:
    report = PartReport()
    theirs: list[files.File] = []
    existing: set[str] = set()
    for _, record in tx.all(BUCKET_FILES):
        file = files.File.from_record(record)
        if file.deleted or not copyable(file):
            continue
        if file.user_id == from_user.id:
            theirs.append( file )
        elif file.user_id == to_user.id:
            existing.add(name_key(file.name))
    taken = set(existing)
    for file in theirs:
        if not file.blob:
            report.skipped += 1
            continue
        name = file.name
        if name_key( name ) in existing:
            report.clash( name )
            if options.on_name_clash == CLASH_SKIP:
                report.skipped += 1
                continue
            base, extension = os.path.splitext(name)
            name = suffixed_name(base, extension, options.from_name, lambda text: len(text.encode()) <= files.NAME_MAX, lambda candidate: name_key(candidate) in taken)
        made = linked_copy(file, to_user.id, name)
        taken.add(name_key(name))
        tx.put(BUCKET_FILES, made.id, made.to_record())
        ids.set("files", file.id, made.id)
        report.copied += 1
    return report


def linked_copy(source: files.File, user_id: int, name: str) -> files.File:
    """A new record of user_id's with source's content: the same blob, and the
    blob's way of storing it (its key is the blob's, not the record's)."""
    return files.File(
        id=encryption.url_token(12),
        user_id=user_id,
        name=name,
        type=source.type,
        size=source.size,
        chunks=source.chunks,
        received=source.chunks,
        state=files.READY,
        key=source.key,
        created_at=source.created_at,
        updated_at=utc_now(),
        encrypted=source.encrypted,
        folder=source.folder,
        kind=source.kind,
        pdf_state=source.pdf_state,
        pdf_error=source.pdf_error,
        pdf=dict(source.pdf),
        expires_at=source.expires_at,
        blob=source.blob,
        keep=source.keep,
    )


def file_mirror_record(file: files.File) -> Record:
    """What of a file may travel in a mirror: never its key, which is read
    from the source record when a copy is made."""
    return {
        "id": file.id,
        "user_id": file.user_id,
        "name": file.name,
        "type": file.type,
        "size": file.size,
        "folder": file.folder,
        "blob": file.blob,
        "created_at": to_iso(file.created_at),
        "deleted_at": to_iso(file.deleted_at),
    }
