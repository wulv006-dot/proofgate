import json
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from proofgate.core import ProofLedger
from proofgate.server import create_server


class TestProofGate(unittest.TestCase):
    def test_six_tier_gate_blocks_premature_done_and_detects_tampering(self):
        with tempfile.TemporaryDirectory() as td:
            ev1 = Path(td) / "ev1.txt"
            ev1.write_text("ok-v1", encoding="utf-8")
            ledger = ProofLedger(Path(td) / "pg.sqlite")
            ledger.create_gate("rel-1", "T5", "Test release")
            # Nonexistent file path MUST raise FileNotFoundError!
            with self.assertRaises(FileNotFoundError):
                ledger.attest_gate("rel-1", "T1", str(Path(td) / "does-not-exist.log"))

            ledger.attest_gate("rel-1", "T1", str(ev1))
            ledger.attest_gate("rel-1", "T2", "inline:ci-pass")
            ledger.attest_gate("rel-1", "T3", "inline:merge-sha")

            res = ledger.verify_gate("rel-1")
            self.assertFalse(res["passed"])
            self.assertTrue(res["false_completion_blocked"])
            self.assertEqual(res["missing_tiers"], ["T4_DEPLOYED_READBACK", "T5_NATURAL_CYCLE"])

            ledger.attest_gate("rel-1", "T4", "inline:readback-200")
            ledger.attest_gate("rel-1", "T5", "inline:cycle-verified")
            res2 = ledger.verify_gate("rel-1")
            self.assertTrue(res2["passed"])

            # Recreating same release_id without reset=True MUST fail (no stale attestations)
            with self.assertRaises(ValueError):
                ledger.create_gate("rel-1", "T5", "Reused ID")

            # Tamper ev1 -> verification MUST fail
            ev1.write_text("tampered-v2", encoding="utf-8")
            res3 = ledger.verify_gate("rel-1")
            self.assertFalse(res3["passed"])
            self.assertIn("T1_LOCAL_TEST", res3["tampered_tiers"])

    def test_fail_closed_receipt_guard(self):
        with tempfile.TemporaryDirectory() as td:
            ledger = ProofLedger(Path(td) / "pg.sqlite")
            self.assertTrue(ledger.check_receipt("op-1", "h1")["allow_write"])
            ledger.record_receipt("op-1", "h1", "UNKNOWN", "timeout")
            blk = ledger.check_receipt("op-1", "h1")
            self.assertFalse(blk["allow_write"])
            self.assertIn("UNKNOWN", blk["reason"])

            # Moving UNKNOWN -> FAILED_SAFE without reconciliation detail MUST fail!
            with self.assertRaises(ValueError):
                ledger.record_receipt("op-1", "h1", "FAILED_SAFE", "")

            ledger.record_receipt("op-1", "h1", "CONFIRMED", "settled")
            self.assertFalse(ledger.check_receipt("op-1", "h1")["allow_write"])
            self.assertFalse(ledger.check_receipt("op-1", "h2")["allow_write"])

            ledger.record_receipt("op-2", "h1", "FAILED_SAFE", "never executed")
            self.assertTrue(ledger.check_receipt("op-2", "h1")["allow_write"])

    def test_blind_review_refuses_early_peek_then_converges(self):
        with tempfile.TemporaryDirectory() as td:
            ledger = ProofLedger(Path(td) / "pg.sqlite")
            ledger.init_review("rv-1", ["alpha", "beta", "gamma"], "Shared brief")
            ledger.submit_review("rv-1", "alpha", "- Shared bug in retry queue\n- Risk: unverified rollback")
            ledger.submit_review("rv-1", "beta", "- Shared bug in retry queue\n- Add rate limit")
            with self.assertRaises(PermissionError):
                ledger.converge_review("rv-1")
            ledger.submit_review("rv-1", "gamma", "- Add rate limit\n- Counter-evidence: spikes happen at deploy")
            conv = ledger.converge_review("rv-1")
            self.assertTrue(conv["revealed"])
            self.assertEqual(len(conv["seals"]), 3)
            self.assertGreaterEqual(len(conv["consensus"]), 2)
            self.assertGreaterEqual(len(conv["counter_evidence"]), 2)
            # Post-reveal edit MUST be blocked!
            with self.assertRaises(PermissionError):
                ledger.submit_review("rv-1", "alpha", "- Rewritten after reveal")

    def test_cli_exit_codes(self):
        with tempfile.TemporaryDirectory() as td:
            db = str(Path(td) / "cli.sqlite")
            r_init = subprocess.run([sys.executable, "-m", "proofgate", "--db", db, "init"], cwd=ROOT, capture_output=True)
            self.assertEqual(r_init.returncode, 0)
            subprocess.run([sys.executable, "-m", "proofgate", "--db", db, "gate", "create", "r1", "--target-tier", "T5"], cwd=ROOT, capture_output=True, check=True)
            subprocess.run([sys.executable, "-m", "proofgate", "--db", db, "gate", "attest", "r1", "--tier", "T3", "--evidence", "inline:merged"], cwd=ROOT, capture_output=True, check=True)
            r_ver = subprocess.run([sys.executable, "-m", "proofgate", "--db", db, "gate", "verify", "r1"], cwd=ROOT, capture_output=True)
            self.assertEqual(r_ver.returncode, 2)

    def test_playground_server_blocks_early_converge(self):
        with tempfile.TemporaryDirectory() as td:
            srv = create_server("127.0.0.1", 0, db_path=Path(td) / "web.sqlite")
            port = srv.server_address[1]
            th = threading.Thread(target=srv.serve_forever, daemon=True)
            th.start()
            try:
                base = f"http://127.0.0.1:{port}"
                health = json.loads(urllib.request.urlopen(f"{base}/api/health", timeout=5).read())
                self.assertTrue(health["ok"])
                req = urllib.request.Request(
                    f"{base}/api/review/init",
                    data=json.dumps({"review_id": "w1", "reviewers": ["a", "b"], "brief": "b"}).encode(),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                urllib.request.urlopen(req, timeout=5).read()
                req2 = urllib.request.Request(
                    f"{base}/api/review/converge",
                    data=json.dumps({"review_id": "w1"}).encode(),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(req2, timeout=5)
                self.assertEqual(ctx.exception.code, 409)
            finally:
                srv.shutdown()
                srv.server_close()


if __name__ == "__main__":
    unittest.main()
