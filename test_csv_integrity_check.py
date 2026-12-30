import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import csv_integrity_check as c

class CoreTests(unittest.TestCase):
    def codes(self, raw, **kw):
        return [d.code for d in c.check_bytes(raw, **kw).issues]

    def test_clean_bom_multilingual(self):
        self.assertEqual(self.codes(b"\xef\xbb\xbf"+ "SKU,Title\n0001,Café\n0002,كتاب\n".encode()), [])

    def test_empty_and_missing_headers(self):
        self.assertIn("MISSING_HEADER", self.codes(b""))
        self.assertIn("EMPTY_HEADER", self.codes(b"SKU,\nA,B\n"))
        self.assertIn("SKU_HEADER", self.codes(b"Title\nBook\n"))

    def test_header_duplicate_and_configurable(self):
        self.assertIn("DUPLICATE_HEADER", self.codes(b"SKU, sku \nA,B\n"))
        self.assertEqual(self.codes(b"Item;Title\n001;Book\n", sku_column="item", delimiter=";"), [])

    def test_width_and_exact_sku(self):
        result = self.codes(b"SKU,Title\n001,A\n001,B\n1,C\n001 ,D\nX\n")
        self.assertEqual(result.count("DUPLICATE_SKU"), 1)
        self.assertIn("ROW_WIDTH", result)

    def test_formula_heuristic(self):
        for value in ("=1+1", "+123", "-3.14", "@TEST", " \u200b=1", "＝1", "\tplain", "\rplain"):
            with self.subTest(value=value): self.assertTrue(c.possible_formula(value))
        self.assertFalse(c.possible_formula("Blue + red"))

    def test_formula_and_multiline_diagnostics(self):
        result = c.check_bytes(b'SKU,Title\n001,"first\nsecond"\n002,=1+1\n')
        self.assertEqual([(d.code,d.line,d.column) for d in result.issues], [("FORMULA_PREFIX",4,2)])

    def test_input_errors(self):
        for raw,code in ((b"\xff","INVALID_UTF8"),(b"SKU\n\x00","NUL_BYTE"),(b'SKU\n"unterminated',"CSV_PARSE")):
            with self.subTest(code=code):
                result=c.check_bytes(raw);self.assertTrue(result.incomplete);self.assertEqual(result.issues[0].code,code)

    def test_bounds(self):
        with patch.object(c,"MAX_BYTES",3):
            self.assertTrue(c.check_bytes(b"SKU\n").incomplete)
        with patch.object(c,"MAX_ROWS",1):
            self.assertTrue(c.check_bytes(b"SKU\nA\nB\n").incomplete)
        with patch.object(c,"MAX_CELLS",3):
            self.assertTrue(c.check_bytes(b"SKU,Title\nA,B\n").incomplete)
        with patch.object(c,"MAX_COLUMNS",1):
            self.assertTrue(c.check_bytes(b"SKU,Title\nA,B\n").incomplete)
        with patch.object(c,"MAX_FIELD",4):
            self.assertTrue(c.check_bytes(b"SKU\nABCDE\n").incomplete)
        with patch.object(c,"MAX_DIAGNOSTICS",1):
            r=c.check_bytes(b"SKU\nA\nA\nA\n")
            self.assertEqual((r.total,len(r.issues)),(2,1))

class CLITests(unittest.TestCase):
    script=Path(__file__).with_name("csv_integrity_check.py")
    def run_cli(self,*args):
        return subprocess.run([sys.executable,"-B",str(self.script),*map(str,args)],capture_output=True,text=True,timeout=10)
    def test_real_cli_readonly_and_no_values(self):
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)/"sample.csv";p.write_bytes(b"SKU,Title\n0001,=SYNTHETIC_SECRET\n0001,private fixture\n")
            before=hashlib.sha256(p.read_bytes()).digest();r=self.run_cli(p)
            self.assertEqual(r.returncode,1);self.assertIn("DUPLICATE_SKU",r.stdout);self.assertIn("FORMULA_PREFIX",r.stdout)
            for secret in ("SYNTHETIC_SECRET","0001","private fixture"):
                self.assertNotIn(secret,r.stdout+r.stderr)
            self.assertEqual(before,hashlib.sha256(p.read_bytes()).digest())
    def test_exit_codes(self):
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)/"sample.csv";p.write_bytes(b"Item;Title\n0001;Book\n")
            self.assertEqual(self.run_cli(p,"--sku-column","Item","--delimiter","semicolon").returncode,0)
            self.assertEqual(self.run_cli(Path(folder)/"absent.csv").returncode,2)
            p.write_bytes(b"\xff");self.assertEqual(self.run_cli(p).returncode,2)
        self.assertEqual(self.run_cli("--help").returncode,0)

if __name__ == "__main__": unittest.main()
