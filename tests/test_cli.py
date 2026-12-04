import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "releaseledger.py"
COMMIT = "0123456789abcdef0123456789abcdef01234567"


class CliTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.artifact = self.directory / "пакет 1.txt"
        self.artifact.write_bytes(b"synthetic build")
        self.manifest = self.directory / "manifest.json"

    def run_cli(self, *args):
        return subprocess.run(
            [sys.executable, str(SCRIPT), *map(str, args)],
            cwd=self.directory, capture_output=True, text=True,
        )

    def record(self, *args, name=None):
        return self.run_cli(
            "record", "--commit", COMMIT, "--tests", "passed", *args,
            name or self.artifact.name,
        )

    def verify(self, *args):
        return self.run_cli("verify", self.manifest, *args)

    def test_round_trip_metadata_and_checksum(self):
        url = "https://example.com/releases/v1.0"
        result = self.record("--release-url", url, "--output", self.manifest)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "")
        data = json.loads(self.manifest.read_text(encoding="utf-8"))
        self.assertEqual(data["commit"], COMMIT)
        self.assertEqual(data["tests"], "passed")
        self.assertEqual(data["release_url"], url)
        self.assertEqual(data["artifacts"][0], {
            "name": self.artifact.name,
            "size": len(self.artifact.read_bytes()),
            "sha256": hashlib.sha256(self.artifact.read_bytes()).hexdigest(),
        })
        result = self.verify("--commit", COMMIT.upper())
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("OK", result.stdout)

    def test_detects_tampering_and_missing_file(self):
        self.assertEqual(self.record("--output", self.manifest).returncode, 0)
        self.artifact.write_bytes(b"synthetic BUILD")
        result = self.verify()
        self.assertEqual(result.returncode, 1)
        self.assertIn("mismatch", result.stderr)
        self.artifact.unlink()
        self.assertEqual(self.verify().returncode, 1)

    def test_checks_expected_commit(self):
        self.assertEqual(self.record("--output", self.manifest).returncode, 0)
        result = self.verify("--commit", "a" * 40)
        self.assertEqual(result.returncode, 1)
        self.assertIn("Commit does not match", result.stderr)
        self.assertEqual(self.verify("--commit", "bad").returncode, 2)

    def test_stdout_no_overwrite(self):
        self.manifest.write_bytes(b"existing")
        self.assertEqual(self.record("--output", self.manifest).returncode, 2)
        self.assertEqual(self.manifest.read_bytes(), b"existing")
        result = self.record()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("release_url", json.loads(result.stdout))

    def test_rejects_traversal_and_bad_manifest(self):
        self.assertEqual(self.record(name="../outer-file").returncode, 2)
        data = json.loads(self.record().stdout)
        data["artifacts"][0]["name"] = r"..\outer-file"
        self.manifest.write_text(json.dumps(data), encoding="utf-8")
        self.assertEqual(self.verify().returncode, 2)
        self.manifest.write_text("{", encoding="utf-8")
        self.assertEqual(self.verify().returncode, 2)

    def test_rejects_symlink_and_url_with_credentials(self):
        link = self.directory / "link"
        try:
            link.symlink_to(self.artifact)
        except (NotImplementedError, OSError):
            self.skipTest("symlinks are unavailable")
        self.assertEqual(self.record(name=link.name).returncode, 2)
        self.assertEqual(self.record("--release-url", "https://user:pass@example.com/").returncode, 2)

    def test_multiple_artifacts_sorted_and_distinct(self):
        (self.directory / "zero.bin").write_bytes(b"")
        result = self.run_cli("record", "--commit", "a" * 64, "--tests", "not-run",
                              self.artifact.name, "zero.bin")
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout)
        self.assertEqual(data["tests"], "not-run")
        self.assertEqual([x["name"] for x in data["artifacts"]], ["zero.bin", self.artifact.name])
        self.assertEqual(self.record(self.artifact.name).returncode, 2)


if __name__ == "__main__":
    unittest.main()
