"""Standard unittest discovery with safe, machine-readable completion markers."""
import sys
import unittest


class Results(unittest.TextTestResult):
    def addSuccess(self, test):
        super().addSuccess(test)
        print('VERIFIED', f'{test.__class__.__module__}.{test._testMethodName}', flush=True)


if __name__ == '__main__':
    suite = unittest.defaultTestLoader.discover('test')
    result = unittest.TextTestRunner(resultclass=Results).run(suite)
    print('UNIT_COUNTS', result.testsRun, len(result.skipped))
    sys.exit(0 if result.testsRun and result.wasSuccessful() else 1)
