"""Manual minutes are attributed to their own Beijing calendar dates."""
from datetime import date
from .task_audit import journal
from .goal_periods import BEIJING


def validate_minutes(value):
    if type(value) is not int or value<=0 or value>9007199254740991:
        raise ValueError('Invalid minutes')
    return value


class Effort:
    def effort_minutes(self,task_id,day=None):
        rows=self.get_task(task_id).get('effort',[])
        values=[r['minutes'] for r in rows if day is None or r['day']==day]
        return sum(values) if values else None

    @journal('log_effort')
    def log_effort(self,task_id,day,minutes,note,now):
        task=self.get_task(task_id)
        when=now.astimezone(BEIJING) if now.tzinfo else now.replace(tzinfo=BEIJING)
        if task.get('deleted_at') or date.fromisoformat(day).isoformat()!=day or day>when.date().isoformat():
            raise ValueError('Invalid effort day')
        if type(note) is not str or len(note)>10000:
            raise ValueError('Invalid effort note')
        entry=dict(day=day,minutes=validate_minutes(minutes),note=note,at=when.isoformat())
        task.setdefault('effort',[]).append(entry)
        return task
