import {ref} from 'vue'
import {request,RequestError} from './api'
import {basePath} from './main'

export function requestId(){
 return Array.from(crypto.getRandomValues(new Uint8Array(16)),byte=>byte.toString(16).padStart(2,'0')).join('')
}

// Keep the same identity for a retry after a missing or late response.
export function useReceipt(){
 const verifying=ref(false)
 let identity='',signature=''
 async function send(payload:Record<string,unknown>,path='workspace/action'){
  const next=JSON.stringify([path,payload])
  let id:number|undefined
  if(verifying.value&&next!==signature)throw new Error('请先核实上一项保存结果')
  if(next!==signature){identity=requestId();signature=next}
  try{
   if(!verifying.value){
    try{id=(await request<{id:number}>(basePath,path,{...payload,request_id:identity})).id}
    catch(e){
     if(e instanceof RequestError&&e.status<500)throw e
     verifying.value=true
    }
   }
   if(verifying.value){
    const result=await request<{saved:boolean;id:number}>(basePath,'workspace/receipt?request_id='+identity)
    id=result.id
    verifying.value=false
    if(!result.saved)throw new Error('尚未查到保存记录。已保留输入，请核对后再保存。')
   }
   signature=''
   return {goal_id:id}
  }catch(e){
   if(verifying.value&&!(e instanceof RequestError&&e.accessDenied))throw new Error('结果待核实，请重试读取。')
   throw e
  }
 }
 return {send,verifying}
}
