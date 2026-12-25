export type Amount=string|null
export type Part={p:Amount;real:Amount;dividend:Amount;change:Amount}
export interface Cycle extends Part {
 adds:number;ordinal:number;held:boolean;days:number;capital:Amount;below:number;priced:number;peak:Amount;giveback:Amount
}
export type Security={alias:string;key?:string;name?:string;asset:string;held:boolean;priceDate?:string;weight:number|null;stale:number|null;full:Part;period:Part;year:Part;cycles:Cycle[]}
export type Batch={alias:string;cycle:number;type:string;cap:Amount;p:Amount;share:number|null;gap:number|null;prior:Amount;open:boolean;day?:string}
export type CycleSummary={n:number;wins:number;losses:number;flat:number;missing:number;days:number|null;ratio:Amount;medianWin:Amount;medianLoss:Amount;p:Amount}
export type Observation={days:number;up:number;median:number;balanced:number;weighted:number}
export type Sample={count:number;used:number;securities:number;excluded:Record<string,number>;stats:Observation[]}
export type Risk={number:number;required:boolean;tag:string;confirmed?:boolean;plan:string;proposed:string;weight:number|null;below:boolean;before?:string;cost?:string;after?:string;budget?:string}
export const limits:Record<string,string>={none:'未设上限',within:'上限内',at:'达到上限',over:'超出上限'}
export type Outcomes={n:number;wins:number;losses:number;flat:number;open:number;missing:number;win:Amount;loss:Amount;ratio:Amount;larger:boolean;total:Amount;worst:string|null;drag:Amount}
export type Discipline={first:Outcomes;add:Outcomes;worst:string|null;best:string|null;afterLoss:Amount;afterBoth:Amount;fragile:boolean}
export type Decision={expectation:string;fresh:string;impact:string;aligned:string;intent:string;basis:string;invalid:string;due:string;budget:string;reviewed:boolean}
export type Version=Decision&{check?:Risk;origin:string;recorded:string;version:number;revision:number}
export type Receipt={addition:boolean;record_id:number;alias:string;cycle:number;date:string;side:string;source:string;reason:string;revision:number;version:number;changed:boolean;over:boolean;due:boolean;invested:string;notes:Version[]}
export interface Review {
 start:string;end:string;today:string;first:string;unit:string;reveal:boolean;count:number;inferred:number
 discipline:Discipline;offset:number|null;total:Part;year:Part;full:Part;repo:Amount;opening:string;unassigned:Amount;unassignedCount:number
 missing:{alias:string;boundary:string}[];securities:Security[];cycles:{held:CycleSummary;closed:CycleSummary}
 batches:Batch[];events:Record<string,Sample>;durations:Record<string,{n:number;median:number|null}>
 journal?:{due:number;noted:number;late:number;complete:number;page:number;items:Receipt[]}
}
export const assets:Record<string,string>={all:'全部类型',equity:'股票',fund:'场内基金',bond:'可转债',other:'待核实'}
export const batchTypes:Record<string,string>={first:'首次买入',down:'低于原成本',up:'不低于原成本',unknown:'成本待核实'}
export const signed=(v:Amount|number)=>v==null?'待核实':(Number(v)>0?'+':'')+Number(v).toFixed(2)
export const tone=(v:Amount|number)=>v==null?'':Number(v)>0?'gain':Number(v)<0?'loss':''
export const blank=():Decision=>({fresh:'',aligned:'',impact:'',expectation:'',intent:'计划内分批',basis:'',invalid:'',budget:'',due:'',reviewed:false})
export function operationId(){
 return Array.from(crypto.getRandomValues(new Uint8Array(16)),n=>n.toString(16).padStart(2,'0')).join('')
}
export function sum(rows:Amount[]){
 return rows.some(v=>v==null)?null:rows.reduce<number>((t,v)=>t+Math.round(Number(v)*100),0)/100
}
