from __future__ import annotations

import hashlib
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from university_os import config  # noqa: E402
from university_os.learning import LearningValidationError, LearningWorkspace  # noqa: E402
from university_os.learning_publishing import LearningPublishingService  # noqa: E402


class LearningPublishingTests(unittest.TestCase):
    def setUp(self):
        config.scratch_dir().mkdir(parents=True, exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(
            prefix="uos-g1g-publish-", dir=str(config.scratch_dir())
        )
        self.addCleanup(self.tmp.cleanup)
        root = pathlib.Path(self.tmp.name)
        self.workspace = LearningWorkspace(root / "uos")
        self.workspace.initialize()
        self.project = self.workspace.create_project(
            title="TOEFL",
            objective="Prepare for TOEFL.",
        )
        self.handbook = self.workspace.record_handbook({
            "family_id": "toefl-handbook",
            "project_id": self.project["id"],
            "title": "TOEFL Handbook",
            "markdown": "# TOEFL\n",
            "resources": [],
            "metadata": {},
        })
        self.export = root / "Learning Exports" / "TOEFL"
        self.export.mkdir(parents=True)
        self.pdf = self.export / "TOEFL_Handbook_v1.pdf"
        self.pdf.write_bytes(b"%PDF-1.7\n" + b"x" * 2048)
        self.service = LearningPublishingService(self.workspace)

    def payload(self):
        digest = hashlib.sha256(self.pdf.read_bytes()).hexdigest().upper()
        return {
            "handbook_id": self.handbook["id"],
            "handbook_version": self.handbook["version"],
            "folder": str(self.export),
            "path": str(self.pdf),
            "file_sha256": digest,
            "size_bytes": self.pdf.stat().st_size,
            "status": "PUBLISHED",
        }

    def test_publication_records_hash_and_detects_update(self):
        publication = self.service.record(self.payload())
        self.assertEqual(publication["handbook_version"], 1)
        status = self.service.status(self.handbook["id"])
        self.assertEqual(status["status"], "PUBLISHED")
        version_two = self.workspace.create_handbook_version(
            self.handbook["id"],
            markdown="# TOEFL\n\nv2\n",
        )
        self.assertEqual(version_two["version"], 2)
        self.assertEqual(
            self.service.status(self.handbook["id"])["status"],
            "UPDATE_AVAILABLE",
        )

    def test_stale_version_is_rejected(self):
        payload = self.payload()
        payload["handbook_version"] = 99
        with self.assertRaises(LearningValidationError):
            self.service.record(payload)


if __name__ == "__main__":
    unittest.main()
