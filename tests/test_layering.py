"""
Bootstrap and layering guarantees which import-linter can't express (plans/layering-cleanup.md phase 5).
Each check runs in a fresh interpreter, so modules imported by other tests can't hide a regression.
"""
import os
import subprocess
import sys
import tempfile
import textwrap

ROOT = os.path.realpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))


def runPython(code):
    with tempfile.TemporaryDirectory(prefix='pyfa-layering-') as saveDir:
        env = dict(os.environ, PYFA_TEST_SAVEDIR=saveDir, PYTHONPATH=ROOT)
        result = subprocess.run(
            [sys.executable, '-c', textwrap.dedent(code)], cwd=ROOT, env=env,
            capture_output=True, text=True, timeout=300)
    assert result.returncode == 0, result.stdout + result.stderr
    return result.stdout


def test_config_does_not_load_wx():
    out = runPython("""
        import os, sys, config
        config.defPaths(os.environ['PYFA_TEST_SAVEDIR'])
        print('wx' in sys.modules)
    """)
    assert out.strip() == 'False'


def test_importing_eos_db_opens_nothing():
    out = runPython("""
        import eos.db
        print(eos.db.gamedata_engine, eos.db.saveddata_engine, eos.db.saveddata_session.bind)
    """)
    assert out.strip() == 'None None None'


def test_engine_and_services_run_without_gui_or_wx():
    out = runPython("""
        import os, sys, config
        config.defPaths(os.environ['PYFA_TEST_SAVEDIR'])
        import eos.db
        eos.db.init()
        import eos.events, service.prefetch
        from service.fit import Fit
        from service.market import Market
        from service.port import Port
        import service.esi, service.character, service.price, service.fitOps
        sFit = Fit.getInstance()
        fitID = sFit.newFit(Market.getInstance().getItem('Rifter').ID, 'headless')
        fit = sFit.getFit(fitID)
        print(fit.ship.item.name, fit.maxSpeed > 0)
        print('wx' in sys.modules, any(m == 'gui' or m.startswith('gui.') for m in sys.modules))
    """)
    lines = out.strip().splitlines()
    assert lines[0] == 'Rifter True'
    assert lines[1] == 'False False', 'wx / gui got imported by engine or services'
