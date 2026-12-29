"""
Core SQLite-backed state machines for ProofGate:
  1. Six-Tier Proof Gate (T1_LOCAL_TEST .. T6_BUSINESS_ACCEPTANCE) with SHA-256 evidence attestations.
  2. Fail-Closed Idempotent Operation Guard (blocks duplicate writes whenever PENDING or UNKNOWN).
  3. Commit-Reveal Blind Multi-Model Review (refuses comparison until all reviewers seal hashes).
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from collections import Counter
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

TIERS = [
    "T1_LOCAL_TEST",
    "T2_PR_CI",
    "T3_MERGED",
    "T4_DEPLOYED_READBACK",
    "T5_NATURAL_CYCLE",
    "T6_BUSINESS_ACCEPTANCE",
]

TIER_ALIAS = {
    "T1": "T1_LOCAL_TEST",
    "T2": "T2_PR_CI",
    "T3": "T3_MERGED",
    "T4": "T4_DEPLOYED_READBACK",
    "T5": "T5_NATURAL_CYCLE",
    "T6": "T6_BUSINESS_ACCEPTANCE",
}


def normalize_tier(raw: str) -> str:
    up = raw.strip().upper()
    if up in TIERS:
        return up
    if up in TIER_ALIAS:
        return TIER_ALIAS[up]
    raise ValueError(f"Unknown tier '{raw}'. Valid: {', '.join(TIERS)}")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file_or_text(evidence: str, allow_inline: bool = False) -> tuple[str, str]:
    raw = str(evidence or "").strip()
    if raw.startswith("inline:"):
        note = raw[len("inline:"):].strip()
        if not note:
            raise ValueError("Inline evidence note cannot be empty")
        return sha256_bytes(note.encode("utf-8")), "inline"
    p = Path(raw)
    if p.is_file():
        return sha256_bytes(p.read_bytes()), str(p.resolve())
    if allow_inline:
        if not raw:
            raise ValueError("Evidence text cannot be empty")
        return sha256_bytes(raw.encode("utf-8")), "inline"
    raise FileNotFoundError(
        f"Evidence file not found: '{raw}'. Pass an existing file path, or prefix intentional notes with 'inline:'."
    )


class ProofLedger:
    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init()

    @contextmanager
    def _conn(self):
        c = sqlite3.connect(self.db_path)
        c.row_factory = sqlite3.Row
        try:
            with c:
                yield c
        finally:
            c.close()

    def _init(self) -> None:
        with self._conn() as c:
            c.executescript(
                """
                CREATE TABLE IF NOT EXISTS gates (
                    release_id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    target_tier TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS gate_attestations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    release_id TEXT NOT NULL,
                    tier TEXT NOT NULL,
                    actor TEXT NOT NULL,
                    evidence_ref TEXT NOT NULL,
                    evidence_sha256 TEXT NOT NULL,
                    attested_at TEXT NOT NULL,
                    UNIQUE(release_id, tier)
                );
                CREATE TABLE IF NOT EXISTS receipts (
                    operation_id TEXT PRIMARY KEY,
                    target_hash TEXT NOT NULL,
                    status TEXT NOT NULL,
                    detail TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS reviews (
                    review_id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    brief_sha256 TEXT NOT NULL,
                    reviewers_json TEXT NOT NULL,
                    revealed INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS review_submissions (
                    review_id TEXT NOT NULL,
                    reviewer TEXT NOT NULL,
                    content_sha256 TEXT NOT NULL,
                    content TEXT NOT NULL,
                    submitted_at TEXT NOT NULL,
                    PRIMARY KEY(review_id, reviewer)
                );
                """
            )

    # ---------- 1. Six-Tier Proof Gate ----------
    def create_gate(self, release_id: str, target_tier: str, title: str = "", reset: bool = False) -> dict[str, Any]:
        tier = normalize_tier(target_tier)
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with self._conn() as c:
            existing = c.execute("SELECT 1 FROM gates WHERE release_id=?", (release_id,)).fetchone()
            if existing and not reset:
                raise ValueError(f"Gate '{release_id}' already exists. Pass reset=True to clear stale attestations.")
            if existing and reset:
                c.execute("DELETE FROM gate_attestations WHERE release_id=?", (release_id,))
            c.execute(
                "INSERT OR REPLACE INTO gates VALUES (?,?,?,?)",
                (release_id, title or release_id, tier, now),
            )
        return self.verify_gate(release_id)

    def attest_gate(self, release_id: str, tier: str, evidence: str, actor: str = "agent", allow_inline: bool = False) -> dict[str, Any]:
        t = normalize_tier(tier)
        digest, ref = sha256_file_or_text(evidence, allow_inline=allow_inline)
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with self._conn() as c:
            row = c.execute("SELECT 1 FROM gates WHERE release_id=?", (release_id,)).fetchone()
            if not row:
                raise KeyError(f"Gate '{release_id}' not found")
            c.execute(
                """
                INSERT INTO gate_attestations (release_id, tier, actor, evidence_ref, evidence_sha256, attested_at)
                VALUES (?,?,?,?,?,?)
                ON CONFLICT(release_id, tier) DO UPDATE SET
                    actor=excluded.actor,
                    evidence_ref=excluded.evidence_ref,
                    evidence_sha256=excluded.evidence_sha256,
                    attested_at=excluded.attested_at
                """,
                (release_id, t, actor, ref, digest, now),
            )
        return self.verify_gate(release_id)

    def verify_gate(self, release_id: str, check_files: bool = True) -> dict[str, Any]:
        with self._conn() as c:
            g = c.execute("SELECT * FROM gates WHERE release_id=?", (release_id,)).fetchone()
            if not g:
                raise KeyError(f"Gate '{release_id}' not found")
            atts = [dict(r) for r in c.execute("SELECT * FROM gate_attestations WHERE release_id=?", (release_id,)).fetchall()]
        att_map = {a["tier"]: a for a in atts}
        target_idx = TIERS.index(g["target_tier"])
        required = TIERS[: target_idx + 1]
        missing = [t for t in required if t not in att_map]
        tampered: list[str] = []
        if check_files:
            for t, a in att_map.items():
                ref = a["evidence_ref"]
                if ref != "inline":
                    p = Path(ref)
                    if not p.is_file() or sha256_bytes(p.read_bytes()) != a["evidence_sha256"]:
                        tampered.append(t)
        highest = "NONE"
        for t in TIERS:
            if t in att_map:
                highest = t
        passed = (len(missing) == 0) and (len(tampered) == 0)
        false_done = (not passed) and highest in ("T1_LOCAL_TEST", "T2_PR_CI", "T3_MERGED")
        return {
            "release_id": g["release_id"],
            "title": g["title"],
            "target_tier": g["target_tier"],
            "highest_tier": highest,
            "required_tiers": required,
            "missing_tiers": missing,
            "tampered_tiers": tampered,
            "attestations": att_map,
            "passed": passed,
            "false_completion_blocked": false_done,
        }

    def list_gates(self) -> list[dict[str, Any]]:
        with self._conn() as c:
            ids = [r[0] for r in c.execute("SELECT release_id FROM gates ORDER BY created_at DESC").fetchall()]
        return [self.verify_gate(rid, check_files=False) for rid in ids]

    # ---------- 2. Fail-Closed Idempotent Operation Guard ----------
    def check_receipt(self, operation_id: str, target_hash: str) -> dict[str, Any]:
        with self._conn() as c:
            row = c.execute("SELECT * FROM receipts WHERE operation_id=?", (operation_id,)).fetchone()
        if not row:
            return {"operation_id": operation_id, "allow_write": True, "reason": "NEW_OPERATION", "status": "ABSENT"}
        st = str(row["status"]).upper()
        if st in ("PENDING", "UNKNOWN"):
            return {
                "operation_id": operation_id,
                "allow_write": False,
                "reason": f"FAIL_CLOSED_BLOCKED_{st}_RECONCILE_FIRST",
                "status": st,
                "target_hash": row["target_hash"],
            }
        if st == "CONFIRMED":
            same = row["target_hash"] == target_hash
            return {
                "operation_id": operation_id,
                "allow_write": False,
                "reason": "ALREADY_CONFIRMED_IDEMPOTENT" if same else "HASH_CONFLICT_ON_CONFIRMED_ID",
                "status": st,
                "target_hash": row["target_hash"],
            }
        return {"operation_id": operation_id, "allow_write": True, "reason": f"PREV_{st}_RETRYABLE", "status": st}

    def record_receipt(self, operation_id: str, target_hash: str, status: str, detail: str = "") -> dict[str, Any]:
        st = status.strip().upper()
        if st not in ("PENDING", "CONFIRMED", "UNKNOWN", "FAILED_SAFE"):
            raise ValueError("status must be PENDING | CONFIRMED | UNKNOWN | FAILED_SAFE")
        clean_detail = detail.strip()
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with self._conn() as c:
            prev = c.execute("SELECT status FROM receipts WHERE operation_id=?", (operation_id,)).fetchone()
            if prev and str(prev["status"]).upper() in ("PENDING", "UNKNOWN") and st == "FAILED_SAFE" and not clean_detail:
                raise ValueError("Reconciling PENDING/UNKNOWN to FAILED_SAFE requires a non-empty reconciliation reference in detail.")
            c.execute(
                "INSERT OR REPLACE INTO receipts VALUES (?,?,?,?,?)",
                (operation_id, target_hash, st, clean_detail[:300], now),
            )
            row = c.execute("SELECT * FROM receipts WHERE operation_id=?", (operation_id,)).fetchone()
        return dict(row)

    # ---------- 3. Commit-Reveal Blind Multi-Model Review ----------
    def init_review(self, review_id: str, reviewers: list[str], brief: str, title: str = "") -> dict[str, Any]:
        rev_list = [r.strip() for r in reviewers if r.strip()]
        if len(rev_list) < 2:
            raise ValueError("Blind review requires at least 2 reviewers")
        bhash, _ = sha256_file_or_text(brief, allow_inline=True)
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with self._conn() as c:
            c.execute(
                "INSERT OR REPLACE INTO reviews VALUES (?,?,?,?,0,?)",
                (review_id, title or review_id, bhash, json.dumps(rev_list), now),
            )
            c.execute("DELETE FROM review_submissions WHERE review_id=?", (review_id,))
        return {"review_id": review_id, "reviewers": rev_list, "brief_sha256": bhash, "revealed": False}

    def submit_review(self, review_id: str, reviewer: str, content_or_path: str) -> dict[str, Any]:
        p = Path(content_or_path)
        content = p.read_text(encoding="utf-8") if p.is_file() else content_or_path
        digest = sha256_bytes(content.encode("utf-8"))
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with self._conn() as c:
            rv = c.execute("SELECT * FROM reviews WHERE review_id=?", (review_id,)).fetchone()
            if not rv:
                raise KeyError(f"Review '{review_id}' not found")
            if int(rv["revealed"] or 0) == 1:
                raise PermissionError("REVIEW_ALREADY_REVEALED_IMMUTABLE: cannot overwrite a submission after reveal")
            expected = json.loads(rv["reviewers_json"])
            if reviewer not in expected:
                raise ValueError(f"Reviewer '{reviewer}' not in quorum {expected}")
            c.execute(
                "INSERT OR REPLACE INTO review_submissions VALUES (?,?,?,?,?)",
                (review_id, reviewer, digest, content, now),
            )
            done = [r[0] for r in c.execute("SELECT reviewer FROM review_submissions WHERE review_id=?", (review_id,)).fetchall()]
        missing = [r for r in expected if r not in done]
        return {
            "review_id": review_id,
            "reviewer": reviewer,
            "sealed_sha256": digest,
            "quorum_sealed": len(missing) == 0,
            "awaiting": missing,
        }

    def converge_review(self, review_id: str) -> dict[str, Any]:
        with self._conn() as c:
            rv = c.execute("SELECT * FROM reviews WHERE review_id=?", (review_id,)).fetchone()
            if not rv:
                raise KeyError(f"Review '{review_id}' not found")
            expected = json.loads(rv["reviewers_json"])
            subs = [dict(r) for r in c.execute("SELECT * FROM review_submissions WHERE review_id=?", (review_id,)).fetchall()]
            done_map = {s["reviewer"]: s for s in subs}
            missing = [r for r in expected if r not in done_map]
            if missing:
                raise PermissionError(f"BLIND_SEAL_ACTIVE: awaiting {missing} before reveal")
            c.execute("UPDATE reviews SET revealed=1 WHERE review_id=?", (review_id,))

        def extract_points(txt: str) -> list[str]:
            pts = []
            for ln in txt.splitlines():
                s = re.sub(r"^[\s\-*#\d.)]+", "", ln).strip()
                if len(s) >= 8:
                    pts.append(s)
            return pts

        def normalize_key(s: str) -> str:
            return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", s.lower())[:32]

        term_counter: Counter[str] = Counter()
        term_display: dict[str, str] = {}
        term_voters: dict[str, list[str]] = {}
        counter_evidence: list[dict[str, str]] = []

        for rname in expected:
            seen_local: set[str] = set()
            for pt in extract_points(done_map[rname]["content"]):
                k = normalize_key(pt)
                if k and k not in seen_local:
                    seen_local.add(k)
                    term_counter[k] += 1
                    term_display.setdefault(k, pt[:140])
                    term_voters.setdefault(k, []).append(rname)
                if any(kw in pt.lower() for kw in ("risk", "counter", "blocker", "objection", "反证", "风险", "阻塞", "推翻")):
                    counter_evidence.append({"reviewer": rname, "point": pt[:160]})

        consensus = [
            {"point": term_display[k], "reviewers": term_voters[k], "votes": cnt}
            for k, cnt in term_counter.items()
            if cnt >= 2
        ]
        divergence = [
            {"point": term_display[k], "reviewers": term_voters[k], "votes": cnt}
            for k, cnt in term_counter.items()
            if cnt == 1
        ][:16]
        seals = {r: done_map[r]["content_sha256"] for r in expected}

        md_lines = [
            f"# Blind-Review Convergence Report: {rv['title']}",
            f"- Review ID: `{review_id}` | Brief SHA-256: `{rv['brief_sha256'][:16]}`",
            "- Sealed Reviewer Inputs:",
        ]
        for r, h in seals.items():
            md_lines.append(f"  - `{r}`: `{h}`")
        md_lines += ["", "## Consensus (>=2 reviewers)"]
        for item in consensus:
            md_lines.append(f"- ({', '.join(item['reviewers'])}) {item['point']}")
        if not consensus:
            md_lines.append("- No exact overlap detected; inspect divergence items below.")
        md_lines += ["", "## Divergence (unique findings)"]
        for item in divergence[:10]:
            md_lines.append(f"- ({item['reviewers'][0]}) {item['point']}")
        md_lines += ["", "## Counter-Evidence & Blockers"]
        for ce in counter_evidence[:10]:
            md_lines.append(f"- [{ce['reviewer']}] {ce['point']}")

        return {
            "review_id": review_id,
            "revealed": True,
            "brief_sha256": rv["brief_sha256"],
            "seals": seals,
            "consensus": consensus,
            "divergence": divergence,
            "counter_evidence": counter_evidence,
            "report_markdown": "\n".join(md_lines) + "\n",
        }
