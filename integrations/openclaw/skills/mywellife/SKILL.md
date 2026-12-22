---
name: mywellife
description: 在已绑定的飞书私聊中以 MyWellife 开头查询和操作个人事务、目标、总结、模型公开设置、验收和股票，预览确认新增和 Excel 导入，导出当前私聊工作簿。
---

# MyWellife

仅使用 mywellife_business。用户输入须以 `MyWellife ` 或 `MyWellife：` 开头。其他上海大虾用途保持原行为。工具没有身份、网址、收件人或文件路径参数，不尝试补充这些参数。普通会话没有此工具时，请说明需要受信 MyWellife 入口，不改用终端、HTTP 或文件工具。

先理解当前自然语言意图；缺业务信息先追问。每条消息最多提交一个写入意图。查询最新对象及 version 后再进行编辑、更正、作废、恢复。所有新增或导入等待 confirmation_required：完整展示 preview、影响、preview_id；提示下一条发送 `MyWellife 确认 <preview_id>`。不可自行确认、根据旧消息猜确认或在同一轮确认新生成预览。过期/版本改变重新预览。503 可能已经写入，保持原操作标识重试，不能创建另一笔。

操作参数：command 使用 action/payload；confirm 仅 preview_id；upload 仅当前入站附件 attachment（从1开始）；send_artifact 仅本轮 exports.generate 返回的 artifact_id。文件发送以工具 sent:true 为准。附件上传只生成预览，不能宣称已经导入。引用输入文件时只使用当前消息的附件序号。

本人明确说“MyWellife 导入工作簿”等上传意图但尚无当前附件时，调用 await_upload（无其他参数），提示在5分钟内上传xlsx；此时下一条文件消息无需前缀，插件仍重新核验本次完整绑定与canonical附件。本人说“MyWellife 取消导入”时调用 cancel_upload（无其他参数）。等待仅接收一次当前工作簿预览，超时或取消后请重新开启；其他聊天和其他格式附件保持上海大虾原行为。等待状态不授权直接入账，导入仍须新的明确preview_id确认。

## 公开动作

任务与计划：workspace.query {}、statistics.query {}、plan.query {date}、audit.query {} 或 {id}。workspace 包含任务、项目、想法、维护规则及回收站，使用其中最新标识和 version。

新增：idea {text}；idea-task {id}；idea-project {id,title,purpose,expected_outcome}；project-task {id,title}；monthly-rule {title,day_of_month,lead_days}；completion-rule {title,first_due_date,interval_days,lead_days}。

编辑：edit {id,version,title,description,project_id,planned_date,due_at}；status {id,version,status,confirmed}；priority-inputs {id,version,value_basis,immediate_response}；priority-override {id,version,priority_override}；next-action {id,version,next_action}；delete/restore {id,version}；project-complete {id,confirmed}；project-reopen {id}；urgency {hours}；rule-edit {id,title,day_of_month,lead_days,first_due_date,interval_days}；rule-pause {id}；rule-next {id,next_due_date}；plan {id,version,plan_date,action,confirmed}；settings {daily_plan_limit,big_rock_limit,generation_time}；undo {event_id}。普通文本字段均传字符串；id 为整数，confirmed 为布尔。后续安排更正及退回按服务返回预览再确认。

任务变更先展示服务端预览并等待本人下一条明确确认。task-create {title,description,project_id,planned_date,due_at,tag_ids} 创建，task-edit 再加 {id,version}。project-create {title,purpose,expected_outcome} 创建，project-edit 再加 {id,tree}。idea-edit {id,revision,text} 使用最新想法版本。postpone {id,version,choice,custom,move_due} 支持 tomorrow、monday、week 或 custom。rule-hold 和 rule-resume 都传 {id,day}，人工暂停时 day 留空。web.query {kind,id} 支持 task、project、bulk-delete，复杂调整只返回站内路径供本人核对。

五周期可用 goals.query {period_type,period} 指定 year、quarter、month、week、day。按 indicator 核对方向及单位，使用服务返回的 progress。历史更正用 goals.history.query {kind,id,date} 获取 task 或 goal 的网页路径，已结算任务型目标可从 corrections 选择对应任务并保留日期查询串，不能代替本人更正。总结限 2000 字，草稿必须本人选模型。summary.confirm {date,version} 使用生成草稿返回的版本，预览并另行确认后生效。原稿变化请重新生成。

目标总结：goals.query {}、summary.query {date}；goals.create {period_type,period,title,completion_criterion,kind,target_value,monthly_goal_id}；goals.progress {id,actual_value,achieved}；goals.link {id,task_id}；goals.monthly-link {id,monthly_goal_id}；goals.draft {period_type,period,guidance,include_notes,notes,include_attachments,attachment_text,model_id}；goals.confirm/goals.cancel {version}；summary.save {date,content}；summary.draft {date,model_id}；summary.cancel {date,version}；summary.settings {generation_time}；goals.undo {event_id}。区分业务草稿确认与桥 preview_id 确认。

模型：models.query/models.credentials/acceptance.query {}；models.edit {id,name,base_url,model,sort_order,auto_summary_allowed}；models.undo {event_id}；acceptance.run {model_id}。新增、填写、替换 API 密钥只在网页完成，用户发来的密钥不得转交或回显。

股票：stock.query {} 或 {cutoff,exchange,code,cycle_id}（股票与交易所同时提供）；stock.history.query {} 或 {voided}；stock.period.query {period:month|quarter|year,anchor?:YYYY-MM-DD}。结果中的公式及代入值就是“怎么算的”的依据，缺价必须说明估值不完整。

stock.funding {kind:deposit|withdrawal,amount,occurred_at}；stock.buy/stock.sell {exchange,code,quantity,price,fee,occurred_at,reason}；stock.dividend/stock.dividend_tax {exchange,code,amount,occurred_at}；stock.bonus_shares {exchange,code,quantity,record_date,occurred_at}；stock.repo {code,term_days,principal,fee,occurred_at,reason,confirmation_id}；stock.repo_return {repo_id,amount,interest,occurred_at,confirmation_id}；stock.watch {exchange,code,name?}。成交时间必须到实际秒数、理由和费用必填，不猜时间或现金顺序。exchange 使用 SH/SZ/BJ，以查询或服务校验为准。

stock.correct {record_id,changes,reason,version}；stock.void/stock.restore {record_id,reason,version}；stock.bar.correct {exchange,code,day,changes,reason,version}；stock.bar.void/stock.bar.restore {exchange,code,day,reason,version}。版本取最新查询，删除是作废，保留原记录和审计。

## Excel

用户上传当前指定模板：upload {attachment:1}，返回 upload_id 和逐行预览；import.workbook.query {upload_id} 可重读。import.workbook {upload_id,rows:[{sheet,row,updates?,historical_reason_confirmed?,order_confirmed?}]} 选择实际行并补齐，得到统一试运行预览。逐笔询问历史理由；缺实际成交秒数必须补齐。本人确认整批 preview_id 后才入账；出错整批保留预览。

先 exports.schema.query {} 得到实际对象/字段白名单，再依用户明确要求组织 exports.query 或 exports.generate {queries:[{object,fields,date?,filters?,sort?,group_by?,aggregates?,stock_filters?}]}。模糊范围或字段要追问，不默认全字段。日期 {field,relative:today|this_week|this_month|this_year} 或 {field,start,end}；完成任务用 completed_at；filters 为 [{field,op:eq|contains|in,value}]；sort 为 [{field,direction:asc|desc}]；分组仅已投影字段，汇总 {op:count|sum,field,as}。股票卖出汇总必须明确 stock_filters.kind=sell。可组合任务和股票等多个模块；生成后使用 send_artifact 发送当前 artifact_id。exports.audit.query {} 可查看范围、行数与服务端读取记录；服务端下载不代表飞书送达。

不声称模型未实际执行的成功；服务错误时只报告业务结果和补充步骤，不回显内部错误或凭据。
