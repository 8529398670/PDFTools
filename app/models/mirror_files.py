"""The files part of a mirror (app/models/mirrors.py), for PDFTools' shared
bytes: a new file is copied as user_data_files.copy_files copies one, a new
record pointing at the same blob, so no bytes are written. After that its
name, folder and deleted mark travel; a file's content never changes once it
is finished. A file not yet on shared bytes is skipped and tried again next
sync. A delete removes the copy's record; its blob stays while any record
names it (files.sweep_files).
"""
from __future__ import annotations

import os
from typing import Callable

from app.core.db import BUCKET_FILES, Record, Transaction
from app.models import files, from_iso, utc_now
from app.models.mirrors import MirrorFields, MirrorSkip, MirrorSync
from app.models.user_data import suffixed_name
from app.models.user_data_files import copyable, file_mirror_record, linked_copy
from app.models.users import User


class FilesMirror:
    def fields( self ) -> MirrorFields:
        def rename( name: str , source_name: str , taken: Callable[ [ str ] , bool ] ) -> str:
            base , extension = os.path.splitext( name )
            return suffixed_name( base , extension , source_name , lambda text: len( text.encode() ) <= files.NAME_MAX , taken )

        return MirrorFields( rename=rename )

    def list(self, tx: Transaction, user: User) -> dict[str, Record]:
        found: dict[str, Record] = {}
        for _, record in tx.all(BUCKET_FILES):
            file = files.File.from_record(record)
            if file.user_id == user.id and copyable(file) and file.blob:
                found[file.id] = file_mirror_record(file)
        return found

    def write(self, tx: Transaction, user: User, record_id: str, record: Record, sync: MirrorSync) -> tuple[str, Record]:
        deleted = from_iso(record.get("deleted_at"))
        if record_id:
            existing = tx.get( BUCKET_FILES , record_id )
            if existing is None:
                raise LookupError( f"file {record_id} not found" )
            file = files.File.from_record( existing )
        else:
            found = tx.get( BUCKET_FILES , record[ "id" ] )
            if found is None:
                raise LookupError(f"file {record['id']} not found")
            source = files.File.from_record(found)
            if not source.blob:
                raise MirrorSkip()
            file = linked_copy(source, user.id, record["name"])
        file.name = record["name"]
        file.folder = record.get("folder", file.folder)
        file.updated_at = utc_now()
        file.deleted_at = deleted
        file.deleted_by = user.id if deleted is not None else None
        tx.put( BUCKET_FILES , file.id , file.to_record() )
        return file.id , file_mirror_record( file )

    def delete(self, tx: Transaction, user: User, record: Record, sync: MirrorSync) -> None:
        tx.delete(BUCKET_FILES, record["id"])
