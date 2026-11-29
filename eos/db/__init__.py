# ===============================================================================
# Copyright (C) 2010 Diego Duclos
#
# This file is part of eos.
#
# eos is free software: you can redistribute it and/or modify
# it under the terms of the GNU Lesser General Public License as published by
# the Free Software Foundation, either version 2 of the License, or
# (at your option) any later version.
#
# eos is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Lesser General Public License for more details.
#
# You should have received a copy of the GNU Lesser General Public License
# along with eos.  If not, see <http://www.gnu.org/licenses/>.
# ===============================================================================

"""
Database access. Importing this package defines tables, mappings and (unbound) sessions only; databases are
opened by init(), which the application bootstrap (config.defPaths), db_update.py and tests call explicitly.
Sessions are created up front and bound to engines by init(), so `from eos.db import saveddata_session`
works regardless of import order.
"""

import re
import threading

from sqlalchemy import MetaData, create_engine, event, text
from sqlalchemy.orm import registry, sessionmaker, scoped_session

from . import migration
from eos import config
from logbook import Logger


pyfalog = Logger(__name__)


class ReadOnlyException(Exception):
    pass


def re_fn(expr, item):
    try:
        reg = re.compile(expr, re.IGNORECASE)
    except (SystemExit, KeyboardInterrupt):
        raise
    except:
        return False
    return reg.search(item) is not None


def create_functions(dbapi_connection, connection_record):
    dbapi_connection.create_function('regexp', 2, re_fn)


# Engines are set by init()
gamedata_engine = None
saveddata_engine = None

gamedata_meta = MetaData()
_gamedataSessionFactory = sessionmaker(autoflush=False, expire_on_commit=False)
GamedataSession = scoped_session(_gamedataSessionFactory)
gamedata_session = GamedataSession()

gamedata_sessions = {threading.get_ident(): gamedata_session}


def get_gamedata_session():
    thread_id = threading.get_ident()
    if thread_id not in gamedata_sessions:
        gamedata_sessions[thread_id] = GamedataSession()
    return gamedata_sessions[thread_id]


saveddata_meta = MetaData()
saveddata_session = sessionmaker(autoflush=False, expire_on_commit=False)()

# a "hack" to use legacy schema declaration - now need to go explicitly through registry
mapper_registry = registry()
mapper = mapper_registry.map_imperatively

# Lock controlling any changes introduced to session
sd_lock = threading.RLock()

pyfalog.debug('Importing gamedata DB scheme')
# Import all the definitions for all our database stuff
# noinspection PyPep8
from eos.db.gamedata import alphaClones, attribute, category, effect, group, item, marketGroup, metaData, metaGroup, queries, traits, unit, dynamicAttributes, implantSet
pyfalog.debug('Importing saveddata DB scheme')
# noinspection PyPep8
from eos.db.saveddata import booster, cargo, character, damagePattern, databaseRepair, drone, fighter, fit, implant, implantSet, \
    miscData, mutatorMod, mutatorDrone, module, override, price, queries, skill, targetProfile, user

pyfalog.debug('Importing gamedata queries')
# noinspection PyPep8
from eos.db.gamedata.queries import *
pyfalog.debug('Importing saveddata queries')
# noinspection PyPep8
from eos.db.saveddata.queries import *


def _createEngine(connection, debug):
    if callable(connection):
        return create_engine("sqlite://", creator=connection, echo=debug)
    return create_engine(connection, echo=debug)


_initializedWith = None


def init(gamedataConnection=None, saveddataConnection=None, debug=None):
    """
    Open the databases. Connections are SQLAlchemy URLs or DB-API connection factories; by default they come
    from eos.config (set by config.defPaths). An in-memory saveddata DB gets its tables created. Calling it again
    with the same connections does nothing (db_update.update_db() and pyfa.py both call it at startup).

    Don't call it before db_update has (re)built the gamedata DB: an open connection prevents replacing the
    file on Windows.
    """
    global gamedata_engine, saveddata_engine, _initializedWith
    if gamedataConnection is None:
        gamedataConnection = config.gamedata_connectionstring
    if saveddataConnection is None:
        saveddataConnection = config.saveddata_connectionstring
    if debug is None:
        debug = config.debug
    if _initializedWith == (gamedataConnection, saveddataConnection):
        return
    _initializedWith = (gamedataConnection, saveddataConnection)
    pyfalog.info("Initializing database")
    pyfalog.info("Gamedata connection: {0}", gamedataConnection)
    pyfalog.info("Saveddata connection: {0}", saveddataConnection)

    gamedata_engine = _createEngine(gamedataConnection, debug)
    event.listen(gamedata_engine, 'connect', create_functions)
    _gamedataSessionFactory.configure(bind=gamedata_engine)
    # Sessions created before init (at least the main thread's one) get the engine too
    for session in gamedata_sessions.values():
        session.bind = gamedata_engine

    pyfalog.debug('Getting gamedata version')
    # Without try-except this breaks when making a new gamedata DB, as there are no tables yet
    try:
        config.gamedata_version = gamedata_session.execute(
                text("SELECT `field_value` FROM `metadata` WHERE `field_name` LIKE 'client_build'")
        ).fetchone()[0]
        config.gamedata_date = gamedata_session.execute(
            text("SELECT `field_value` FROM `metadata` WHERE `field_name` LIKE 'dump_time'")
        ).fetchone()[0]
    except (KeyboardInterrupt, SystemExit):
        raise
    except Exception as e:
        pyfalog.warning("Missing gamedata version.")
        pyfalog.critical(e)
        config.gamedata_version = None
        config.gamedata_date = None

    if saveddataConnection is not None:
        saveddata_engine = _createEngine(saveddataConnection, debug)
        saveddata_session.bind = saveddata_engine
        # If using in memory saveddata, you'll want to reflect it so the data structure is good.
        if saveddataConnection == "sqlite:///:memory:":
            saveddata_meta.create_all(saveddata_engine)
            pyfalog.info("Running database out of memory.")


def rollback():
    with sd_lock:
        pyfalog.warning("Session rollback triggered.")
        saveddata_session.rollback()
