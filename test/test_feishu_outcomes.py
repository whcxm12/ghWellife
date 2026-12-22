"""One bound conversation, isolated model and service clock."""
import tempfile
import secrets
import unittest
from unittest.mock import patch
from datetime import datetime,timedelta
from pathlib import Path
from mywellife.feishu import FeishuQuery,FeishuConfig
from mywellife.task_management import TaskManagement
from mywellife.maintenance_schedule import ZONE

NOW=datetime(2026,12,21,14,tzinfo=ZONE)
DAY='2026-12-21'


def seed(tm):
    periods=tm.get_goal_period_context(NOW)
    for i,kind in enumerate(('year','quarter','month','week','day')):
        direction=['minimum','reduce','limit'][i%3]
        metric=dict(unit='件',direction=direction,baseline='80' if direction=='reduce' else '',
                    increment='',source='manual',actual='')
        tm.create_goal(kind,periods['current_'+kind],kind+'目标','成果','quantitative',
                       '70' if direction=='reduce' else '10',indicator=metric,registered=DAY)
    tm.create_task('用于核对')
    tm.save_ai_model('本地替身','https://fixture.invalid',secrets.token_hex(10),'fake')


class Outcomes(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path=Path(folder.name)/'data.json'
        self.tm=TaskManagement(self.path)
        seed(self.tm)
        self.config=FeishuConfig(secrets.token_urlsafe(32),'fixture','fixture-dm')
        self.bridge=FeishuQuery(self.tm,self.config,now=NOW)

    def call(self,**fields):
        return self.bridge.command(dict(dict(sender_id='fixture',chat_id='fixture-dm',chat_type='p2p',
                    request_id=secrets.token_hex(8)),**fields))

    def command(self,action,**payload):
        code,body=self.call(action=action,payload=payload)
        self.assertEqual(code,200,body)
        return body

    def confirmed(self,action,**fields):
        preview=self.command(action,**fields)
        key=preview['preview_id']
        code,reply=self.call(confirm=key)
        self.assertEqual(code,200,reply)
        self.assertEqual(self.call(confirm=key)[1]['result'],reply['result'])
        return reply['result']

    def test_periods(self):
        expected=['120%','80%','使用率']
        for i,kind in enumerate(('year','quarter','month','week','day')):
            value=['12','72','6'][i%3]
            self.confirmed('goals.progress',id=i+1,actual_value=value,achieved=False)
            period=self.tm.get_goal_period_context(NOW)['current_'+kind]
            goals=self.command('goals.query',period_type=kind,period=period)['result']['goals']
            self.assertEqual(len(goals),1)
            self.assertEqual((goals[0]['id'],goals[0]['actual_value'],goals[0]['indicator']['unit']),(i+1,value,'件'))
            self.assertIn(expected[i%3],goals[0]['progress'])
            if kind=='month':self.assertIn('期末判定',goals[0]['progress'])
        history=self.command('goals.history.query',kind='task',id=1,date='2026-12-20')['result']
        self.assertEqual(history['path'],'/tasks/1/?correction=2026-12-20')
        self.assertFalse(self.tm.data.get('corrections'))
        self.assertEqual(self.command('goals.history.query',kind='goal',id=3,date=DAY)['result']['path'],'/goals/3/')
        self.assertTrue(any(e['platform']=='feishu' for e in self.tm.change_index()))

    def test_history(self):
        self.tm.create_goal('day','2026-12-20','已关闭','完成','qualitative')
        self.tm.create_task('范围外')
        for i in (1,2):self.tm.update_goal_member(6,'task_ids',i,True)
        self.tm.set_goal_scope(6,'selected',[1],[])
        self.tm.settle_goals(NOW)
        result=self.command('goals.history.query',kind='goal',id=6,date='2026-12-20')['result']
        self.assertFalse(self.tm.history_impact(2,'2026-12-20')['goals'])
        self.assertEqual(result['corrections'],['/tasks/1/?correction=2026-12-20'])
        self.assertFalse(self.command('goals.history.query',kind='goal',id=6,date=DAY)['result']['corrections'])
        self.assertFalse(self.command('goals.history.query',kind='goal',id=3,date=DAY)['result']['corrections'])
        self.assertFalse(self.tm.data.get('corrections'))

    def test_guard(self):
        p=dict(id=1,actual_value='12',achieved=False)
        self.assertEqual(self.call(action='goals.progress',payload=p,sender_id='other')[0],403)
        stale=self.command('goals.progress',**p)['preview_id']
        self.tm.save_goal_progress(1,'8',False,NOW.isoformat())
        self.assertEqual(self.call(confirm=stale)[0],409)
        expired=self.command('goals.progress',**p)['preview_id']
        self.bridge.now=NOW+timedelta(minutes=11)
        self.assertEqual(self.call(confirm=expired)[0],409)
        self.assertEqual(TaskManagement(self.path).get_goal(1)['actual_value'],'8')

    def test_summary(self):
        text='正文'*1000
        self.confirmed('summary.save',date=DAY,content=text)
        self.assertEqual(self.call(action='summary.save',payload=dict(date=DAY,content=text+'尾'))[0],400)
        self.assertEqual(self.command('summary.query',date=DAY)['result']['content'],text)
        with patch('mywellife.ai.request_model_content',return_value='草稿'*1000) as model:
            self.assertEqual(self.call(action='summary.draft',payload=dict(date=DAY,model_id=''))[0],400)
            model.assert_not_called()
            draft=self.confirmed('summary.draft',date=DAY,model_id='1')
            self.assertEqual(self.tm.get_summary(DAY),text)
            old=draft
            draft=self.confirmed('summary.draft',date=DAY,model_id='1')
            self.assertEqual(self.call(action='summary.cancel',payload=dict(date=DAY,version=old['version']))[0],409)
            self.command('summary.cancel',date=DAY,version=draft['version'])
            self.assertEqual(self.call(action='summary.confirm',payload=dict(date=DAY,version=draft['version']))[0],409)
            draft=self.confirmed('summary.draft',date=DAY,model_id='1')
            self.tm.save_summary(DAY,'他处版本')
            self.assertEqual(self.call(action='summary.confirm',payload=dict(date=DAY,version=draft['version']))[0],409)
            self.assertEqual(self.tm.get_summary(DAY),'他处版本')
            draft=self.confirmed('summary.draft',date=DAY,model_id='1')
            self.confirmed('summary.confirm',date=DAY,version=draft['version'])
            self.bridge=FeishuQuery(TaskManagement(self.path),self.config,now=NOW)
            loaded=self.command('summary.query',date=DAY)['result']
            self.assertEqual(loaded['content'],'草稿'*1000)
            self.assertIn('他处版本',self.bridge.tasks.data['summary_versions'][DAY])
            self.assertTrue(any(e['actor']=='ai_confirmed' and e['platform']=='feishu'
                                for e in self.bridge.tasks.data['audit_events'] if e['object_type']=='summary'))
