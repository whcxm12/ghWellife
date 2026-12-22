"""Dashboard, day review and explicitly confirmed proposals."""
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from mywellife.maintenance_schedule import ZONE
from mywellife.task_management import TaskManagement

NOW=datetime(2026,12,21,14,tzinfo=ZONE)
DAY='2026-12-21'


class Assistance(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/'test.json'
        self.tm=TaskManagement(self.path)

    def test_dashboard(self):
        from mywellife.day_review import queues
        tm=self.tm
        tm.create_idea('甲')
        tm.create_idea('乙')
        tm.create_task_from_idea(2)
        for h in (13,15):
            tm.create_task('临期',due_at=f'{DAY}T{h}:00')
        tm.create_task('已取消',due_at=DAY+'T12:00')
        tm.transition(4,'cancelled',NOW)
        grouped=queues(tm,NOW)
        self.assertEqual(len(grouped),6)
        self.assertEqual([[r['id'] for r in grouped[k]] for k in ('ideas','late','soon')],[[1],[2],[3]])

    def test_summary(self):
        tm=self.tm
        old='  初稿\n  '
        tm.save_summary(DAY,old)
        tm.save_summary(DAY,'文🌻'*1000)
        with self.assertRaises(ValueError):tm.save_summary(DAY,'文'*2001)
        tm.save_generated_summary(DAY,'替代','隔离')
        tm=TaskManagement(self.path)
        self.assertEqual(tm.get_summary(DAY),'文🌻'*1000)
        self.assertEqual(tm.data['summary_versions'][DAY],[old])

    def test_statistics(self):
        from mywellife.day_review import statistics
        tm=self.tm
        tm.create_task('计划内',planned_date=DAY,created_at=NOW.isoformat())
        tm.generate_daily_plan(NOW)
        tm.create_task('计划外',created_at=NOW.isoformat())
        for i in (1,2):tm.transition(i,'done',NOW,confirmed=True)
        tm.create_goal('day',DAY,'仅目标','完成','qualitative')
        tm.add_task_to_goal(1,2)
        self.assertNotIn(2,tm.data['daily_plans'][DAY]['task_ids'])
        s=statistics(tm,DAY,DAY)
        self.assertEqual((s['planned'],s['inside'],s['outside'],s['added']),(1,1,1,2))

    def test_progress_changes(self):
        from unittest.mock import patch
        from mywellife.day_review import statistics
        tm=self.tm
        with patch('mywellife.audit.datetime') as clock:
            clock.now.return_value=NOW
            tm.create_project('交付')
            tm.create_goal('week','2026-W52','周进展','核对','qualitative')
            tm.create_goal('month','2026-12','月进展','核对','qualitative')
            tm.create_task('共享',project_id=1,goal_ids=[1,2],created_at=NOW.isoformat())
            tm.transition(1,'done',NOW)
        result=statistics(TaskManagement(self.path),DAY,DAY)['changes']
        self.assertEqual(result['项目 #1']['end'],'100.0%')
        for key in ['周目标 #1','月目标 #2']:
            self.assertIn('100',result[key]['end'])
        self.assertFalse(statistics(tm,'2026-12-20',DAY)['changes'])

    def test_proposal(self):
        import json
        from unittest.mock import patch
        from mywellife.ai import generate_goal_draft,AIModelError
        tm=self.tm
        tm.save_ai_model('替身','https://example.invalid','fictional-model-credential','fake')
        tm.create_task('关联')
        tm.create_task('移至项目')
        tm.create_task('待删除')
        tm.create_project('目标组')
        tm.create_idea('提取想法')
        def generate(period_type='week',period='2026-W52',model='1',mode='goal',source=0):
            return generate_goal_draft(tm,period_type,period,'指导',False,'不要发送',False,'附件',model,mode,source)
        proposal=dict(title='新目标',completion_criterion='完成',kind='qualitative',
                      proposed_tasks=[dict(title='分解')],task_changes=[])
        with patch('mywellife.ai.request_model_content') as call:
            call.return_value=json.dumps(proposal)
            with self.assertRaises(AIModelError):generate(model='')
            call.assert_not_called()
            for k,p in [('day',DAY),('week','2026-W52'),('month','2026-12'),('quarter','2026-Q4'),('year','2026')]:
                generate(k,p)
                self.assertNotIn('不要发送',str(call.call_args))
                self.assertNotIn('附件',str(call.call_args))
                tm.save_goal_draft(None)
            self.assertFalse(tm.list_goals())
            proposal['task_changes']=[dict(task_id=1,link=True),dict(task_id=2,project_id=1,planned_date=DAY),dict(task_id=3,delete=True)]
            call.return_value=json.dumps(proposal)
            tm.complete_project(1,True,NOW.isoformat())
            draft=generate()
            for name in ['关联','移动','修改','删除','新建']:
                self.assertIn(name,str(draft['effects']))
            tm.transition(1,'in_progress',NOW)
            with self.assertRaises(ValueError):tm.confirm_goal_draft(NOW.isoformat())
            self.assertFalse(tm.list_goals())
            generate()
            from mywellife.project_state import ReopenRequired,approval
            with self.assertRaises(ReopenRequired) as reopen:tm.confirm_goal_draft(NOW.isoformat())
            self.assertFalse(tm.list_goals())
            self.assertEqual(tm.get_project(1)['status'],'completed')
            with approval(reopen.exception.version,NOW):
                tm.confirm_goal_draft(NOW.isoformat())
            self.assertEqual(tm.get_task(2)['project_id'],1)
            self.assertTrue(tm.get_task(3)['deleted_at'])
            self.assertIn(1,tm.get_goal(1)['task_ids'])
            proposal['task_changes']=[]
            call.return_value=json.dumps(proposal)
            for mode in ['breakdown','idea-task','idea-project']:
                generate(mode=mode,source=1)
                tm.confirm_goal_draft(NOW.isoformat())
            self.assertEqual(tm.idea_view(tm.get_idea(1))['state'],'converted')
            self.assertEqual(len(tm.list_goals()),1)
            self.assertEqual(len(tm.list_projects()),2)
            self.assertTrue(any(e['actor']=='ai_confirmed' for e in tm.change_index()))

    def test_bridge(self):
        import secrets
        from datetime import timedelta
        from mywellife.feishu import FeishuConfig,FeishuQuery
        tm=self.tm
        tm.save_tag('分类','#AABBCC',0)
        bridge=FeishuQuery(tm,FeishuConfig(secrets.token_urlsafe(32),'demo','demo-dm'),now=NOW)
        def send(**data):
            return bridge.command(dict({'sender_id':'demo','chat_id':'demo-dm','chat_type':'p2p','request_id':secrets.token_hex(8)},**data))
        def preview(action,**payload):
            code,body=send(action=action,payload=payload)
            self.assertEqual(code,200,body)
            return body['preview_id']
        def save(action,**payload):
            key=preview(action,**payload)
            code,body=send(confirm=key)
            self.assertEqual(code,200,body)
            self.assertEqual(send(confirm=key)[1]['result'],body['result'])
            return body['result']['id']
        def version():
            return dict(id=1,version=tm.daily_plan_task_version(1))
        def read():
            return send(action='workspace.query',payload={})[1]['result']
        create=dict(title='新建',tag_ids=[1],description='',planned_date=DAY,due_at='',project_id=None)
        self.assertEqual(send(action='task-create',payload=create,sender_id='other')[0],403)
        expired=preview('task-create',**create)
        bridge.now=NOW+timedelta(minutes=11)
        self.assertEqual(send(confirm=expired)[0],409)
        self.assertFalse(tm.list_tasks())
        bridge.now=NOW
        save('task-create',**create)
        self.assertEqual(len(tm.list_tasks()),1)
        self.assertEqual(read()['tasks'][0]['tag_ids'],[1])
        stale=preview('postpone',**version(),choice='tomorrow',custom='',move_due=False)
        tm.transition(1,'waiting',NOW)
        self.assertEqual(send(confirm=stale)[0],409)
        self.assertEqual(tm.get_task(1)['planned_date'],DAY)
        save('postpone',**version(),choice='tomorrow',custom='',move_due=False)
        save('task-edit',**version(),**dict(create,title='修改'))
        for status in ['paused','todo','in_progress','cancelled','todo','done']:
            save('status',**version(),status=status,confirmed=True)
            self.assertEqual(read()['tasks'][0]['status'],status)
        save('idea',text='甲')
        save('idea-edit',id=1,text='乙',revision=read()['ideas'][0]['revision'])
        save('project-create',title='项目',purpose='',expected_outcome='')
        save('project-edit',id=1,title='改动',purpose='',expected_outcome='',tree=read()['tree'])
        self.assertEqual(read()['projects'][0]['title'],'改动')
        self.assertEqual(read()['ideas'][0]['text'],'乙')
        tm.create_maintenance_rule('例行','22','0')
        save('rule-hold',id=1,day='2026-12-24')
        self.assertEqual(read()['rules'][0]['resume_day'],'2026-12-24')
        save('rule-resume',id=1,day='')
        save('rule-hold',id=1,day='')
        save('rule-resume',id=1,day='')
        self.assertFalse(read()['rules'][0]['paused'])
        tm.create_completion_maintenance_rule('限制','2026-12-24','2','0')
        save('rule-pause',id=2)
        past=preview('rule-next',id=2,next_due_date='2026-12-20')
        self.assertEqual(send(confirm=past)[0],400)
        self.assertTrue(tm.get_maintenance_rule(2)['paused'])
        self.assertTrue(any(e['platform']=='feishu' for e in tm.change_index()))
        self.assertEqual(send(action='web.query',payload=dict(kind='project',id=1))[1]['result']['path'],'/projects/1/')
        self.assertEqual(send(action='web.query',payload=dict(kind='settings',id=1))[0],400)
