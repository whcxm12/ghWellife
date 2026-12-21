"""Probe the tools and inputs actually used by the local quality command."""
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys


def inputs(root):
    folder = root / 'frontend'
    for path in folder.rglob('*'):
        if 'node_modules' in path.parts or not path.is_file():
            continue
        if path.suffix in ('.js', '.ts', '.vue', '.css', '.html', '.json', '.mjs', '.py'):
            if b'\r' in path.read_bytes():
                raise ValueError('frontend line endings must be LF')
    package = json.loads((folder / 'package.json').read_bytes())
    raw = (folder / 'package-lock.json').read_bytes()
    lock = json.loads(raw)
    if lock.get('lockfileVersion') != 3 or '' not in lock.get('packages', {}):
        raise ValueError('expected npm lock v3')
    for key in ('name', 'version', 'dependencies', 'devDependencies', 'optionalDependencies'):
        if package.get(key) != lock['packages'][''].get(key):
            raise ValueError('package and lock differ')
    return dict(lock=hashlib.sha256(raw).hexdigest(), frontend_eol='LF')


def version(name):
    binary = shutil.which(name)
    if not binary:
        raise ValueError(name + ' missing')
    return subprocess.check_output([binary, '--version'], stderr=subprocess.DEVNULL,
                                   timeout=15, text=True).strip().lstrip('v')


def probe(root):
    phase = 'python'
    try:
        if sys.version_info < (3, 10) or not __debug__ or os.getenv('PYTHONOPTIMIZE') not in (None, '', '0'):
            raise ValueError('Python 3.10+ with assertions required')
        phase = 'lock_and_lf'
        result = inputs(root)
        phase = 'node'
        node = version('node')
        major, minor = map(int, node.split('.')[:2])
        if not ((major == 20 and minor >= 19) or (major == 22 and minor >= 13) or major >= 24):
            raise ValueError('unsupported Node')
        phase = 'npm'
        npm = version('npm.cmd' if os.name == 'nt' else 'npm')
        if int(npm.split('.')[0]) < 9:
            raise ValueError('unsupported npm')
        phase = 'playwright'
        from importlib.metadata import version as installed
        from playwright.sync_api import sync_playwright
        package = installed('playwright')
        phase = 'chromium'
        with sync_playwright() as playwright:
            with playwright.chromium.launch(executable_path=os.getenv('CHROMIUM_PATH')) as browser:
                if browser.new_page().evaluate('1 + 1') != 2:
                    raise ValueError('browser probe')
                browser_version = browser.version
        return dict(status='passed', system=platform.system(), python=platform.python_version(),
                    node=node, npm=npm, playwright=package, chromium=browser_version, **result)
    except Exception as error:
        return dict(status='failed', phase=phase, reason=type(error).__name__)


if __name__ == '__main__':
    result = probe(Path(__file__).resolve().parents[1])
    print(json.dumps(result))
    sys.exit(int(result['status'] != 'passed'))
