# 工单与完成状态

本机在 `.scratch/<feature>/spec.md` 维护主规格，工单在同级 `issues/NN-slug.md`。复盘跨阶段沿用总编号。每份文件顶部只有一个 Status 行，末尾按日期在 Comments 下追加证据与决定。本目录由 Git 忽略，交接时单独保护和备份。

|Status 值|含义|
|---|---|
|needs-triage|待分类|
|needs-info|缺少信息|
|ready-for-agent|范围明确并获准执行|
|ready-for-human|待人工判断、复核或确认|
|done|验收清单完成，已有相应范围的用户确认并归档|
|wontfix|决定不处理，保留理由|

自测完成后记录实际提交、检查、跳过与限制，勾选验收及「敏感信息脱敏检查」并转 ready-for-human。人工核实授权、证据和范围后执行以下命令，替换参数。

```sh
python -B scripts/tickets.py .scratch/feature/issues/01-example.md --confirmed "日期、用户确认范围、版本，见[主规格](../spec.md)"
```

脚本校验当前状态、正文验收项、未勾选项、脱敏项和确认说明中的证据链接格式，原地更新状态和追加记录。它无法替人核实授权真实性。全部工单完成后同步更新主规格和本机索引。重开时保留原记录并追加原因、日期和新范围。done 仅指约定交付范围，不能作为部署许可。
