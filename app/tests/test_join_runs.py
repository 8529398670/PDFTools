"""Runs that join several files, and runs that take a password: the routes
that start them, the worker that runs them, and that no password is left
behind."""
from __future__ import annotations

import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

import pikepdf

from app.actions import pdf as pdf_tools
from app.core.db import BUCKET_RUNS
from app.models import files, runs
from app.tests import tool_fixtures as make
from app.tests.test_chain import ChainTest as _Worker

try:
    from app.tests.route_support import RoutesTestCase
except unittest.SkipTest:
    RoutesTestCase = None  # type: ignore[assignment,misc]


def put(store, cfg, user_id: int, path: Path, keep: str = "") -> files.File:  # type: ignore[no-untyped-def]
    data = path.read_bytes()
    made = files.create_file(store, cfg, user_id, path.name, "application/pdf", len(data), keep=keep)
    files.write_chunk(store, cfg, made, 0, data)
    files.finish_file(store, cfg, files.get_file(store, made.id))
    try:
        files.set_pdf_info(store, made.id, files.PDF_OK, pdf_tools.inspect(path))
    except pdf_tools.NotAPDFError as error:
        files.set_pdf_info(store, made.id, files.PDF_INVALID, {}, str(error))
    return files.get_file(store, made.id)


class JoinWorkerTest(unittest.TestCase):
    setUp = _Worker.setUp

    def put(self, name: str, first: int, count: int, keep: str = "") -> files.File:
        path = self.dir / name
        make.numbered_pdf(path, first, count)
        return put(self.store, self.cfg, self.user.id, path, keep)

    def test_merge_reads_every_file_then_drops_the_uploads(self) -> None:
        one, two, again = self.put("One.pdf", 1, 2, files.KEEP_RUN), self.put("Two.pdf", 11, 3, files.KEEP_RUN), self.put("Kept.pdf", 21, 1)
        started = runs.create_run(self.store, self.user.id, "merge", one, {}, [two.id, again.id])
        self.assertEqual(runs.get_run(self.store, started.id).file_ids, [one.id, two.id, again.id])
        self.worker.run_once()
        done = runs.get_run(self.store, started.id)
        self.assertEqual((done.state, done.result), (runs.DONE, {"files": 3, "pages": 6}))
        self.assertEqual([files.get_file(self.store, file.id).deleted for file in (one, two, again)], [True, True, False])

    def test_a_missing_file_fails_it(self) -> None:
        one, two = self.put("One.pdf", 1, 2), self.put("Two.pdf", 11, 3)
        started = runs.create_run(self.store, self.user.id, "merge", one, {}, [two.id])
        files.delete_file(self.store, two.id, self.user.id)
        self.worker.run_once()
        self.assertEqual((runs.get_run(self.store, started.id).state, runs.get_run(self.store, started.id).message), (runs.FAILED, "source_gone"))

    def test_text_is_not_a_pdf(self) -> None:
        make.text_pdf(self.dir / "Text.pdf")
        started = runs.create_run(self.store, self.user.id, "extract_text", put(self.store, self.cfg, self.user.id, self.dir / "Text.pdf"), {})
        self.worker.run_once()
        made = runs.outputs_of(self.store, runs.get_run(self.store, started.id))[0]
        self.assertEqual((made.name, made.type, made.pdf_state), ("Text.txt", "text/plain", files.PDF_INVALID))

    def test_a_password_goes_when_the_run_ends(self) -> None:
        one = self.put("One.pdf", 1, 2)
        for password, state in (("sesame", runs.DONE), ("x" * 100 + "\u00e9" * 20, runs.FAILED)):
            started = runs.create_run(self.store, self.user.id, "protect", one, {"open_password": ""}, None, {"open_password": password})
            kept = self.store.get(BUCKET_RUNS, started.id) if hasattr(self.store, "get") else None
            self.assertNotIn(password, str(kept))
            self.assertTrue(runs.get_run(self.store, started.id).secret)
            self.assertEqual(runs.open_secrets(self.store, runs.get_run(self.store, started.id)), {"open_password": password})
            self.worker.run_once()
            done = runs.get_run(self.store, started.id)
            self.assertEqual((done.state, done.secret), (state, ""))
            if state == runs.DONE:
                path = files.readable_path(self.store, runs.outputs_of(self.store, done)[0])
                with pikepdf.open(path, password=password) as pdf:
                    self.assertEqual(len(pdf.pages), 2)
        started = runs.create_run(self.store, self.user.id, "protect", one, {}, None, {"open_password": "a"})
        runs.request_cancel(self.store, started.id)
        self.assertEqual(runs.get_run(self.store, started.id).secret, "")


@unittest.skipIf(RoutesTestCase is None, "needs httpx2")
class JoinRoutesTest(RoutesTestCase or unittest.TestCase):  # type: ignore[misc]
    def setUp(self) -> None:
        super().setUp()
        self.set_config(files=replace(self.holder.get().files, max_file_bytes=10**9, quota_bytes_per_user=10**9))
        self.app.state.runner.submit = lambda run_id: None  # type: ignore[method-assign]
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.dir = Path(scratch.name)
        make.numbered_pdf(self.dir / "One.pdf", 1, 2)
        make.numbered_pdf(self.dir / "Two.pdf", 11, 2)
        with pikepdf.open(self.dir / "One.pdf") as pdf:
            pdf.save(self.dir / "Locked.pdf", encryption=pikepdf.Encryption(user="open me", owner="x"))
        (self.dir / "Broken.pdf").write_bytes(b"%PDF-1.4 nothing else")
        self.one, self.two, self.locked, self.broken = (
            put(self.store, self.holder.get(), self.user.id, self.dir / f"{name}.pdf") for name in ("One", "Two", "Locked", "Broken"))

    def post(self, path: str, body: dict):  # type: ignore[no-untyped-def,type-arg]
        return self.request("POST", path, cookie=self.user_cookie, body={**body, "csrf_token": self.csrf(self.user_cookie)})

    def test_join(self) -> None:
        answer = self.post("/api/actions/merge/join", {"file_ids": [self.one.id, self.two.id], "options": {"bookmarks": False}})
        self.assertEqual(answer.status_code, 201, answer.text)
        self.assertEqual((answer.json()["files_in"], answer.json()["file_name"]), (2, "One.pdf"))
        for body, status in (
            ({"file_ids": [self.one.id]}, 400),
            ({"file_ids": [self.one.id, "nope"]}, 404),
            ({"file_ids": [self.one.id, self.locked.id]}, 409),
            ({"file_ids": [self.one.id, self.two.id], "options": {"nope": 1}}, 400),
        ):
            self.assertEqual(self.post("/api/actions/merge/join", body).status_code, status, body)
        self.assertEqual(self.post("/api/actions/rotate/join", {"file_ids": [self.one.id]}).status_code, 400)
        theirs = put(self.store, self.holder.get(), self.admin.id, self.dir / "Two.pdf")
        self.assertEqual(self.post("/api/actions/merge/join", {"file_ids": [self.one.id, theirs.id]}).status_code, 404)
        # Starting one file at a time refuses an action that joins them.
        self.assertEqual(self.post(f"/api/files/{self.one.id}/actions/merge", {}).status_code, 409)
        self.assertEqual(self.post("/api/actions/merge/start", {"file_ids": [self.one.id]}).status_code, 409)

    def test_passwords_are_never_answered(self) -> None:
        started = self.post(f"/api/files/{self.one.id}/actions/protect", {"options": {"open_password": "hush-hush"}})
        self.assertEqual(started.status_code, 201, started.text)
        run_id = started.json()["id"]
        for text in (started.text, self.request("GET", f"/api/runs/{run_id}", cookie=self.user_cookie).text, self.request("GET", "/api/runs", cookie=self.user_cookie).text):
            self.assertNotIn("hush-hush", text)
            self.assertIn('"open_password":""', text.replace(" ", ""))
        runs.request_cancel(self.store, run_id)
        self.assertEqual(self.post(f"/api/runs/{run_id}/restart", {}).status_code, 409)

    def test_files_other_tools_cannot_read(self) -> None:
        self.assertEqual(self.post(f"/api/files/{self.locked.id}/actions/unprotect", {"options": {"password": "open me"}}).status_code, 201)
        self.assertEqual(self.post(f"/api/files/{self.broken.id}/actions/repair", {}).status_code, 201)
        self.assertEqual(self.post(f"/api/files/{self.locked.id}/actions/repair", {}).status_code, 409)
        self.assertEqual(self.post(f"/api/files/{self.broken.id}/actions/rotate", {}).status_code, 409)

    def test_chains_refuse_what_they_cannot_hold(self) -> None:
        step = lambda action, **options: {"action": action, "options": options}  # noqa: E731
        for steps in ([step("merge")], [step("rotate"), step("protect", open_password="a")], [step("extract_text"), step("rotate")]):
            self.assertEqual(self.post("/api/chains", {"file_ids": [self.one.id], "steps": steps}).status_code, 400, steps)
        self.assertEqual(self.post("/api/chains", {"file_ids": [self.one.id], "steps": [step("rotate"), step("extract_text")]}).status_code, 201)


if __name__ == "__main__":
    unittest.main()
