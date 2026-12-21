from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import unittest

from mywellife.task_management import TaskManagement, StaleTaskError
from mywellife.task_api import BEIJING


class BatchTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / 'isolated.json'
        self.tm = TaskManagement(self.path)

    def test_project_tree_moves_preserve_subtree_and_source(self):
        tm = self.tm
        with self.assertRaises(ValueError):
            tm.create_project('  ')
        self.assertEqual(tm.create_project(' 根 ')['status'], 'not_started')
        for i in range(1, 4):
            tm.create_project(str(i), parent_project_id=i)
        tm.create_project_task(1, '直属任务')
        self.assertEqual(tm.get_project_task_counts(1), (0, 1))
        tm.create_project_from_idea(tm.create_idea('想法')['id'], '原项目', '目的', '成果')
        version = tm.project_tree_version()
        for invalid in (1, 4):
            with self.assertRaises(ValueError):
                tm.edit_project(1, version, '根', parent_project_id=invalid)
            self.assertEqual(tm.project_tree_version(), version)
        tm.edit_project(2, version, '移动', parent_project_id=5)
        with self.assertRaises(StaleTaskError):
            tm.edit_project(2, version, '覆盖', parent_project_id=None)
        tm.edit_project(5, tm.project_tree_version(), '修改', purpose='用途', description='说明',
                        expected_outcome='结果', planned_start='2026-12-21', planned_end='2027-01-01')
        copy = TaskManagement(self.path)
        self.assertEqual([p['parent_project_id'] for p in copy.list_projects()], [None, 5, 2, 3, None])
        self.assertEqual(copy.get_task(1)['project_id'], 1)
        self.assertEqual(copy.get_project(5)['source_idea_id'], 1)
        self.assertEqual(copy.get_project(5)['description'], '说明')
        self.assertEqual(copy.get_project(5)['planned_end'], '2027-01-01')
        self.assertEqual(copy.get_project(1)['title'], '根')

    def test_full_task_creation_edit_undo_and_validation(self):
        tm = self.tm
        with self.assertRaises(ValueError):
            tm.create_task("  ")
        for invalid in (0, -1, True, float('nan'), float('inf')):
            with self.assertRaises(ValueError):
                tm.create_task('invalid', weight=invalid)
        task = tm.create_task('  首项  ')
        self.assertEqual((task['title'], task['status'], task['weight'], task['immediate_response'],
                          task['priority_override'], task['source_idea_id']), ('首项', 'todo', 1, False, '', None))
        tm.create_project('项目')
        item = tm.create_task('整项', project_id=1, planned_date='2026-12-22', due_at='2026-12-21T18:00',
                              description='说明', weight=2.5, immediate_response=True, value_basis='价值',
                              next_action='跟进', entry='today')
        self.assertTrue(tm.has_schedule_conflict(item))
        tm.edit_task(2, tm.daily_plan_task_version(2), '整项', '', None, '', '',
                     weight=1, value_basis='', next_action='', immediate_response=False)
        copy = TaskManagement(self.path)
        saved = copy.get_task(2)
        self.assertEqual((saved['project_id'], saved['weight'], saved['description'], saved['planned_date'],
                          saved['due_at'], saved['entry']), (None, 1, '', '', '', 'today'))
        copy.undo_task_edit(copy.list_audit_events(2)[-1]['id'])
        self.assertEqual(copy.get_task(2)['weight'], 2.5)
        self.assertEqual(copy.get_task(2)['next_action'], '跟进')
        self.assertEqual(len(copy.list_tasks()), 2)

    def test_goal_periods_and_parents(self):
        from mywellife.goal_periods import bounds, goal_view
        tm = self.tm
        context = tm.get_goal_period_context(datetime(2024, 12, 29, 16, tzinfo=timezone.utc))
        self.assertEqual(context['current_day'], '2024-12-30')
        self.assertEqual(context['current_week'], '2025-W01')
        self.assertEqual(bounds('week', '2025-W01'), ('2024-12-30', '2025-01-05'))
        legacy = dict(period_type='week',period='2025-W1',kind='quantitative',target_value='4.00',
                      actual_value='3.10', monthly_goal_id=42)
        self.assertEqual(goal_view(legacy)['start'],'2024-12-30')
        self.assertEqual(goal_view(legacy)['parent_goal_id'],42)
        self.assertEqual((legacy['period'],legacy['actual_value']),('2025-W1','3.10'))
        self.assertEqual(bounds('quarter', '2024-Q1'), ('2024-01-01', '2024-03-31'))
        self.assertEqual(bounds('month', '2024-02')[1], '2024-02-29')
        for typ, label in [('week','2025-W53'), ('day','2024-02-30'), ('quarter','2025-Q5')]:
            with self.assertRaises(ValueError):
                bounds(typ, label)
        def add(kind, label, parent=None):
            return tm.create_goal(kind, label, label, '达成', 'qualitative', parent_goal_id=parent)['id']
        year = add('year','2024')
        quarter = add('quarter','2024-Q4',year)
        first = add('month','2024-12',quarter)
        second = add('month','2025-01')
        week = add('week','2025-W01',first)
        day = add('day','2024-12-31',year)
        tm.save_goal_progress(day, achieved=True)
        tm.link_goal_parent(week,second)
        self.assertEqual(tm.get_goal(week)['monthly_goal_id'],second)
        for child, parent in [(year,day),(day,second),(day,day)]:
            with self.assertRaises(ValueError):
                tm.link_goal_parent(child,parent)
        tm.link_goal_parent(day, week)
        loaded = TaskManagement(self.path)
        self.assertTrue(loaded.get_goal(day)['achieved'])
        self.assertEqual(loaded.get_goal(day)['parent_goal_id'],week)
        self.assertFalse(loaded.list_projects())

    def test_weekly_schedule_boundaries_and_retries(self):
        from concurrent.futures import ThreadPoolExecutor
        from mywellife.maintenance_schedule import preview
        now = datetime(2026,12,23,15,tzinfo=BEIJING)
        fields = dict(frequency='weekly', title='周维护', weekdays=[1,3,5], lead_days='0', due_time='15:00')
        for shift, clock, expected in [(-1,'15:00',1),(0,'15:00',0),(1,'15:00',0),
                                       (0,'14:59',0),(0,'15:01',1),(-86400,'15:00',0)]:
            for background in (False, True):
                path = self.path.with_name(f'{shift}-{clock.replace(":","")}-{background}.json')
                tm = TaskManagement(path)
                instant = now+timedelta(seconds=shift)
                draft = dict(fields,due_time=clock)
                before = preview(tm, now-timedelta(minutes=2), draft)
                self.assertEqual(len(before['rows']),5)
                self.assertEqual(before['immediate'],1)
                self.assertFalse(tm.list_maintenance_rules())
                rule = tm.save_schedule(now-timedelta(days=1) if background else instant, draft)
                if background:
                    self.assertEqual(len(tm.generate_maintenance_tasks(instant)),expected)
                self.assertEqual(len(tm.list_tasks()),expected)
                if not expected and shift!=-86400:
                    self.assertIn('2026-12-23', rule['skipped'])
                if expected:
                    task, = tm.list_tasks()
                    self.assertEqual(task['planned_date'],'2026-12-23')
                    tm.edit_task(task['id'],tm.daily_plan_task_version(task['id']),'改期','',None,'','2026-12-24T18:00')
                    tm.delete_task(task['id'])
                    tm.save_schedule(instant, draft, rule['id'])
                    self.assertFalse(tm.generate_maintenance_tasks(instant))
                    self.assertEqual(len(TaskManagement(path).data['tasks']),1)
        with self.assertRaises(ValueError):
            preview(self.tm,now,dict(fields,weekdays=[]))
        self.tm.save_schedule(now-timedelta(days=1),fields)
        with ThreadPoolExecutor(4) as pool:
            results=list(pool.map(self.tm.generate_maintenance_tasks,[now-timedelta(seconds=1)]*4))
        self.assertEqual(sum(map(len,results)),1)
        self.assertEqual(len(TaskManagement(self.path).list_tasks()),1)

    def test_monthly_and_completion_expiry(self):
        tm = self.tm
        now = datetime(2026,12,23,18,tzinfo=BEIJING)
        tm.create_maintenance_rule('月',23,0)
        tm.create_completion_maintenance_rule('周期','2026-12-23',7,0)
        self.assertFalse(tm.generate_maintenance_tasks(now))
        for rule in TaskManagement(self.path).list_maintenance_rules():
            self.assertIn('到期时间已过',rule['skipped']['2026-12-23'])
        fields = dict(frequency='completion_based',title='首次',first_due_date='2026-12-23',interval_days='7')
        with self.assertRaises(ValueError):
            tm.save_schedule(now,fields)
        tm.pause_completion_maintenance_rule(2)
        with self.assertRaises(ValueError):
            tm.set_completion_maintenance_next_due_date(2,'2026-12-23',now)
        self.assertTrue(tm.get_maintenance_rule(2)['paused'])
        tm.set_completion_maintenance_next_due_date(2,'2026-12-24',now+timedelta(hours=23))
        self.assertEqual(len(TaskManagement(self.path).list_tasks()),1)
