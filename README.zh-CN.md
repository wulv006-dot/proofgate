# ProofGate（中文说明）

**终结 AI 编程 Agent「合并了 PR 就报完成」的幻觉交付。**

ProofGate 是一个零第三方依赖、MIT 开源的可执行验证账本，把三条经过高强度多模型实战验证的工程纪律固化为 CLI 与 CI 门禁：

> **重名重要提醒**：PyPI 上的 `proofgate` 属于无关的第三方区块链项目，**请勿直接执行 `pip install proofgate`**，仅从本 GitHub 仓库克隆安装。
>
> **诚实边界说明**：ProofGate 是**防篡改的证据登记账本**（校验登记文件是否存在、指纹是否变动、是否缺步），**不是语义测谎仪**，不能替代真实的线上回读与人工业务验收。

1. **六阶证据闸门**：`T1_LOCAL_TEST` → `T2_PR_CI` → `T3_MERGED` → `T4_DEPLOYED_READBACK` → `T5_NATURAL_CYCLE` → `T6_BUSINESS_ACCEPTANCE`。必须传入真实存在的证据文件路径（如确需写文字说明，须显式加 `inline:` 前缀），文件不存在直接报错；缺任一必选阶在 CI 返回退出码 `2`。
2. **Fail-Closed 幂等操作护栏**：写入操作超时或状态 `UNKNOWN` 时阻断盲目重试（退出码 `3`）；从 `UNKNOWN`/`PENDING` 改为 `FAILED_SAFE` 必须填写非空对账凭证说明。
3. **提交-揭示多模型盲审**：多模型独立评审先各自密封 SHA-256，全员交齐前拒绝揭盲（退出码 `4` / HTTP `409`），**揭盲后拒绝覆盖修改原稿**。

## 快速上手

```bash
python -m proofgate init
python -m proofgate serve --port 8765
# 打开 http://127.0.0.1:8765 体验交互式演示场
```

运行测试与安全卫生检查：

```bash
python -m unittest discover -s tests -t .
```
