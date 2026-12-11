"""The web server's side of the work: the first look at each imported PDF,
queueing runs, and telling open pages when anything moved.

Actions themselves are run by a RunWorker (app/core/run_worker.py): in a
process of their own (`python -m app worker`) when files.separate_worker is
on, the default, or on threads here when it is off. Either way the queue is
the runs bucket, so this side only writes a run as queued, nudges the
workers, and asks for cancels on the record.

Looks stay here, on two threads of their own: they are quick pikepdf reads,
and a fresh upload should never wait behind a long split to show its pages and
bookmarks.

Every change, made here or by a worker in another process, bumps the work
counter (runs.bump_work) in that instance's database. A watcher thread reads
it every WATCH_SECONDS, for each instance that has a page listening, and
announces "runs" or "files" on that instance's hub, and the page fetches what
it shows again.

Each instance is its own database (app/core/instances.py). Nothing here holds
one: a look borrows its instance's database for as long as it runs, by the
scope the request came with, and every event goes to that scope's hub only.
"""
from __future__ import annotations

import asyncio
import threading
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from app.actions import pdf as pdf_tools
from app.core import config_live, db, instances, run_worker, sse
from app.models import files, runs

LOOK_WORKERS = 2
WATCH_SECONDS = 0.5

EVENT_RUNS = sse.event("runs", "1")
EVENT_FILES = sse.event("files", "1")


class Runner:
    def __init__(self, manager: instances.Manager, settings: config_live.Holder, hubs: sse.Hubs) -> None:
        self.manager = manager
        self.settings = settings
        self.hubs = hubs
        boot = settings.boot()
        self.app_dir = boot.app_dir
        self.looks = ThreadPoolExecutor(max_workers=LOOK_WORKERS, thread_name_prefix="look")
        self.loop: asyncio.AbstractEventLoop | None = None
        self.stopping = threading.Event()
        # Off: this process runs actions too.
        self.inline: run_worker.RunWorker | None = None
        if not boot.files.separate_worker:
            from app.models import chains

            self.inline = run_worker.RunWorker(manager, settings, where="server", after_run=chains.after_run)
        self._watcher: threading.Thread | None = None

    # -- the outside ---------------------------------------------------------

    def start(self, loop: asyncio.AbstractEventLoop) -> None:
        """Pick up what a stop left, and start watching for changes. From the
        event loop; the reading happens in a worker."""
        self.loop = loop
        self.looks.submit(self._pick_up)
        self._watcher = threading.Thread(target=self._watch, name="work-watch", daemon=True)
        self._watcher.start()
        if self.inline is not None:
            self.inline.start()

    def stop(self) -> None:
        """Ask what is running to stop at its next step, and drop what has not
        started. Does not wait: the records say where each one got to."""
        self.stopping.set()
        self.looks.shutdown(wait=False, cancel_futures=True)
        if self.inline is not None:
            self.inline.stop()

    def submit(self, run_id: str) -> None:
        """A run was written as queued: wake whichever worker is idle."""
        run_worker.nudge(self.app_dir)

    def look_at(self, store: db.Store, file_id: str) -> None:
        """Look at a finished import of store's instance (the request's own),
        later, on a thread of its own."""
        self.looks.submit(self._look, store.scope, file_id)

    def cancel(self, store: db.Store, run_id: str) -> None:
        """A queued run is marked at once; a running one stops at its next
        step, and its worker marks it."""
        runs.request_cancel(store, run_id)

    def restart(self, run_id: str) -> None:
        """runs.restart_run has put the run back to queued."""
        self.submit(run_id)

    def publish(self, scope: str, message: bytes) -> None:
        """Tell the pages open in scope (an instance id) only. From any
        thread."""
        if self.loop is None or not scope:
            return
        try:
            self.loop.call_soon_threadsafe(self.hubs.publish, scope, message)
        except RuntimeError:
            pass  # the loop is closed: the server is on its way out

    def _drop_used_upload(self, store: db.Store, file_id: str) -> None:
        run_worker.drop_used_upload(store, file_id)

    def _borrow(self, scope: str) -> Any:
        """The instance's database, for a with block. Control holds no files."""
        return self.manager.borrow(scope)

    # -- the watcher -----------------------------------------------------------

    def _listened(self) -> list[str]:
        """The scopes with a page listening now. The hubs are the event
        loop's; a copy of the keys is enough to read from here."""
        return [scope for scope, hub in list(self.hubs.hubs.items()) if hub.clients and scope != instances.CONTROL_SCOPE]

    def _watch(self) -> None:
        seen: dict[str, tuple[int, int]] = {}
        while not self.stopping.wait(WATCH_SECONDS):
            listened = self._listened()
            for scope in [scope for scope in seen if scope not in listened]:
                del seen[scope]
            for scope in listened:
                try:
                    with self._borrow(scope) as store:
                        now = runs.work_version(store)
                except Exception:  # noqa: BLE001 -- a busy database, or an instance gone: look again next time
                    continue
                before = seen.get(scope)
                if before is not None and now != before:
                    if now[0] != before[0]:
                        self.publish(scope, EVENT_RUNS)
                    if now[1] != before[1]:
                        self.publish(scope, EVENT_FILES)
                seen[scope] = now

    # -- the looks -------------------------------------------------------------

    def _pick_up(self) -> None:
        """What a stop left, in every active instance."""
        for instance in self.manager.active():
            if self.stopping.is_set():
                return
            try:
                with self._borrow(instance.iid) as store:
                    looking = set()
                    for file in files.all_files(store):
                        if file.state == files.READY and not file.deleted and file.kind == files.KIND_IMPORT and file.pdf_state == files.PDF_PENDING:
                            looking.add(file.id)
                            self.look_at(store, file.id)
                    # Files that still have their own bytes, from before an
                    # adoption was cut off or from before bytes were shared.
                    for file_id in files.files_to_adopt(store):
                        if file_id not in looking:
                            self.looks.submit(self._adopt_in, instance.iid, file_id)
            except Exception:  # noqa: BLE001 -- one instance's bad record must not stop the others
                traceback.print_exc()

    def _adopt_in(self, scope: str, file_id: str) -> None:
        if self.stopping.is_set():
            return
        try:
            with self._borrow(scope) as store:
                self._adopt(store, file_id)
        except instances.InstanceError:
            pass  # archived or being restored: the next start tries again

    def _adopt(self, store: db.Store, file_id: str) -> None:
        """Move a file onto the shared bytes (files.adopt_blob). A failure is
        logged and the file keeps its own bytes; the next start tries again."""
        if self.stopping.is_set():
            return
        try:
            files.adopt_blob(store, file_id)
        except Exception:  # noqa: BLE001 -- the file is fine as it is
            traceback.print_exc()

    def _look(self, scope: str, file_id: str) -> None:
        if self.stopping.is_set():
            return
        try:
            with self._borrow(scope) as store:
                self._look_in(store, file_id)
        except instances.InstanceError:
            pass  # archived or being restored: the next start looks again

    def _look_in(self, store: db.Store, file_id: str) -> None:
        """The first look at an import: its bytes shared with any file of the
        same instance that has the same content, then is it a PDF, how many
        pages, how deep do its bookmarks go. What another file with the same
        bytes found is taken as it is."""
        self._adopt(store, file_id)
        file = files.get_file(store, file_id)
        if file is None or file.deleted or file.state != files.READY:
            return
        if file.blob:
            found = files.sibling_pdf(store, file.blob, file.id)
            if found is not None:
                files.set_pdf_info(store, file.id, found[0], found[1], found[2])
                self.publish(store.scope, EVENT_FILES)
                return
        scratch: Path | None = None
        try:
            if file.encrypted:
                scratch = files.work_dir(store) / f"look-{file.id}.pdf"
                files.plain_copy(store, file, scratch)
                path = scratch
            else:
                path = files.readable_path(store, file)
            info = pdf_tools.inspect(path)
            files.set_pdf_info(store, file.id, files.PDF_OK, info)
        except pdf_tools.NotAPDFError as refusal:
            files.set_pdf_info(store, file.id, files.PDF_INVALID, {}, str(refusal))
        except Exception:  # noqa: BLE001 -- whatever it was, this file cannot be read
            traceback.print_exc()
            files.set_pdf_info(store, file.id, files.PDF_INVALID, {}, "damaged")
        finally:
            if scratch is not None:
                scratch.unlink(missing_ok=True)
        self.publish(store.scope, EVENT_FILES)
