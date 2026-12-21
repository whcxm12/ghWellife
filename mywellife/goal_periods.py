"""Inclusive natural periods. A week belongs to its ISO week-year."""
from calendar import monthrange
from datetime import date, timedelta, timezone
from decimal import Decimal
import re

KINDS = ('day', 'week', 'month', 'quarter', 'year')
BEIJING = timezone(timedelta(hours=8))


def bounds(kind, label):
    year = int(label[:4])
    if kind == 'day':
        start = end = date.fromisoformat(label)
        canonical = start.isoformat()
    elif kind == 'week':
        start = date.fromisocalendar(year, int(label[6:]), 1)
        end = start + timedelta(days=6)
        canonical = f'{year:04}-W{start.isocalendar().week:02}'
    elif kind == 'month':
        month = int(label[5:])
        start = date(year, month, 1)
        end = date(year, month, monthrange(year, month)[1])
        canonical = start.isoformat()[:7]
    elif kind == 'quarter' and re.fullmatch(r'[0-9]{4}-Q[1-4]', label):
        month = int(label[-1]) * 3
        start = date(year, month-2, 1)
        end = date(year, month, monthrange(year, month)[1])
        canonical = label
    elif kind == 'year':
        start, end = date(year, 1, 1), date(year, 12, 31)
        canonical = f'{year:04}'
    else:
        raise ValueError('Invalid period')
    if canonical != label:
        raise ValueError('Invalid period')
    return start.isoformat(), end.isoformat()


def stored_bounds(kind, label):
    if kind == 'week' and re.fullmatch(r'[0-9]{4}-W[1-9]', label):
        label = label[:-1]+'0'+label[-1]
    return bounds(kind, label)


def parent_id(goal):
    return goal.get('parent_goal_id', goal.get('monthly_goal_id'))


def validated_parent(tm, kind, label, parent, child=None):
    start, end = (stored_bounds if child else bounds)(kind, label)
    if parent in (None, ''):
        return None
    if type(parent) is not int or parent <= 0:
        raise ValueError('Invalid parent')
    target = tm.get_goal(parent)
    left, right = stored_bounds(target['period_type'], target['period'])
    if KINDS.index(kind) >= KINDS.index(target['period_type']) or left > end or right < start:
        raise ValueError('Parent period must be larger and overlap')
    visited = {child}
    while parent:
        if parent in visited:
            raise ValueError('Goal cycle')
        visited.add(parent)
        parent = parent_id(tm.get_goal(parent))
    return target


def goal_view(goal):
    try:
        start, end = stored_bounds(goal['period_type'], goal['period'])
    except (ValueError, OverflowError):
        # Old, noncanonical week labels must remain readable without rewriting them.
        start = end = ''
    done = goal['achieved'] if goal['kind'] == 'qualitative' else bool(
        goal['actual_value'] and Decimal(goal['actual_value']) >= Decimal(goal['target_value']))
    return dict(start=start, end=end, parent_goal_id=parent_id(goal), done=done)
