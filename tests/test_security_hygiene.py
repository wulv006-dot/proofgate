"""Automated public-repository security and path hygiene checks for ProofGate."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

SECRET_PATTERNS = [
    ("private_key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("openai_key", re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b")),
    ("github_pat", re.compile(r"\bghp_[A-Za-z0-9]{20,}\b")),
    ("google_key", re.compile(r"\bAIza[0-9A-Za-z_-]{20,}\b")),
]

LOCAL_PATH_PATTERNS = [
    ("windows_user_path", re.compile(r"[A-Za-z]:\\Users\\", re.IGNORECASE)),
    ("macos_user_path", re.compile(r"/Users/[A-Za-z0-9._-]+/")),
    ("windows_drive_path", re.compile(r"\b[D-Z]:\\", re.IGNORECASE)),
]

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
ALLOWED_EMAIL_SUFFIXES = ("@example.com", "@users.noreply.github.com")


class TestSecurityHygiene(unittest.TestCase):
    def test_no_secrets_local_paths_or_personal_emails(self):
        hits = []
        for path in ROOT.rglob("*"):
            if not path.is_file():
                continue
            if any(part in (".git", "__pycache__", ".proofgate") for part in path.parts):
                continue
            if path.name == "test_security_hygiene.py":
                continue
            try:
                text = path.read_text(encoding="utf-8", errors="ignore")
            except Exception:
                continue
            rel = path.relative_to(ROOT)
            for label, pat in SECRET_PATTERNS + LOCAL_PATH_PATTERNS:
                if pat.search(text):
                    hits.append(f"{rel}: matched {label}")
            for em in EMAIL_RE.findall(text):
                if not em.lower().endswith(ALLOWED_EMAIL_SUFFIXES):
                    hits.append(f"{rel}: matched non-example email {em}")
        self.assertEqual(hits, [], f"Security hygiene issues found: {hits}")


if __name__ == "__main__":
    unittest.main()
