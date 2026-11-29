"""
Test bootstrap: isolated user data in a temporary folder and the real gamedata DB (eve.db, build it with
db_update.py first). Engine and services don't need the GUI; a hidden wx app is still created because
config.py builds wx colours (plans/layering-cleanup.md phase 5).

Order matters (see plans/layering-cleanup.md, phase 5): config.defPaths() has to run before anything
imports eos.db, which creates database engines at import time.
"""
import atexit
import os
import shutil
import sys
import tempfile

import pytest

ROOT = os.path.realpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

if not os.path.isfile(os.path.join(ROOT, 'eve.db')):
    raise pytest.UsageError('eve.db not found, build it with "python db_update.py" first')

import logbook  # noqa: E402

# Keep test output clean; pyfa logs a lot at debug level
logbook.NullHandler().push_application()

import wx  # noqa: E402

_wxApp = wx.App(False)

_saveDir = tempfile.mkdtemp(prefix='pyfa-tests-')
atexit.register(shutil.rmtree, _saveDir, ignore_errors=True)

import config  # noqa: E402

config.defPaths(_saveDir)

import eos.db  # noqa: E402
import eos.events  # noqa: E402, F401
import service.prefetch  # noqa: E402, F401

eos.db.saveddata_meta.create_all(eos.db.saveddata_engine)

# Legacy tests rely on fixtures which no longer exist
collect_ignore = ['test_modules', 'test_locale', 'test_unread_desc.py']


def pytest_addoption(parser):
    parser.addoption(
        '--update-golden', action='store_true', default=False,
        help='Rewrite golden stat snapshots from current engine output instead of comparing to them')


@pytest.fixture
def updateGolden(request):
    return request.config.getoption('--update-golden')
