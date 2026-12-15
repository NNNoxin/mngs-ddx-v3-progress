# 泄漏日志补充：E3v2/preds.json 的 sha256

本文件补充 `泄漏日志.md` 第 1 条记录中缺失的文件 sha256。原文件 `泄漏日志.md` 不作修改。

- 文件：`/workspace/mngs-takeover/new-chat/outputs/coco接管_20261210/DDx_v2_实验/results/E3v2/preds.json`
- sha256：`d67129e2a490ecf7eb41e5ad9be964e12fff18d171b64576ea3897892cf8a66e`
- 出处：交接时的文件清单 `/workspace/mngs-takeover/v3优化_交接/文件清单_sha256.txt` 第 24385 行。
- 取值方式：直接读取上述清单，**未再次打开测试集预测文件**。
- 核对命令：

```
rg -n "E3v2/preds.json" /workspace/mngs-takeover/v3优化_交接/文件清单_sha256.txt
```

- 该条泄漏登记的其余内容（时间、读取目的、只读预测未读金标准、未用于任何选择）见 `泄漏日志.md`。
- 今后反向测试一律使用合成的假测试集 ID 作为测试夹具，不再打开真实测试集文件。
