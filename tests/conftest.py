"""
Test bootstrap: isolated user data in a temporary folder and the real gamedata DB (eve.db, build it with
db_update.py first). Engine and services don't need the GUI nor wx (tests/test_layering.py checks that), so
tests run headless.

config.defPaths() runs before eos.db is imported: it sets eos.config options (gamedata query caching) which
eos.db modules read at import. Databases are opened by eos.db.init().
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

_saveDir = tempfile.mkdtemp(prefix='pyfa-tests-')
atexit.register(shutil.rmtree, _saveDir, ignore_errors=True)

import config  # noqa: E402

config.defPaths(_saveDir)

import eos.db  # noqa: E402

eos.db.init()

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
