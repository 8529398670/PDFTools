"""Runs actions: claims queued runs from the database and does them.

The same code runs in two places:

- inside the web server, when files.separate_worker is off;
- in a process of its own, `python -m app worker` (app/worker/run.py), which
  scripts/run.sh starts beside the server and docker/run.sh runs as a
  container of its own, so a heavy action never slows a page.

Either way the queue is the runs bucket (app/models/runs.py) of each
instance's own database (app/core/instances.py): each of files.workers
threads goes round the active instances, claims the oldest queued run of one
with a lease, and does it with that instance's database borrowed until it
ends, so a run only ever reads and writes its own instance's records and
files. A heartbeat thread renews the leases while it works, and a run whose
worker died is claimed again once its lease runs out. A new run touches a
nudge file in the app directory, which wakes an idle worker at once; without
one it looks every few seconds anyway. The nudge and the worker's check-in
(in control.db) say nothing about any instance's data.

Stopping ends what is running at its next step and puts it back in the queue,
for this worker or another, which starts it again from the beginning.
"""
from __future__ import annotations

import os
import shutil
import socket
import threading
import time
import traceback
import uuid
from pathlib import Path
from typing import Any, Callable

from app.actions import ACTIONS, ActionError, Cancelled, Context, Source, parse_options
from app.actions import pdf as pdf_tools
from app.core import config_live, db, instances
from app.models import files, retention, runs, utc_now

# How often a run's progress is written while it moves, and how often its
# cancel flag is read.
PROGRESS_SECONDS = 1.0
CANCEL_CHECK_SECONDS = 1.0
# How long an idle worker waits before looking at the queue again, when no
# nudge comes.
IDLE_SECONDS = 3.0
NUDGE_POLL_SECONDS = 0.25
HEARTBEAT_SECONDS = runs.LEASE_SECONDS / 3
NUDGE_NAME = "runs.nudge"
# How often the list of instances is read again from control.db, so one made
# or archived by the server (another process) is seen.
SCOPES_SECONDS = 5.0


def nudge_path(app_dir: Path) -> Path:
    return app_dir / NUDGE_NAME


def nudge(app_dir: Path) -> None:
    """Wake the workers: a run was queued. Touching a file works across
    processes and containers that share the app directory."""
    path = nudge_path(app_dir)
    try:
        path.touch(mode=0o600)
        os.utime(path, None)
    except OSError:
        pass  # they look every IDLE_SECONDS anyway


class RunWorker:
    def __init__(self, manager: instances.Manager, settings: config_live.Holder, where: str = "server",
                 after_run: Callable[[db.Store, runs.Run], Any] | None = None,
                 ready: Callable[[str], bool] | None = None) -> None:
        self.manager = manager
        self.settings = settings
        boot = settings.boot()
        self.app_dir = boot.app_dir
        self.threads = boot.files.workers
        self.where = where
        # Called after each run ends, whatever became of it, with the run's
        # own instance's database (chains hang the next step off it;
        # app/models/chains.py).
        self.after_run = after_run
        # Whether an instance may be worked in yet: the worker process asks
        # that its database is at this code's version, since it never
        # migrates one itself (app/worker/run.py). None: always.
        self.ready = ready
        self.id = f"{socket.gethostname()}-{os.getpid()}-{uuid.uuid4().hex[:6]}"
        self.started = time.time()
        self.stopping = threading.Event()
        # Each run in hand, by id, with the database of its instance.
        self._doing: dict[str, db.Store] = {}
        self._lock = threading.Lock()
        self._scopes: list[str] = []
        self._scopes_read = 0.0
        self._next = 0
        self._pool: list[threading.Thread] = []
        self._beat: threading.Thread | None = None

    # -- the outside ---------------------------------------------------------

    def start(self) -> None:
        self.beat()
        self._beat = threading.Thread(target=self._heartbeat, name="run-heartbeat", daemon=True)
        self._beat.start()
        for index in range(self.threads):
            thread = threading.Thread(target=self._loop, name=f"run-{index}", daemon=True)
            thread.start()
            self._pool.append(thread)

    def stop(self, wait: float = 0.0) -> None:
        """Ask what is running to stop at its next step. With wait, give the
        threads that long to hand their runs back; whatever is still held then
        is released so another worker can take it at once."""
        self.stopping.set()
        deadline = time.monotonic() + wait
        for thread in self._pool:
            thread.join(max(0.0, deadline - time.monotonic()))
        for scope in self._active(fresh=True):
            try:
                with self.manager.borrow(scope) as store:
                    runs.release(store, self.id)
            except Exception:  # noqa: BLE001 -- the leases run out by themselves
                traceback.print_exc()
        try:
            runs.gone(self.manager.control, self.id)
        except Exception:  # noqa: BLE001 -- it ages out
            traceback.print_exc()

    def run_once(self) -> int:
        """Claim and run what is due, one at a time, then answer how many ran.
        For `python -m app worker --once` and the tests."""
        done = 0
        while not self.stopping.is_set():
            if not self._claim_and_do(fresh=True):
                return done
            done += 1
        return done

    # -- the instances ---------------------------------------------------------

    def _active(self, fresh: bool = False) -> list[str]:
        """The active instances, read again from control.db every
        SCOPES_SECONDS: the server makes and archives them."""
        with self._lock:
            if fresh or time.monotonic() - self._scopes_read >= SCOPES_SECONDS:
                self.manager.reload()
                self._scopes = [instance.iid for instance in self.manager.active()]
                self._scopes_read = time.monotonic()
            return list(self._scopes)

    def _claim_and_do(self, fresh: bool = False) -> bool:
        """Go round the active instances, starting one further each time so a
        busy one does not starve the rest, and do the first queued run found,
        with its instance's database borrowed until it ends. False when no
        instance had one."""
        scopes = self._active(fresh)
        if not scopes:
            return False
        with self._lock:
            start = self._next % len(scopes)
            self._next += 1
        for scope in scopes[start:] + scopes[:start]:
            if self.stopping.is_set():
                return False
            if self.ready is not None and not self.ready(scope):
                continue
            try:
                with self.manager.borrow(scope) as store:
                    run = runs.claim_next(store, self.id)
                    if run is None:
                        continue
                    self._do(store, run)
                    return True
            except instances.InstanceError:
                continue  # archived or being restored since the list was read
        return False

    # -- checking in -----------------------------------------------------------

    def beat(self) -> None:
        """Check in, in control.db: who this worker is and how many runs it
        has in hand. Which runs, and whose, stay in their instances."""
        with self._lock:
            doing = len(self._doing)
        runs.beat(self.manager.control, {
            "id": self.id, "host": socket.gethostname(), "pid": os.getpid(), "where": self.where,
            "started": self.started, "threads": self.threads, "doing": doing,
        })

    def _heartbeat(self) -> None:
        while not self.stopping.wait(HEARTBEAT_SECONDS):
            try:
                with self._lock:
                    held = list(self._doing.items())
                for run_id, store in held:
                    runs.renew(store, run_id, self.id)
                self.beat()
            except Exception as error:  # noqa: BLE001 -- a busy database: try again next beat
                print(f"[worker] heartbeat: {error!r}", flush=True)

    # -- the loop --------------------------------------------------------------

    def _wait_for_nudge(self) -> None:
        path = nudge_path(self.app_dir)

        def stamp() -> float:
            try:
                return path.stat().st_mtime
            except OSError:
                return 0.0

        seen = stamp()
        deadline = time.monotonic() + IDLE_SECONDS
        while time.monotonic() < deadline and not self.stopping.is_set():
            if stamp() != seen:
                return
            self.stopping.wait(NUDGE_POLL_SECONDS)

    def _loop(self) -> None:
        while not self.stopping.is_set():
            try:
                did = self._claim_and_do()
            except Exception as error:  # noqa: BLE001 -- a busy database: try again soon
                print(f"[worker] claim: {error!r}", flush=True)
                did = False
            if not did:
                self._wait_for_nudge()

    def _do(self, store: db.Store, run: runs.Run) -> None:
        """Do one claimed run, with its instance's database, which the caller
        holds borrowed throughout."""
        with self._lock:
            self._doing[run.id] = store
        cfg = self.settings.get()
        work = files.work_dir(store) / f"run-{run.id}"
        try:
            self._execute(store, run, cfg, work)
        except Exception:  # noqa: BLE001 -- the worker goes on
            traceback.print_exc()
        finally:
            shutil.rmtree(work, ignore_errors=True)
            with self._lock:
                self._doing.pop(run.id, None)
            runs.bump_work(store, "files")
        if self.after_run is not None:
            try:
                finished = runs.get_run(store, run.id)
                if finished is not None and self.after_run(store, finished):
                    nudge(self.app_dir)
            except Exception:  # noqa: BLE001 -- a chain step that cannot be queued is reported on the chain
                traceback.print_exc()

    def _storage_limit(self, store: db.Store, cfg: Any) -> int:
        """The instance's storage_bytes, 0 for none."""
        instance = self.manager.get(store.scope)
        return 0 if instance is None else instance.effective(cfg.instances).storage_bytes

    def _held(self, store: db.Store, run_id: str) -> bool:
        run = runs.get_run(store, run_id)
        return run is not None and run.owner == self.id and run.state == runs.RUNNING

    def _execute(self, store: db.Store, run: runs.Run, cfg: Any, work: Path) -> None:
        if run.cancel_requested:
            runs.update(store, run.id, state=runs.CANCELLED, owner="", lease_until=0.0, cancel_requested=False, finished_at=utc_now())
            return
        action = ACTIONS.get(run.action)
        found = [files.get_file(store, file_id) for file_id in run.file_ids]
        sources = [file for file in found if file is not None and not file.deleted and file.state == files.READY]
        if action is None or len(sources) != len(found):
            self._fail(store, run, "source_gone" if action else "unknown_action")
            return
        source = sources[0]
        if run.outputs:
            runs.drop_outputs(store, run)
        shutil.rmtree(work, ignore_errors=True)
        work.mkdir(mode=0o700, parents=True)
        runs.update(store, run.id, started_at=utc_now(), progress=0.0, message="", result={})

        last_write = 0.0
        last_check = 0.0
        asked = False

        def progress(fraction: float, step: str) -> None:
            nonlocal last_write
            now = time.monotonic()
            if now - last_write < PROGRESS_SECONDS and fraction < 1:
                return
            last_write = now
            runs.update(store, run.id, progress=round(max(0.0, min(fraction, 1.0)), 4), step=step)

        def cancelled() -> bool:
            nonlocal last_check, asked
            if self.stopping.is_set() or asked:
                return True
            now = time.monotonic()
            if now - last_check >= CANCEL_CHECK_SECONDS:
                last_check = now
                asked = runs.cancel_requested(store, run.id)
            return asked

        def add_output(name: str, path: Path, info: dict[str, Any]) -> None:
            # The instance's storage limit holds for what an action makes, as
            # for an upload (instance_limits.storage_room).
            limit = self._storage_limit(store, cfg)
            if limit and files.storage_used(store) + path.stat().st_size > limit:
                raise files.FileQuotaError()
            kind_expiry = retention.expiry_for(store, run.user_id, files.KIND_OUTPUT)
            made = files.add_output(store, cfg, run.user_id, name, path, run.id, source.id, info, kind_expiry)
            runs.add_output(store, run.id, made.id)

        try:
            options = parse_options(action, {**run.options, **runs.open_secrets(store, run)})
            inputs = []
            for index, file in enumerate(sources):
                if file.encrypted:
                    readable = work / (f"source-{index}.pdf" if index else "source.pdf")
                    files.plain_copy(store, file, readable)
                else:
                    readable = files.readable_path(store, file)
                inputs.append(Source(readable, file.name))
            readable = inputs[0].path
            info = source.pdf
            if (run.chain_id and source.pdf_state == files.PDF_OK) or (action.needs_bookmarks and not info.get("levels")):
                # A step of a chain gets a file another step made, whose
                # record says only what that step knew: look again.
                info = pdf_tools.inspect(readable)
            if action.needs_bookmarks and not info.get("bookmarks"):
                raise ActionError("no_bookmarks")
            context = Context(
                run_id=run.id,
                source=readable,
                source_name=source.name,
                work=work,
                source_info=info,
                progress=progress,
                cancelled=cancelled,
                add_output=add_output,
                sources=inputs,
            )
            result = action.run(context, options)
        except Cancelled:
            current = runs.get_run(store, run.id)
            if current is not None:
                runs.drop_outputs(store, current)
            if self.stopping.is_set() and not asked:
                # Picked up again, by this worker's next start or another one.
                runs.update(store, run.id, state=runs.QUEUED, owner="", lease_until=0.0, progress=0.0, step="")
            else:
                runs.update(store, run.id, state=runs.CANCELLED, owner="", lease_until=0.0, cancel_requested=False, step="", finished_at=utc_now())
            return
        except files.FileQuotaError:
            self._fail(store, run, "file_quota")
            return
        except (ActionError, pdf_tools.NotAPDFError) as refusal:
            self._fail(store, run, str(refusal))
            return
        except Exception:  # noqa: BLE001 -- the run fails, the worker goes on
            traceback.print_exc()
            self._fail(store, run, "internal")
            return
        if not self._held(store, run.id):
            # Another worker took it over while this one was stalled: its
            # result is the one that counts.
            return
        runs.update(store, run.id, state=runs.DONE, owner="", lease_until=0.0, progress=1.0, step="", result=result, finished_at=utc_now())
        if not run.chain_id and not action.keeps_upload(options):
            for file_id in run.file_ids:
                drop_used_upload(store, file_id)

    def _fail(self, store: db.Store, run: runs.Run, code: str) -> None:
        current = runs.get_run(store, run.id)
        if current is not None:
            runs.drop_outputs(store, current)
        runs.update(store, run.id, state=runs.FAILED, owner="", lease_until=0.0, message=code, step="", finished_at=utc_now())


def drop_used_upload(store: db.Store, file_id: str) -> None:
    """An upload its owner chose to keep only for the run (files.KEEP_RUN)
    goes to the bin once a run on it is done, unless another run on it is
    still to come. A cancelled or failed run leaves it, so it can be
    restarted; it expires in a day anyway."""
    source = files.get_file(store, file_id)
    if source is None or source.deleted or source.keep != files.KEEP_RUN:
        return
    if any(file_id in other.file_ids for other in runs.unfinished(store)):
        return
    files.delete_file(store, file_id, source.user_id)
    runs.bump_work(store, "files")
