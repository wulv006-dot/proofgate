# ProofGate

**Stop AI coding agents from claiming "PR merged = done".**

ProofGate is a zero-dependency, MIT-licensed verification ledger for agentic engineering teams. It turns three battle-tested operational disciplines into enforceable CLI/CI primitives:

1. **Six-Tier Proof Gates** (`T1_LOCAL_TEST` → `T2_PR_CI` → `T3_MERGED` → `T4_DEPLOYED_READBACK` → `T5_NATURAL_CYCLE` → `T6_BUSINESS_ACCEPTANCE`): Every tier requires a SHA-256-hashed evidence artifact. CI exits with code `2` whenever an agent stops at `T3_MERGED` for a release requiring `T5`.
2. **Fail-Closed Idempotent Operation Guard**: Records every side-effecting write request with `operation_id` and `target_hash`. Any timeout or `UNKNOWN` state **blocks duplicate retries** (exit code `3`) until reconciled.
3. **Commit-Reveal Blind Multi-Model Review**: When dispatching 2+ models to review a high-risk change, ProofGate seals each submission with SHA-256 and **refuses to reveal or converge** (exit code `4` / HTTP `409`) until the full quorum seals—eliminating anchoring bias and groupthink.

> **Important Naming Notice**: The `proofgate` package on PyPI belongs to an unrelated third-party blockchain project. **Do NOT run `pip install proofgate`.** Install strictly from this repository clone (`pip install -e .` or `pip install git+https://github.com/wulv006-dot/proofgate.git`).
>
> **Honest Scope**: ProofGate is a **tamper-evident attestation ledger**, not a semantic truth oracle. It verifies that required evidence files exist and match their recorded SHA-256 hashes; it cannot prove business correctness on its own.

## Quickstart

```bash
git clone https://github.com/wulv006-dot/proofgate.git
cd proofgate
pip install -e .
proofgate init

# 1) Block premature "done" claims in CI (requires real file paths, or explicit 'inline:' prefix)
proofgate gate create rel-042 --target-tier T5 --title "Checkout retry fix"
proofgate gate attest rel-042 --tier T1 --evidence tests.log
proofgate gate attest rel-042 --tier T2 --evidence ci.json
proofgate gate attest rel-042 --tier T3 --evidence merge.txt
proofgate gate verify rel-042   # Exits 2: missing T4_DEPLOYED_READBACK, T5_NATURAL_CYCLE

# 2) Prevent duplicate side effects after a timeout
proofgate receipt record op-99 --target-hash sha256_xyz --status UNKNOWN --detail "timeout"
proofgate receipt check  op-99 --target-hash sha256_xyz  # Exits 3: blocked until reconciled

# 3) Run commit-reveal blind multi-model review
proofgate review init rv-1 --reviewers alpha,beta,gamma --brief brief.md
proofgate review submit rv-1 --reviewer alpha --file alpha.md
proofgate review converge rv-1  # Exits 4: awaiting beta, gamma

# 4) Interactive Web Playground
proofgate serve --port 8765
```

## Documentation

- Repository: [github.com/wulv006-dot/proofgate](https://github.com/wulv006-dot/proofgate)
- 中文说明：[README.zh-CN.md](README.zh-CN.md)
- Contributing: [CONTRIBUTING.md](CONTRIBUTING.md)
- Security: [SECURITY.md](SECURITY.md)

## License

MIT © ProofGate Contributors
