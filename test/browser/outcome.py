"""Emit only stable scenario names after every assertion in a scenario succeeds."""
from functools import wraps
from pathlib import Path
from inspect import signature


def variant(params):
    if 'origin' in params:
        source = {'': 'overview', 'trades/': 'trades'}[params['origin']]
        return source + '-' + params['day']
    if 'stock' in params:
        return str(params['stock'].width)
    if 'width' in params:
        return str(params['width'])
    return 'once'


def verified(check):
    name = f'{Path(check.__code__.co_filename).stem}.{check.__name__}'

    @wraps(check)
    def run(*args, **kwargs):
        result = check(*args, **kwargs)
        values = signature(check).bind(*args, **kwargs).arguments
        print('VERIFIED', name, variant(values), flush=True)
        return result
    return run
