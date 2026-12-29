# ProofGate（中文说明）

**终结 AI 编程 Agent「合并了 PR 就报完成」的幻觉交付。**

ProofGate 是一个零第三方依赖、MIT 开源的可执行验证账本，把三条经过高强度多模型实战验证的工程纪律固化为 CLI 与 CI 门禁：

1. **六阶证据闸门**：`T1_LOCAL_TEST` → `T2_PR_CI` → `T3_MERGED` → `T4_DEPLOYED_READBACK` → `T5_NATURAL_CYCLE` → `T6_BUSINESS_ACCEPTANCE`。每阶绑定证据文件 SHA-256（篡改即失败），缺任一必选阶在 CI 直接返回退出码 `2`。
2. **Fail-Closed 幂等操作护栏**：写入操作超时或状态 `UNKNOWN` 时，数学上阻断任何盲目重试（退出码 `3`），强制先只读对账。
3. **提交-揭示盲审（Commit-Reveal Blind Review）**：多模型独立评审时先各自密封提交 SHA-256，全员交齐前拒绝揭盲（退出码 `4` / HTTP `409`），齐备后自动输出共识、分歧与反证报告。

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
