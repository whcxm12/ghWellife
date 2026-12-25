# MyWellife 前端需求与验收追踪矩阵

以[页面 SRS](01-需求与规划/MyWellife前端优化-SRS需求规格说明书-V1.0.md) §3.3–3.5、§4–5 和 §8.3 为准。P 为页面，R 为验收规则，工单号对应原 A 方案的 01 导航、02 工作台、03 任务、04 目标总结、05 股票、06 设置和 07 全站复验。TM 前缀单列任务管理升级工单。一个条件可覆盖多个页面。用例列用空格分隔，全部成功才满足本行。机器检查矩阵时按连续编号读取，追加新条件沿用格式。

|条件|页面|规则|工单|操作与可观察结果|用例|
|---|---|---|---|---|---|
|AC-01|P01 P14|R1|01|四档宽度各有八个接口匿名返回 401，登录恢复登记模块，伪造表单返回 403|authentication.check_access|
|AC-02|P01 P02 P03|R1|01 02|旧书签登录后到今日计划，导航展开时定位当前项，Esc 关闭后焦点返回|workbench.check_login_and_plan workbench.check_dashboard|
|AC-03|P02 P03|R2|02|完成重点任务后核对完成数与重点摘要，刷新、撤销并复核，移出和加入更新集合|workbench.check_dashboard workbench.check_login_and_plan|
|AC-04|P03|R2|02|取消维护完成确认不改变任务，计划刷新失败可重读|workbench.check_login_and_plan|
|AC-05|P02 P03 P04.1|R2 R3|02 03|触控完成及撤销，长中文内容和清空可选日期后的状态可重读|mobile.toggle_completion mobile.clear_dates|
|AC-06|P04.3|R3|03|想法保存成功、读取失败后重试只保留一条，提交中重复触发也只写一次|recovery.idea network_failures.double_submit|
|AC-07|P05|R3|04|周月目标关联可查询，目标保存后重读失败仍可恢复|test_feishu_goals.test_web_logs_undo_and_monthly_links_share_public_projection workbench.check_read_recovery|
|AC-08|P06|R3|04|切日失败时禁止错日保存，恢复草稿并重读两天正文|recovery.summary workbench.check_failed_reads|
|AC-09|P06|R3|04|定时执行、延迟返回及重启后仍以人工总结为准|test_business_boundaries.test_manual_summary_survives_job_delayed_result_and_restart|
|AC-10|P02 P03|R2 R4|02 06|编辑或退回后刷新失败不虚报成功，重试后详情一致且审计各一条|recovery.task|
|AC-11|P07|R4|06|取消退回保留变更，确认后恢复，冲突返回 409，模型密钥不被回退|workbench.check_model_changes test_feishu_models.test_public_edit_audit_and_restart_undo_preserve_credential|
|AC-12|P05 P06|R4|04 06|目标和总结退回后重启保留结果，存在后续依赖时拒绝|test_feishu_goals.test_progress_and_summary_undo_survive_restart_and_reject_dependencies|
|AC-13|P06 P08|R1|04 05|已有数据时模拟拒绝访问，隐藏旧正文或金额，禁止继续操作|recovery.denied_summary recovery.denied_stock|
|AC-14|P04.1 P04.3 P06|R1 R3|03 04|防伪校验失败后保留当前表单输入，禁止误报已保存|permissions.summary_csrf permissions.task_csrf permissions.idea_csrf|
|AC-15|P10 P13|R1|05|拒绝后隐藏历史详情和选中记录，迟到的拒绝不覆盖新响应，跨页拒绝不丢导入草稿|permissions.denied_history permissions.denied_trades permissions.late_denial permissions.import_draft|
|AC-16|P08 P10|R5|05|两入口补录早于、等于、晚于估值日的成交，保留原截止日或切日提示|recovery.stock|
|AC-17|P08 P09 P10 P11 P13|R5 R6|05|核对持仓、自选与个股下钻，历史切换、草稿返回与放弃路径，长证券名、金额及导入文件名在窄屏可读|stock_flow.check_positions_and_watchlist stock_navigation.check_cutoff_history stock_navigation.check_bookmark_returns stock_navigation.stock_layout|
|AC-18|P02 P10 P11|R5|02 05|从总驾驶舱打开资金明细，定位成交，手机首次和再次定位详情时焦点及标题可见，返回恢复日期、筛选和位置，历史范围与导出相符，筛选可重置|stock_flow.check_cash_history stock_navigation.cash_detail workbench.check_stock_filters|
|AC-19|P11 P12 P13|R5 R6|05|资金明细和盈亏区间导出与查询一致，指定导出预览显示业务记录和行情条数、区间盈亏及计算说明，Excel 保留对应明细|stock_flow.check_funds_and_profit|
|AC-20|P09 P12 P13|R5 R6|05|缺价补行情回到来源范围重算，预览确认和返回受保护|stock_flow.check_valuation_and_missing_quotes stock_flow.check_pending_quote_confirmation stock_navigation.check_quote_preview|
|AC-21|P10 P13|R6|05|只有昨日等历史成交可逐笔确认理由例外，当日拒绝，失败不改余额|test_business_boundaries.test_only_confirmed_historical_reason_can_be_omitted test_business_boundaries.test_mixed_buy_sell_needs_confirmation_for_each_historical_row|
|AC-22|P13|R6|05|混合表验证失败整批不入账，修复或替换文件后再确认|test_stock_import.test_cross_sheet_batch_repairs_and_atomic_confirmation stock_navigation.check_workbook_replacement|
|AC-23|P13|R6|05|回执仅重读，成交、资金、权益独立分组并可下钻，其他刷新失败不串页|stock_flow.check_import_and_receipt stock_navigation.check_receipt_links receipt.check_receipt_and_audit|
|AC-24|P07 P13|R4 R6|05 06|失败操作有中文说明，新审计和公开结果不含临时预览编号，旧记录展示脱敏|receipt.check_receipt_and_audit test_stock_import.test_legacy_import_identifiers_never_reappear_in_history_or_reports test_business_boundaries.test_only_confirmed_historical_reason_can_be_omitted|
|AC-25|P10 P13|R6|05|更正可追溯，冲突被拒且原有结果保留|stock_flow.check_trade_drafts_and_correction test_stock_history.test_funding_distribution_repo_and_bar_history_conflicts|
|AC-26|P01 P04.1 P05|R1 R3|01 03 04|未知页面显示 404，栏目搜索可重置，登记入口由书签恢复|workbench.check_read_recovery workbench.check_workspaces|
|AC-27|P04.1|R3|03|读取超时或 500 后只读重试恢复任务列表|network_failures.read_retry|
|AC-28|P01 P02 P07 P14|R1 R4|07|12 个工作区及登录四档宽度无整页横向溢出，另查大额摘要、长模型名、编辑按钮间距、错误重试、登记模块长标题与进度|workbench.check_responsive authentication.check_access authentication.check_common_layout|
|AC-29|P03|R2 R3|TM01|按原集合回读历史，未知值与当前信息分开，读失败可重试|plan_history.check_plan_history test_task_upgrade.test_history_retains_missing_and_deleted_without_substituting_current test_task_upgrade.test_history_uses_beijing_cutoff_and_only_dated_evidence test_task_upgrade.test_reopen_cannot_invent_old_plan_status|
|AC-30|P04.1 P04.2 P04.3 P04.4 P04.5 P04.6|R2 R3 R7|TM01|旧任务及归属、想法、维护规则、回收站、计划与紧急性设置能从工作区服务回读，编号不复用|plan_history.check_legacy_details test_task_upgrade.test_missing_references_are_never_reused_by_new_entities|
|AC-31|P05 P06|R3|TM01|升级重跑保留目标原关联、进度与总结原文，中断后能重新打开原件|plan_history.check_legacy_details test_task_upgrade.test_upgrade_twice_preserves_identity_and_progress test_task_upgrade.test_interrupted_upgrade_reopens_original_and_retries test_task_upgrade.test_non_object_source_must_not_become_empty_workbench|
|AC-32|P04.1 P07|R3 R4|TM02|双窗口冲突保留输入，丢失回执后核实结果，编辑前后值限本人按事件查阅，撤回受后续状态保护|task_conflict.check_edit_conflict task_conflict.check_same_field_and_session test_task_audit.test_authenticated_web_edit_log_and_csrf_undo test_task_audit.test_edit_and_undo_survive_restart_without_values_in_log test_task_audit.test_later_status_changes_and_aba_prevent_undo test_task_audit.test_project_changes_block_undo_of_transfer recovery.task permissions.task_csrf|
|AC-33|P01 P03 P04.1 P04.2 P04.3 P04.4 P04.5 P04.6 P05 P06|R1 R7|TM05|桌面手机同序九栏目，长标题和缩窗不遮挡操作，旧书签直接恢复，已入计划逾期任务可查，筛选与详情往返，区分删除、无权和不存在|task_navigation.check_columns task_navigation.check_task_layout task_navigation.check_confirmation_layout task_navigation.check_bookmarks task_navigation.check_unknown_result network_failures.read_retry|
|AC-34|P04.2|R3 R7|TM03|多级项目创建、移动预览、回读及上级限制|task_batch.project_tree test_task_batch.test_project_tree_moves_preserve_subtree_and_source|
|AC-35|P03 P04.1|R3 R7|TM06|统一任务窗口、失败与连续新建、排期和扩展字段退回|task_batch.task_create test_task_batch.test_full_task_creation_edit_undo_and_validation|
|AC-36|P05|R3 R7|TM17|五种自然周期、跨月周与跨级关系、查询与层级回读|task_batch.goal_periods test_task_batch.test_goal_periods_and_parents|
|AC-37|P04.4|R3 R7|TM23|每周多选预览、到期边界与并发重试、历史规则跳过逾期|task_batch.weekly_schedule test_task_batch.test_weekly_schedule_boundaries_and_retries test_task_batch.test_monthly_and_completion_expiry|
|AC-38|P04.2|R3 R7|TM04|不同项目独立权重、子树去重、转入关联项目与退回|task_extensions.cross_project test_task_extensions.test_project_weights_and_ownership test_task_extensions.test_transfer_and_tag_dependencies|
|AC-39|P04.1 P04.6|R3 R7|TM08|多标签、固定列与自选列偏好、合并停用及退回保护|task_extensions.tags test_task_extensions.test_tag_merge_and_history test_task_extensions.test_transfer_and_tag_dependencies|
|AC-40|P05|R3 R7|TM20|三种指标方向、登记与期初值依据、超额及零分母|task_extensions.indicator test_task_extensions.test_indicator_directions_and_baseline test_task_extensions.test_indicator_source_and_precision|
|AC-41|P04.4|R3 R7|TM24|日历规则预览、固定起点和月末合并、跨年有效期|task_extensions.calendar test_task_extensions.test_calendar_previews_and_generation test_task_extensions.test_calendar_active_range_and_year_boundary|
|AC-42|P04.1|R3 R7|TM07|六状态、恢复及延期历史、完成日期与下期确认、取消回读|task_workflows.lifecycle test_task_workflows.test_lifecycle_and_postponement test_task_workflows.test_completion_details_and_next_date|
|AC-43|P04.1|R3 R7|TM09|多标签组合与管理、相对日期跨周重算、默认和显式链接|task_workflows.filters test_task_workflows.test_saved_filters_relative_dates|
|AC-44|P04.2|R3 R7|TM12|项目定位、子项目、关联预览取消、项目内连续创建与来源|task_workflows.projects test_task_workflows.test_project_creation_source_and_link|
|AC-45|P04.1 P03|R3 R7|TM10|预览不写、排除项、清单确认与变更后整组停止|task_planning.bulk test_task_planning.test_batch_preflight_and_atomic_commit test_task_planning.test_early_finish_and_plan_overrides|
|AC-46|P03 P04.1 P06|R3 R7|TM11|按实际投入日期多次记账、补录与取消后保留|task_planning.effort test_task_planning.test_effort_by_day|
|AC-47|P04.3|R3 R7|TM13|主动重复转化、已有事项和删除恢复原想法|task_planning.ideas test_task_planning.test_repeated_idea_conversions|
|AC-48|P04.2|R3 R7|TM14|项目有效事项阻止结项、受影响上级与关联项目重开确认|task_planning.closure test_task_planning.test_closure_and_reopen_all_affected|
|AC-49|P05 P04.1 P04.2|R3 R7|TM18|复用工作、嵌套取消、引用保留原树、组合确认与防环|task_planning.composition test_task_planning.test_goal_composition_reference_move_and_cycle test_task_planning.test_goal_reuse_and_bulk_operations|
|AC-50|P04.4 P03|R3 R7|TM25|首次到期时刻、完成周期、跨期积压限制与恢复并发|task_planning.backlog test_task_planning.test_one_known_occurrence test_task_planning.test_backlog_across_restart test_task_planning.test_early_finish_and_plan_overrides|
|AC-51|P04.2 P04.5|R3 R7|TM15|三种项目删除范围、归属保护、已删深链与按批恢复|task_recovery.recycle test_task_recovery.test_delete_modes_and_restore test_task_recovery.test_restore_preview_and_weighted_subset|
|AC-52|P04.1 P04.2|R3 R7|TM16|双向转换预览、阻塞项、来源及历史保留|task_recovery.convert test_task_recovery.test_conversion_and_history|
|AC-53|P05|R3 R7|TM19|整体和指定范围、任务完成联动、子项目确认与重新打开|task_recovery.outcome test_task_recovery.test_scope_and_outcome test_task_recovery.test_restore_preview_and_weighted_subset|
|AC-54|P04.4|R3 R7|TM26|模板继承、时间边界、预览与个人字段保护、结项阻塞隔离|task_recovery.template test_task_recovery.test_template_inheritance_and_sync test_task_recovery.test_closed_template_does_not_block_other_rules|
|AC-55|P05|R3 R7|TM21|目标编辑、历史冻结、回收与结转复用|task_cycle.carry test_task_cycle.test_settle_and_carry test_task_cycle.test_crossing_boundary test_task_cycle.test_carry_subset_or_stop_and_batch|
|AC-56|P04.4|R3 R7|TM27|暂停、到期恢复、联动保护与规则回收|task_cycle.pause test_task_cycle.test_pause_and_recover test_task_cycle.test_auto_resume_retains_choice|
|AC-57|P04.1|R3 R7|TM29|保留查询、重要范围、紧急边界与手动象限|task_cycle.quadrants test_task_cycle.test_priority_ranges|
|AC-58|P04.1|R3 R7|TM30|日目标与手动移出、恢复及未来计划日选择|task_cycle.day test_task_cycle.test_day_decisions|
|AC-59|P03 P05 P06 P07|R3 R7|TM22|跨日影响、差异确认、局部更正、历史记录与版本保护|task_history.history test_task_history.test_correction test_task_history.test_partial_snapshot|
|AC-60|P04.4|R3 R7|TM28|生成历史、单期重试与解除后原期次占用|task_history.occurrence test_task_history.test_rule_history test_task_history.test_detach_completion test_task_history.test_skip_and_reselect_same_day|
|AC-61|P03|R3 R7|TM31|九级顺序、容量、已移出保护、昨日重排与分区|task_history.ordered test_task_history.test_nine_levels test_task_history.test_capacity test_task_history.test_new_required_after_initial_plan|
|AC-62|P03 P06|R3 R7|TM32|按投入日和任务去重，分类独立统计、超量与历史数据提示|task_ledger.totals test_task_ledger.test_workload|
|AC-63|P07|R3 R7|TM36|本人变更明细、跨对象版本保护与安全撤回|task_ledger.changes workbench.check_model_changes test_task_ledger.test_owner_history test_task_ledger.test_dependency test_task_ledger.test_prior_owner test_task_ledger.test_settled_hours_and_correction_log test_feishu_models.test_public_edit_audit_and_restart_undo_preserve_credential|
|AC-64|P02|R1 R3|TM33|首页目标进度、六组条件下钻及返回|task_assistance.overview test_task_assistance.test_dashboard workbench.check_dashboard|
|AC-65|P06|R3 R7|TM34|计划内外执行、旧稿、两千字及切日保护|task_assistance.writing test_task_assistance.test_summary test_task_assistance.test_statistics test_task_assistance.test_progress_changes|
|AC-66|P05|R3 R7|TM37|五周期建议、目标分解、想法转化和整组复核|task_assistance.proposal test_task_assistance.test_proposal|
|AC-67|P04.2|R3 R7|TM39|飞书隔离命令、回执重放和登录回跳|task_assistance.bridge test_task_assistance.test_bridge test_feishu_tasks.test_original_workspace_actions_and_plan_fields_share_domain_results|
|AC-68|P04.6|R3 R7|TM35|八区参数、修改与恢复预览及新建时读取|task_preferences.settings test_task_preferences.test_preferences task_extensions.tags|
|AC-69|P03 P06|R3 R7|TM38|可核对依据的建议、草稿冲突及模型不可用|task_preferences.advice test_task_preferences.test_advice test_task_preferences.test_offline|
|AC-70|P04.1 P05 P06|R3 R7|TM40|五周期指标读写、草稿保护、确认重放及更正链接|task_outcomes.web_readback test_feishu_outcomes.test_guard test_feishu_outcomes.test_history test_feishu_outcomes.test_periods test_feishu_outcomes.test_summary|
|AC-71|P15|R1 R2 R3 R7|01 07|手册登录恢复、九栏定位、搜索展开、打印全册、保留原页筛选与四档布局|task_help.check_manual|
|AC-72|P15|R1 R5 R6|01 05 07|股票手册六栏及个股定位、搜索、打印、切换手册、无效章节回退和四档布局|task_help.check_stock_manual|
|AC-73|P08 P09|R5|05|驾驶舱首屏不传日 K 与审计明细，个股按估值日核对持仓和交易周期，页面及筛选不取日线明细、不展示图表，更正、作废与恢复后估值一致|test_stock_market.test_workspace_prices_follow_revisions_without_sending_history stock_navigation.check_dashboard_payload test_stock_export.test_bonus_rights_and_holding_cycles_each_include_cash_without_duplicate_rows|
|AC-74|P08 P09 P10 P12 P13 P15|R5 R6|05|个人复盘按需匿名读取、归因、行情更正、补记与遮挡|test_stock_review.test_empty_account_before_any_deposit test_stock_review.test_closed_wins_do_not_hide_open_loss test_stock_review.test_batch_matches_and_revisions test_stock_review.test_same_window_censoring_and_equity_dates test_stock_review.test_private_decisions_atomic_and_versioned stock_navigation.personal_review|
|AC-75|P10 P12 P15|R5 R6|05|买入风险与四问、周期预算、第三次复核、月度盈亏与双项暂扣、匿名版本隔离|test_stock_risk.test_purchase_review test_stock_risk.test_budget_confirmation_and_notes test_stock_risk.test_discipline_extremes_and_month stock_navigation.discipline_review|

## 使用边界

执行[质量检查](quality.md)生成逐行证据。表中列举第一阶段关键业务行为，不以页面出现过代替所有交互覆盖。视觉、读屏、真实设备及生产验证另列，未运行的项目不能据此标记通过。
