"""Single-worker jobs. A job ID names one attempt and can be published only once."""

import hashlib
import json
import secrets
import subprocess
import tempfile
import time
import zipfile
from contextlib import closing, contextmanager
from pathlib import Path

from fastapi import HTTPException, Request
from fastapi.responses import FileResponse
from starlette.concurrency import run_in_threadpool

from .bundle import Job, decode, verify
from .registry import digest
from .render import BENCHMARKS, GPU_DISK
from .transfer import LIMIT, unpack

LEASE = 120


def require(ok, code, reason):
    if not ok:
        raise HTTPException(code, reason)


async def receive(request, path):
    size = 0
    h = hashlib.sha256()
    with path.open("xb") as dst:
        async for block in request.stream():
            size += len(block)
            require(size <= LIMIT, 413, "archive too large")
            h.update(block)
            dst.write(block)
    require(h.hexdigest() == request.headers.get("x-sha256"), 422, "archive checksum mismatch")
    return h.hexdigest()


def inspect(path, spec=None):
    try:
        folder = path.parent / "staged"
        unpack(path, folder, result=spec is not None)
        if spec is None:
            job = Job.model_validate_json((folder / "job.json").read_bytes())
            job.validate_inputs(folder)
            return job
        verify(folder, spec)
        if spec["operation"] == "benchmark-film":
            from .benchmark import verify_winner

            # Published jobs are immutable and the reference was checked on submission.
            with zipfile.ZipFile(path.parent.parent / (spec["project"] + ".result")) as source:
                verify_winner(folder, source.read("comparison.json"))
        if spec["operation"] not in BENCHMARKS:
            decode(folder, spec)
    except (
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        IndexError,
        OSError,
        RuntimeError,
        zipfile.BadZipFile,
        subprocess.SubprocessError,
    ) as exc:
        raise HTTPException(422, f"invalid bundle: {str(exc)[:300]}") from None


def benchmark_ready(status, operation):
    report = status["report"]
    return (
        not status["blocked"]["production"]
        and report["power"] == "ac"
        and report["free"] >= GPU_DISK[operation] * 1024**3
        and report["tools"].get("gpu_" + operation.replace("-", "_")) == "1"
    )


def install(api, registry):
    root = registry.path.parent
    with closing(registry.connect()) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS jobs(
            id TEXT PRIMARY KEY, worker TEXT, spec TEXT, state TEXT, deadline REAL,
            input_hash TEXT, result_hash TEXT, error TEXT)""")

    @contextmanager
    def transaction():
        with closing(registry.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute(
                """UPDATE jobs SET state='failed',error='lease expired or worker revoked'
                          WHERE state IN ('running','queued') AND
                          (deadline<=? OR worker IN (SELECT name FROM workers WHERE revoked))""",
                (time.time(),),
            )
            yield db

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

    def active(db, request, job):
        row = db.execute(
            "SELECT * FROM jobs WHERE id=? AND worker=? AND state='running'",
            (job, worker(db, request)),
        ).fetchone()
        require(row, 409, "inactive assignment")
        return row

    @api.post("/v1/jobs")
    async def submit(request: Request):
        editor(request)
        job = secrets.token_hex(16)
        with tempfile.TemporaryDirectory(dir=root) as tmp:
            path = Path(tmp) / "input.zip"
            checksum = await receive(request, path)
            spec = await run_in_threadpool(inspect, path)
            with transaction() as db:
                require(
                    db.execute(
                        "SELECT 1 FROM workers WHERE name=? AND revoked=0", (spec.worker,)
                    ).fetchone(),
                    404,
                    "worker unavailable",
                )
                if spec.operation == "benchmark-film":
                    source = db.execute(
                        "SELECT spec FROM jobs WHERE id=? AND worker=? AND state='published'",
                        (spec.project, spec.worker),
                    ).fetchone()
                    require(
                        source
                        and json.loads(source["spec"])["operation"] == "benchmark-long"
                        and json.loads(source["spec"])["engine"] == spec.engine,
                        409,
                        "need a published long benchmark on this worker and revision",
                    )
                if spec.operation in GPU_DISK:
                    require(
                        benchmark_ready(registry.workers(spec.worker)[0], spec.operation),
                        409,
                        f"need online {spec.operation} support, AC, production tools and {GPU_DISK[spec.operation]} GiB free",
                    )
                db.execute(
                    "INSERT INTO jobs(id,worker,spec,state,input_hash) VALUES(?,?,?,'queued',?)",
                    (job, spec.worker, spec.model_dump_json(), checksum),
                )
                path.rename(root / (job + ".input"))
        return {"id": job, "sha256": checksum}

    @api.get("/v1/jobs")
    def jobs(request: Request):
        editor(request)
        with transaction() as db:
            return [
                dict(r)
                for r in db.execute(
                    "SELECT id,worker,state,error,input_hash,result_hash FROM jobs ORDER BY rowid DESC"
                )
            ]

    @api.get("/v1/jobs/{job}")
    def fetch(job: str, request: Request):
        editor(request)
        with transaction() as db:
            row = db.execute(
                "SELECT result_hash FROM jobs WHERE id=? AND state='published'", (job,)
            ).fetchone()
            require(row, 409, "no published result")
        return FileResponse(root / (job + ".result"), headers={"X-SHA256": row["result_hash"]})

    @api.post("/v1/claim")
    def claim(request: Request):
        with transaction() as db:
            name = worker(db, request)
            if db.execute(
                "SELECT 1 FROM jobs WHERE worker=? AND state='running'", (name,)
            ).fetchone():
                return None
            status = registry.workers(name)[0]
            for row in db.execute(
                "SELECT * FROM jobs WHERE worker=? AND state='queued' ORDER BY rowid", (name,)
            ):
                spec = json.loads(row["spec"])
                if spec["operation"] in GPU_DISK and (
                    request.headers.get("gpu-" + spec["operation"]) != "1"
                    or not benchmark_ready(status, spec["operation"])
                ):
                    continue
                profile = (
                    "production" if spec["operation"] in ("production", *GPU_DISK) else "preview"
                )
                if status["blocked"][profile] or (
                    profile == "preview" and request.headers.get("library") != "1"
                ):
                    continue
                db.execute(
                    "UPDATE jobs SET state='running',deadline=? WHERE id=?",
                    (time.time() + LEASE, row["id"]),
                )
                return {"id": row["id"], "sha256": row["input_hash"], "spec": spec}
        return None

    @api.get("/v1/work/{job}")
    def inputs(job: str, request: Request):
        with transaction() as db:
            row = active(db, request, job)
        return FileResponse(root / (job + ".input"), headers={"X-SHA256": row["input_hash"]})

    @api.post("/v1/work/{job}/renew")
    def renew(job: str, request: Request):
        with transaction() as db:
            active(db, request, job)
            db.execute("UPDATE jobs SET deadline=? WHERE id=?", (time.time() + LEASE, job))
        return True

    @api.post("/v1/work/{job}/failure")
    def failure(job: str, request: Request, data: dict):
        with transaction() as db:
            active(db, request, job)
            db.execute(
                "UPDATE jobs SET state='failed',error=? WHERE id=?",
                (str(data["error"])[:2000], job),
            )
        return True

    @api.post("/v1/work/{job}/result")
    async def publish(job: str, request: Request):
        with transaction() as db:
            spec = json.loads(active(db, request, job)["spec"])
        with tempfile.TemporaryDirectory(dir=root) as tmp:
            path = Path(tmp) / "result.zip"
            checksum = await receive(request, path)
            await run_in_threadpool(inspect, path, spec)
            with transaction() as db:
                active(db, request, job)
                path.rename(root / (job + ".result"))
                db.execute(
                    "UPDATE jobs SET state='published',result_hash=? WHERE id=?", (checksum, job)
                )
        return True
