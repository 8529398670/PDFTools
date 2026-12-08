"""The jobs the template itself runs (app/core/jobs.py): dropping what has
expired, applying the activity log's retention, the scheduled backup, and
clearing out files. An
app adds its own the same way, from main.build_app.
"""
from __future__ import annotations

from typing import Callable

from app.core import config_live, db, logs
from app.core.jobs import Registry
from app.models import credentials, login_tokens, sessions
from app.models import api_keys
from app.models import files, retention, runs
from app.models import invite_links
from app.models import sign_in

HOUR_SECONDS = 60 * 60


def purge(store: db.Store) -> tuple[str, str]:
    """Disable the accounts past their expiry and revoke their access (see
    credentials.expire_due_accounts), then drop expired sessions, expired
    login tokens, the API keys and invite
    links that have been dead long enough to stop being worth listing, and old
    webhook rows.
    None of it is a correctness issue -- every one of those is already refused
    on read, an expired account included -- so this is only here to make an
    expiry final and keep the file from growing forever.

    Every step runs even when one fails, so a damaged invite link cannot stop
    expired sessions being dropped, and the errors are reported together."""
    # The note's words are Go's, in its order, with a count for every step
    # whether or not it removed anything (a step that failed counts 0).
    steps: tuple[tuple[str, str, Callable[[db.Store], int]], ...] = (
        # First, so what an expiring account held goes in this same pass.
        ("expired accounts", "expired {} accounts", credentials.expire_due_accounts),
        ("sessions", "removed {} sessions", sessions.purge_expired_sessions),
        ("login tokens", "{} login links", login_tokens.purge_expired_login_tokens),
        ("api keys", "{} keys", api_keys.purge_dead_api_keys),
        ("invite links", "{} invite links", invite_links.purge_dead_invite_links),
        ("sign-in challenges", "{} challenges", sign_in.purge_expired_challenges),
    )
    parts: list[str] = []
    errors: list[str] = []
    changed = False
    for name, words, step in steps:
        try:
            count = step(store)
        except Exception as error:  # noqa: BLE001 -- the next step still runs
            errors.append(f"{name}: {error}")
            count = 0
        changed = changed or count > 0
        parts.append(words.format(count))
    note = ", ".join(parts)
    if changed:
        print(f"[purge] {note}", flush=True)
    return note, "; ".join(errors)


def prune_logs(logger: logs.Logger) -> tuple[str, str]:
    """The activity log's retention: compress, expire, recycle."""
    pruned = logger.prune()
    if pruned["deleted"] or pruned["compressed"]:
        print(f"[purge] logs: {pruned['deleted']} days deleted, {pruned['compressed']} compressed", flush=True)
        logger.system(logs.LEVEL_INFO, "logs pruned", {"deleted": pruned["deleted"], "compressed": pruned["compressed"]})
    return f"{pruned['deleted']} days deleted, {pruned['compressed']} compressed", ""




def sweep_files(store: db.Store, settings: config_live.Holder) -> tuple[str, str]:
    """Remove what uploads leave behind; see files.sweep_files. It runs with
    files.enabled off as well: switching uploads off is no reason to keep a
    deleted file past its undo window."""
    removed, strays = files.sweep_files(store, settings.get())
    return f"removed {removed} files, {strays} strays", ""


def apply_retention(store: db.Store) -> tuple[str, str]:
    """Move files past their expiry to the bin (retention.expire_due), and
    drop run records with nothing left to show. The files job removes the
    bytes once the undo window has passed."""
    expired = retention.expire_due(store)
    swept = runs.sweep_runs(store)
    from app.models import chains

    chained = chains.sweep_chains(store)
    return f"expired {expired} files, removed {swept} runs, {chained} chains", ""


def register(registry: Registry, store: db.Store, settings: config_live.Holder, logger: logs.Logger) -> None:
    registry.register("purge", HOUR_SECONDS, lambda: purge(store))
    if logger.enabled:
        registry.register("prune-logs", HOUR_SECONDS, lambda: prune_logs(logger))
    registry.register("retention", HOUR_SECONDS, lambda: apply_retention(store))
    registry.register("files", HOUR_SECONDS, lambda: sweep_files(store, settings))
