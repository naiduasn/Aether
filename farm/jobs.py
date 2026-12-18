"""Persistent job queue. Each job runs as fenced, leased attempts and publishes at most once.

Jobs carry their queue policy (priority, remaining retries, optional worker pin) in SQLite, apart
from the frozen spec. An attempt ID is the only key a worker can use to read inputs, renew, stream
its log or publish. Expiry, cancellation, a battery drain or a newer attempt fences the old ID.
"""

import asyncio
import hashlib
import json
import os
import secrets
import subprocess
import tempfile
import time
import zipfile
from collections import defaultdict
from contextlib import closing, contextmanager
from pathlib import Path

from fastapi import HTTPException, Request
from fastapi.responses import FileResponse
from starlette.concurrency import run_in_threadpool

from .bundle import Job, decode, result_kind, verify
from .registry import digest
from .render import BENCHMARKS, GPU_DISK
from .transfer import LIMIT, check, digest_name, relative, sha

PENDING = json.dumps({"state": "pending"})
LEASE = 120
LOG_LIMIT = 64 * 1024**2
COLUMNS = {
    "priority": "INTEGER NOT NULL DEFAULT 0",
    "retries": "INTEGER NOT NULL DEFAULT 1",
    "attempt": "TEXT",
    "result": "TEXT",
    "submitted": "REAL",
    "cleanup": "TEXT",
}


def require(ok, code, reason):
    if not ok:
        raise HTTPException(code, reason)


def renderer(report):
    """Coordinator view of a worker's renderer, recorded with each attempt."""
    tools = report.get("tools", {})
    fields = [report.get(k) for k in ("arch", "os_build", "gpu")]
    fields += [tools.get(k) for k in ("clang++", "metal")]
    return hashlib.sha256(json.dumps(fields).encode()).hexdigest()


def store(blobs, path):
    """Move a verified file into the blob store and return (sha256, size)."""
    h, size = sha(path), path.stat().st_size
    target = blobs / h
    if target.exists():
        path.unlink()
    else:
        path.replace(target)
    return h, size


def migrate(db, root, blobs):
    """Bring W0.2 state forward in place. Never deletes the original archives."""
    present = {row[1] for row in db.execute("PRAGMA table_info(jobs)")}
    for name, ddl in COLUMNS.items():
        if name not in present:
            db.execute(f"ALTER TABLE jobs ADD COLUMN {name} {ddl}")
    db.execute("""CREATE TABLE IF NOT EXISTS attempts(
        id TEXT PRIMARY KEY, job TEXT NOT NULL, worker TEXT NOT NULL, renderer TEXT,
        state TEXT NOT NULL, deadline REAL, started REAL, ended REAL, error TEXT,
        log INTEGER NOT NULL DEFAULT 0)""")
    rows = db.execute("SELECT id,state,spec FROM jobs WHERE submitted IS NULL").fetchall()
    for row in rows:
        job, state = row["id"], row["state"]
        archive = root / (job + (".result" if state == "published" else ".input"))
        # W0.2 rows have no submission time. Record the archive time once, marking them upgraded.
        stamp = archive.stat().st_mtime if archive.exists() else 0.0
        db.execute("UPDATE jobs SET submitted=? WHERE id=?", (stamp, job))
        if state not in ("queued", "running", "published"):
            continue
        manifest, error = {}, None
        try:
            with zipfile.ZipFile(archive) as z, tempfile.TemporaryDirectory(dir=blobs) as tmp:
                for entry in z.infolist():
                    relative(entry.filename)
                    staged = Path(tmp) / "entry"
                    with z.open(entry) as src, staged.open("wb") as dst:
                        while chunk := src.read(1024 * 1024):
                            dst.write(chunk)
                    h, size = store(blobs, staged)
                    manifest[entry.filename] = {"sha256": h, "size": size}
        except (OSError, ValueError, zipfile.BadZipFile) as exc:
            error = f"W0.2 archive unreadable during upgrade: {exc}"
        if state == "published":
            if error:
                db.execute("UPDATE jobs SET state='failed',error=? WHERE id=?", (error, job))
            else:
                db.execute("UPDATE jobs SET result=? WHERE id=?", (json.dumps(manifest), job))
            continue
        files = json.loads(row["spec"])["files"]
        if error is None and any(manifest.get(k, {}).get("sha256") != v for k, v in files.items()):
            error = "W0.2 input archive does not match its manifest"
        # A W0.2 attempt has no fencing ID. Requeue it so only a new attempt can publish.
        db.execute(
            "UPDATE jobs SET state=?,error=? WHERE id=?",
            ("failed" if error else "queued", error, job),
        )


def benchmark_ready(status, operation, film_processes=None):
    report = status["report"]
    return (
        not status["blocked"]["production"]
        and report["power"] == "ac"
        and report["free"] >= GPU_DISK[operation] * 1024**3
        and report["tools"].get("gpu_" + operation.replace("-", "_")) == "1"
        and (film_processes != 8 or report["tools"].get("gpu_benchmark_film_8") == "1")
    )


def cartoon_ready(status, cartoon):
    """The worker advertises this backend, and the pinned identity when the job names one."""
    shown = ((status.get("report") or {}).get("tools") or {}).get("cartoon_" + cartoon["backend"])
    return shown is not None and cartoon.get("identity") in (None, shown)


def install(api, registry):
    root = registry.path.parent
    blobs = root / "blobs"
    partial = blobs / "partial"
    logs = root / "logs"
    partial.mkdir(parents=True, exist_ok=True)
    logs.mkdir(exist_ok=True)
    locks = defaultdict(asyncio.Lock)  # One coordinator process owns the store.
    with closing(registry.connect()) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS jobs(
            id TEXT PRIMARY KEY, worker TEXT, spec TEXT, state TEXT, deadline REAL,
            input_hash TEXT, result_hash TEXT, error TEXT)""")
        db.execute("BEGIN IMMEDIATE")
        migrate(db, root, blobs)
        # A coordinator restart must not cost running attempts their lease.
        db.execute(
            "UPDATE attempts SET deadline=MAX(deadline,?) WHERE state='running'",
            (time.time() + LEASE,),
        )

    def finish(db, attempt, state, error, retry=True):
        """End one attempt. Requeue its job if the attempt was current and retries remain."""
        row = db.execute(
            "SELECT a.job,j.state,j.attempt,j.retries FROM attempts a JOIN jobs j ON j.id=a.job "
            "WHERE a.id=? AND a.state='running'",
            (attempt,),
        ).fetchone()
        if row is None:
            return
        db.execute(
            "UPDATE attempts SET state=?,ended=?,error=? WHERE id=?",
            (state, time.time(), error[:2000], attempt),
        )
        if row["state"] != "running" or row["attempt"] != attempt:
            return
        if state == "drained":
            db.execute("UPDATE jobs SET state='queued',attempt=NULL WHERE id=?", (row["job"],))
        elif retry and row["retries"] > 0:
            db.execute(
                "UPDATE jobs SET state='queued',attempt=NULL,retries=retries-1,error=? WHERE id=?",
                (f"retrying after {state} attempt: {error}"[:2000], row["job"]),
            )
        else:
            db.execute(
                "UPDATE jobs SET state='failed',attempt=NULL,error=? WHERE id=?",
                (error[:2000], row["job"]),
            )

    def sweep(db):
        now = time.time()
        for row in db.execute(
            "SELECT a.id,a.deadline,w.revoked,w.report FROM attempts a "
            "JOIN workers w ON w.name=a.worker WHERE a.state='running'"
        ).fetchall():
            report = json.loads(row["report"] or "{}")
            if row["revoked"]:
                finish(db, row["id"], "expired", "worker revoked")
            elif row["deadline"] <= now:
                finish(db, row["id"], "expired", "lease expired")
            elif report.get("ac_only") and report.get("power") != "ac":
                finish(db, row["id"], "drained", f"worker on {report.get('power')} power")
        db.execute(
            """UPDATE jobs SET state='failed',error='pinned worker revoked'
               WHERE state='queued' AND worker IN (SELECT name FROM workers WHERE revoked)"""
        )

    @contextmanager
    def transaction():
        with closing(registry.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            sweep(db)
            # Keep expiry and drain decisions even if the request they fence is refused.
            db.execute("SAVEPOINT request")
            try:
                yield db
            except HTTPException:
                db.execute("ROLLBACK TO request")
                db.commit()
                raise

    def editor(request):
        path = root / "editor.sha256"
        require(
            path.exists()
            and secrets.compare_digest(
                digest(request.headers.get("authorization", "")), path.read_text()
            ),
            403,
            "editor only",
        )

    def worker(db, request):
        header = request.headers.get("authorization", "")
        row = db.execute(
            "SELECT name FROM workers WHERE credential=? AND revoked=0",
            (digest(header.removeprefix("Bearer ")),),
        ).fetchone()
        require(header.startswith("Bearer ") and row, 403, "worker denied")
        return row["name"]

    def active(db, request, attempt):
        row = db.execute(
            "SELECT j.*,a.log FROM attempts a JOIN jobs j ON j.id=a.job AND j.attempt=a.id "
            "WHERE a.id=? AND a.worker=? AND a.state='running' AND j.state='running'",
            (attempt, worker(db, request)),
        ).fetchone()
        require(row, 409, "inactive attempt")
        return row

    # Content-addressed store. Editors upload inputs; workers upload results of an active attempt.

    def offsets(sizes):
        require(isinstance(sizes, dict) and len(sizes) <= 65536, 422, "expected {sha256: size}")
        result = {}
        for h, size in sizes.items():
            try:
                digest_name(h)
            except ValueError:
                raise HTTPException(422, "invalid SHA-256") from None
            require(isinstance(size, int) and 0 <= size <= LIMIT, 413, "file too large")
            if not (blobs / h).is_file():
                part = partial / h
                result[h] = part.stat().st_size if part.exists() else 0
        return result

    async def receive(h, request):
        try:
            digest_name(h)
            offset = int(request.headers["upload-offset"])
            length = int(request.headers["upload-length"])
        except (ValueError, KeyError):
            raise HTTPException(422, "invalid upload headers") from None
        require(0 <= offset <= length <= LIMIT, 413, "invalid upload range")
        async with locks[h]:
            if (blobs / h).is_file():
                return {"offset": length}
            part = partial / h
            have = part.stat().st_size if part.exists() else 0
            require(have == offset, 409, f"resume from offset {have}")
            with part.open("ab") as stream:
                async for block in request.stream():
                    have += len(block)
                    if have > length:
                        stream.close()
                        part.unlink()
                        raise HTTPException(422, "upload longer than declared")
                    stream.write(block)
            if have == length:
                if await run_in_threadpool(sha, part) != h:
                    part.unlink()
                    raise HTTPException(422, "corrupted upload discarded, restart from 0")
                part.replace(blobs / h)
            return {"offset": have}

    def blob(h, name="blob"):
        try:
            path = blobs / digest_name(h)
        except ValueError:
            raise HTTPException(422, "invalid SHA-256") from None
        require(path.is_file(), 404, "unknown file")
        return FileResponse(path, filename=Path(name).name, headers={"X-SHA256": h})

    @api.post("/v1/blobs")
    def editor_offsets(request: Request, sizes: dict):
        editor(request)
        return offsets(sizes)

    @api.put("/v1/blobs/{h}")
    async def editor_upload(h: str, request: Request):
        editor(request)
        return await receive(h, request)

    @api.get("/v1/blobs/{h}")
    def editor_download(h: str, request: Request):
        editor(request)
        return blob(h)

    def staged(folder, files):
        """Link verified blobs into a private folder for checks. Never copies."""
        for name, h in files.items():
            target = folder / relative(name)
            target.parent.mkdir(parents=True, exist_ok=True)
            os.link(blobs / h, target)
        return folder

    def accept(spec):
        try:
            job = Job.model_validate(spec)
            damaged = sorted({h for h in job.files.values() if sha(blobs / h) != h})
            for h in damaged:
                # Storage damaged a verified file. Drop it so the editor uploads it again.
                (blobs / h).unlink(missing_ok=True)
            if damaged:
                raise HTTPException(409, f"stored inputs were damaged and removed: {damaged[:3]}")
            with tempfile.TemporaryDirectory(dir=root) as tmp:
                job.validate_inputs(staged(Path(tmp), job.files))
            return job
        except (ValueError, TypeError, KeyError, AttributeError, IndexError, OSError) as exc:
            raise HTTPException(422, f"invalid job: {str(exc)[:300]}") from None

    @api.post("/v1/jobs")
    async def submit(request: Request, data: dict):
        editor(request)
        priority, retries = data.get("priority", 0), data.get("retries", 1)
        require(
            isinstance(priority, int) and -100 <= priority <= 100, 422, "priority is -100 to 100"
        )
        require(isinstance(retries, int) and 0 <= retries <= 5, 422, "retries is 0 to 5")
        require(isinstance(data.get("spec"), dict), 422, "expected job spec")
        files = data["spec"].get("files")
        require(isinstance(files, dict), 422, "missing input files")
        try:
            missing = [k for k, h in files.items() if not (blobs / digest_name(h)).is_file()]
        except (ValueError, TypeError):
            raise HTTPException(422, "invalid input hash") from None
        require(not missing, 409, f"upload missing inputs first: {missing[:5]}")
        spec = await run_in_threadpool(accept, data["spec"])
        job = secrets.token_hex(16)
        with transaction() as db:
            if spec.worker:
                require(
                    db.execute(
                        "SELECT 1 FROM workers WHERE name=? AND revoked=0", (spec.worker,)
                    ).fetchone(),
                    404,
                    "worker unavailable",
                )
                if spec.operation == "benchmark-film":
                    if spec.film_processes is None:
                        spec.film_processes = 4
                    source = db.execute(
                        "SELECT spec FROM jobs WHERE id=? AND worker=? AND state='published'",
                        (spec.project, spec.worker),
                    ).fetchone()
                    comparison = json.loads(source["spec"]) if source else {}
                    # A scaling report may predate film support. The worker checks
                    # the renderer identity and the serial hashes for its windows.
                    require(
                        comparison.get("operation") == "benchmark-scale"
                        or (
                            comparison.get("operation") == "benchmark-long"
                            and comparison["engine"] == spec.engine
                        ),
                        409,
                        "need a published scaling or same-revision long benchmark on this worker",
                    )
                    if spec.film_processes == 8:
                        require(
                            comparison["operation"] == "benchmark-scale",
                            409,
                            "eight processes require a published scaling comparison",
                        )
                if spec.cartoon:
                    require(
                        cartoon_ready(registry.workers(spec.worker)[0], spec.cartoon.model_dump()),
                        409,
                        f"{spec.worker} does not advertise the {spec.cartoon.backend} backend"
                        + (" with that identity" if spec.cartoon.identity else ""),
                    )
                if spec.operation in GPU_DISK:
                    require(
                        benchmark_ready(
                            registry.workers(spec.worker)[0], spec.operation, spec.film_processes
                        ),
                        409,
                        f"need online {spec.operation} support, AC, production tools and {GPU_DISK[spec.operation]} GiB free",
                    )
            db.execute(
                """INSERT INTO jobs(id,worker,spec,state,input_hash,priority,retries,submitted)
                   VALUES(?,?,?,'queued',?,?,?,?)""",
                (
                    job,
                    spec.worker,
                    spec.model_dump_json(),
                    hashlib.sha256(spec.model_dump_json().encode()).hexdigest(),
                    priority,
                    retries,
                    time.time(),
                ),
            )
        return {"id": job}

    def summary(db, row):
        attempts = [
            dict(a)
            for a in db.execute(
                "SELECT id,worker,renderer,state,started,ended,error,log FROM attempts "
                "WHERE job=? ORDER BY started",
                (row["id"],),
            )
        ]
        return {
            k: row[k]
            for k in (
                "id",
                "worker",
                "state",
                "error",
                "priority",
                "retries",
                "attempt",
                "submitted",
            )
        } | {
            "operation": json.loads(row["spec"])["operation"],
            "attempts": attempts,
            "cleanup": json.loads(row["cleanup"]) if row["cleanup"] else None,
            "result": json.loads(row["result"]) if row["result"] else None,
        }

    @api.get("/v1/jobs")
    def jobs(request: Request):
        editor(request)
        with transaction() as db:
            rows = db.execute("SELECT * FROM jobs ORDER BY rowid DESC").fetchall()
            return [summary(db, r) for r in rows]

    def job_row(db, job):
        row = db.execute("SELECT * FROM jobs WHERE id=?", (job,)).fetchone()
        require(row, 404, "unknown job")
        return row

    @api.get("/v1/jobs/{job}")
    def status(job: str, request: Request):
        editor(request)
        with transaction() as db:
            row = job_row(db, job)
            return summary(db, row) | {"spec": json.loads(row["spec"])}

    @api.post("/v1/jobs/{job}/cancel")
    def cancel(job: str, request: Request):
        editor(request)
        with transaction() as db:
            row = job_row(db, job)
            require(row["state"] in ("queued", "running"), 409, f"job is {row['state']}")
            if row["attempt"]:
                finish(db, row["attempt"], "cancelled", "cancelled by editor", retry=False)
            db.execute(
                "UPDATE jobs SET state='cancelled',attempt=NULL,error='cancelled by editor' "
                "WHERE id=?",
                (job,),
            )
        return True

    @api.post("/v1/jobs/{job}/priority")
    def reprioritize(job: str, request: Request, data: dict):
        editor(request)
        priority = data.get("priority")
        require(
            isinstance(priority, int) and -100 <= priority <= 100, 422, "priority is -100 to 100"
        )
        with transaction() as db:
            require(job_row(db, job)["state"] in ("queued", "running"), 409, "job already finished")
            db.execute("UPDATE jobs SET priority=? WHERE id=?", (priority, job))
        return True

    @api.get("/v1/jobs/{job}/log")
    def read_log(job: str, request: Request, offset: int = 0, attempt: str | None = None):
        editor(request)
        with transaction() as db:
            row = job_row(db, job)
            attempts = [
                a["id"]
                for a in db.execute("SELECT id FROM attempts WHERE job=? ORDER BY started", (job,))
            ]
        require(attempt is None or attempt in attempts, 404, "unknown attempt")
        chosen = attempt or (attempts[-1] if attempts else None)
        data = b""
        if chosen and (logs / chosen).exists():
            with (logs / chosen).open("rb") as stream:
                stream.seek(max(0, offset))
                data = stream.read(1024 * 1024)
        return {
            "attempt": chosen,
            "attempts": attempts,
            "state": row["state"],
            "running": row["attempt"] == chosen and row["state"] == "running",
            "offset": max(0, offset) + len(data),
            "text": data.decode(errors="replace"),
        }

    def reference(db, spec):
        if spec["operation"] != "benchmark-film":
            return None
        source = db.execute("SELECT result FROM jobs WHERE id=?", (spec["project"],)).fetchone()
        return json.loads(source["result"])["comparison.json"]["sha256"]

    @api.post("/v1/claim")
    def claim(request: Request):
        with transaction() as db:
            name = worker(db, request)
            # A worker claims only when idle, so any attempt it still holds died with its process.
            for row in db.execute(
                "SELECT id FROM attempts WHERE worker=? AND state='running'", (name,)
            ).fetchall():
                finish(db, row["id"], "abandoned", "worker restarted without its attempt")
            status = registry.workers(name)[0]
            for row in db.execute(
                """SELECT * FROM jobs WHERE state='queued' AND (worker IS NULL OR worker=?)
                   ORDER BY priority DESC, rowid""",
                (name,),
            ).fetchall():
                spec = json.loads(row["spec"])
                if spec["operation"] in GPU_DISK and (
                    request.headers.get("gpu-" + spec["operation"]) != "1"
                    or not benchmark_ready(status, spec["operation"], spec.get("film_processes"))
                ):
                    continue
                profile = (
                    "production"
                    if spec["operation"] in ("production", *GPU_DISK)
                    else "blender"
                    if spec["operation"] == "blender"
                    else "preview"
                )
                cartoon = spec.get("cartoon")
                if status["blocked"][profile] or (
                    profile == "preview" and not cartoon and request.headers.get("library") != "1"
                ):
                    continue
                if cartoon and not cartoon_ready(status, cartoon):
                    continue
                attempt = secrets.token_hex(16)
                now = time.time()
                db.execute(
                    """INSERT INTO attempts(id,job,worker,renderer,state,deadline,started)
                       VALUES(?,?,?,?,'running',?,?)""",
                    (attempt, row["id"], name, renderer(status["report"]), now + LEASE, now),
                )
                db.execute(
                    "UPDATE jobs SET state='running',attempt=?,error=NULL WHERE id=?",
                    (attempt, row["id"]),
                )
                return {
                    "attempt": attempt,
                    "job": row["id"],
                    "worker": name,
                    "spec": spec,
                    "reference": reference(db, spec),
                }
            # Give renders priority. A lost response leaves this idempotent task pending.
            if (
                request.headers.get("benchmark-cleanup") == "1"
                and status["report"]["power"] == "ac"
            ):
                item = db.execute(
                    """SELECT a.id,j.id AS job,j.result,j.spec FROM jobs j
                       JOIN attempts a ON j.id=a.job WHERE j.cleanup=?
                       AND j.state='published' AND a.state='published' AND a.worker=?
                       ORDER BY j.rowid LIMIT 1""",
                    (PENDING, name),
                ).fetchone()
                if item:
                    h = digest_name(json.loads(item["result"])["comparison.json"]["sha256"])
                    if (blobs / h).is_file() and sha(blobs / h) == h:
                        return {
                            "cleanup": h,
                            "attempt": item["id"],
                            "job": item["job"],
                            "worker": name,
                            "operation": json.loads(item["spec"])["operation"],
                        }
                    db.execute(
                        "UPDATE jobs SET cleanup=? WHERE id=?",
                        (json.dumps({"state": "report unavailable"}), item["job"]),
                    )
        return None

    @api.post("/v1/cleanup/{attempt}")
    def cleaned(attempt: str, request: Request, data: dict):
        require(
            set(data) == {"removed", "bytes", "missing", "skipped"}
            and all(type(n) is int and 0 <= n <= 2**50 for n in data.values()),
            422,
            "invalid cleanup receipt",
        )
        with transaction() as db:
            name = worker(db, request)
            receipt = dict(data, state="partial" if data["skipped"] else "complete")
            changed = db.execute(
                """UPDATE jobs SET cleanup=? WHERE state='published' AND cleanup=?
                   AND id IN (SELECT job FROM attempts WHERE id=? AND worker=? AND state='published')""",
                (json.dumps(receipt), PENDING, attempt, name),
            )
            require(changed.rowcount, 409, "no pending cleanup for this worker")
        return True

    @api.get("/v1/work/{attempt}/blobs/{h}")
    def inputs(attempt: str, h: str, request: Request):
        with transaction() as db:
            spec = json.loads(active(db, request, attempt)["spec"])
            ref = reference(db, spec)
        require(h == ref or h in spec["files"].values(), 404, "not an input of this attempt")
        return blob(h)

    @api.post("/v1/work/{attempt}/blobs")
    def worker_offsets(attempt: str, request: Request, sizes: dict):
        with transaction() as db:
            active(db, request, attempt)
        return offsets(sizes)

    @api.put("/v1/work/{attempt}/blobs/{h}")
    async def worker_upload(attempt: str, h: str, request: Request):
        with transaction() as db:
            active(db, request, attempt)
        return await receive(h, request)

    @api.post("/v1/work/{attempt}/renew")
    def renew(attempt: str, request: Request):
        with transaction() as db:
            active(db, request, attempt)
            db.execute("UPDATE attempts SET deadline=? WHERE id=?", (time.time() + LEASE, attempt))
        return True

    @api.post("/v1/work/{attempt}/log")
    async def append_log(attempt: str, request: Request):
        with transaction() as db:
            active(db, request, attempt)
        try:
            offset = int(request.headers["upload-offset"])
        except (KeyError, ValueError):
            raise HTTPException(422, "missing log offset") from None
        body = await request.body()
        with transaction() as db:
            held = active(db, request, attempt)["log"]
            # Concurrent retries must compare with the offset at append time.
            require(0 <= offset <= held <= offset + len(body), 409, f"resume log from {held}")
            body = body[held - offset :]
            require(held + len(body) <= LOG_LIMIT, 413, "log limit reached")
            with (logs / attempt).open("ab") as stream:
                stream.truncate(held)
                stream.write(body)
            db.execute("UPDATE attempts SET log=? WHERE id=?", (held + len(body), attempt))
        return {"offset": held + len(body)}

    @api.post("/v1/work/{attempt}/failure")
    def failure(attempt: str, request: Request, data: dict):
        with transaction() as db:
            active(db, request, attempt)
            finish(db, attempt, "failed", str(data.get("error"))[:2000], data.get("retry") is True)
        return True

    def inspect(spec, attempt, files, ref):
        try:
            for name, item in files.items():
                result_kind(name, spec)
                check(
                    isinstance(item, dict)
                    and (blobs / digest_name(item["sha256"])).is_file()
                    and (blobs / item["sha256"]).stat().st_size == item["size"],
                    f"missing uploaded result {name}",
                )
            for h in {item["sha256"] for item in files.values()}:
                if sha(blobs / h) != h:
                    (blobs / h).unlink(missing_ok=True)
                    raise ValueError("damaged result blob")
            review = {k: v["sha256"] for k, v in files.items() if result_kind(k, spec) == "review"}
            with tempfile.TemporaryDirectory(dir=root) as tmp:
                folder = staged(Path(tmp), review)
                check(
                    json.loads((folder / "attempt.json").read_bytes())["attempt"] == attempt,
                    "result names another attempt",
                )
                verify(folder, spec, {k: v["sha256"] for k, v in files.items()})
                if ref:
                    from .benchmark import verify_film

                    verify_film(folder, (blobs / ref).read_bytes(), spec.get("film_processes", 4))
                if spec["operation"] not in (*BENCHMARKS, "blender"):
                    decode(folder, spec)
        except (
            ValueError,
            TypeError,
            KeyError,
            AttributeError,
            IndexError,
            OSError,
            RuntimeError,
            subprocess.SubprocessError,
        ) as exc:
            raise HTTPException(422, f"invalid result: {str(exc)[:300]}") from None

    @api.post("/v1/work/{attempt}/result")
    async def publish(attempt: str, request: Request, data: dict):
        with transaction() as db:
            spec = json.loads(active(db, request, attempt)["spec"])
            ref = reference(db, spec)
        files = data.get("files")
        require(isinstance(files, dict) and len(files) <= 8192, 422, "expected result files")
        await run_in_threadpool(inspect, spec, attempt, files, ref)
        with transaction() as db:
            row = active(db, request, attempt)
            db.execute(
                "UPDATE jobs SET state='published',attempt=NULL,result=?,result_hash=? WHERE id=?",
                (
                    json.dumps(files),
                    hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest(),
                    row["id"],
                ),
            )
            if spec["operation"] in BENCHMARKS:
                db.execute("UPDATE jobs SET cleanup=? WHERE id=?", (PENDING, row["id"]))
            db.execute(
                "UPDATE attempts SET state='published',ended=? WHERE id=?", (time.time(), attempt)
            )
        return True
