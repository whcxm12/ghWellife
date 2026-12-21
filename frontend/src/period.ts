import type {Goal} from './goals'

export const kinds:Record<string,string>={day:'日',week:'周',month:'月',quarter:'季',year:'年'}
const size=(kind:string)=>Object.keys(kinds).indexOf(kind)
export function preference(){
 try{
  const key=localStorage.getItem('goal-period')||''
  if(size(key)>=0)return key
 }catch{ /* private browsing */ }
 return 'day'
}
export function remember(key:string){
 try{localStorage.setItem('goal-period',key)}catch{ /* use this session */ }
}
// The server supplies the Beijing calendar date. UTC arithmetic avoids host timezone and DST shifts.
export function period(kind:string,day:string,step=0){
 const date=new Date(day+'T00:00Z')
 const iso=()=>date.toISOString().slice(0,10)
 const move=(n:number)=>date.setUTCDate(date.getUTCDate()+n)
 const months=({month:1,quarter:3,year:12} as Record<string,number>)[kind]
 if(months)date.setUTCMonth(Math.floor(date.getUTCMonth()/months)*months+step*months,1)
 else if(kind==='week')move(-(date.getUTCDay()+6)%7+step*7)
 else move(step)
 const start=iso()
 let label=start
 if(months){
  label=kind==='year'?start.slice(0,4):kind==='month'?start.slice(0,7):start.slice(0,4)+'-Q'+(1+date.getUTCMonth()/3)
  date.setUTCMonth(date.getUTCMonth()+months,0)
 }else if(kind==='week'){
  move(3)
  const year=date.getUTCFullYear()
  const n=1+Math.floor((date.getTime()-Date.parse(iso().slice(0,4)+'-01-01'))/604800000)
  label=String(year).padStart(4,'0')+'-W'+String(n).padStart(2,'0')
  move(3)
 }
 return {start,end:iso(),period:label,period_type:kind}
}
export function parents(goals:Goal[],child:Pick<Goal,'period_type'|'start'|'end'>){
 return goals.filter(g=>size(g.period_type)>size(child.period_type)&&g.start<=child.end&&g.end>=child.start)
}
