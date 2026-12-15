"""Argument parsing for the worker setup script, without running setup."""

import re
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).with_name("Prepare-Aether-Worker.command").resolve()


class PrepareCartoon(unittest.TestCase):
    def zsh(self, *args):
        with tempfile.TemporaryDirectory() as tmp:
            # Stop at the platform check if an invalid argument makes it past the parser.
            (Path(tmp) / ".zshenv").write_text("uname() { return 1; }\n")
            return subprocess.run(
                ["/bin/zsh", *args],
                cwd=tmp,
                env={"HOME": tmp, "ZDOTDIR": tmp, "TMPDIR": tmp, "PATH": "/usr/bin:/bin"},
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )

    def test_unknown_flag_prints_cartoon_usage(self):
        result = self.zsh(SCRIPT, "--bogus")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertRegex(result.stderr, r"Usage:[^\n]*--cartoon")

    def test_zsh_syntax(self):
        result = self.zsh("-n", SCRIPT)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_parser_accepts_cartoon_and_existing_flags(self):
        parser = re.search(
            r'^case "\$\{1:-\}" in\n(.*?)^esac$', SCRIPT.read_text(), re.MULTILINE | re.DOTALL
        )
        self.assertIsNotNone(parser, "missing setup argument parser")
        accepted = {
            flag.strip()
            for branch in re.findall(r"^\s*(--[^)]+)\)", parser[1], re.MULTILINE)
            for flag in branch.split("|")
        }
        for flag in ("--cartoon", "--check", "--refresh", "--refresh-engine"):
            with self.subTest(flag=flag):
                self.assertIn(flag, accepted)
