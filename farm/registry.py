"""Local administrator operations and the worker-only HTTPS endpoint."""

import hashlib
import logging
import re
import secrets
import sqlite3
import time
from contextlib import closing

from fastapi import FastAPI, Header, HTTPException

from .model import GIB, STALE, TOOLS, Report, blockers


def digest(secret):
    return hashlib.sha256(secret.encode()).hexdigest()


class Registry:
    def __init__(self, root):
        self.path = root / "workers.sqlite"
        with closing(self.connect()) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS workers(
                name TEXT PRIMARY KEY, invitation TEXT UNIQUE, credential TEXT UNIQUE,
                seen REAL, report TEXT, revoked INTEGER NOT NULL DEFAULT 0)""")

            db.execute("""CREATE TABLE IF NOT EXISTS worker_upgrades(
                name TEXT PRIMARY KEY, revision TEXT NOT NULL, request_id TEXT NOT NULL)""")

    def request_upgrade(self, name, revision):
        row = self.workers(name)[0]
        if row["state"] != "online" or "worker_revision" not in row["report"]["tools"]:
            raise ValueError("need an online render worker with the self-update installer")
        with closing(self.connect()) as db:
            db.execute(
                "INSERT OR REPLACE INTO worker_upgrades VALUES(?,?,?)",
                (name, revision, secrets.token_hex(16)),
            )

    def connect(self):
        # A slow disk can hold a write for seconds; wait instead of failing the request with a 500.
        db = sqlite3.connect(self.path, isolation_level=None, timeout=30)
        db.execute("PRAGMA journal_mode=WAL")  # readers no longer block the writer
        db.row_factory = sqlite3.Row
        return db

    def invite(self, name):
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,62}", name):
            raise ValueError("use a short worker name with letters, numbers, _ or -")
        token = secrets.token_urlsafe(32)
        with closing(self.connect()) as db:
            db.execute("INSERT INTO workers(name, invitation) VALUES (?,?)", (name, digest(token)))
        return token

    def revoke(self, name):
        with closing(self.connect()) as db:
            if not db.execute(
                "UPDATE workers SET revoked=1, invitation=NULL WHERE name=?",
                (name,),
            ).rowcount:
                raise ValueError("unknown worker")

    def heartbeat(self, credential, invitation, report):
        # Consume the invitation on first contact. Retrying with the same device
        # credential is safe even if the original HTTPS response was lost.
        key = digest(credential)
        with closing(self.connect()) as db:
            row = db.execute(
                """UPDATE workers SET credential=?, invitation=NULL, seen=?, report=?
                   WHERE revoked=0 AND name=COALESCE(
                       (SELECT name FROM workers WHERE credential=?),
                       (SELECT name FROM workers WHERE invitation=? AND credential IS NULL)
                   )
                   RETURNING name""",
                (
                    key,
                    time.time(),
                    report.model_dump_json(),
                    key,
                    digest(invitation) if invitation else None,
                ),
            ).fetchone()
        if row is None:
            raise PermissionError("invalid, consumed or revoked worker identity")
        if report.tools.get("worker_revision"):
            with closing(self.connect()) as db:
                db.execute(
                    "DELETE FROM worker_upgrades WHERE name=? AND revision=?",
                    (row["name"], report.tools["worker_revision"]),
                )
        return row["name"]

    def workers(self, name=None, disk_bytes=GIB, memory_bytes=1):
        if disk_bytes <= 0 or memory_bytes <= 0:
            raise ValueError("requirements must be positive")
        with closing(self.connect()) as db:
            upgrades = {r["name"]: dict(r) for r in db.execute("SELECT * FROM worker_upgrades")}
            rows = db.execute(
                "SELECT name, seen, report, revoked FROM workers WHERE ? IS NULL OR name=? ORDER BY name",
                (name, name),
            ).fetchall()
        if name and not rows:
            raise ValueError("unknown worker")
        result = []
        now = time.time()
        for row in rows:
            report = Report.model_validate_json(row["report"]) if row["report"] else None
            if row["revoked"]:
                state = "revoked"
            elif report is None:
                state = "invited"
            elif not 0 <= now - row["seen"] < STALE:
                state = "offline"
            else:
                state = "online"
            reasons = {
                p: blockers(report, p, disk_bytes, memory_bytes) if state == "online" else [state]
                for p in TOOLS
            }
            result.append(
                {
                    "name": row["name"],
                    **({"upgrade": upgrades[row["name"]]} if row["name"] in upgrades else {}),
                    "state": state,
                    "seen": row["seen"],
                    "report": report.model_dump() if report else None,
                    "blocked": reasons,
                }
            )
        return result


def app(registry):
    api = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @api.post("/v1/heartbeat")
    def heartbeat(
        report: Report,
        authorization: str = Header(default=""),
        invitation: str | None = Header(default=None),
    ):
        if not re.fullmatch(r"Bearer [a-zA-Z0-9_-]{43}", authorization):
            raise HTTPException(401, "worker credential required")
        try:
            name = registry.heartbeat(authorization[7:], invitation, report)
        except PermissionError:
            raise HTTPException(403, "worker access denied") from None
        result = registry.workers(name)[0]
        logging.getLogger("uvicorn.error").info(
            "%s • %s • %s • %s", name, result["state"], report.gpu, result["blocked"]
        )
        return result

    from .jobs import install

    install(api, registry)
    return api
