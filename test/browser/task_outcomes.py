"""Web readback and correction navigation after isolated Feishu operations."""
import secrets
from datetime import timedelta
from browser_fixture import NOW,button,login,local_app
from outcome import verified
from playwright.sync_api import expect
from task_extensions import fits
from mywellife.feishu import FeishuQuery,FeishuConfig


def bridge(tm):
    api=FeishuQuery(tm,FeishuConfig(secrets.token_urlsafe(32),'fixture','fixture-dm'),now=NOW)
    def send(**fields):
        code,body=api.command(dict(request_id=secrets.token_hex(8),sender_id='fixture',
                         chat_id='fixture-dm',chat_type='p2p',**fields))
        assert code==200
        return body
    def call(action,**payload):
        result=send(action=action,payload=payload)
        if 'preview_id' in result:
            key=result['preview_id']
            result=send(confirm=key)
            assert send(confirm=key)['result']==result['result']
        return result['result']
    return call


@verified
def web_readback(page,base,width,tm,secret):
    call=bridge(tm)
    history=call('goals.history.query',kind='task',id=1,date='2026-12-20')
    login(page,base+history['path'].lstrip('/'),secret,mobile=width<=768)
    expect(page.get_by_label('更正日期')).to_have_value('2026-12-20')
    button(page,'预览历史差异').press('Enter')
    expect(page.locator('.correction form')).to_be_visible()
    fits(page,width)
    assert not tm.data.get('corrections')
    for i,g in enumerate(tm.list_goals()):
        actual=['12','72','6'][i%3]
        call('goals.progress',id=g['id'],actual_value=actual,achieved=False)
        selected=call('goals.query',period_type=g['period_type'],period=g['period'])['goals'][0]
        if i==0:
            page.context.clear_cookies()
            login(page,base+selected['path'].lstrip('/'),secret,mobile=width<=768)
        else:page.goto(base+'app'+selected['path'])
        expect(page.locator('#goal-actual')).to_have_value(actual)
        expect(page.locator('#content')).to_contain_text(selected['progress'])
        expect(page.locator('#content')).to_contain_text('件')
        fits(page,width)
    text='核对'*1000
    call('summary.save',date='2026-12-21',content=text)
    summary=call('summary.query',date='2026-12-21')
    page.context.clear_cookies()
    login(page,base+summary['path'].lstrip('/'),secret,mobile=width<=768)
    expect(page.locator('#summary-content')).to_have_value(text)
    expect(page.locator('#content')).to_contain_text('飞书')
    fits(page,width)
    page.goto(base+'app/tasks/?q=排序&page=2&sort=name')
    row=page.locator('.workspace-item').last
    expect(row).to_contain_text('排序28')
    for back in (False,True):
        trigger=row.get_by_role('button',name='任务操作')
        trigger.scroll_into_view_if_needed()
        top=page.evaluate('scrollY')
        assert top>0
        trigger.tap() if width<=768 else trigger.click()
        link=button(page,'返回任务列表')
        expect(link).to_be_visible()
        if back:page.go_back()
        else:link.press('Enter')
        expect(page.locator('#task-query')).to_have_value('排序')
        expect(row).to_contain_text('排序28')
        page.wait_for_function('n=>Math.abs(scrollY-n)<5',arg=top,timeout=2000)
        expect(trigger).to_be_focused()
    tm.delete_task(1,NOW.isoformat())
    page.goto(base+'app'+history['path'])
    expect(page.locator('#content h1')).to_have_text('该事项已删除')


def main():
    for width in (1440,768,390,320):
        with local_app() as (server,browser,base,secret):
            tm=server.RequestHandlerClass.task_management
            tm.create_task('昨日任务',planned_date='2026-12-20')
            tm.generate_daily_plan(NOW-timedelta(days=1))
            tm.settle_goals(NOW)
            for n in range(29):tm.create_task(f'排序{n:02d}')
            periods=tm.get_goal_period_context(NOW)
            for i,kind in enumerate(('year','quarter','month','week','day')):
                direction=['minimum','reduce','limit'][i%3]
                metric=dict(unit='件',direction=direction,baseline='80' if direction=='reduce' else '',
                            increment='',source='manual',actual='')
                tm.create_goal(kind,periods['current_'+kind],kind+'目标','交付','quantitative',
                               '70' if direction=='reduce' else '10',indicator=metric,registered='2026-12-21')
            page=browser.new_page(viewport=dict(width=width,height=850),is_mobile=width<=768,has_touch=True)
            page.set_default_timeout(5000)
            try:
                web_readback(page,base,width,tm,secret)
            finally:page.close()


if __name__=='__main__':
    main()
