import {reactive} from 'vue'

export interface PreviewRow {
  sheet:string
  row:number
  fields:Record<string,string>
  error:string|null
  warnings:string[]
  selected:boolean
  historical_reason_confirmed:boolean
  order_confirmed:boolean
}
type SheetColumns=Record<string,string[]>
export function createWorkbookDraft(){
  return reactive({
    rows:[] as PreviewRow[], originalFields:[] as Record<string,string>[], token:'',
    headers:{} as SheetColumns, columns:{} as SheetColumns, active:'股票成交', lastReceipt:'', filename:'', busy:false,error:'',
  })
}
export type WorkbookDraft=ReturnType<typeof createWorkbookDraft>

interface QuoteRow {row:number;values:string[];error:string|null}

export function createQuoteDraft(){
  return reactive({token:'',filename:'',rows:[] as QuoteRow[],selected:[] as number[],busy:false,error:'',message:''})
}
export type QuoteDraft=ReturnType<typeof createQuoteDraft>

export function createQuoteSession(){
  return reactive({drafts:{} as Record<string,QuoteDraft>, revision:0})
}
export type QuoteSession=ReturnType<typeof createQuoteSession>
