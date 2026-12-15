"""Cartoon Farm packaging, coordinator scheduling and receipt contracts, without a GPU."""

import argparse
import io
import json
import shutil
import subprocess
import tempfile
import unittest
import wave
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

from director.revision import digest as director_digest
from fastapi.testclient import TestClient

from . import bundle, editor, render
from .model import GIB, TOOLS
from .registry import Registry, app
from .registry import digest as token_digest

FIXTURE = bundle.ROOT / "examples/biscuit"
LIBRARY = FIXTURE / "library"
SHOT = "project/biscuit.json"
FILM = "project/film.json"
WAV = "dialogue/mum_call_01/1.wav"
ENGINE = "60db87b72ce0bded7bc6ae6aaa28f01ebf9870e7"
IDENTITY = "a" * 64
OTHER_IDENTITY = "b" * 64
LEGACY_PROJECT = b'{"library":{"digest":"pin"},"fps":24,"duration_s":1}'


def encoded(value):
    return json.dumps(value).encode()


def snapshot(operation="preview", project=None, library=LIBRARY, options=()):
    parser = argparse.ArgumentParser()
    editor.commands(parser, parser.add_subparsers(required=True))
    project = project or FIXTURE / ("biscuit.json" if operation == "preview" else "film.json")
    argv = ["submit", operation, str(project), "--frames", "1:3", "--width", "320"]
    if library is not None:
        argv += ["--library", str(library)]
    with patch.object(bundle, "main_revision", return_value=ENGINE):
        job, paths = bundle.snapshot(parser.parse_args(argv + list(options)))
    return job.model_dump(), {name: path.read_bytes() for name, path in paths.items()}


def wav_bytes(sample_width, size=8):
    stream = io.BytesIO()
    with wave.open(stream, "wb") as clip:
        clip.setparams((1, sample_width, 48000, 0, "NONE", "not compressed"))
        clip.writeframes(bytes(size * sample_width))
    return stream.getvalue()


class CartoonInputs(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def write(self, name, data):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def validate(self, spec, files, *, refresh=True):
        with tempfile.TemporaryDirectory(dir=self.root) as tmp:
            stage = Path(tmp)
            for name, data in files.items():
                target = stage / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
            if refresh:
                spec = spec | {
                    "files": {name: sha256(data).hexdigest() for name, data in files.items()}
                }
            bundle.Job.model_validate(spec).validate_inputs(stage)

    def pin(self, files, rel, data):
        """Update both hashes so asset validation must inspect the offending bytes."""
        shot = json.loads(files[SHOT])
        lock = shot["library"]
        lock["files"][rel] = sha256(data).hexdigest()
        lock["digest"] = director_digest(lock["files"])
        files[SHOT] = encoded(shot)
        files["library/" + rel] = data

    def test_biscuit_snapshots_ship_only_pinned_files(self):
        library = shutil.copytree(LIBRARY, self.root / "library")
        (library / "unreferenced.json").write_text("{}")
        expected = {
            "library/library.json",
            "library/cast/milo/1.json",
            "library/sets/kitchen/1.json",
            "library/props/biscuit/1.json",
            "library/dialogue/mum_call_01/1.json",
            "library/dialogue/mum_call_01/1.wav",
            "library/dialogue/milo_reply_01/1.json",
            "library/dialogue/milo_reply_01/1.wav",
        }
        for operation, projects in (("preview", {SHOT}), ("sequence", {FILM, SHOT})):
            with self.subTest(operation=operation):
                spec, files = snapshot(operation, library=library)
                self.assertEqual(set(files), expected | projects)
                self.assertEqual(
                    spec["cartoon"], {"backend": "synthetic", "identity": None, "aspect": [16, 9]}
                )
                self.validate(spec, files, refresh=False)

    def test_legacy_snapshot_and_stored_spec(self):
        spec, files = snapshot(project=self.write("legacy.json", LEGACY_PROJECT), library=None)
        self.assertNotIn("cartoon", spec)
        self.validate(spec, files, refresh=False)
        # Field order and compact encoding used by the coordinator before Cartoon was added.
        stored = (
            '{"version":1,"worker":"mini","engine":"'
            + ENGINE
            + '","operation":"preview","project":"legacy.json","frames":[1,3],'
            '"width":320,"samples":2,"files":{"project/legacy.json":"'
            + sha256(LEGACY_PROJECT).hexdigest()
            + '"},"outputs":[]}'
        )
        job = bundle.Job.model_validate_json(stored)
        self.assertNotIn("cartoon", job.model_dump())
        self.assertEqual(job.model_dump_json(), stored)

    def test_digest_matches_director(self):
        for value in (None, [1, True, 2.5, {"z": "café", "a": "雪"}], {"b": [], "a": {"x": 1}}):
            with self.subTest(value=value):
                self.assertEqual(render.digest(value), director_digest(value))

    def test_manifest_rejects_extra_missing_and_damaged_files(self):
        spec, files = snapshot()
        audio = "library/" + WAV
        cases = (
            ("extra", files | {"library/props/biscuit/2.json": b"{}"}, "Library files differ"),
            ("missing", {k: v for k, v in files.items() if k != audio}, "Library files differ"),
            ("damaged", files | {audio: files[audio][:-1]}, "Library files differ from the lock"),
        )
        for label, altered, error in cases:
            with self.subTest(label=label), self.assertRaisesRegex(ValueError, error):
                self.validate(spec, altered)
        with self.assertRaisesRegex(ValueError, "input hashes differ"):
            self.validate(spec, cases[-1][1], refresh=False)

    def test_rejects_unsafe_and_executable_library_paths(self):
        spec, files = snapshot()
        with self.assertRaisesRegex(ValueError, "unsafe archive path"):
            self.validate(
                spec | {"files": spec["files"] | {"library/../escape.json": IDENTITY}},
                files,
                refresh=False,
            )
        for rel in ("props/biscuit/1.py", "props/biscuit/1.gd"):
            with self.subTest(rel=rel), self.assertRaisesRegex(ValueError, "unsafe Library path"):
                altered = files.copy()
                self.pin(altered, rel, b"")
                self.validate(spec, altered)

    def test_rejects_active_or_external_svg(self):
        spec, files = snapshot()
        for label, prefix, content, error in (
            ("href", "", '<image href="https://example.invalid/asset.svg"/>', "external reference"),
            (
                "style",
                "",
                '<rect style="fill:url(http://example.invalid/a)"/>',
                "external reference",
            ),
            ("script", "", "<script/>", "<script> not allowed"),
            ("foreignObject", "", "<foreignObject/>", "<foreignObject> not allowed"),
            ("handler", "", '<rect onload="noop()"/>', "event handler"),
            ("doctype", "<!DOCTYPE svg>", "", "DTD or entity"),
            (
                "entity",
                '<!DOCTYPE svg [<!ENTITY label "text">]>',
                "<text>&label;</text>",
                "DTD or entity",
            ),
        ):
            with self.subTest(label=label), self.assertRaisesRegex(ValueError, error):
                altered = files.copy()
                svg = f'{prefix}<svg xmlns="http://www.w3.org/2000/svg">{content}</svg>'.encode()
                self.pin(altered, "props/biscuit/1.svg", svg)
                self.validate(spec, altered)

    def test_rejects_svg_check_bypasses(self):
        """Encodings, escapes, trailing text, animation and image-set() found by the e2e review."""
        svg = '<svg xmlns="http://www.w3.org/2000/svg">{}</svg>'
        for label, data, error in (
            (
                "utf-16 dtd",
                ('<!DOCTYPE svg [<!ENTITY x "y">]>' + svg.format("")).encode("utf-16"),
                "UTF-8",
            ),
            (
                "utf-16 pi",
                ('<?xml-stylesheet href="https://e/x.css"?>' + svg.format("")).encode("utf-16"),
                "UTF-8",
            ),
            ("css escape", svg.format('<rect style="fill:u\\72l(https://e)"/>').encode(), "escape"),
            ("tail", svg.format('<g><title/>@import "https://e";</g>').encode(), "external"),
            ("smil", svg.format('<set attributeName="href" to="https://e"/>').encode(), "<set>"),
            ("style element", svg.format("<style>rect{}</style>").encode(), "<style>"),
            (
                "image-set",
                svg.format("<rect style=\"fill:image-set('https://e' 1x)\"/>").encode(),
                "external",
            ),
            (
                "latin-1",
                ('<?xml version="1.0" encoding="latin-1"?>' + svg.format("")).encode(),
                "non-UTF-8",
            ),
        ):
            with self.subTest(label=label), self.assertRaisesRegex(ValueError, error):
                render.check_svg(data, label)
        render.check_svg(
            (
                '<?xml version="1.0" encoding="UTF-8"?>'
                + svg.format('<path d="M0 0L1 1" style="fill:url(#g)"/><use href="#a"/>')
            ).encode(),
            "static",
        )

    def test_nonfinite_json_numbers_are_refused(self):
        for token in ("1e999", "-1e999", "Infinity", "NaN"):
            with self.subTest(token=token), self.assertRaisesRegex(ValueError, "non-finite"):
                render.strict_json(('{"n": ' + token + "}").encode(), "shot")

    def test_rejects_invalid_or_misplaced_wav(self):
        spec, files = snapshot()
        for rel, data, error in (
            (WAV, wav_bytes(2, 0), "empty WAV"),
            (WAV, wav_bytes(2)[:-2], "truncated"),
            (WAV, wav_bytes(1), "expected 16-bit PCM"),
            ("props/biscuit/1.wav", wav_bytes(2), "audio outside dialogue"),
        ):
            with self.subTest(error=error), self.assertRaisesRegex(ValueError, error):
                altered = files.copy()
                self.pin(altered, rel, data)
                self.validate(spec, altered)

    def test_rejects_unknown_versions_and_tampered_lock(self):
        spec, files = snapshot()
        for field, value, error in (
            ("cartoon", 2, "cartoon version"),
            ("cartoon_lock", 2, "unknown cartoon Library lock"),
            ("digest", OTHER_IDENTITY, "tampered Library lock"),
        ):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, error):
                shot = json.loads(files[SHOT])
                (shot if field == "cartoon" else shot["library"])[field] = value
                self.validate(spec, files | {SHOT: encoded(shot)})
        lib = json.loads(files["library/library.json"])
        self.pin(files, "library.json", encoded(lib | {"cartoon_library": 2}))
        with self.assertRaisesRegex(ValueError, "unknown cartoon Library version"):
            self.validate(spec, files)

    def test_rejects_conflicting_pins_and_mixed_sequence(self):
        spec, files = snapshot("sequence")
        film = json.loads(files[FILM])
        film["clips"][1]["project"] = "second.json"
        files[FILM] = encoded(film)
        shot = json.loads(files[SHOT])
        lock = shot["library"]
        lock["files"][WAV] = OTHER_IDENTITY
        lock["digest"] = director_digest(lock["files"])
        with self.assertRaisesRegex(ValueError, "pinned differently"):
            self.validate(spec, files | {"project/second.json": encoded(shot)})
        with self.assertRaisesRegex(ValueError, "cartoon version"):
            self.validate(spec, files | {"project/second.json": LEGACY_PROJECT})
        self.write("biscuit.json", files[SHOT])
        self.write("second.json", LEGACY_PROJECT)
        with self.assertRaisesRegex(ValueError, "cannot mix cartoon and Metal"):
            snapshot("sequence", project=self.write("film.json", files[FILM]))

    def test_rejects_wrong_aspect_legacy_cartoon_and_instruments(self):
        spec, files = snapshot()
        with self.assertRaisesRegex(ValueError, "does not match its canvas aspect"):
            self.validate(spec | {"cartoon": spec["cartoon"] | {"aspect": [4, 3]}}, files)
        with self.assertRaisesRegex(ValueError, "cartoon projects need a cartoon job"):
            self.validate(spec | {"cartoon": None}, {SHOT: files[SHOT]})
        with self.assertRaisesRegex(ValueError, "unexpected input instruments"):
            self.validate(spec, files | {"instruments/piano.wav": wav_bytes(2)})
        with self.assertRaisesRegex(ValueError, "own dialogue"):
            snapshot(options=("--instruments", str(self.root)))

    def test_snapshot_rejects_linked_file_or_directory(self):
        for rel in (WAV, "dialogue/mum_call_01"):
            with self.subTest(rel=rel), tempfile.TemporaryDirectory(dir=self.root) as tmp:
                library = shutil.copytree(LIBRARY, Path(tmp) / "library")
                original = library / rel
                target = original.rename(Path(tmp) / "moved")
                original.symlink_to(target, target_is_directory=target.is_dir())
                with self.assertRaisesRegex(ValueError, "link in the Library"):
                    snapshot(library=library)

    def test_snapshot_rejects_changed_byte(self):
        library = shutil.copytree(LIBRARY, self.root / "library")
        wav = library / WAV
        data = wav.read_bytes()
        wav.write_bytes(data[:-1] + bytes([data[-1] ^ 1]))
        with self.assertRaisesRegex(ValueError, "damaged or substituted"):
            snapshot(library=library)


class CartoonClaims(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        registry = Registry(root)
        self.api = self.enterContext(TestClient(app(registry)))
        self.editor = {"Authorization": "Bearer editor"}
        (root / "editor.sha256").write_text(token_digest(self.editor["Authorization"]))
        self.worker = {"Authorization": "Bearer " + "w" * 43}
        self.report = {
            "version": 2,
            "arch": "arm64",
            "os_build": "test",
            "gpu": "test",
            "metal_error": None,
            "memory": 16 * GIB,
            "free": 10 * GIB,
            "power": "ac",
            "ac_only": True,
            "tools": {name: "test" for name in TOOLS["preview"]},
        }
        self.beat(headers={"Invitation": registry.invite("mini")})

    def beat(self, capabilities=None, headers=None):
        report = self.report | {"tools": self.report["tools"] | (capabilities or {})}
        response = self.api.post(
            "/v1/heartbeat", headers=self.worker | (headers or {}), json=report
        )
        self.assertEqual(response.status_code, 200, response.text)

    def submit(self, spec, files, status=200):
        for data in files.values():
            response = self.api.put(
                f"/v1/blobs/{sha256(data).hexdigest()}",
                content=data,
                headers=self.editor | {"Upload-Offset": "0", "Upload-Length": str(len(data))},
            )
            self.assertEqual(response.status_code, 200, response.text)
        response = self.api.post("/v1/jobs", headers=self.editor, json={"spec": spec})
        self.assertEqual(response.status_code, status, response.text)
        return response.json()

    def claim(self, headers=None):
        response = self.api.post("/v1/claim", headers=self.worker | (headers or {}))
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_cartoon_requires_advertised_backend_but_not_library_header(self):
        job = self.submit(*snapshot())["id"]
        self.assertIsNone(self.claim({"Library": "1"}))
        self.beat({"cartoon_synthetic": IDENTITY})
        self.assertEqual(self.claim()["job"], job)

    def test_wrong_backend_and_identity_are_skipped(self):
        self.submit(*snapshot(options=("--backend", "godot")))
        job = self.submit(*snapshot(options=("--backend-identity", IDENTITY)))["id"]
        self.beat({"cartoon_synthetic": OTHER_IDENTITY})
        self.assertIsNone(self.claim())
        self.beat({"cartoon_synthetic": IDENTITY})
        self.assertEqual(self.claim()["job"], job)

    def test_targeted_submit_rejects_missing_backend(self):
        detail = self.submit(*snapshot(options=("--worker", "mini")), status=409)["detail"]
        self.assertIn("mini does not advertise the synthetic backend", detail)

    def test_legacy_still_needs_library_header(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "legacy.json"
            project.write_bytes(LEGACY_PROJECT)
            job = self.submit(*snapshot(project=project, library=None))["id"]
        self.beat({"cartoon_synthetic": IDENTITY})
        self.assertIsNone(self.claim())
        self.assertEqual(self.claim({"Library": "1"})["job"], job)


class CartoonResults(unittest.TestCase):
    def result(self, folder, operation):
        spec, files = snapshot(operation, options=("--backend-identity", IDENTITY))
        (folder / "movie.mp4").write_bytes(b"movie fixture")
        movie = sha256(b"movie fixture").hexdigest()
        lock = json.loads(files[SHOT])["library"]
        settings = {
            "width": 320,
            "height": 180,
            "aspect": "16:9" if operation == "preview" else [16, 9],
            "frames": spec["frames"],
            "samples": spec["samples"],
        }
        receipt = {
            "engine": {"head": ENGINE},
            "decoded": {
                "failures": [],
                "video": ["h264", 320, 180, 2, "yuv420p"],
                "audio": ["aac", 2, 48000, 4000],
                "audio_correlation": [1, 1],
                "max_pts_error": 0,
            },
        }
        if operation == "preview":
            receipt.update(
                settings=settings,
                project={"sha256": spec["files"][SHOT]},
                library={"lock": lock},
                mp4={"sha256": movie},
            )
            receipt["engine"]["build_sha256"] = IDENTITY
        else:
            frames = b"[]"
            (folder / "frames.json").write_bytes(frames)
            receipt.update(
                cartoon=IDENTITY,
                mp4_sha256=movie,
                frames_sha256=sha256(frames).hexdigest(),
                plan={
                    "settings": settings,
                    "frames": spec["frames"],
                    "sequence_sha256": spec["files"][FILM],
                    "shots": {
                        "wide": {"identity": {"project_sha256": spec["files"][SHOT], "lock": lock}}
                    },
                },
            )
        (folder / "timing.json").write_bytes(encoded({"total": 0}))
        return spec, receipt

    def test_verify_preview_and_sequence_cartoon_receipts(self):
        for operation in ("preview", "sequence"):
            with self.subTest(operation=operation), tempfile.TemporaryDirectory() as tmp:
                folder = Path(tmp)
                spec, original = self.result(folder, operation)
                attempt = {"cartoon": {"backend": "synthetic", "identity": IDENTITY}}
                cases = {
                    "valid": "",
                    "substituted backend": "backend, identity or dimensions",
                    "wrong attempt identity": "backend, identity or dimensions",
                    "wrong pin": "backend or identity differs",
                    "missing attempt cartoon": "backend or identity differs",
                    "wrong aspect": "cartoon aspect differs",
                    "wrong height": "backend, identity or dimensions",
                    "wrong lock pins": "receipt Library pins differ",
                }
                for fault, error in cases.items():
                    with self.subTest(fault=fault):
                        job, receipt, record = deepcopy((spec, original, attempt))
                        if operation == "preview":
                            settings, lock = receipt["settings"], receipt["library"]["lock"]
                        else:
                            settings = receipt["plan"]["settings"]
                            lock = receipt["plan"]["shots"]["wide"]["identity"]["lock"]
                        if fault == "substituted backend":
                            receipt["cartoon_backend"] = "godot"
                        elif fault == "wrong attempt identity":
                            # Unpin the job to isolate its receipt-to-attempt identity check.
                            job["cartoon"]["identity"] = None
                            record["cartoon"]["identity"] = OTHER_IDENTITY
                        elif fault == "wrong pin":
                            job["cartoon"]["identity"] = OTHER_IDENTITY
                        elif fault == "missing attempt cartoon":
                            record.clear()
                        elif fault == "wrong aspect":
                            settings["aspect"] = "4:3" if operation == "preview" else [4, 3]
                        elif fault == "wrong height":
                            settings["height"] = receipt["decoded"]["video"][2] = 182
                        elif fault == "wrong lock pins":
                            lock["files"][WAV] = OTHER_IDENTITY
                            lock["digest"] = director_digest(lock["files"])
                        (folder / "farm.json").write_bytes(encoded(job))
                        (folder / "receipt.json").write_bytes(encoded(receipt))
                        (folder / "attempt.json").write_bytes(encoded(record))
                        if error:
                            with self.assertRaisesRegex(ValueError, error):
                                bundle.verify(folder, job)
                        else:
                            bundle.verify(folder, job)


class CartoonBackendDiscovery(unittest.TestCase):
    python = "worker-python"
    engine = Path("engine")

    def setUp(self):
        self.discovery = [self.python, "-B", "-m", "director.cartoon_backend", "available"]
        self.probe = [self.python, "-B", "-m", "director.cartoon_godot", "probe"]
        self.discovered = {"synthetic": IDENTITY, "thorvg": OTHER_IDENTITY}
        self.advertised = {"cartoon_synthetic": IDENTITY, "cartoon_thorvg": OTHER_IDENTITY}

    def test_failed_or_timed_out_probe_drops_only_godot(self):
        shown = subprocess.CompletedProcess(
            self.discovery, 0, json.dumps(self.discovered | {"godot": IDENTITY})
        )
        for error in (
            subprocess.CalledProcessError(1, self.probe),
            subprocess.TimeoutExpired(self.probe, 300),
            OSError("probe could not start"),
        ):
            with (
                self.subTest(error=type(error).__name__),
                patch.object(render.subprocess, "run", side_effect=[shown, error]) as run,
            ):
                self.assertEqual(render.backends(self.python, self.engine), self.advertised)
                self.assertEqual(
                    [call.args[0] for call in run.call_args_list], [self.discovery, self.probe]
                )

    def test_successful_probe_keeps_godot(self):
        shown = subprocess.CompletedProcess(
            self.discovery, 0, json.dumps(self.discovered | {"godot": IDENTITY})
        )
        with patch.object(
            render.subprocess,
            "run",
            side_effect=[shown, subprocess.CompletedProcess(self.probe, 0)],
        ) as run:
            self.assertEqual(
                render.backends(self.python, self.engine),
                self.advertised | {"cartoon_godot": IDENTITY},
            )
        self.assertEqual(
            [call.args[0] for call in run.call_args_list], [self.discovery, self.probe]
        )
        self.assertEqual(run.call_args.kwargs["cwd"], self.engine)
        self.assertTrue(run.call_args.kwargs["check"])

    def test_no_probe_when_godot_is_absent(self):
        shown = subprocess.CompletedProcess(self.discovery, 0, json.dumps(self.discovered))
        with patch.object(render.subprocess, "run", return_value=shown) as run:
            self.assertEqual(render.backends(self.python, self.engine), self.advertised)
        run.assert_called_once()
        self.assertEqual(run.call_args.args[0], self.discovery)


class EngineStartupRefresh(unittest.TestCase):
    def test_success_passes_refresh_flag_and_engine(self):
        engine = Path("engine with spaces")
        with patch.object(
            render.subprocess, "run", return_value=subprocess.CompletedProcess([], 0)
        ) as run:
            self.assertIsNone(render.refresh_engine(engine))
        run.assert_called_once()
        shell, script, flag = run.call_args.args[0]
        self.assertEqual(
            (shell, script.name, flag),
            ("/bin/zsh", "Prepare-Aether-Worker.command", "--refresh-engine"),
        )
        self.assertEqual(run.call_args.kwargs["env"]["AETHER_ENGINE"], str(engine))
        self.assertEqual(run.call_args.kwargs["timeout"], 300)
        self.assertTrue(run.call_args.kwargs["check"])

    def test_nonzero_exit_returns_command_error(self):
        error = subprocess.CalledProcessError(1, "prepare", stderr="engine checkout\n is dirty\n")
        with patch.object(render.subprocess, "run", side_effect=error):
            self.assertEqual(render.refresh_engine(Path("engine")), "engine checkout is dirty")

    def test_timeout_returns_command_error(self):
        error = subprocess.TimeoutExpired("prepare", 300)
        with patch.object(render.subprocess, "run", side_effect=error):
            self.assertIn("timed out", render.refresh_engine(Path("engine")))
