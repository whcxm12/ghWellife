import {computed} from 'vue'
import {useRoute, useRouter} from 'vue-router'

export function stockQuery(name:string, fallback='') {
  const route = useRoute()
  const router = useRouter()
  return computed({
    get: () => typeof route.query[name] === 'string' ? String(route.query[name]) : fallback,
    set: (value:string) => { void router.replace({query:{...route.query, [name]:value || undefined}}) }
  })
}

export function fundsTabForRecord(kind:string){
  if(['repo','repo_return'].includes(kind))return 'repo'
  return ['deposit','withdrawal'].includes(kind)?'funding':'equity'
}

export function recordDestination(id:number, kind:string, cutoff?:string) {
  const query = {record:id, cutoff:cutoff || undefined}
  if (kind === 'buy' || kind === 'sell') return {path:'/stock/trades/', query}
  const tab = fundsTabForRecord(kind)
  return {path:'/stock/funds/', query:{...query,tab}}
}

export function quoteImportDestination(symbol:string, day:string, from:string) {
  return {path:'/stock/data/', query:{view:'quotes',symbol,day,from}}
}
