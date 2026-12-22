"""Settlement and carry-over, generation holds and explicit day decisions."""
from datetime import datetime,timedelta
from pathlib import Path
import tempfile
import unittest

from mywellife.task_management import TaskManagement
from mywellife.maintenance_schedule import ZONE

NOW=datetime(2026,12,21,14,tzinfo=ZONE)


class Cycle(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/'isolated.json'
        self.tm=TaskManagement(self.path)

    def test_settle_and_carry(self):
        tm=self.tm
        tm.create_project('甲')
        tm.create_goal('day','2026-12-21','十项','完成','qualitative')
        for i in range(1,11):
            tm.create_task('章节'+str(i),project_id=1,goal_ids=[1])
            if i<=7:tm.transition(i,'done',NOW)
        later=NOW+timedelta(days=1)
        tm.settle_goals(later)
        tm.settle_goals(later)
        goal=tm.get_goal(1)
        self.assertEqual(goal['snapshot']['result']['execution']['percent'],70)
        args=dict(period_type='day',period='2026-12-22',ids=[8,9,10],title='余下')
        new=tm.carry_goal(1,**args)
        self.assertEqual(tm.carry_goal(1,**args)['id'],new['id'])
        self.assertEqual(new['task_ids'],[8,9,10])
        self.assertEqual(len(tm.list_goals()),2)
        for i in (8,9,10):tm.transition(i,'done',later)
        tm.edit_task(8,tm.daily_plan_task_version(8),'新名','',None,'','',weight=4)
        copy=TaskManagement(self.path)
        old=copy.goal_projection(copy.get_goal(1),'2026-12-22')
        self.assertEqual(old['execution']['percent'],70)
        self.assertEqual(old['latest']['execution']['percent'],100)
        self.assertEqual(old['snapshot']['tasks'][7]['title'],'章节8')
        self.assertEqual(len(copy.list_tasks()),10)

    def test_pause_and_recover(self):
        tm=self.tm
        rule=tm.save_schedule(NOW,dict(title='每日',frequency='daily',lead_days=3,due_time='12:00'))
        tm.transition(1,'paused',NOW)
        tm.transition(2,'in_progress',NOW)
        tm.rule_action(1,'pause',NOW,effect='pause')
        self.assertEqual(tm.get_task(3)['status'],'paused')
        self.assertEqual(tm.get_task(2)['status'],'in_progress')
        later=NOW+timedelta(days=15)
        tm=TaskManagement(self.path)
        self.assertFalse(tm.generate_maintenance_tasks(later))
        tm.rule_action(1,'resume',later,resume_tasks=True)
        self.assertEqual(tm.get_task(1)['status'],'paused')
        self.assertEqual(tm.get_task(3)['status'],'todo')
        self.assertTrue(all(t['due_at'][:10]>later.date().isoformat() for t in tm.list_tasks()[3:]))
        tm.rule_action(1,'pause',later,day='2027-01-08')
        tm.generate_maintenance_tasks(later+timedelta(days=3))
        self.assertFalse(tm.get_maintenance_rule(1)['paused'])
        tm.rule_action(1,'delete',later+timedelta(days=3))
        tm.rule_action(1,'restore',later+timedelta(days=3))
        self.assertTrue(tm.get_maintenance_rule(1)['paused'])

    def test_priority_ranges(self):
        tm=self.tm
        tm.create_project('年度')
        tm.create_task('普通',project_id=1,due_at='2026-12-23T14:00')
        tm.create_task('阶段',project_id=1)
        tm.create_goal('year','2026','全年','验收','qualitative')
        tm.update_goal_member(1,'project_ids',1,True)
        def quad(i):
            return tm.get_task_priority(tm.get_task(i),NOW)['quadrant']
        self.assertEqual(quad(1),'not_important_urgent')
        tm.set_goal_scope(1,'selected',[2],[])
        self.assertEqual(quad(2),'important_not_urgent')
        tm.set_urgency_threshold(47)
        self.assertEqual(quad(1),'not_important_not_urgent')
        tm.create_goal('month','2026-12','本月','验收','qualitative')
        tm.update_goal_member(2,'project_ids',1,True)
        self.assertEqual(quad(1),'important_not_urgent')
        tm.save_task_priority_override(1,'not_important_urgent')
        self.assertEqual(quad(1),'not_important_urgent')
        tm.save_task_priority_override(1,'')
        self.assertEqual(quad(1),'important_not_urgent')

    def test_day_decisions(self):
        tm=self.tm
        tm.create_task('当天',due_at='2026-12-21T12:00')
        tm.create_task('将来',planned_date='2026-12-28')
        tm.transition(2,'waiting',NOW)
        tm.generate_daily_plan(NOW)
        day='2026-12-21'
        tm.remove_task_from_daily_plan(day,1)
        plan=lambda:tm.get_daily_plan(day,now=NOW)
        with self.assertRaises(ValueError):
            tm.day_action(1,NOW,'target')
        tm.day_action(1,NOW,'target','only')
        self.assertIn(1,plan()['manually_removed_task_ids'])
        tm.day_action(1,NOW,'target','join')
        self.assertEqual(plan()['task_ids'].count(1),1)
        with self.assertRaises(ValueError):
            tm.day_action(2,NOW,'target')
        tm.day_action(2,NOW,'target','keep')
        self.assertIn(2,plan()['task_ids'])
        self.assertEqual(tm.get_task(2)['planned_date'],'2026-12-28')
        tm.day_action(2,NOW,'remove','keep')
        self.assertIn(2,plan()['task_ids'])
        self.assertNotIn(2,tm.day_targets(day))

    def test_crossing_boundary(self):
        tm=self.tm
        tm.create_goal('day','2026-12-21','原期','完工','qualitative')
        tm.create_task('原任务',goal_ids=[1],immediate_response=True)
        tm.log_effort(1,'2026-12-21',12,'',NOW)
        tm.goal_action(1,'delete',NOW)
        later=NOW+timedelta(days=1)
        tm.transition(1,'done',later)
        tm.goal_action(1,'restore',later)
        g=tm.get_goal(1)
        self.assertEqual(g['snapshot']['result']['execution']['percent'],0)
        self.assertEqual(g['snapshot']['tasks'][0]['effort'][0]['minutes'],12)
        self.assertEqual(tm.get_task_priority(tm.get_task(1),later)['quadrant'],'not_important_not_urgent')

    def test_auto_resume_retains_choice(self):
        tm=self.tm
        tm.save_schedule(NOW,dict(title='每期',frequency='daily',lead_days=3,due_time='15:00'))
        tm.rule_action(1,'pause',NOW,day='2026-12-22',effect='pause')
        tm.transition(1,'paused',NOW)
        later=NOW+timedelta(days=1)
        tm.generate_maintenance_tasks(later)
        tm.rule_action(1,'release',later)
        self.assertEqual(tm.get_task(1)['status'],'paused')
        self.assertEqual(tm.get_task(2)['status'],'todo')
        self.assertFalse(tm.get_maintenance_rule(1)['held_tasks'])

    def test_carry_subset_or_stop_and_batch(self):
        tm=self.tm
        for title in ('继续','到此为止'):
            tm.create_goal('day','2026-12-21',title,'标准','qualitative')
        for i in range(10):
            tm.create_task(str(i),goal_ids=[1,2])
            if i<7:tm.transition(i+1,'done',NOW)
        later=NOW+timedelta(days=1)
        tm.settle_goals(later)
        tm.goal_action(2,'stop',later)
        args=dict(period_type='month',period='2027-02',ids=[8,9],title='部分')
        with self.assertRaises(ValueError):tm.carry_goal(2,**args)
        new=tm.carry_goal(1,**args)
        self.assertEqual(new['task_ids'],[8,9])
        preview=tm.batch_preview(later,[8,9],'unlink','3')
        tm.edit_task(8,tm.daily_plan_task_version(8),'已改','',None,'','')
        from mywellife.task_bulk import BatchChanged
        with self.assertRaises(BatchChanged):
            tm.apply_batch(later,[8,9],'unlink','3',preview['token'],True)
        self.assertEqual(tm.get_goal(3)['task_ids'],[8,9])
        self.assertEqual(tm.get_goal(1)['snapshot']['result']['execution']['percent'],70)
