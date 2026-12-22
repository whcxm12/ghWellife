"""Resource budget of the actual public frontend, independent of build filenames."""
from pathlib import Path
import unittest

ASSETS = Path(__file__).resolve().parents[1] / 'mywellife/static/frontend/assets'


class FrontendBudget(unittest.TestCase):
    def test_resources_remain_smaller_than_the_phase_two_baseline(self):
        # Keep the release contract and Vite's default 500 kB chunk warning boundary.
        files = [p for p in ASSETS.rglob('*') if p.is_file()]
        self.assertEqual(len(files), 4)
        self.assertEqual(sum(p.name == 'startup.js' for p in files), 1)
        js, = ASSETS.glob('index-*.js')
        framework, = ASSETS.glob('framework-*.js')
        self.assertLessEqual(framework.stat().st_size, 500_000)
        css, = [p for p in files if p.suffix == '.css']
        self.assertLessEqual(js.stat().st_size, 500_000)
        self.assertLessEqual(css.stat().st_size, 433_976)
        self.assertLess(sum(p.stat().st_size for p in files), 1_524_355)

    def test_wrong_platform_cannot_supply_linux_browser_evidence(self):
        import json
        import platform
        import subprocess
        import sys
        root = Path(__file__).resolve().parents[1]
        if platform.system() == 'Linux':
            # The optional Linux run requires a browser. This case only covers the negative path.
            self.skipTest('platform rejection requires a non-Linux host')
        result = subprocess.run([sys.executable, '-B', 'test/browser/compatibility.py',
                                 '--require-linux', 'chromium'], cwd=root, timeout=10,
                                capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(json.loads(result.stdout)['reason'], 'linux_required')
