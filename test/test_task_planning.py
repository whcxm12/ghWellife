"""Concurrency, historical facts and atomic writes for multi-item workflows."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timedelta
from pathlib import Path
import tempfile
import unittest

from mywellife.task_management import TaskManagement
from mywellife.maintenance_schedule import ZONE, preview, backlog

NOW=datetime(2026,12,21,14,tzinfo=ZONE)


class Planning(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/'isolated.json'
        self.tm=TaskManagement(self.path)

    def test_backlog_across_restart(self):
        tm=self.tm
        fields=dict(title='定期',frequency='daily',due_time='15:00',lead_days='5')
        free=tm.save_schedule(NOW,fields)
        self.assertEqual(backlog(tm,free),6)
        fields.update(limit_backlog=True)
        self.assertEqual(preview(tm,NOW,fields)['immediate'],1)
        rule=tm.save_schedule(NOW,fields)
        item,=tm.list_maintenance_tasks(rule['id'])
        later=NOW+timedelta(days=3,hours=2)
        tm.generate_maintenance_tasks(later)
        self.assertEqual(backlog(tm,rule),1)
        tm.transition(item['id'],'done',later)
        tm=TaskManagement(self.path)
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(tm.generate_maintenance_tasks,[later]*4))
        old,new=tm.list_maintenance_tasks(rule['id'])
        self.assertEqual(new['due_at'],'2026-12-25T15:00')
        self.assertEqual(old['status'],'done')
        self.assertEqual(backlog(tm,rule),1)
        self.assertIn('2026-12-24',tm.get_maintenance_rule(rule['id'])['skipped'])

    def test_one_known_occurrence(self):
        tm=self.tm
        fields=dict(title='按完成',frequency='completion_based',due_time='14:00',lead_days='20',
                    first_due_date='2026-12-21',interval_days='7')
        with self.assertRaises(ValueError):
            tm.save_schedule(NOW,fields)
        fields.update(due_time='15:00')
        self.assertEqual(len(preview(tm,NOW,fields)['rows']),1)
        rule=tm.save_schedule(NOW,fields)
        later=NOW+timedelta(days=1)
        self.assertFalse(tm.generate_maintenance_tasks(later))
        tm.transition(1,'done',later,confirmed=True)
        self.assertEqual(rule['next_due_date'],'2026-12-29')
        with self.assertRaises(ValueError):
            tm.transition(1,'done',later,confirmed=True)
        self.assertEqual(len(tm.generate_maintenance_tasks(later)),1)
        self.assertFalse(tm.generate_maintenance_tasks(later))

    def test_effort_by_day(self):
        tm=self.tm
        tm.create_task('阅读',estimate_minutes=120)
        self.assertIsNone(tm.effort_minutes(1))
        tm.log_effort(1,'2026-12-19',90,'第一笔',NOW)
        self.assertEqual(tm.effort_minutes(1),90)
        tm.log_effort(1,'2026-12-19',30,'第二笔',NOW)
        tm.log_effort(1,'2026-12-20',180,'',NOW)
        with self.assertRaises(ValueError):
            tm.log_effort(1,'2026-12-22',15,'',NOW)
        tm.transition(1,'done',NOW,extra_minutes=60)
        with self.assertRaises(ValueError):
            tm.transition(1,'done',NOW,extra_minutes=60)
        tm.transition(1,'todo',NOW)
        tm.transition(1,'cancelled',NOW)
        copy=TaskManagement(self.path)
        self.assertEqual(copy.get_task(1)['estimate_minutes'],120)
        self.assertEqual(copy.effort_minutes(1),360)
        self.assertEqual(copy.effort_minutes(1,'2026-12-19'),120)
        self.assertEqual(copy.effort_minutes(1,'2026-12-21'),60)
        self.assertIsNone(copy.effort_minutes(1,'2026-12-18'))

    def test_repeated_idea_conversions(self):
        tm=self.tm
        idea=tm.create_idea('原文',NOW.isoformat())
        self.assertEqual(tm.idea_view(idea)['state'],'pending')
        for i in ('一','二'):
            tm.create_task('任务'+i,entry='idea',source_idea_id=1)
            tm.project_from_idea(1,'项目'+i,'','')
        tm.create_task('独立')
        tm.change_idea(1,'link-task',NOW,target=3)
        tm.change_idea(1,'edit',NOW,text='新原文')
        tm.change_idea(1,'archive',NOW)
        self.assertEqual(tm.idea_view(idea)['state'],'archive')
        tm.change_idea(1,'delete',NOW)
        self.assertFalse(tm.list_ideas())
        self.assertEqual(tm.get_task(1)['title'],'任务一')
        self.assertIsNone(tm.get_task(3)['source_idea_id'])
        tm.change_idea(1,'restore',NOW)
        copy=TaskManagement(self.path)
        info=copy.idea_view(copy.get_idea(1))
        self.assertEqual(info['tasks'],[1,2,3])
        self.assertEqual(info['projects'],[1,2])
        self.assertEqual(info['text'],'新原文')

    def test_closure_and_reopen_all_affected(self):
        from mywellife.project_state import ReopenRequired, approval
        tm=self.tm
        tm.create_project('上级')
        tm.create_project('执行',parent_project_id=1)
        tm.create_project('关联')
        tm.create_task('共同工作',project_id=2)
        tm.link_project_task(3,1,True)
        with self.assertRaises(ValueError):
            tm.complete_project(2,True)
        tm.transition(1,'in_progress',NOW)
        self.assertEqual(tm.get_project(2)['status'],'active')
        tm.transition(1,'done',NOW)
        self.assertEqual(tm.get_project(2)['status'],'pending')
        with self.assertRaises(ValueError):
            tm.complete_project(1,True)
        for i in (2,1,3):
            tm.complete_project(i,True,NOW.isoformat())
        before=self.path.read_bytes()
        with self.assertRaises(ReopenRequired) as raised:
            tm.transition(1,'todo',NOW)
        self.assertEqual(set(raised.exception.ids),{1,2,3})
        self.assertEqual(self.path.read_bytes(),before)
        with self.assertRaises(ReopenRequired):
            tm.create_project('下级',parent_project_id=2)
        with self.assertRaises(ReopenRequired):
            tm.create_task('新增',project_id=2)
        with approval(raised.exception.version,NOW):
            tm.transition(1,'todo',NOW)
        copy=TaskManagement(self.path)
        self.assertEqual([p['status'] for p in copy.list_projects()],['active']*3)
        copy.transition(1,'cancelled',NOW)
        copy.complete_project(2,True)
        self.assertTrue(copy.get_project(2)['completed_at'])

    def test_batch_preflight_and_atomic_commit(self):
        tm=self.tm
        tm.create_project('归属')
        for name in ('甲','乙','丙'):
            tm.create_task(name)
        tm.delete_task(3)
        request=dict(ids=[1,2,3],operation='project',value='1')
        before=self.path.read_bytes()
        view=tm.batch_preview(NOW,**request)
        self.assertEqual(len(view['excluded']),1)
        self.assertTrue(view['confirm'])
        self.assertEqual(before,self.path.read_bytes())
        tm.transition(2,'in_progress',NOW)
        with self.assertRaises(ValueError):
            tm.apply_batch(NOW,**request,token=view['token'],confirmed=True)
        self.assertIsNone(tm.get_task(1)['project_id'])
        view=tm.batch_preview(NOW,**request)
        tm.create_project('新依赖')
        with self.assertRaises(ValueError):
            tm.apply_batch(NOW,**request,token=view['token'],confirmed=True)
        view=tm.batch_preview(NOW,**request)
        tm.apply_batch(NOW,**request,token=view['token'],confirmed=True)
        self.assertEqual([t['project_id'] for t in TaskManagement(self.path).list_tasks()],[1,1])
        self.assertFalse(tm.batch_preview(NOW,**request)['valid'])

    def test_goal_composition_reference_move_and_cycle(self):
        tm=self.tm
        goal=tm.create_goal('month','2026-12','成果','验收','qualitative')
        tm.create_project('甲')
        tm.create_project('甲下级',parent_project_id=1)
        tm.create_project('乙')
        tm.create_project('乙下级',parent_project_id=3)
        tm.create_task('已有',project_id=2)
        tm.create_task('未归属')
        tm.link_project_task(4,1,True)
        args=dict(tasks=[1,2],projects=[2,4],moves=[],new_tasks=[],new_projects=[],title='组合')
        tm.compose_goal(1,args,NOW)
        self.assertEqual(goal['project_ids'],[5])
        self.assertEqual(tm.get_project(5)['references'],[2,4])
        self.assertEqual(tm.get_task(1)['project_id'],2)
        self.assertEqual(tm.get_task(2)['project_id'],5)
        self.assertEqual(tm.project_progress(5)['count'],2)
        self.assertEqual(tm.get_project(4)['parent_project_id'],3)
        with self.assertRaises(ValueError):
            tm.edit_project(5,tm.project_tree_version(),'组合',parent_project_id=2)
        self.assertIsNone(tm.get_project(5)['parent_project_id'])
        second=tm.create_goal('week','2026-W52','本周','验收','qualitative')
        args.update(tasks=[1],projects=[])
        tm.compose_goal(second['id'],args,NOW)
        self.assertEqual(second['task_ids'],[1])
        self.assertEqual(len(tm.list_projects()),5)
        args.update(new_tasks=[dict(title='嵌套')],new_projects=[''])
        with self.assertRaises(ValueError):
            tm.compose_goal(1,args,NOW)
        self.assertEqual(len(TaskManagement(self.path).list_tasks()),2)

    def test_early_finish_and_plan_overrides(self):
        tm=self.tm
        tm.create_completion_maintenance_rule('复核','2026-12-22',1,1)
        tm.generate_maintenance_tasks(NOW)
        tm.transition(1,'done',NOW,confirmed=True)
        t,=tm.generate_maintenance_tasks(NOW)
        self.assertEqual(t['due_at'],'2026-12-22T18:00')
        self.assertFalse(tm.generate_maintenance_tasks(NOW))
        tm.transition(t['id'],'waiting',NOW)
        tm.generate_daily_plan(NOW)
        request=dict(ids=[t['id']],operation='today',value='keep')
        plan=tm.batch_preview(NOW,**request)
        self.assertTrue(plan['confirm'])
        with self.assertRaises(ValueError):
            tm.apply_batch(NOW,**request,token=plan['token'],confirmed=False)
        tm.apply_batch(NOW,**request,token=plan['token'],confirmed=True)
        self.assertIn(t['id'],tm.get_daily_plan('2026-12-21',now=NOW)['task_ids'])
        self.assertEqual(tm.get_task(t['id'])['planned_date'],'2026-12-22')

    def test_goal_reuse_and_bulk_operations(self):
        tm=self.tm
        for kind,period in [('day','2026-12-21'),('week','2026-W52'),('month','2026-12'),('week','2026-W53')]:
            tm.create_goal(kind,period,'复用','完成','qualitative')
        tm.create_task('同一任务',goal_ids=[1,2,3])
        tm.edit_task(1,tm.daily_plan_task_version(1),'同一任务','',None,'','',goal_ids=[1,2,3,4])
        tm.create_project('项目',goal_ids=[2,3])
        self.assertEqual(tm.linked_goals('task_ids',1),[1,2,3,4])
        self.assertEqual(tm.linked_goals('project_ids',1),[2,3])
        for op,v in [('planned_date','2026-12-21'),('due_at','2026-12-21T15:00'),('unlink','4'),('goal','4'),
                     ('important','no'),('urgent','yes'),('status','waiting'),('delete','')]:
            view=tm.batch_preview(NOW,[1],op,v)
            tm.apply_batch(NOW,[1],op,v,view['token'],view['confirm'])
        stored=TaskManagement(self.path)
        self.assertEqual(len(stored.data['tasks']),1)
        self.assertTrue(stored.get_task(1)['deleted_at'])
        self.assertEqual(stored.get_task(1)['priority_override'],'not_important_urgent')
        self.assertEqual(stored.get_goal(4)['task_ids'],[1])
