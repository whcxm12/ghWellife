import type {Repo} from './StockRepo.vue'
export interface Cycle {id:number;ordinal:number;opened_at:string;closed_at:string|null;first_buy_at:string|null;latest_buy_at:string|null;net_dividend:string;quantity:number;realized:string;record_ids:number[]}
export interface Holding {price_date?:string|null;close?:string|null;market_value?:string|null;exchange:string;code:string;name:string;quantity:number;cost:string;unit_cost:string|null;average_price:string|null;cycle_count:number;cycles:Cycle[];realized:string;net_dividend:string;first_buy_at:string|null;latest_buy_at:string|null}
export interface Match {source_buy_id?:number;buy_id:number;sell_id:number;quantity:number;buy_at:string;sell_at:string;cost:string;fee:string;realized:string;holding_days:number}
export interface Allocation {buy_id:number;quantity:number;buy_at:string;entitlement_cycle_id:number}
export interface RecordItem {cash_change?:string;cash_balance?:string;unrealized?:string|null;price_date?:string|null;principal?:string;interest?:string;repo_id?:number;term_days?:number;record_date?:string;attribution_status?:string;entitlement_cycle_ids?:number[];allocations?:Allocation[];allocation_method?:string;id:number;kind:string;occurred_at:string;recorded_at:string;amount?:string;exchange?:string;code?:string;name?:string;quantity?:number;price?:string;fee?:string;unit_cost?:string;cost?:string;reason?:string;broker_id?:string;note?:string;cycle_id?:number;matches?:Match[];remaining_quantity?:number;remaining_cost?:string;realized?:string;net?:string;holding_days?:number}
export interface Audit {recorded_at:string;actor:string;platform:string;operation:string;object_id:number|string;object_type:string;after?:{kind?:string;occurred_at?:string;date?:string;name?:string;exchange?:string;code?:string;amount?:string;quantity?:number;import_source?:{receipt_id?:string;sheet:string;row:number}}|null}
export interface State {known_market_value:string;repos:Repo[];repo_occupied:string;repo_net_income:string;cash:string;holdings:Holding[];stocks:Holding[];records:RecordItem[];audit:Audit[];valuation_complete:boolean;market_value:string|null;total_assets:string|null;valuation_date:string;unvalued_holdings:Holding[];watchlist:Holding[]}

export function stockLabel(stock: Pick<Holding, 'exchange'|'code'|'name'>) {
  const symbol = stock.exchange + stock.code
  return stock.name ? symbol + ' · ' + stock.name : symbol
}

export const kinds:Record<string,string>={deposit:'转入',withdrawal:'转出',buy:'买入',sell:'卖出',dividend:'股息入账',dividend_tax:'实际后扣税',bonus_shares:'红股入账',repo:'逆回购成交',repo_return:'到期回款'}
