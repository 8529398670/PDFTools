"""`python -m app worker`: the process that runs actions.

The web server only queues runs (app/routes/runs.py, app/routes/chains.py);
with files.separate_worker on, the default, this process does them. It is
scripts/run.sh's second process, and docker/run.sh's second container
(docker/Dockerfile.worker, Debian, so the YOLO section finder's wheels fit
there later). It needs no network and publishes nothing.

It shares only the app directory with the server, in the layout of
app/core/instances.py: control.db, which lists the instances, and each
instance's own directory, instances/<iid>/ (its app.db, its storage/ and its
work/ directory). The worker goes round the active instances and does each
run with that run's own instance's database and files only
(app/core/run_worker.py). Each database is SQLite in WAL mode, so both have it
open; a run is claimed with a lease, so several workers never take the same
one, and one that dies gives its runs back when the lease runs out. Several
workers may run at once, on one machine or several containers on the same
data directory.

It never migrates or moves anything: it waits until the server has made
control.db (moving a database from before instances into one, on its first
start) and brought it to the version this code knows, and it leaves an
instance alone until the server has brought that one's database up to date.
It holds worker.lock shared, so a restore or a key rotation refuses while it
runs, and borrows an instance as the server does (instance.lock, shared), so
a restore of one instance waits for the run in hand there.

SIGTERM or Ctrl-C stops it: each run in hand stops at its next step and goes
back in the queue, to start again from the beginning here or in another
worker.
"""
from __future__ import annotations

import argparse
import signal
import threading
import time
from typing import Any

WAIT_SECONDS = 2.0
STOP_WAIT_SECONDS = 15.0


def parse(arguments: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m app worker", description="Run queued actions.")
    parser.add_argument("--once", action="store_true", help="run what is queued now, then stop")
    return parser.parse_args(arguments)


def _at_version(path: Any, key: str, encrypt: bool) -> bool:
    """Whether the database at path exists and is at the version this code
    knows. Newer is an error: this worker is older than the server."""
    from app.core import db

    if not path.exists() or path.stat().st_size == 0:
        return False
    version = db.Store(path, key, encrypt).schema_version()
    if version > db.latest_schema_version():
        raise RuntimeError("the database was written by a newer version of this app: update the worker too")
    return version == db.latest_schema_version()


def _has_instances(cfg: Any) -> bool:
    """Whether control.db lists an instance yet: the server writes the first
    row only once control.db is wholly set up (a move, or a first start's
    bootstrap), so the worker never opens one being made."""
    from app.core import db, instances

    try:
        store = db.Store(instances.control_path(cfg.app_dir), cfg.secret_key, cfg.encrypt_at_rest)
        return any(True for _ in store.all(db.BUCKET_INSTANCES))
    except Exception:  # noqa: BLE001 -- not set up yet: look again
        return False


def open_manager(cfg: Any) -> Any:
    """control.db and the instances, once the server has made control.db and
    brought it to the version this code knows. An app.db with no control.db
    beside it is a server from before instances: the server moves it on its
    first start, never the worker, so the worker waits for that too."""
    from app.core import config, instances

    told = False
    while True:
        if _at_version(instances.control_path(cfg.app_dir), cfg.secret_key, cfg.encrypt_at_rest) and _has_instances(cfg):
            return instances.Manager.open(cfg)
        if not told:
            print(f"[worker] waiting for the server to set up {instances.control_path(cfg.app_dir)}", flush=True)
            told = True
        time.sleep(WAIT_SECONDS)
        cfg = config.load()


def instance_ready(cfg: Any) -> Any:
    """RunWorker's ready check: an instance's database is at this code's
    version. The server brings each one up to date when it first opens it;
    until then the worker leaves that instance's runs queued. Remembered once
    true, since a database never goes back."""
    from app.core import instances

    known: set[str] = set()

    def ready(iid: str) -> bool:
        if iid in known:
            return True
        if _at_version(instances.database_path(cfg.app_dir, iid), instances.root(cfg.secret_key, iid), cfg.encrypt_at_rest):
            known.add(iid)
            return True
        return False

    return ready


def main(arguments: list[str]) -> None:
    from app.core import config, config_live, run_worker, server_lock
    from app.models import chains, files

    args = parse(arguments)
    cfg = config.load()
    if cfg.rotation_pending:
        raise RuntimeError(config.ROTATION_PENDING_MESSAGE)
    manager = open_manager(cfg)
    lock = server_lock.acquire_shared(cfg.app_dir / server_lock.WORKER_LOCK_NAME)
    files.use_lock_dir(cfg.app_dir)
    settings = config_live.Holder(cfg)
    worker = run_worker.RunWorker(manager, settings, where="worker", after_run=chains.after_run, ready=instance_ready(cfg))
    stopped = threading.Event()

    def stop(signum: int, frame: Any) -> None:
        print("[worker] stopping: the runs in hand go back in the queue", flush=True)
        stopped.set()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    print(f"[worker] {worker.id}: {worker.threads} at a time, on {cfg.app_dir}", flush=True)
    try:
        if args.once:
            worker.beat()
            done = worker.run_once()
            print(f"[worker] ran {done}", flush=True)
            return
        worker.start()
        while not stopped.wait(2.0):
            try:
                settings.poll()
            except Exception as error:  # noqa: BLE001 -- a bad edit keeps the last good config
                print(f"[worker] config: {error}", flush=True)
    finally:
        worker.stop(wait=STOP_WAIT_SECONDS)
        manager.close()
        if lock is not None:
            lock.release()
        print("[worker] stopped", flush=True)


def healthy(within: float = 60.0) -> None:
    """Raises unless a worker on this host checked in within the last within
    seconds: the worker container's HEALTHCHECK."""
    import socket

    from app.core import config, instances
    from app.models import runs

    cfg = config.load()
    # Workers check in to control.db (run_worker.RunWorker.beat). Not there
    # yet is not healthy, and a health check never waits for it.
    if not _at_version(instances.control_path(cfg.app_dir), cfg.secret_key, cfg.encrypt_at_rest):
        raise RuntimeError("control.db is not set up yet")
    manager = instances.Manager.open(cfg)
    host = socket.gethostname()
    try:
        checked_in = any(worker.get("host") == host for worker in runs.workers(manager.control, within))
    finally:
        manager.close()
    if not checked_in:
        raise RuntimeError(f"no worker on {host} has checked in for {int(within)}s")
