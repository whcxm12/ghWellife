"""Value-free audit envelope shared by JSON and SQLite business modules."""
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from uuid import uuid4

_context = ContextVar('audit_context', default=('owner', 'system'))
_source = ContextVar('audit_source_reference', default=None)

@contextmanager
def audit_context(actor='owner', platform='system', source_reference=None):
    if platform not in ('web', 'feishu', 'system') or not isinstance(actor, str) or not actor:
        raise ValueError('Invalid audit context')
    token = _context.set((actor, platform))
    if source_reference is not None and (not isinstance(source_reference, str) or not source_reference or len(source_reference) > 128):
        _context.reset(token)
        raise ValueError('Invalid source reference')
    source_token = _source.set(source_reference) if source_reference is not None else None
    try:
        yield
    finally:
        _context.reset(token)
        if source_token is not None:
            _source.reset(source_token)

def source_reference():
    return _source.get()

def make_event(module, object_type, object_id, operation, changed_fields, *, undo_of=None):
    actor, platform = _context.get()
    return dict(id=uuid4().hex, at=datetime.now(timezone.utc).isoformat(),
                module=module, object_type=object_type, object_id=object_id,
                operation=operation, actor=actor, platform=platform,
                changed_fields=sorted(set(changed_fields)), undo_of=undo_of,
                source_reference=source_reference())
