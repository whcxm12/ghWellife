"""Explicit corrections, per-occurrence retry and plan ordering."""
import tempfile
import unittest
from pathlib import Path
from datetime import datetime,timedelta
from unittest.mock import patch

from mywellife.maintenance_schedule import ZONE
from mywellife.task_management import TaskManagement

NOW=datetime(2026,12,21,14,tzinfo=ZONE)
DAY='2026-12-21'


class History(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/'isolated.json'
        self.tm=TaskManagement(self.path)

    def test_correction(self):
        tm=self.tm
        tm.create_goal('day',DAY,'本日','完成','qualitative')
        tm.create_goal('week','2026-W52','本周','完成','qualitative')
        tm.create_task('历史名称',goal_ids=[1,2],weight=2)
        tm.create_task('其余',goal_ids=[1])
        tm.generate_daily_plan(NOW)
        tm.save_summary(DAY,'保持原文')
        later=NOW+timedelta(days=8)
        tm.settle_goals(later)
        tm.log_effort(1,DAY,30,'',later)
        tm.transition(1,'done',later,actual=DAY+'T17:00')
        tm.edit_task(1,tm.daily_plan_task_version(1),'已改','',None,'','',weight=4)
        self.assertEqual(tm.read_plan_history(DAY)['tasks'][0]['status'],'todo')
        self.assertEqual(tm.get_goal(1)['snapshot']['result']['execution']['done'],0)
        preview=tm.history_impact(1,DAY)
        self.assertEqual([g['id'] for g in preview['goals']],[1,2])
        args=dict(ident=1,day=DAY,reason='补录当日工作',ids=[1],plan=True,version=preview['version'])
        with self.assertRaises(ValueError):tm.correct_history(**dict(args,reason=''))
        tm.log_effort(1,DAY,5,'',later)
        with self.assertRaises(ValueError):tm.correct_history(**args)
        args['version']=tm.history_impact(1,DAY)['version']
        tm.correct_history(**args)
        tm=TaskManagement(self.path)
        row=tm.read_plan_history(DAY)['tasks'][0]
        self.assertEqual((row['title'],row['minutes'],row['status']),('历史名称',35,'done'))
        self.assertEqual(tm.get_goal(1)['snapshot']['result']['execution']['percent'],66.67)
        self.assertEqual(tm.get_goal(2)['snapshot']['result']['execution']['done'],0)
        self.assertEqual(tm.get_summary(DAY),'保持原文')
        self.assertEqual(tm.data['corrections'][0]['reason'],args['reason'])

    def test_rule_history(self):
        tm=self.tm
        tm.save_schedule(NOW,dict(title='固定',frequency='daily',lead_days=0,due_time='18:00'))
        tm.postpone(1,NOW,'week',move_due=True)
        tm.detach_occurrence(1,NOW)
        self.assertFalse(tm.generate_maintenance_tasks(NOW))
        self.assertFalse(tm.get_task(1).get('maintenance_rule_id'))
        self.assertEqual(tm.rule_history(1,NOW)['rows'][0]['id'],1)
        later=NOW+timedelta(days=1)
        with patch('mywellife.maintenance_schedule.instance',side_effect=ValueError('simulated')):
            tm.get_maintenance_rule(1)['template']={'title':'示例'}
            tm.generate_maintenance_tasks(later)
        self.assertIn('2026-12-22',tm.get_maintenance_rule(1)['failures'])
        tm.get_maintenance_rule(1).pop('template')
        tm.retry_occurrence(1,'2026-12-22',later)
        tm=TaskManagement(self.path)
        tm.retry_occurrence(1,'2026-12-22',later)
        self.assertEqual(len(tm.list_tasks()),2)
        self.assertEqual(tm.get_task(2)['due_at'],'2026-12-22T18:00')

    def test_detach_completion(self):
        tm=self.tm
        tm.save_schedule(NOW,dict(title='完成后',frequency='completion_based',lead_days=1,
            first_due_date='2026-12-22',interval_days=3,due_time='18:00'))
        with self.assertRaises(ValueError):tm.detach_occurrence(1,NOW)
        with self.assertRaises(ValueError):tm.detach_occurrence(1,NOW,'next',DAY+'T14:00')
        self.assertEqual(tm.get_task(1)['maintenance_rule_id'],1)
        tm.detach_occurrence(1,NOW,'pause')
        self.assertTrue(tm.get_maintenance_rule(1)['paused'])

    def test_nine_levels(self):
        tm=self.tm
        tm.save_daily_plan_settings(9,2,'06:00',90)
        tm.create_goal('day',DAY,'任务','验收','qualitative')
        for n in range(9,0,-1):
            tm.create_task(str(n),estimate_minutes=10,immediate_response=n==3,
                due_at={4:DAY+'T11:00',5:DAY+'T19:00',7:'2026-12-22T12:00'}.get(n,''),
                goal_ids=[1] if n==2 else [],planned_date=DAY if n==6 else '',
                value_basis='重要' if n in (7,8) else '')
        self.assertIsNone(tm.generate_daily_plan(NOW.replace(hour=5)))
        plan=tm.generate_daily_plan(NOW)
        self.assertEqual(plan['task_ids'],list(range(8,0,-1))+[9])
        tm.remove_task_from_daily_plan(DAY,9)
        tm.add_task_to_daily_plan(DAY,9)
        self.assertEqual(tm.generate_daily_plan(NOW)['task_ids'],list(range(9,0,-1)))
        tm.transition(8,'paused',NOW)
        self.assertIn(8,tm.get_daily_plan(DAY,NOW)['held_ids'])

    def test_capacity(self):
        tm=self.tm
        tm.save_daily_plan_settings(2,1,'06:00',30)
        for i in range(4):tm.create_task(str(i),estimate_minutes=20,immediate_response=i<3)
        plan=tm.generate_daily_plan(NOW)
        self.assertTrue(plan['over_limit'])
        self.assertTrue(plan['over_time'])
        self.assertEqual(plan['candidate_task_ids'],[4])
        tm.remove_task_from_daily_plan(DAY,1)
        self.assertNotIn(1,tm.generate_daily_plan(NOW)['task_ids'])
        later=NOW+timedelta(days=1)
        tm.settle_goals(later)
        self.assertEqual(tm.yesterday_tasks(later),[2,3])

    def test_partial_snapshot(self):
        tm=self.tm
        tm.create_task('缺状态')
        plan=tm.generate_daily_plan(NOW)
        plan['task_snapshots']={'1':{'minutes':0}}
        item=tm.history_impact(1,DAY)
        self.assertIsNone(item['plan']['before']['status'])
        self.assertEqual(item['plan']['after']['minutes'],0)

    def test_skip_and_reselect_same_day(self):
        tm=self.tm
        tm.save_schedule(NOW,dict(title='下一次',frequency='completion_based',lead_days=0,
            first_due_date='2026-12-22',interval_days=2,due_time='18:00'))
        tm.rule_action(1,'skip',NOW,effect='next',day='2026-12-22',clock='19:00')
        tm.generate_maintenance_tasks(NOW+timedelta(days=1))
        self.assertEqual(tm.get_task(1)['due_at'],'2026-12-22T19:00')

    def test_new_required_after_initial_plan(self):
        tm=self.tm
        tm.create_task('手动移出',immediate_response=True)
        tm.generate_daily_plan(NOW)
        tm.remove_task_from_daily_plan(DAY,1)
        tm.create_task('后来到期',due_at=DAY+'T19:00')
        self.assertEqual(tm.generate_daily_plan(NOW)['task_ids'],[2])
        tm.transition(2,'waiting',NOW)
        tm.get_daily_plan(DAY,NOW)
        tm.transition(2,'todo',NOW)
        self.assertEqual(tm.generate_daily_plan(NOW)['task_ids'],[])
