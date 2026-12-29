(() => {
  const $ = (s) => document.querySelector(s);
  const TIERS = ["T1_LOCAL_TEST", "T2_PR_CI", "T3_MERGED", "T4_DEPLOYED_READBACK", "T5_NATURAL_CYCLE", "T6_BUSINESS_ACCEPTANCE"];

  async function post(url, body) {
    const r = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    return { status: r.status, data: await r.json() };
  }

  function renderTiers(attestations = {}) {
    $("#tierChips").innerHTML = TIERS.map((t) => `<span class="t-chip ${attestations[t] ? "ok" : ""}">${t.split("_")[0]} ${attestations[t] ? "✓" : "·"}</span>`).join("");
  }

  $("#btnCreateGate").onclick = async () => {
    const res = await post("/api/gate/create", { release_id: $("#relId").value.trim(), target_tier: $("#relTarget").value });
    renderTiers(res.data.attestations);
    $("#gateOut").textContent = JSON.stringify(res.data, null, 2);
  };

  document.querySelectorAll("[data-att]").forEach((btn) => {
    btn.onclick = async () => {
      const t = btn.dataset.att;
      const res = await post("/api/gate/attest", { release_id: $("#relId").value.trim(), tier: t, evidence: `inline:playground-note-${t}-${Date.now()}`, actor: "playground" });
      renderTiers(res.data.attestations);
      $("#gateOut").textContent = JSON.stringify(res.data, null, 2);
    };
  });

  $("#btnVerifyGate").onclick = async () => {
    const res = await post("/api/gate/verify", { release_id: $("#relId").value.trim() });
    renderTiers(res.data.attestations);
    $("#gateOut").textContent = JSON.stringify(res.data, null, 2);
  };

  $("#btnCheckOp").onclick = async () => {
    const res = await post("/api/receipt/check", { operation_id: $("#opId").value.trim(), target_hash: $("#opHash").value.trim() });
    $("#rcptOut").textContent = JSON.stringify(res.data, null, 2);
  };

  const rec = async (status) => {
    const res = await post("/api/receipt/record", { operation_id: $("#opId").value.trim(), target_hash: $("#opHash").value.trim(), status, detail: `playground:${status}` });
    $("#rcptOut").textContent = JSON.stringify(res.data, null, 2);
  };
  $("#btnMarkUnknown").onclick = () => rec("UNKNOWN");
  $("#btnMarkConfirmed").onclick = () => rec("CONFIRMED");
  $("#btnMarkSafe").onclick = () => rec("FAILED_SAFE");

  $("#btnInitRev").onclick = async () => {
    const res = await post("/api/review/init", { review_id: $("#revId").value.trim(), reviewers: ["alpha", "beta", "gamma"], brief: "Architecture review brief v1", title: "Architecture Blind Review" });
    $("#revOut").textContent = JSON.stringify(res.data, null, 2);
  };

  document.querySelectorAll("[data-sub]").forEach((btn) => {
    btn.onclick = async () => {
      const name = btn.dataset.sub;
      const map = { alpha: "#revAlpha", beta: "#revBeta", gamma: "#revGamma" };
      const res = await post("/api/review/submit", { review_id: $("#revId").value.trim(), reviewer: name, content: $(map[name]).value });
      $("#revOut").textContent = JSON.stringify(res.data, null, 2);
    };
  });

  $("#btnConvergeRev").onclick = async () => {
    const res = await post("/api/review/converge", { review_id: $("#revId").value.trim() });
    $("#revOut").textContent = res.data.report_markdown || JSON.stringify(res, null, 2);
  };

  renderTiers({});
})();
