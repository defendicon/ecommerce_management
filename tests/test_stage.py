import gzip
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from tools.stage import prepare


class StageTests(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        folder = Path(temp.name)
        self.bench, self.target = folder / "bench", folder / "stage"
        (self.bench / "env/bin").mkdir(parents=True)
        (self.bench / "env/bin/python").touch()
        (self.bench / "sites").mkdir()
        (self.bench / "sites/apps.txt").write_text("frappe\nerpnext\n")
        (self.bench / "sites/common_site_config.json").write_text('{"db_name":"live"}')
        self.backup = folder / "synthetic-database.sql.gz"
        self.backup.write_bytes(gzip.compress(b"SELECT 1;"))

    @patch("tools.stage.shutil.which", return_value="/stub")
    def test_private_copy(self, _):
        sites, socket = prepare(self.bench, self.backup, self.target)
        cfg = json.loads((sites / "common_site_config.json").read_text())
        self.assertTrue(cfg["pause_scheduler"] and cfg["mute_emails"])
        self.assertNotIn("db_name", cfg)
        self.assertEqual(cfg["redis_queue"], f"unix://{socket}?db=1")
        self.assertEqual((self.bench / "sites/apps.txt").read_text(), "frappe\nerpnext\n")
        self.assertEqual(self.target.stat().st_mode & 0o777, 0o700)
        with self.assertRaises(SystemExit):
            prepare(self.bench, self.backup, self.target)

    def test_reject_production_folder(self):
        with self.assertRaises(SystemExit):
            prepare(self.bench, self.backup, self.bench / "sites/stage")
