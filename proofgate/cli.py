"""ProofGate CLI entrypoint."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from proofgate.core import ProofLedger
from proofgate.server import create_server

DEFAULT_DB = Path(".proofgate") / "ledger.sqlite"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="proofgate", description="Six-tier proof gates, fail-closed receipts, and blind multi-model review.")
    ap.add_argument("--db", default=str(DEFAULT_DB), help="Path to ledger SQLite file")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("init", help="Initialize .proofgate/ledger.sqlite")

    p_gate = sub.add_parser("gate", help="Six-tier release proof gate")
    gs = p_gate.add_subparsers(dest="action", required=True)
    gc = gs.add_parser("create")
    gc.add_argument("release_id")
    gc.add_argument("--target-tier", required=True)
    gc.add_argument("--title", default="")
    ga = gs.add_parser("attest")
    ga.add_argument("release_id")
    ga.add_argument("--tier", required=True)
    ga.add_argument("--evidence", required=True)
    ga.add_argument("--actor", default="agent")
    gv = gs.add_parser("verify")
    gv.add_argument("release_id")

    p_rcpt = sub.add_parser("receipt", help="Fail-closed idempotent operation guard")
    rs = p_rcpt.add_subparsers(dest="action", required=True)
    rk = rs.add_parser("check")
    rk.add_argument("operation_id")
    rk.add_argument("--target-hash", required=True)
    rr = rs.add_parser("record")
    rr.add_argument("operation_id")
    rr.add_argument("--target-hash", required=True)
    rr.add_argument("--status", required=True)
    rr.add_argument("--detail", default="")

    p_rev = sub.add_parser("review", help="Commit-reveal blind multi-model review")
    vs = p_rev.add_subparsers(dest="action", required=True)
    vi = vs.add_parser("init")
    vi.add_argument("review_id")
    vi.add_argument("--reviewers", required=True, help="Comma-separated reviewer names")
    vi.add_argument("--brief", required=True)
    vi.add_argument("--title", default="")
    vb = vs.add_parser("submit")
    vb.add_argument("review_id")
    vb.add_argument("--reviewer", required=True)
    vb.add_argument("--file", required=True)
    vc = vs.add_parser("converge")
    vc.add_argument("review_id")
    vc.add_argument("--out", default="")

    p_srv = sub.add_parser("serve", help="Run interactive web playground")
    p_srv.add_argument("--host", default="127.0.0.1")
    p_srv.add_argument("--port", type=int, default=8765)

    args = ap.parse_args(argv)
    db_path = Path(args.db)

    if args.cmd == "init":
        ProofLedger(db_path)
        print(json.dumps({"ok": True, "ledger": str(db_path.resolve())}, ensure_ascii=False))
        return 0

    if args.cmd == "serve":
        srv = create_server(args.host, args.port, db_path=db_path)
        print(f"ProofGate playground listening at http://{args.host}:{args.port}")
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            srv.server_close()
        return 0

    ledger = ProofLedger(db_path)

    if args.cmd == "gate":
        if args.action == "create":
            out = ledger.create_gate(args.release_id, args.target_tier, args.title)
            print(json.dumps(out, ensure_ascii=False, indent=2))
            return 0
        if args.action == "attest":
            out = ledger.attest_gate(args.release_id, args.tier, args.evidence, args.actor)
            print(json.dumps(out, ensure_ascii=False, indent=2))
            return 0
        if args.action == "verify":
            out = ledger.verify_gate(args.release_id)
            print(json.dumps(out, ensure_ascii=False, indent=2))
            return 0 if out["passed"] else 2

    if args.cmd == "receipt":
        if args.action == "check":
            out = ledger.check_receipt(args.operation_id, args.target_hash)
            print(json.dumps(out, ensure_ascii=False, indent=2))
            return 0 if out["allow_write"] else 3
        if args.action == "record":
            out = ledger.record_receipt(args.operation_id, args.target_hash, args.status, args.detail)
            print(json.dumps(out, ensure_ascii=False, indent=2))
            return 0

    if args.cmd == "review":
        if args.action == "init":
            revs = [x.strip() for x in args.reviewers.split(",") if x.strip()]
            out = ledger.init_review(args.review_id, revs, args.brief, args.title)
            print(json.dumps(out, ensure_ascii=False, indent=2))
            return 0
        if args.action == "submit":
            out = ledger.submit_review(args.review_id, args.reviewer, args.file)
            print(json.dumps(out, ensure_ascii=False, indent=2))
            return 0
        if args.action == "converge":
            try:
                out = ledger.converge_review(args.review_id)
            except PermissionError as e:
                print(json.dumps({"blocked": True, "error": str(e)}, ensure_ascii=False))
                return 4
            if args.out:
                Path(args.out).write_text(out["report_markdown"], encoding="utf-8")
            print(json.dumps(out, ensure_ascii=False, indent=2))
            return 0

    return 1
