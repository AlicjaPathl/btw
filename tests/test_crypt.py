import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from btwSrc.crypt_cmd import _MAGIC, fDecrypt, fEncrypt
from btwSrc.debug import BtwLogger
from btwSrc.toml_parse import BtwToml


class TestBtwCrypt(unittest.TestCase):
    def setUp(self):
        self.oTmpDir = tempfile.TemporaryDirectory()
        self.oRoot = Path(self.oTmpDir.name)
        (self.oRoot / ".btw").mkdir(parents=True)
        self.oTomlPath = self.oRoot / ".btw" / "btw.toml"
        self.oLog = BtwLogger(bDebug=False)

    def tearDown(self):
        self.oTmpDir.cleanup()

    def _vWriteToml(self, sCryptBlock):
        sContent = """[projekt]
name = "crypttest"
lang = ["py"]
version = "0.0.1v"

[runtime]
run = "py"
file = "main.py"
flags = []

""" + sCryptBlock
        self.oTomlPath.write_text(sContent, encoding="utf-8")

    def test_toml_parses_crypt_section(self):
        self._vWriteToml("""[crypt]
files = ["config.toml", "secrets.txt", "private/"]
btwFolder = true
""")
        oToml = BtwToml(str(self.oTomlPath))
        self.assertTrue(oToml.bLoad())
        self.assertTrue(oToml.bHasCrypt)
        self.assertEqual(oToml.tCryptFiles, ["config.toml", "secrets.txt", "private/"])
        self.assertTrue(oToml.bCryptBtwFolder)

    def test_toml_rejects_invalid_crypt_types(self):
        self._vWriteToml("""[crypt]
files = "not-a-list.txt"
btwFolder = "yes"
""")
        oToml = BtwToml(str(self.oTomlPath))
        self.assertFalse(oToml.bLoad())

    def test_toml_without_crypt_still_loads_and_encrypt_fails(self):
        self._vWriteToml("")
        oToml = BtwToml(str(self.oTomlPath))
        self.assertTrue(oToml.bLoad())
        self.assertFalse(oToml.bHasCrypt)
        self.assertEqual(fEncrypt(oToml, self.oLog, sProjectRoot=self.oRoot, sPassword="secret"), 1)

    def test_encrypt_decrypt_scope_and_btw_folder_false(self):
        (self.oRoot / "config.toml").write_text("token = 'abc'\n", encoding="utf-8")
        (self.oRoot / "secrets.txt").write_text("top-secret", encoding="utf-8")
        (self.oRoot / "private" / "nested").mkdir(parents=True)
        (self.oRoot / "private" / "a.key").write_bytes(b"\x00\x01\x02key")
        (self.oRoot / "private" / "nested" / "b.txt").write_text("nested-data", encoding="utf-8")
        (self.oRoot / "public.txt").write_text("leave-me-alone", encoding="utf-8")
        (self.oRoot / ".btw" / "note.txt").write_text("btw-note", encoding="utf-8")

        self._vWriteToml("""[crypt]
files = ["config.toml", "secrets.txt", "private/"]
btwFolder = false
""")
        oToml = BtwToml(str(self.oTomlPath))
        self.assertEqual(fEncrypt(oToml, self.oLog, sProjectRoot=self.oRoot, sPassword="strong-password"), 0)

        for oPath in [
            self.oRoot / "config.toml",
            self.oRoot / "secrets.txt",
            self.oRoot / "private" / "a.key",
            self.oRoot / "private" / "nested" / "b.txt",
        ]:
            self.assertTrue(oPath.read_bytes().startswith(_MAGIC), f"Not encrypted: {oPath}")

        # Out-of-scope and .btw files must remain untouched
        self.assertEqual((self.oRoot / "public.txt").read_text(encoding="utf-8"), "leave-me-alone")
        self.assertEqual((self.oRoot / ".btw" / "note.txt").read_text(encoding="utf-8"), "btw-note")
        self.assertFalse(self.oTomlPath.read_bytes().startswith(_MAGIC))

        # Verify password is never written anywhere in .btw/
        for oItem in (self.oRoot / ".btw").rglob("*"):
            if oItem.is_file():
                self.assertNotIn(b"strong-password", oItem.read_bytes())

        # Decrypt back
        oTomlDec = BtwToml(str(self.oTomlPath))
        self.assertEqual(fDecrypt(oTomlDec, self.oLog, sProjectRoot=self.oRoot, sPassword="strong-password"), 0)
        self.assertEqual((self.oRoot / "config.toml").read_text(encoding="utf-8"), "token = 'abc'\n")
        self.assertEqual((self.oRoot / "secrets.txt").read_text(encoding="utf-8"), "top-secret")
        self.assertEqual((self.oRoot / "private" / "a.key").read_bytes(), b"\x00\x01\x02key")
        self.assertEqual((self.oRoot / "private" / "nested" / "b.txt").read_text(encoding="utf-8"), "nested-data")

    def test_btw_folder_true_encrypts_and_decrypts_btw_dir(self):
        (self.oRoot / "secrets.txt").write_text("hello", encoding="utf-8")
        (self.oRoot / ".btw" / "cache.json").write_text("{}", encoding="utf-8")
        self._vWriteToml("""[crypt]
files = ["secrets.txt"]
btwFolder = true
""")
        sOrigToml = self.oTomlPath.read_text(encoding="utf-8")
        oToml = BtwToml(str(self.oTomlPath))

        self.assertEqual(fEncrypt(oToml, self.oLog, sProjectRoot=self.oRoot, sPassword="pw123"), 0)
        self.assertTrue((self.oRoot / "secrets.txt").read_bytes().startswith(_MAGIC))
        self.assertTrue((self.oRoot / ".btw" / "cache.json").read_bytes().startswith(_MAGIC))
        self.assertTrue(self.oTomlPath.read_bytes().startswith(_MAGIC))

        # Wrong password when btw.toml is encrypted must fail without modifying anything
        bEncCache = (self.oRoot / ".btw" / "cache.json").read_bytes()
        oTomlWrong = BtwToml(str(self.oTomlPath))
        self.assertEqual(fDecrypt(oTomlWrong, self.oLog, sProjectRoot=self.oRoot, sPassword="wrong"), 1)
        self.assertEqual((self.oRoot / ".btw" / "cache.json").read_bytes(), bEncCache)

        # Correct password decrypts everything including .btw/btw.toml
        oTomlDec = BtwToml(str(self.oTomlPath))
        self.assertEqual(fDecrypt(oTomlDec, self.oLog, sProjectRoot=self.oRoot, sPassword="pw123"), 0)
        self.assertEqual((self.oRoot / "secrets.txt").read_text(encoding="utf-8"), "hello")
        self.assertEqual((self.oRoot / ".btw" / "cache.json").read_text(encoding="utf-8"), "{}")
        self.assertEqual(self.oTomlPath.read_text(encoding="utf-8"), sOrigToml)

    def test_missing_and_traversal_paths_do_not_modify_anything(self):
        (self.oRoot / "ok.txt").write_text("intact", encoding="utf-8")
        self._vWriteToml("""[crypt]
files = ["ok.txt", "missing.txt"]
btwFolder = false
""")
        oToml = BtwToml(str(self.oTomlPath))
        self.assertEqual(fEncrypt(oToml, self.oLog, sProjectRoot=self.oRoot, sPassword="pw"), 1)
        self.assertEqual((self.oRoot / "ok.txt").read_text(encoding="utf-8"), "intact")

        self._vWriteToml("""[crypt]
files = ["ok.txt", "../outside.txt"]
btwFolder = false
""")
        oTomlTrav = BtwToml(str(self.oTomlPath))
        self.assertEqual(fEncrypt(oTomlTrav, self.oLog, sProjectRoot=self.oRoot, sPassword="pw"), 1)
        self.assertEqual((self.oRoot / "ok.txt").read_text(encoding="utf-8"), "intact")

    def test_wrong_password_and_corrupted_data_preserve_files(self):
        (self.oRoot / "a.txt").write_text("alpha", encoding="utf-8")
        (self.oRoot / "b.txt").write_text("beta", encoding="utf-8")
        self._vWriteToml("""[crypt]
files = ["a.txt", "b.txt"]
btwFolder = false
""")
        oToml = BtwToml(str(self.oTomlPath))
        self.assertEqual(fEncrypt(oToml, self.oLog, sProjectRoot=self.oRoot, sPassword="right"), 0)

        bEncA = (self.oRoot / "a.txt").read_bytes()
        bEncB = (self.oRoot / "b.txt").read_bytes()

        # Wrong password leaves both files encrypted & unchanged
        self.assertEqual(fDecrypt(oToml, self.oLog, sProjectRoot=self.oRoot, sPassword="wrong"), 1)
        self.assertEqual((self.oRoot / "a.txt").read_bytes(), bEncA)
        self.assertEqual((self.oRoot / "b.txt").read_bytes(), bEncB)

        # Corrupt one byte in b.txt -> decrypt fails atomically and a.txt remains encrypted!
        bCorruptedB = bEncB[:-1] + bytes([bEncB[-1] ^ 0xFF])
        (self.oRoot / "b.txt").write_bytes(bCorruptedB)
        self.assertEqual(fDecrypt(oToml, self.oLog, sProjectRoot=self.oRoot, sPassword="right"), 1)
        self.assertEqual((self.oRoot / "a.txt").read_bytes(), bEncA)
        self.assertEqual((self.oRoot / "b.txt").read_bytes(), bCorruptedB)

    def test_cli_encrypt_and_decrypt(self):
        (self.oRoot / "secret.txt").write_text("cli-secret", encoding="utf-8")
        self._vWriteToml("""[crypt]
files = ["secret.txt"]
btwFolder = false
""")
        env = os.environ.copy()
        env["BTW_CRYPT_PASSWORD"] = "cli-pass-123"

        r_enc = subprocess.run(
            [sys.executable, str(ROOT_DIR / "btw.py"), "encrypt"],
            cwd=self.oRoot,
            env=env,
            capture_output=True,
            text=True,
        )
        self.assertEqual(r_enc.returncode, 0, r_enc.stdout + r_enc.stderr)
        self.assertTrue((self.oRoot / "secret.txt").read_bytes().startswith(_MAGIC))

        r_dec = subprocess.run(
            [sys.executable, str(ROOT_DIR / "btw.py"), "decrypt"],
            cwd=self.oRoot,
            env=env,
            capture_output=True,
            text=True,
        )
        self.assertEqual(r_dec.returncode, 0, r_dec.stdout + r_dec.stderr)
        self.assertEqual((self.oRoot / "secret.txt").read_text(encoding="utf-8"), "cli-secret")

    def test_crypt_wildcards(self):
        (self.oRoot / "keys").mkdir()
        (self.oRoot / "keys" / "a.key").write_text("k1", encoding="utf-8")
        (self.oRoot / "keys" / "b.key").write_text("k2", encoding="utf-8")
        (self.oRoot / "keys" / "keep.txt").write_text("plain", encoding="utf-8")

        self._vWriteToml("""[crypt]
files = ["keys/*.key"]
btwFolder = false
""")
        oToml = BtwToml(str(self.oTomlPath))
        self.assertEqual(fEncrypt(oToml, self.oLog, sProjectRoot=self.oRoot, sPassword="pw"), 0)
        self.assertTrue((self.oRoot / "keys" / "a.key").read_bytes().startswith(_MAGIC))
        self.assertTrue((self.oRoot / "keys" / "b.key").read_bytes().startswith(_MAGIC))
        self.assertEqual((self.oRoot / "keys" / "keep.txt").read_text(encoding="utf-8"), "plain")

        oTomlDec = BtwToml(str(self.oTomlPath))
        self.assertEqual(fDecrypt(oTomlDec, self.oLog, sProjectRoot=self.oRoot, sPassword="pw"), 0)
        self.assertEqual((self.oRoot / "keys" / "a.key").read_text(encoding="utf-8"), "k1")
        self.assertEqual((self.oRoot / "keys" / "b.key").read_text(encoding="utf-8"), "k2")


if __name__ == "__main__":
    unittest.main()
