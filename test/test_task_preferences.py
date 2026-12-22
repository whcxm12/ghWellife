"""Settings are scoped. Advice remains read-only even on model failure."""
import json
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path
from datetime import datetime
from mywellife.maintenance_schedule import ZONE
from mywellife.task_management import TaskManagement
from mywellife import ai

NOW=datetime(2026,12,21,14,tzinfo=ZONE)
DAY='2026-12-21'


class Preferences(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/'fixture.json'
        self.tm=TaskManagement(self.path)

    def test_preferences(self):
        from mywellife.preferences import settings,apply
        tm=self.tm
        baseline=settings(tm)
        self.assertEqual(len(baseline['areas']),8)
        self.assertEqual(baseline['areas']['plan'],dict(limit=6,rocks=3,time='06:00',capacity=None))
        self.assertEqual(baseline['areas']['priority']['hours'],48)
        self.assertEqual(baseline['areas']['summary']['time'],'22:00')
        tm.save_daily_plan_settings(8,2,'06:30',90)
        tm.save_tag('乙','#AACCEE',9)
        tm.save_tag('甲','#BBBBBB',1)
        def change(area,reset=False,**data):
            current=settings(tm)
            with tm.business_transaction():
                apply(tm,area,dict(current['areas'][area],**data),current['version'],reset)
        for key,value in [('limit',0),('rocks',9),('rocks',-1),('capacity',1500)]:
            with self.assertRaises(ValueError):change('plan',**{key:value})
        change('task',weight=2,estimate=45,due='17:30')
        change('rule',lead=2,time='17:30')
        change('goal',kind='quarter',remind=True)
        change('list',size=10,view='quadrants',columns=['weight'])
        change('summary',time='20:30')
        change('priority',hours=24000000000)
        tm.create_task('下周',due_at='2026-12-27T18:00')
        tm.get_task_priority(tm.get_task(1),NOW)
        change('priority',hours=0)
        with self.assertRaises(ValueError):apply(tm,'task',{},baseline['version'],True)
        change('tags',True)
        self.assertEqual([t['name'] for t in tm.list_tags()],['乙','甲'])
        change('list',True)
        values=settings(TaskManagement(self.path))['areas']
        self.assertIn('tags',values['list']['columns'])
        self.assertEqual(values['plan']['capacity'],90)
        self.assertEqual(values['task']['weight'],2)
        self.assertEqual(values['priority']['hours'],0)
        self.assertEqual(values['goal']['kind'],'quarter')
        self.assertEqual(values['summary']['time'],'20:30')

    def test_advice(self):
        tm=self.tm
        tm.create_project('交付')
        tm.create_goal('day',DAY,'今天','完成','qualitative')
        tm.create_goal('week','2026-W52','项目周目标','完成','qualitative')
        tm.update_goal_member(2,'project_ids',1,True)
        tm.create_goal('year','2027','未来目标','完成','qualitative')
        tm.create_task('保留',description='不发送',project_id=1,goal_ids=[1,3],estimate_minutes=90)
        tm.create_task('移出',planned_date=DAY)
        tm.save_daily_plan_settings(6,3,'06:00',60)
        tm.generate_daily_plan(NOW)
        if 2 not in tm.data['daily_plans'][DAY]['task_ids']:tm.day_action(2,NOW,'join','keep')
        tm.act_on_daily_plan_task(DAY,2,'remove',tm.daily_plan_task_version(2),NOW)
        tm.postpone(1,NOW,'tomorrow')
        tm.save_ai_model('替身','https://example.invalid','fictional-model-credential','fake')
        before=json.dumps(tm.data)
        with patch('mywellife.ai.request_model_content',return_value='先做一件事') as model:
            with self.assertRaises(ai.AIModelError):ai.advice(tm,'plan',None,'',NOW)
            model.assert_not_called()
            plan=ai.advice(tm,'plan',None,'1',NOW)
            self.assertIn('60',str(plan['basis']))
            self.assertIn('今天',str(plan['basis']))
            self.assertIn('移出',str(plan['basis']))
            self.assertIn('项目周目标',str(plan['basis']))
            self.assertNotIn('未来目标',str(plan['basis']))
            self.assertNotIn('不发送',str(model.call_args))
            project=ai.advice(tm,'project',1,'1',NOW)
            self.assertIn(DAY,str(project['basis']))
        self.assertEqual(json.dumps(tm.data),before)

    def test_offline(self):
        tm=self.tm
        tm.save_ai_model('未授权','https://example.invalid','fictional-model-credential','fake')
        tm.save_ai_model('授权','https://model.invalid','fictional-model-credential','fake',True)
        with patch('mywellife.ai.request_model_content',side_effect=ai.AIModelError()) as model:
            ai.generate_daily_summary(tm,DAY,NOW)
            self.assertEqual(model.call_count,1)
            self.assertEqual(model.call_args.args[0]['name'],'授权')
            self.assertEqual(tm.get_summary_state(DAY)['status'],'pending')
            tm.save_summary(DAY,'手稿')
            tm.generate_daily_plan(NOW)
            tm.generate_maintenance_tasks(NOW)
            self.assertEqual(tm.get_summary(DAY),'手稿')
        self.assertEqual(ai.combine_daily_summary_content('文'*2000,['另有建议']),'文'*2000)
