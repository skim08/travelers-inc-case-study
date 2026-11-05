"""Tests for secret_scan.py. Fake keys are assembled at runtime so this file
never contains a string the scanner itself would flag."""

import io
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import secret_scan  # noqa: E402

STRIPE = "sk_" + "live_" + "A1b2C3d4E5f6G7h8I9j0K1l2"
ANTHROPIC = "sk-" + "ant-" + "api03-" + "x" * 40 + "Q9zA"


def _git(repo, *args):
    subprocess.run(["git", "-C", repo, *args], check=True, capture_output=True)


def _docx(text):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("word/document.xml", f"<w:document><w:t>{text}</w:t></w:document>")
    return buf.getvalue()


class TempRepo:
    def __enter__(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = self.tmp.name
        _git(self.path, "init", "-q")
        _git(self.path, "config", "user.email", "t@example.com")
        _git(self.path, "config", "user.name", "t")
        return self

    def write(self, rel, data):
        with open(os.path.join(self.path, rel), "wb") as f:
            f.write(data if isinstance(data, bytes) else data.encode())

    def commit(self, msg="c"):
        _git(self.path, "add", "-A")
        _git(self.path, "commit", "-q", "-m", msg)

    def __exit__(self, *exc):
        self.tmp.cleanup()


class FindSecretsTest(unittest.TestCase):
    def test_detects_and_names_each_key_once(self):
        found = list(secret_scan.find_secrets(f"a={STRIPE}\nb={ANTHROPIC}"))
        self.assertEqual(sorted(n for n, _ in found),
                         ["Anthropic API key", "Stripe live secret key"])

    def test_publishable_key_is_not_a_secret(self):
        self.assertEqual(list(secret_scan.find_secrets("pk_" + "live_" + "Z" * 24)), [])

    def test_mask_shows_prefix_and_last4_only(self):
        self.assertEqual(secret_scan.mask(STRIPE), "sk_live_...K1l2")
        self.assertEqual(secret_scan.mask(ANTHROPIC), "sk-ant-...Q9zA")
        self.assertNotIn(STRIPE[10:20], secret_scan.mask(STRIPE))


class ScanRepoTest(unittest.TestCase):
    def test_clean_repo_exits_zero(self):
        with TempRepo() as r:
            r.write("a.txt", "nothing to see")
            r.commit()
            self.assertEqual(secret_scan.main(["--repo", r.path, "--history"]), 0)

    def test_key_in_word_document_is_found(self):
        with TempRepo() as r:
            r.write("API Keys.docx", _docx(f"Anthropic: {ANTHROPIC}"))
            r.commit()
            rows = secret_scan.summarize(secret_scan.scan_tree(r.path), set())
            self.assertEqual([x["rule"] for x in rows], ["Anthropic API key"])

    def test_deleted_key_is_still_found_in_history(self):
        with TempRepo() as r:
            r.write("keys.txt", STRIPE)
            r.commit("add")
            os.remove(os.path.join(r.path, "keys.txt"))
            r.commit("remove")
            self.assertEqual(secret_scan.scan_tree(r.path), [])
            hist = secret_scan.scan_history(r.path)
            self.assertEqual({f["secret"] for f in hist}, {STRIPE})
            self.assertEqual(secret_scan.main(["--repo", r.path, "--history"]), 1)

    def test_deleted_word_document_is_still_found_in_history(self):
        with TempRepo() as r:
            r.write("k.docx", _docx(STRIPE))
            r.commit("add")
            os.remove(os.path.join(r.path, "k.docx"))
            r.commit("remove")
            self.assertEqual({f["secret"] for f in secret_scan.scan_history(r.path)}, {STRIPE})

    def test_allow_file_silences_rotated_key(self):
        with TempRepo() as r:
            r.write("keys.txt", STRIPE)
            r.write(".secretscan-allow", secret_scan.fingerprint(STRIPE) + "  # rotated\n")
            r.commit()
            self.assertEqual(secret_scan.main(["--repo", r.path]), 0)


if __name__ == "__main__":
    unittest.main()
