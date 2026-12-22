"""Owner-only changes and deduplicated daily totals."""
import json
import tempfile
import unittest
from pathlib import Path
from datetime import datetime,timedelta
from mywellife.audit import audit_context
from mywellife.maintenance_schedule import ZONE
from mywellife.task_management import TaskManagement

NOW=datetime(2026,12,21,14,tzinfo=ZONE)
DAY='2026-12-21'


class Ledger(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/'isolated.json'
        self.tm=TaskManagement(self.path)

    def test_workload(self):
        tm=self.tm
        for n in range(3):tm.save_tag('分类'+str(n),'#AABBCC',n)
        tm.create_goal('day',DAY,'日目标','完成','qualitative')
        tm.create_task('共享',tag_ids=[1,2,3],estimate_minutes=90,goal_ids=[1])
        tm.save_daily_plan_settings(6,3,'06:00',60)
        tm.generate_daily_plan(NOW)
        for minutes in [60,60,60]:tm.log_effort(1,DAY,minutes,'',NOW)
        tm.log_effort(1,'2026-12-20',10,'',NOW)
        result=tm.workload(DAY)
        self.assertEqual((result['count'],result['estimate'],result['actual']),(1,90,180))
        self.assertTrue(result['over'])
        self.assertEqual(len(result['tags']),3)
        for tag in result['tags']:
            self.assertEqual((tag['count'],tag['actual']),(1,180))
        tm.transition(1,'cancelled',NOW)
        tm.get_daily_plan(DAY,NOW)
        self.assertEqual(tm.workload(DAY)['actual'],180)
        self.assertIsNone(tm.workload(DAY)['remaining'])
        tm.transition(1,'todo',NOW,confirmed=True,rejoin=True)
        self.assertEqual(tm.workload(DAY)['estimate'],90)
        self.assertEqual(tm.workload('2026-12-20')['actual'],10)

    def test_owner_history(self):
        tm=self.tm
        with audit_context(platform='web'):
            tm.create_idea('想法')
            tm.create_project('项目')
            tm.save_tag('分类','#AABBCC',0)
            tm.create_goal('day',DAY,'日目标','完成','qualitative')
            tm.create_task('原名',project_id=1,goal_ids=[1],tag_ids=[1])
            tm.save_schedule(NOW,dict(title='例行',frequency='daily',lead_days=0,due_time='18:00'))
            tm.generate_daily_plan(NOW)
            tm.log_effort(1,DAY,30,'',NOW)
        copy=TaskManagement(self.path)
        records=copy.change_index()
        self.assertTrue({'idea','task','project','goal','task_tag','maintenance_rule','daily_plan','effort'}<={d['kind'] for d in records})
        self.assertNotIn('原名',json.dumps(records,ensure_ascii=False))
        self.assertNotIn('原名',json.dumps(copy.list_audit_events(),ensure_ascii=False))
        event=next(d for d in records if d['kind']=='effort')
        self.assertEqual(event['platform'],'web')
        detail=copy.change_detail(event['id'])
        self.assertTrue(detail['allowed'])
        self.assertIn('30',json.dumps(detail['changes']))
        count=len(copy.list_audit_events())
        copy.undo_change(event['id'],detail['version'])
        self.assertEqual(len(copy.list_audit_events()),count+1)
        self.assertIsNone(copy.effort_minutes(1))
        with self.assertRaises(ValueError):copy.undo_change(event['id'],detail['version'])

    def test_dependency(self):
        tm=self.tm
        tm.create_project('项目')
        tm.create_task('第一版',project_id=1)
        tm.save_task_next_action(1,'说明')
        event=tm.change_index()[0]
        detail=tm.change_detail(event['id'])
        self.assertTrue(detail['allowed'])
        tm.create_task('无关')
        self.assertTrue(tm.change_detail(event['id'])['allowed'])
        tm.transition(1,'done',NOW)
        tm.transition(1,'todo',NOW)
        with self.assertRaises(ValueError):tm.undo_change(event['id'],detail['version'])
        self.assertEqual(tm.get_task(1)['next_action'],'说明')
        self.assertFalse(tm.change_detail(event['id'])['allowed'])

    def test_prior_owner(self):
        tm=self.tm
        tm.create_project('甲')
        tm.create_project('乙')
        tm.create_task('移交',project_id=1)
        tm.edit_task(1,tm.daily_plan_task_version(1),'移交','',2,'','')
        change=tm.change_index()[0]
        detail=tm.change_detail(change['id'])
        self.assertTrue(detail['allowed'])
        plan=tm.work_preview('project',1,'single')
        tm.apply_work(NOW,'project',1,'single',False,plan['version'])
        with self.assertRaises(ValueError):tm.undo_change(change['id'],detail['version'])
        self.assertEqual(tm.get_task(1)['project_id'],2)

    def test_settled_hours_and_correction_log(self):
        tm=self.tm
        tm.create_task('任务')
        tm.generate_daily_plan(NOW)
        tm.log_effort(1,DAY,20,'',NOW)
        later=NOW+timedelta(days=1)
        tm.settle_goals(later)
        tm.log_effort(1,DAY,30,'',later)
        self.assertEqual(tm.workload(DAY)['actual'],20)
        tm.correct_history(1,DAY,[],True,'按原始记录补录',tm.history_impact(1,DAY)['version'])
        self.assertEqual(tm.workload(DAY)['actual'],50)
        detail=tm.change_detail(tm.change_index()[0]['id'])
        self.assertIn('按原始记录补录',json.dumps(detail,ensure_ascii=False))
        self.assertFalse(detail['allowed'])
