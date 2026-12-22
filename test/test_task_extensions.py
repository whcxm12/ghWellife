"""Third dependency batch, isolated business checks."""
from datetime import datetime, timedelta
from pathlib import Path
import tempfile
import unittest

from mywellife.task_management import TaskManagement
from mywellife.task_api import BEIJING


class Extensions(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)/'sample.json'
        self.tm = TaskManagement(self.path)

    def test_project_weights_and_ownership(self):
        tm = self.tm
        for name,parent in [('总',None),('甲',1),('合并',1),('乙',3),('丙',3)]:
            tm.create_project(name,parent_project_id=parent)
        a=tm.create_task('任务',project_id=2,weight=2)
        tm.set_task_status(a['id'],'done')
        tm.create_task('未完',project_id=4,weight=3)
        tm.link_project_task(4,1)
        self.assertEqual(tm.project_progress(4)['count'],1)
        tm.link_project_task(4,1,True,'5')
        tm.link_project_task(5,1,True,'3')
        for key,ratio in [(2,100),(4,62.5),(3,62.5),(1,40)]:
            self.assertEqual(tm.project_progress(key)['percent'],ratio)
        self.assertEqual(tm.project_progress(1)['count'],2)
        self.assertEqual(tm.get_task(1)['project_id'],2)
        tm.link_project_task(4,1,True)
        self.assertEqual(tm.project_progress(4)['weight'],5)
        tm.delete_task(2)
        self.assertEqual(TaskManagement(self.path).project_progress(4)['percent'],100)
        tm.get_task(1)['status']='cancelled'
        self.assertIsNone(tm.project_progress(1)['percent'])

    def test_tag_merge_and_history(self):
        tm=self.tm
        one=tm.save_tag('学习','#2266aa',3)
        two=tm.save_tag('复习','#2266bb',1)
        tm.create_task('阅读',tag_ids=[one['id'],two['id']])
        self.assertEqual(tm.list_tags()[0]['name'],'复习')
        tm.save_tag('研读','#443355',2,one['id'])
        with self.assertRaises(ValueError):
            tm.save_tag('复习','#443355',2)
        tm.retire_tag(one['id'],two['id'])
        self.assertEqual(tm.get_task(1)['tag_ids'],[two['id']])
        tm.retire_tag(two['id'])
        with self.assertRaises(ValueError):
            tm.create_task('停用后',tag_ids=[two['id']])
        copy=TaskManagement(self.path)
        self.assertEqual(len(copy.list_tasks()),1)
        self.assertEqual(copy.get_task(1)['tag_ids'],[two['id']])
        self.assertTrue(all(not t['active'] for t in copy.list_tags()))

    def test_indicator_directions_and_baseline(self):
        from mywellife.indicators import measure
        tm=self.tm
        today='2026-12-21'
        def add(direction,target,actual,baseline='',increment='',source='manual'):
            return tm.create_goal('month','2026-12','阅读','完成','quantitative',target,
                indicator=dict(direction=direction,unit='章',baseline=baseline,increment=increment,
                               source=source,actual=actual),registered=today)
        g=add('minimum','100','55','40','20')
        self.assertIn('55/100',measure(g,today)['progress'])
        self.assertIn('15/20',measure(g,today)['progress'])
        self.assertEqual(measure(g,today)['percent'],75)
        self.assertEqual(measure(add('minimum','10','12'),today)['percent'],120)
        self.assertEqual(measure(add('reduce','70','72','80'),today)['percent'],80)
        cap=add('limit','20','15')
        self.assertIsNone(measure(cap,today)['done'])
        self.assertTrue(measure(cap,'2027-01-01')['done'])
        self.assertFalse(measure(add('limit','20','21'),'2027-01-01')['done'])
        zero=add('minimum','0','5')
        self.assertTrue(measure(zero,today)['done'])
        self.assertIn('不适用',measure(zero,today)['progress'])
        with self.assertRaises(ValueError):
            add('reduce','70','75')
        with self.assertRaises(ValueError):
            add('minimum','100','50','','20')
        registered=add('minimum','100','42','','20','registration')
        tm.save_goal_progress(registered['id'],'57')
        self.assertEqual(measure(registered,today)['percent'],75)
        tm.create_task('章节')
        tm.add_task_to_goal(1,1)
        tm.set_task_status(1,'done')
        saved=TaskManagement(self.path).get_goal(1)
        self.assertEqual((saved['actual_value'],saved['indicator']['unit']),('55','章'))

    def test_calendar_previews_and_generation(self):
        from mywellife.maintenance_schedule import preview
        now=datetime(2027,4,29,12,tzinfo=BEIJING)
        for freq,extra,days in [
            ('daily',{},['04-29','04-30','05-01','05-02','05-03']),
            ('weekly',dict(weekdays=[4,5]),['04-29','04-30','05-06','05-07','05-13']),
            ('monthly',dict(month_days=[30,31]),['04-30','05-30','05-31','06-30','07-30']),
            ('interval',dict(origin='2027-04-25',interval_days='3'),['05-01','05-04','05-07','05-10','05-13']),
            ('yearly',dict(annual='02-29'),['02-29','02-28','02-28','02-28','02-29'])]:
            tm=TaskManagement(self.path.with_name(freq+'.json'))
            draft=dict(title='周期',frequency=freq,**extra)
            forecast=preview(tm,now,draft)
            self.assertEqual([r['planned_date'][5:] for r in forecast['rows']],days)
            tm.save_schedule(now,draft)
            for row in forecast['rows']:
                at=datetime.fromisoformat(row['generation']+'T10:00').replace(tzinfo=BEIJING)
                tm.generate_maintenance_tasks(at)
                task=tm.list_tasks()[-1]
                self.assertEqual(task['due_at'],row['due_at'])
                if freq=='interval':
                    tm.set_task_status(task['id'],'done',(at+timedelta(days=1)).isoformat())
            self.assertEqual(len(tm.list_tasks()),5)

    def test_calendar_active_range_and_year_boundary(self):
        from mywellife.maintenance_schedule import preview
        now=datetime(2026,12,30,12,tzinfo=BEIJING)
        draft=dict(title='跨年',frequency='daily',start_date='2026-12-31',end_date='2027-01-01',lead_days='2')
        result=preview(self.tm,now,draft)
        self.assertEqual(result['immediate'],0)
        self.assertEqual([r['generation'] for r in result['rows']],['2026-12-31']*2)
        for i in range(2):
            self.tm.save_schedule(now,draft)
        self.assertFalse(self.tm.list_tasks())
        self.assertEqual(len(self.tm.generate_maintenance_tasks(now+timedelta(days=1))),4)
        self.assertFalse(self.tm.generate_maintenance_tasks(now+timedelta(days=2)))
        self.assertFalse(self.tm.generate_maintenance_tasks(now+timedelta(days=3)))
        self.assertFalse(preview(self.tm,now+timedelta(days=3),draft)['rows'])

    def test_transfer_and_tag_dependencies(self):
        from mywellife.task_management import StaleTaskError
        tm=self.tm
        tm.create_project('甲')
        tm.create_project('乙')
        tm.save_tag('旧','#445577',1)
        tm.save_tag('新','#336699',2)
        tm.create_task('示例',project_id=1,tag_ids=[1])
        tm.link_project_task(2,1,True,'7')
        tm.edit_task(1,tm.daily_plan_task_version(1),'示例','',2,'','')
        self.assertFalse(tm.get_project(2)['task_links'])
        tm.undo_task_edit(tm.list_audit_events(1)[-1]['id'])
        self.assertEqual(tm.get_project(2)['task_links'][0]['weight'],7)
        tm.edit_task(1,tm.daily_plan_task_version(1),'示例','',1,'','',tag_ids=[])
        event=tm.list_audit_events(1)[-1]
        tm.retire_tag(1,2)
        with self.assertRaises(StaleTaskError):
            tm.undo_task_edit(event['id'])

    def test_indicator_source_and_precision(self):
        from mywellife.indicators import measure
        tm=self.tm
        base=dict(unit='章',direction='minimum',source='registration',increment='10',actual='40',baseline='')
        with self.assertRaises(ValueError):
            tm.create_goal('month','2027-01','同名','标准','quantitative','100',indicator=base,registered='2026-12-21')
        tm.create_goal('month','2026-12','同名','标准','quantitative','100',indicator=base,registered='2026-12-31')
        g=tm.create_goal('month','2027-01','同名','标准','quantitative','100',
                         indicator=dict(base,source='record',actual='49'),registered='2027-01-02')
        self.assertEqual(measure(g,'2027-01-02')['percent'],90)
        tm.create_goal('day','2027-01-01','精度','标准','quantitative','0.00000001',
                       indicator=dict(base,increment='',actual='999999999999999999'))
        self.assertGreater(measure(TaskManagement(self.path).get_goal(3),'2027-01-02')['percent'],100)
