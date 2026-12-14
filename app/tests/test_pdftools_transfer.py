"""PDFTools' parts of moving an account (app/models/transfer.py): the account's
settings (pdf_links, tool_modes, retention) and its library of imports travel;
runs, chains and the outputs of runs stay behind. Exported from one instance,
imported into an account of another, and moved in one call, which deletes the
source with each part's left."""
from __future__ import annotations

import io
import json
import os
import tarfile
from dataclasses import replace
from typing import Any

from app.core.db import BUCKET_FILES, BUCKET_RETENTION, BUCKET_USERS
from app.models import files, retention, transfer, users
from app.tests.route_support import RoutesTestCase

DATA = os.urandom(files.CHUNK_BYTES + 777)
OTHER = b"%PDF-1.7 a second file"


def pack(entries: list[dict[str, Any]]) -> bytes:
    """A bundle from entries with a path and one of text, json or jsonl."""
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz", format=tarfile.PAX_FORMAT) as tar:
        for entry in entries:
            info = tarfile.TarInfo(entry["path"])
            info.mode = 0o600
            if "text" in entry:
                data = entry["text"].encode()
            elif "json" in entry:
                data = json.dumps(entry["json"]).encode()
            else:
                data = "".join(json.dumps(line) + "\n" for line in entry["jsonl"]).encode()
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return buffer.getvalue()


def unpack(bundle: bytes) -> dict[str, bytes]:
    found: dict[str, bytes] = {}
    with tarfile.open(fileobj=io.BytesIO(bundle), mode="r:gz") as tar:
        for member in tar:
            stream = tar.extractfile(member)
            found[member.name] = stream.read() if stream is not None else b""
    return found


class PdfToolsTransfer(RoutesTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.alice = users.create_user(self.store, "Alice", users.ROLE_USER)
        instance, self.target, _ = self.second_instance()
        self.target_iid = instance.iid
        self.receiver = users.create_user(self.target, "Alice", users.ROLE_USER)
        with self.store.transaction() as tx:
            record = tx.get(BUCKET_USERS, self.alice.id)
            record["pdf_links"] = "download"
            record["tool_modes"] = {"*": "server", "merge": "device"}
            tx.put(BUCKET_USERS, self.alice.id, record)
        retention.set_preference(self.store, self.alice.id, 7, 3)
        self.book = self.upload(self.alice.id, DATA, "book.pdf")
        files.set_pdf_info(self.store, self.book.id, files.PDF_OK, {"pages": 12}, "")
        files.rename_file(self.store, self.book.id, "book.pdf")
        self.upload(self.alice.id, OTHER, "other.pdf", adopt=False)
        # What stays behind: an output of a run, and an upload kept for one run.
        self.output = self.upload(self.alice.id, b"made by a run", "out.pdf", kind=files.KIND_OUTPUT)
        self.once = self.upload(self.alice.id, b"for one run", "once.pdf", keep=files.KEEP_RUN)

    def upload(self, user_id: int, data: bytes, name: str, adopt: bool = True, kind: str = files.KIND_IMPORT, keep: str = "") -> files.File:
        cfg = self.holder.get()
        made = files.create_file(self.store, cfg, user_id, name, "application/pdf", len(data))
        for index in range(made.chunks):
            files.write_chunk(self.store, cfg, made, index, data[index * files.CHUNK_BYTES:(index + 1) * files.CHUNK_BYTES])
        files.finish_file(self.store, cfg, files.get_file(self.store, made.id))
        if adopt:
            files.adopt_blob(self.store, made.id)

        def mutate(record: Any) -> None:
            record["kind"], record["keep"] = kind, keep

        self.store.update_value(BUCKET_FILES, made.id, mutate)
        return files.get_file(self.store, made.id)

    def exported(self, user_id: int) -> bytes:
        cookie = self.owner_cookie
        response = self.client.post(
            f"/api/admin/users/{user_id}/export",
            headers={"content-type": "application/json", "cookie": cookie},
            content=json.dumps({"csrf_token": self.csrf(cookie)}),
        )
        self.assertEqual(response.status_code, 200, response.text)
        return response.content

    def import_(self, user_id: int, bundle: bytes, query: str = "") -> tuple[int, Any]:
        cookie = self.session(users.get_owner_id(self.target), self.target)
        path = f"/api/admin/users/{user_id}/import" + ("?" + query if query else "")
        response = self.client.post(
            path,
            headers={"content-type": transfer.MEDIA_TYPE, "cookie": cookie, "x-csrf-token": self.csrf(cookie)},
            content=bundle,
        )
        return response.status_code, response.json()

    def part(self, reply: Any, name: str) -> dict[str, Any]:
        [found] = [each for each in reply["parts"] if each["name"] == name]
        return found

    def on_disk(self, store: Any) -> list[str]:
        found = []
        for directory in (store.uploads_dir, store.files_dir):
            if directory.is_dir():
                found += [path.name for path in directory.iterdir() if path.is_file()]
        return sorted(found)

    def read(self, store: Any, file: files.File) -> bytes:
        return b"".join(files.FileReader(store, file))

    def test_the_bundle_carries_the_settings_and_the_library_only(self) -> None:
        entries = unpack(self.exported(self.alice.id))
        manifest = json.loads(entries["manifest.json"])
        carried = {each["name"] for each in manifest["parts"]}
        self.assertTrue({"pdf_links", "tool_modes", "retention", "files"} <= carried, carried)
        self.assertEqual(json.loads(entries["parts/pdf_links.jsonl"]), {"pdf_links": "download"})
        self.assertEqual(json.loads(entries["parts/tool_modes.jsonl"]), {"tool_modes": {"*": "server", "merge": "device"}})
        self.assertEqual(json.loads(entries["parts/retention.jsonl"]), {"import_days": 7, "output_days": 3})
        lines = [json.loads(line) for line in entries["parts/files.jsonl"].splitlines()]
        self.assertEqual({line["name"] for line in lines}, {"book.pdf", "other.pdf"})
        self.assertTrue(all("key" not in line and "blob" not in line for line in lines))
        self.assertEqual(sorted(name for name in entries if name.startswith("files/")), sorted(f"files/{line['id']}" for line in lines))
        # runs and chains are not carried: their records are not a part of the bundle.
        self.assertFalse({"runs", "chains"} & carried)

    def test_import_gives_the_target_the_settings_and_the_files(self) -> None:
        bundle = self.exported(self.alice.id)
        status, dry = self.import_(self.receiver.id, bundle, "dry_run=true")
        self.assertEqual((status, dry["dry_run"]), (200, True), dry)
        self.assertEqual(files.list_files(self.target, self.receiver.id), [])
        self.assertEqual(self.on_disk(self.target), [])
        self.assertIsNone(self.target.get(BUCKET_RETENTION, f"user:{self.receiver.id}"))

        status, reply = self.import_(self.receiver.id, bundle)
        self.assertEqual(status, 200, reply)
        self.assertEqual(self.part(reply, "files")["imported"], 2)
        for name, count in (("pdf_links", 1), ("tool_modes", 2), ("retention", 1)):
            self.assertEqual(self.part(reply, name)["imported"], count, name)
        record = self.target.get(BUCKET_USERS, self.receiver.id)
        self.assertEqual((record["pdf_links"], record["tool_modes"]), ("download", {"*": "server", "merge": "device"}))
        self.assertEqual(retention.get_preference(self.target, self.receiver.id), retention.Preference(7, 3))
        moved = {file.name: file for file in files.list_files(self.target, self.receiver.id)}
        self.assertEqual(set(moved), {"book.pdf", "other.pdf"})
        self.assertEqual(self.read(self.target, moved["book.pdf"]), DATA)
        self.assertEqual(self.read(self.target, moved["other.pdf"]), OTHER)
        self.assertNotEqual(moved["book.pdf"].id, self.book.id)
        self.assertEqual((moved["book.pdf"].pdf_state, moved["book.pdf"].pdf), (files.PDF_OK, {"pages": 12}))
        self.assertEqual(moved["book.pdf"].kind, files.KIND_IMPORT)
        # The staged bytes moved into storage; nothing is left in uploads/.
        self.assertEqual(list(self.target.uploads_dir.iterdir()), [])
        # Export copies: the source keeps all it had.
        self.assertEqual(self.read(self.store, files.get_file(self.store, self.book.id)), DATA)

    def test_what_the_target_already_has_is_kept(self) -> None:
        with self.target.transaction() as tx:
            record = tx.get(BUCKET_USERS, self.receiver.id)
            record["pdf_links"] = "open-ish"
            record["tool_modes"] = {"*": "auto"}
            tx.put(BUCKET_USERS, self.receiver.id, record)
        retention.set_preference(self.target, self.receiver.id, 1, 1)
        status, reply = self.import_(self.receiver.id, self.exported(self.alice.id))
        self.assertEqual(status, 200, reply)
        for name in ("pdf_links", "tool_modes", "retention"):
            self.assertEqual(self.part(reply, name)["imported"], 0, name)
            self.assertGreater(self.part(reply, name)["skipped"], 0, name)
        record = self.target.get(BUCKET_USERS, self.receiver.id)
        self.assertEqual((record["pdf_links"], record["tool_modes"]), ("open-ish", {"*": "auto"}))
        self.assertEqual(retention.get_preference(self.target, self.receiver.id), retention.Preference(1, 1))

    def test_a_malformed_record_is_a_bad_bundle_and_leaves_nothing(self) -> None:
        good = unpack(self.exported(self.alice.id))
        for part, line in (
            ("pdf_links", {"pdf_links": "sideways"}),
            ("tool_modes", {"tool_modes": {"no_such_tool": "server"}}),
            ("tool_modes", {"tool_modes": {"*": "elsewhere"}}),
            ("retention", {"import_days": -1, "output_days": None}),
            ("retention", {"import_days": "7", "output_days": None}),
        ):
            with self.subTest(part=part, line=line):
                entries = [{"path": name, "text": data.decode()} for name, data in good.items() if name not in (f"parts/{part}.jsonl", "manifest.json", "parts/files.jsonl") and not name.startswith("files/")]
                manifest = json.loads(good["manifest.json"])
                manifest["parts"] = [each for each in manifest["parts"] if each["name"] not in ("files", part)]
                manifest["parts"].append({"name": part, "records": 1})
                entries.append({"path": "manifest.json", "json": manifest})
                entries.append({"path": f"parts/{part}.jsonl", "jsonl": [line]})
                status, reply = self.import_(self.receiver.id, pack(entries))
                self.assertEqual((status, reply.get("code")), (400, "bad_bundle"), reply)
        record = self.target.get(BUCKET_USERS, self.receiver.id)
        self.assertFalse(record.get("tool_modes") or record.get("pdf_links"))
        self.assertEqual(files.list_files(self.target, self.receiver.id), [])

    def test_a_move_takes_the_account_and_deletes_the_source(self) -> None:
        cookie = self.control_cookie
        status, reply = self.call(
            "POST", f"/api/owner/instances/{self.iid}/users/{self.alice.id}/move", cookie=cookie,
            body={"to_iid": self.target_iid, "csrf_token": self.csrf(cookie)},
        )
        self.assertEqual(status, 200, reply)
        self.assertTrue(reply["source_deleted"])
        made = users.get_user(self.target, reply["user_id"])
        record = self.target.get(BUCKET_USERS, made.id)
        self.assertEqual(record["pdf_links"], "download")
        self.assertEqual(retention.get_preference(self.target, made.id), retention.Preference(7, 3))
        self.assertEqual({file.name for file in files.list_files(self.target, made.id)}, {"book.pdf", "other.pdf"})
        # Gone from the source: the account, its retention record and its files.
        self.assertIsNone(users.get_user(self.store, self.alice.id))
        self.assertIsNone(self.store.get(BUCKET_RETENTION, f"user:{self.alice.id}"))
        self.assertEqual([key for key, record in self.store.all(BUCKET_FILES) if record["user_id"] == self.alice.id], [])
