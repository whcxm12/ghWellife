"""Recoverable project graphs, object conversion, scoped outcomes and schedules."""
from datetime import datetime,timedelta
from pathlib import Path
import tempfile
import unittest

from mywellife.task_management import TaskManagement
from mywellife.maintenance_schedule import ZONE,preview

NOW=datetime(2026,12,22,14,tzinfo=ZONE)


class Recovery(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/'isolated.json'
        self.tm=tm=TaskManagement(self.path)
        tm.create_project('母')
        tm.create_project('甲',parent_project_id=1)
        tm.create_project('甲下级',parent_project_id=2)
        tm.create_project('乙')
        tm.create_task('直属',project_id=2)
        tm.create_task('下级',project_id=3)
        tm.create_task('外部',project_id=4)
        tm.link_project_task(2,3,True)
        tm.create_goal('day','2026-12-22','日目标','验收','qualitative')
        tm.update_goal_member(1,'project_ids',2,True)

    def action(self,kind,ident,mode,choice=False):
        args=dict(kind=kind,ident=ident,mode=mode,choice=choice)
        before=self.path.read_bytes()
        result=self.tm.work_preview(**args)
        self.assertEqual(before,self.path.read_bytes())
        return self.tm.apply_work(NOW,**args,version=result['version'])

    def test_delete_modes_and_restore(self):
        tm=self.tm
        self.action('project',2,'single')
        self.assertEqual(tm.get_project(3)['parent_project_id'],1)
        self.assertIsNone(tm.get_task(1)['project_id'])
        tm.edit_task(1,tm.daily_plan_task_version(1),'直属','',4,'','')
        self.action('project',2,'restore')
        self.assertEqual(tm.get_task(1)['project_id'],4)
        self.assertEqual(tm.get_project(3)['parent_project_id'],2)
        self.action('project',2,'tree')
        self.assertEqual(len(tm.list_tasks()),3)
        self.assertIsNone(tm.get_task(2)['project_id'])
        self.assertEqual(len(tm.list_projects()),2)
        self.action('project',2,'group')
        tm.generate_daily_plan(NOW)
        self.action('project',2,'cascade')
        self.assertEqual([t['id'] for t in tm.list_tasks()],[1,3])
        self.action('task',2,'group')
        copy=TaskManagement(self.path)
        self.assertEqual(len(copy.list_projects()),4)
        self.assertEqual(copy.get_task(2)['project_id'],3)
        self.assertNotIn(2,copy.get_daily_plan('2026-12-22',now=NOW)['task_ids'])
        self.assertEqual(copy.get_task(3)['project_id'],4)

    def test_conversion_and_history(self):
        tm=self.tm
        with self.assertRaises(ValueError):
            self.action('project',2,'demote')
        with self.assertRaises(ValueError):
            self.action('project',3,'demote')
        tm.transition(2,'done',NOW)
        tm.update_goal_member(1,'task_ids',2,True)
        original=tm.get_task(2)['completed_at']
        project=self.action('task',2,'promote',True)
        self.assertEqual(tm.get_task(2)['project_id'],project['id'])
        self.assertIn(project['id'],tm.get_goal(1)['project_ids'])
        task=self.action('project',project['id'],'demote')
        self.assertEqual(task['title'],'下级')
        self.assertEqual(tm.get_task(2)['completed_at'],original)
        self.assertIn(task['id'],tm.get_goal(1)['task_ids'])
        tm.create_completion_maintenance_rule('周期','2026-12-22',7,0)
        item,=tm.generate_maintenance_tasks(NOW)
        with self.assertRaises(ValueError):
            self.action('task',item['id'],'promote')

    def test_scope_and_outcome(self):
        tm=self.tm
        for n in range(27):
            tm.create_task('章'+str(n),project_id=2)
        tm.set_goal_scope(1,'selected',[1],[])
        tm.transition(1,'done',NOW)
        result=tm.scope_progress(tm.get_goal(1))
        self.assertTrue(result['done'])
        self.assertEqual(result['whole']['count'],30)
        self.assertEqual(result['whole']['done'],1)
        tm.transition(1,'todo',NOW)
        tm.transition(1,'cancelled',NOW)
        self.assertEqual(tm.scope_progress(tm.get_goal(1))['progress'],'待补范围')
        tm.transition(2,'done',NOW)
        tm.set_goal_scope(1,'selected',[],[3])
        self.assertFalse(tm.scope_progress(tm.get_goal(1))['done'])
        tm.complete_project(3,True,NOW.isoformat())
        self.assertTrue(tm.scope_progress(tm.get_goal(1))['done'])
        tm.reopen_project(3)
        self.assertFalse(tm.scope_progress(tm.get_goal(1))['done'])

    def test_template_inheritance_and_sync(self):
        tm=self.tm
        tm.save_tag('模板','#456abc',1)
        template=dict(title='每期',description='模板说明',weight=2,estimate_minutes=90,
                      value_basis='工作',priority_override='important_urgent',
                      project_id=2,tag_ids=[1],plan_lead=4)
        fields=dict(title='周规则',frequency='weekly',weekdays=[5],due_time='15:00',lead_days='3',template=template)
        with self.assertRaises(ValueError):
            tm.save_schedule(NOW,fields)
        template['plan_lead']=0
        tm.save_schedule(NOW,fields)
        item,=tm.list_maintenance_tasks(1)
        self.assertEqual(item['planned_date'],'2026-12-25')
        self.assertEqual(item['estimate_minutes'],90)
        tm.edit_task(4,tm.daily_plan_task_version(4),'本人改名','模板说明',2,item['planned_date'],item['due_at'])
        fields['template']=dict(template,title='新名称',weight=5,plan_lead=2)
        fields['sync']=True
        plan=preview(tm,NOW,fields,1)
        self.assertIn('title',plan['changes'][0]['protected'])
        self.assertEqual(tm.get_task(4)['weight'],2)
        fields['sync_version']=plan['sync_version']
        tm.save_schedule(NOW,fields,1)
        item=tm.get_task(4)
        self.assertEqual(item['title'],'本人改名')
        self.assertEqual(item['weight'],5)
        self.assertEqual(item['planned_date'],'2026-12-23')
        self.assertFalse(tm.generate_maintenance_tasks(NOW))
        new,=tm.generate_maintenance_tasks(NOW+timedelta(days=7))
        self.assertEqual(new['title'],'新名称')
        self.assertEqual(new['maintenance_due_date'],'2027-01-01')

    def test_restore_preview_and_weighted_subset(self):
        tm=self.tm
        plan=tm.work_preview('project',2,'single')
        self.assertIn('甲下级',plan['projects'])
        self.action('project',2,'single')
        plan=tm.work_preview('project',2,'restore')
        self.assertIn('直属',plan['tasks'])
        self.assertIn('甲下级',plan['projects'])
        self.action('project',2,'restore')
        tm.edit_task(1,tm.daily_plan_task_version(1),'直属','',2,'','',weight=2)
        tm.edit_task(2,tm.daily_plan_task_version(2),'下级','',3,'','',weight=5)
        tm.link_project_task(3,1,True,'5')
        tm.set_goal_scope(1,'selected',[],[3])
        tm.transition(1,'done',NOW)
        result=tm.scope_progress(tm.get_goal(1))
        self.assertEqual(result['execution']['percent'],50)
        tm.set_goal_scope(1,'increment',[],[],4)
        self.assertEqual(tm.scope_progress(tm.get_goal(1))['execution']['percent'],25)

    def test_closed_template_does_not_block_other_rules(self):
        tm=self.tm
        tm.create_project('待结项')
        fields=dict(title='按天',frequency='daily',due_time='12:00',lead_days='0')
        tm.save_schedule(NOW,dict(fields,template=dict(project_id=5)))
        tm.save_schedule(NOW,fields)
        tm.complete_project(5,True)
        other,=tm.generate_maintenance_tasks(NOW+timedelta(hours=20))
        self.assertEqual(other['maintenance_rule_id'],2)
        self.assertTrue(tm.get_maintenance_rule(1)['project_block'])
        tm.reopen_project(5)
        first,=tm.generate_maintenance_tasks(NOW+timedelta(hours=20))
        self.assertEqual(first['maintenance_rule_id'],1)
