export type Advisor={id:number;name:string}
export type TaskDefaults={due:string;estimate:number|null;weight:number}
export type Areas={
 plan:{limit:number;rocks:number;capacity:number|null;time:string}
 priority:{hours:number}
 task:TaskDefaults
 tags:{order:number[]}
 rule:{lead:number;time:string}
 goal:{kind:string;remind:boolean}
 summary:{time:string}
 list:{size:number;columns:string[];view:string;preset:number|null}
}
export type Preferences={version:string;areas:Areas;defaults:Areas;edits:Partial<Record<keyof Areas,number>>}
export const columnNames:Record<string,string>={tags:'任务标签',owner:'所属项目',goal:'关联目标',status:'状态',priority:'象限',
 plan:'计划执行日',due:'到期时间',late:'逾期天数',description:'说明',linked:'关联项目',weight:'权重',entry:'来源',created:'创建时间',completed:'实际完成时间',next:'下一步'}
