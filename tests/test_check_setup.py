import importlib.util
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

spec = importlib.util.spec_from_file_location("check_setup", Path(__file__).resolve().parent.parent / "scripts" / "check_setup.py")
cs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cs)


class CheckSetupTests(unittest.TestCase):
    def test_env_parser_handles_comments_quotes_and_blank_lines(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / ".env"
            p.write_text('# comment\n\nNVIDIA_API_KEY="nvapi-abc"\nOTHER = x y \nBROKEN\n', encoding="utf-8")
            self.assertEqual(cs.parse_env(p), {"NVIDIA_API_KEY": "nvapi-abc", "OTHER": "x y"})
            self.assertEqual(cs.parse_env(Path(d) / "missing"), {})

    def test_key_check_never_echoes_the_secret(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(cs.check_key({})[0], cs.FAIL)
            self.assertEqual(cs.check_key({"NVIDIA_API_KEY": "nvapi-your-key-here"})[0], cs.FAIL)
            status, name, hint = cs.check_key({"NVIDIA_API_KEY": "nvapi-SECRETVALUE123"})
            self.assertEqual(status, cs.OK)
            self.assertNotIn("SECRETVALUE", name + hint)
            self.assertEqual(cs.check_key({"NVIDIA_API_KEY": "gsk_wrongprovider"})[0], cs.WARN)

    def test_data_check_accepts_folder_zip_or_database_url(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {}, clear=True):
            root = Path(d)
            self.assertEqual(cs.check_data({}, root)[0], cs.FAIL)
            (root / "PDF_db.zip").write_bytes(b"x")
            self.assertEqual(cs.check_data({}, root)[0], cs.OK)
            (root / "PDF_db.zip").unlink()
            (root / "pdf_db" / "chromadb").mkdir(parents=True)
            (root / "pdf_db" / "chromadb" / "chroma.sqlite3").write_bytes(b"data")
            self.assertEqual(cs.check_data({}, root)[0], cs.OK)
            self.assertEqual(cs.check_data({"DATABASE_URL": "postgresql://x"}, Path(d) / "nothing")[0], cs.OK)

    def test_frontend_check_reports_missing_build(self):
        with tempfile.TemporaryDirectory() as d:
            rows = cs.check_frontend(Path(d))
            self.assertTrue(any(r[0] == cs.FAIL and "not built" in r[1] for r in rows))
            (Path(d) / "frontend" / "dist").mkdir(parents=True)
            (Path(d) / "frontend" / "dist" / "index.html").write_text("<html>")
            self.assertTrue(any(r[0] == cs.OK and "built" in r[1] for r in cs.check_frontend(Path(d))))


if __name__ == "__main__":
    unittest.main()
