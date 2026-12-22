"""Real task transitions, query preferences and project creation."""
from datetime import datetime,timedelta
from pathlib import Path
import tempfile
import unittest

from mywellife.task_management import TaskManagement
from mywellife.task_api import BEIJING

NOW=datetime(2026,12,21,14,tzinfo=BEIJING)


class Workflows(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/'isolated.json'
        self.tm=TaskManagement(self.path)
        self.tm.create_project('甲')
        self.tm.create_task('原任务',project_id=1,due_at='2026-12-20T12:00')

    def test_lifecycle_and_postponement(self):
        tm=self.tm
        for state in ['waiting','paused']:
            t=tm.transition(1,state,NOW,resume_date='2026-12-22')
            self.assertTrue(tm.is_task_overdue(t,NOW.replace(tzinfo=None)))
            self.assertEqual(tm.project_progress(1)['count'],1)
            self.assertFalse(tm.is_task_eligible_for_daily_plan(t,'2026-12-21'))
        tm.resume_scheduled(NOW+timedelta(days=1))
        self.assertEqual(tm.get_task(1)['status'],'todo')
        tm.transition(1,'cancelled',NOW)
        self.assertFalse(tm.project_progress(1)['count'])
        with self.assertRaises(ValueError):
            tm.transition(1,'todo',NOW)
        tm.transition(1,'todo',NOW,confirmed=True)
        self.assertEqual(tm.project_progress(1)['count'],1)
        tm.transition(1,'in_progress',NOW)
        tm.postpone(1,NOW,'tomorrow')
        self.assertEqual(tm.get_task(1)['due_at'],'2026-12-20T12:00')
        tm.postpone(1,NOW,'monday',move_due=True)
        self.assertEqual(tm.get_task(1)['due_at'],'2026-12-28T12:00')
        tm.postpone(1,NOW+timedelta(days=1),'week')
        tm.postpone(1,NOW,'custom','2027-01-07')
        with self.assertRaises(ValueError):
            tm.postpone(1,NOW,'custom','2026-01-07')
        saved=TaskManagement(self.path).get_task(1)
        self.assertEqual(saved['planned_date'],'2027-01-07')
        self.assertEqual(len(saved['postponements']),4)
        self.assertEqual(saved['postponements'][1]['old_due'],'2026-12-20T12:00')

    def test_completion_details_and_next_date(self):
        tm=self.tm
        t=tm.transition(1,'done',NOW,actual='2026-12-20T22:30',note='已核对',following='复查',create_next=True)
        self.assertEqual(t['completion_note'],'已核对')
        self.assertEqual(tm.get_task(2)['previous_task_id'],1)
        self.assertEqual(tm.get_task(2)['project_id'],1)
        tm.transition(1,'todo',NOW)
        self.assertFalse(t['completed_at'])
        tm.create_completion_maintenance_rule('重复','2026-12-21',7,0)
        item,=tm.generate_maintenance_tasks(NOW)
        with self.assertRaises(ValueError):
            tm.transition(item['id'],'done',NOW,actual='2026-12-20T22:30')
        self.assertEqual(tm.get_task(item['id'])['status'],'todo')
        tm.transition(item['id'],'done',NOW,actual='2026-12-20T22:30',confirmed=True)
        self.assertEqual(tm.get_maintenance_rule(1)['next_due_date'],'2026-12-27')
        with self.assertRaises(ValueError):
            tm.set_task_status(item['id'],'todo')

    def test_saved_filters_relative_dates(self):
        tm=self.tm
        query=dict(range='week',sort='name',q='阅读',tag='1',status='todo')
        saved=tm.save_filter('本周阅读',query)
        tm.change_filter(saved['id'],'rename','本周')
        tm.change_filter(saved['id'],'default','')
        copy=TaskManagement(self.path)
        self.assertEqual(copy.data['default_filter'],saved['id'])
        self.assertEqual(copy.data['task_filters'][0]['query'],query)
        self.assertEqual(copy.data['task_filters'][0]['name'],'本周')
        with self.assertRaises(ValueError):
            copy.save_filter('未知',{'bogus':'x'})
        copy.change_filter(saved['id'],'delete','')
        self.assertFalse(copy.data['default_filter'])
        self.assertFalse(copy.data['task_filters'])

    def test_project_creation_source_and_link(self):
        tm=self.tm
        tm.create_project('乙')
        params=dict(entry='project',context_project_id=1,project_id=2,counted=True)
        with self.assertRaises(ValueError):
            tm.create_task('失败',link_weight='0',**params)
        self.assertEqual(len(TaskManagement(self.path).list_tasks()),1)
        t=tm.create_task('关联',link_weight='3',**params)
        self.assertEqual(tm.project_progress(1)['weight'],4)
        self.assertEqual(tm.project_progress(2)['weight'],1)
        tm.edit_task(t['id'],tm.daily_plan_task_version(t['id']),'关联','',None,'','')
        t=TaskManagement(self.path).get_task(t['id'])
        self.assertEqual(t['context_project_id'],1)
        self.assertIsNone(t['project_id'])
        self.assertEqual(t['entry'],'project')
