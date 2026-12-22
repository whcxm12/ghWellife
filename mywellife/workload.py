"""Count each planned task once, and each actual entry on its own day."""
from collections import defaultdict


def workload(tm,day,today=None):
    plan=tm.data['daily_plans'].get(day,{})
    included=set(plan.get('task_ids',[]))|tm.day_targets(day)
    frozen=plan.get('task_snapshots',{})
    historical='task_snapshots' in plan or bool(today and day<today)
    if historical:
        included=set(plan.get('task_ids',[]))|set(plan.get('target_ids',[]))
    by_tag=defaultdict(list)
    entries=[]
    names={g['id']:g['name'] for g in tm.list_tags()}
    for t in tm.data['tasks']:
        i=t['id']
        saved=frozen.get(str(i))
        actual=saved.get('minutes') if saved else tm.effort_minutes(i,day)
        status=(saved or {}).get('status') if historical else t['status']
        planned=i in included and status!='cancelled' and (historical or not t.get('deleted_at'))
        if not planned and actual is None:continue
        estimate=((saved or {}) if historical else t).get('estimate_minutes') if planned else None
        row=dict(id=i,actual=actual,estimate=estimate,planned=bool(planned),
                 remaining=estimate if status in ('todo','in_progress') else None)
        entries.append(row)
        tags=set((saved or {}).get('tags') or []) if historical else {names.get(k,'历史标签 #'+str(k)) for k in t.get('tag_ids',[])}
        for name in tags:by_tag[name].append(row)
    def totals(rows):
        def total(key):
            return sum(r[key] or 0 for r in rows) or None
        return dict(count=len(rows),estimate=total('estimate'),actual=total('actual'),
                    remaining=total('remaining'),unknown=sum(r['planned'] and r['estimate'] is None for r in rows))
    result=totals(entries)
    cap=plan.get('capacity') if plan else tm.data.get('daily_capacity')
    return dict(result,incomplete=historical and not plan.get('totals_frozen'),capacity=cap,over=bool(cap and max(result['estimate'] or 0,result['actual'] or 0)>cap),
                tags=[dict(name=name,**totals(rows)) for name,rows in sorted(by_tag.items())])
