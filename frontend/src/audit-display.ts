const labels: Record<string,string> = {
  web:'网页',feishu:'飞书',system:'系统',owner:'本人',create:'新增',edit:'编辑',undo:'退回',
  draft:'生成草稿',replace_draft:'覆盖草稿',cancel:'取消草稿',cancel_draft:'取消草稿',
  confirm:'确认草稿',generate:'定时生成',pending:'生成待补',import:'导入',correct:'更正',
  void:'作废',restore:'恢复',update:'修改',export:'导出',delete:'删除',run:'执行',
  goal:'目标',goals:'目标',goal_draft:'目标草稿',summary:'每日总结',summaries:'总结内容',
  summary_states:'总结状态',summary_settings:'总结设置',daily_summary_generation_time:'每日生成时间',
  model:'模型标识',id:'编号',name:'配置名称',sort_order:'调用顺序',auto_summary_allowed:'自动总结授权',
  base_url:'服务地址',credential_configured:'已配置密钥',credential_replaced:'已更换密钥',
  content:'正文',task:'任务',tasks:'任务',projects:'项目',stock_record:'账本记录',
  daily_bar:'日 K 行情',watchlist:'自选股',funding:'资金',settings:'设置',
  watch:'更新自选股',stock:'股票',import_failed:'导入失败',workbook:'工作簿',stock_export:'股票工作簿'
}
/** Translate a known business identifier without exposing internal names. */
export function label(key:string,fallback='其他'){return labels[key]??fallback}
/** Older workbook failures used a private preview token in place of a public reference. */
export function stockReference(entry:{operation:string;object_type:string;object_id:string|number}){
 const id=String(entry.object_id)
 if((entry.operation==='import_failed'||entry.object_type==='workbook')&&!/^failed-\d+$/.test(id))return ''
 return ' #'+id
}
/** Display an audit event in Beijing time, regardless of device timezone. */
export function time(at:string){
 const value=new Date(at)
 return Number.isNaN(value.getTime())?'时间未知':value.toLocaleString('zh-CN',{timeZone:'Asia/Shanghai',hour12:false})+'（北京时间）'
}
