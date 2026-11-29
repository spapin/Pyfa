# pyfa — working reference

pyfa (Python Fitting Assistant) is a desktop ship-fitting simulator for EVE Online: wxPython GUI, SQLite (via
SQLAlchemy 2.0, imperative mappings) for both static game data and user data, and a homegrown "dogma" attribute
engine (`eos`) that reproduces in-game stat calculations. GPLv3 (eos itself is LGPL).

## Running / tooling

- Python 3.14 (`.python-version`), deps managed by **uv** (`pyproject.toml`, `uv.lock`). `uv sync` → `.venv`.
- Build gamedata + translations before first run: `uv run python scripts/compile_lang.py`, `uv run python db_update.py`.
- Run: `uv run python pyfa.py` (flags: `-d` debug/console log, `-l debug` log level, `-s <dir>` save path,
  `-r` save in repo root, `-p <dir>` cProfile, `-i xx_YY` language).
- Lint: `.venv/Scripts/ruff.exe check <path>` (rules E/W/F, line length 120, formatter disabled). The repo has
  ~1.8k pre-existing findings (mostly E501) — lint only the files you touch, don't mass-reformat.
- Tests: `uv run pytest` (needs `eve.db`). `tests/conftest.py` boots config into a temp save dir + hidden
  `wx.App`; legacy `tests/test_modules`, `test_locale`, `test_unread_desc.py` are ignored (stale fixtures).
  - `tests/engine/test_golden_stats.py`: stats of reference fits (`tests/support/fits.py`, EFT text) vs
    `golden_stats.json`. After a gamedata update or an *intended* calc change: `pytest tests/engine --update-golden`
    and review the JSON diff.
  - `tests/fitops/`: every calc command Do + Undo round-trip (contents and stats restored).
- Layering: `uv run lint-imports` (contracts in `pyproject.toml` `[tool.importlinter]`). The `ignore_imports`
  allowlists are the burn-down list for `plans/layering-cleanup.md` — remove entries as leaks get fixed,
  never add new ones.
- CI: `.github/workflows/checks.yml` (lint-imports + pytest under xvfb, every push/PR); `build.yml` packages
  releases. Check from the terminal with `gh run list` / `gh run view`.
- Version shown to users comes from `version.yml` (the `pyproject.toml` version is fake).
- `eve.db` (~100 MB) is a build artifact generated from `staticdata/` JSON by `db_update.py`; `pyfa.py` rebuilds it
  automatically when `client_build` or `GAMEDATA_SCHEMA_VERSION` mismatches.

## Layering (top → bottom)

```
pyfa.py ─ config.py (bootstrap: paths, cipher, logging, eos options; no wx)
  gui/        wx views, context menus, columns, dialogs; GUI undo/redo commands (gui/fitCommands/gui)
  graphs/     graphs/gui (wx, matplotlib) over graphs/data/<graph>/{graph,getter,calc,cache}.py (no GUI)
  service/    singletons (`X.getInstance()`): Fit, Market, Character, Price, Port, Esi, Settings…;
              service/fitOps: undo-able fit operations (no wx)
  eos/        engine: gamedata + saveddata models, ORM mappings, effects, attribute calc
  eos/db      SQLAlchemy engines/sessions, table+mapper definitions, queries, saveddata migrations
  utils/      pure helpers (formatting, rounding, i18n hook) — imports nothing from pyfa
```

Cleanup plan with measured leaks and progress: `plans/layering-cleanup.md`. Rules are enforced by
`lint-imports`; services and graph data import neither `gui` nor `wx` (only `service/prereqsCheck.py`, by
design). Remaining leaks: `eos/db/migration.py` → root `config` (allowlisted); `config.py` imports `wx` and
`eos.const` (not covered by the contracts); `eos/modifiedAttributeDict.py` imports `eos.db` queries.
Below the GUI: translate with `from utils.i18n import _t`; deliver worker-thread results with
`utils.events.runOnMainThread(fn, ...)`; announce things the GUI must react to with a `utils.events.Signal`
(e.g. `Fit.fitDeleted`, `Esi.loggedIn` / `loggedOut`) that the GUI connects to. `gui/__init__.py` plugs wx into
both hooks (`wx.GetTranslation`, `wx.CallAfter`); `gui/app.py` provides `LocaleSettings.languagesProvider`.
Don't add upward imports.

## Startup sequence (pyfa.py)

`version_precheck()` → set `config.*` from CLI → `config.defPaths()` (paths, `.secret` Fernet key, sets
`eos.config` connection strings + `eos.config.configure(settings, lang)`, loads settings + locale) →
`config.defLogging()` → `db_update.update_db()` if needed (calls `eos.db.init()` itself after deleting the old
file) → `eos.db.init()` (opens databases; idempotent) → `import eos.events` (modified-date listeners) →
`import service.prefetch` (saveddata migration + default data, **at import**) → `create_all` → `PyfaApp`
(`gui/__init__` installs translator + main-thread dispatcher; `gui/app` the language provider) → `applyTheme` →
`MainFrame` → ESI token validation thread → `MainLoop` → stop threads with `.stop()`.

Importing `eos.db` has no side effects (sessions exist unbound, `init()` binds them). Still: run
`config.defPaths()` before importing `eos.db` (gamedata query caching is chosen from `eos.config` at import),
and never `init()` before `update_db()` — an open connection keeps Windows from replacing `eve.db`. Scripts
and tests: `config.defPaths(dir)` → `import eos.db; eos.db.init()` → (optionally) `import service.prefetch`.
A running pyfa instance (e.g. started from the IDE) holds `eve.db` open too.

## eos — the engine

### Data
- **Gamedata** (read-only, `eve.db`): `eos/gamedata.py` (`Item`, `Attribute`, `Effect`, `Group`, `Category`,
  `MarketGroup`, `DynamicItem` = mutaplasmid…), mapped in `eos/db/gamedata/*.py`, queried via
  `eos/db/gamedata/queries.py` (`getItem(idOrName)`, `getGroup`, `getAttributeInfo`, …). Query caching is
  **disabled** (`config.py` sets `eos.config.gamedataCache = False`); hot paths memoize in module dicts instead
  (see `modifiedAttributeDict.py` caches). `get_gamedata_session()` keeps one session per thread.
- **Saveddata** (user DB `~/.pyfa/saveddata.db`): `eos/saveddata/*.py` (`Fit`, `Module`, `Drone`, `Fighter`,
  `Cargo`, `Implant`, `Booster`, `Character`, `Skill`, `DamagePattern`, `TargetProfile`, `ImplantSet`,
  `CommandLink`, `Mutator`, `Price`, `SsoCharacter`…), tables/mappers in `eos/db/saveddata/*.py`, queries in
  `eos/db/saveddata/queries.py` (wrap writes in `sd_lock`). Single global `saveddata_session`
  (autoflush off, expire_on_commit off). `eos.db.getFit`, `eos.db.save`, `eos.db.commit`, `eos.db.flush`.
- Saveddata schema changes: add `eos/db/migrations/upgradeN.py` (applied by `eos/db/migration.py` using
  `PRAGMA user_version`); also update the table definition in `eos/db/saveddata/`.
- `eos/events.py` listens to column/relationship changes to bump `Fit.modified`.
- Gamedata schema changes: bump `GAMEDATA_SCHEMA_VERSION` in `db_update.py`.

### Effects (`eos/effects.py`, ~45k lines, ~2.5k classes)
- One class per dogma effect, named `Effect<effectID>` (custom pyfa effects use 100000+). `Effect.__generateHandler`
  (`eos/gamedata.py`) binds by `getattr(eos.effects, f"Effect{ID}")`; missing → `DummyEffect` (logged at
  *error* level via the AttributeError branch).
- Class attributes: `type` (tuple of `'passive' | 'active' | 'overheat' | 'offline' | 'projected' | 'gang' |
  'structure'…`), `runTime` (`'earliest' | 'early' | 'normal' | 'late'`), optional `activeByDefault`,
  `dealsDamage`, `prefix`, etc.
- Handler: `handler(fit, src, context, projectionRange, **kwargs)` where `context` is e.g. `("module",)`,
  `("projected","module")`, `("moduleCharge",)`, `("skill",)`; `kwargs['effect']` is the Effect.
  Typical body uses the `HandledList` helpers on fit collections:
  `fit.modules.filteredItemBoost(lambda mod: mod.item.requiresSkill("X"), "attr", value, stackingPenalties=True)`
  and `fit.ship.boostItemAttr(...)` / `multiplyItemAttr` / `increaseItemAttr` / `forceItemAttr` (+ `Charge`
  variants). The docstring lists the effect name and "Used by:" (regenerated by `scripts/effectUsedBy.py`).
- When CCP adds items, the usual work is: update `staticdata/` → `db_update.py` → add/adjust `EffectNNNN`
  classes → maybe a `service/conversions/releaseXxx.py` rename map.

### Attribute calculation
- `eos/modifiedAttributeDict.py::ModifiedAttributeDict` holds per-item `original` values plus queued operations
  (`preAssign`, `increase` pre/post, `multiply`, stacking-penalised `multiply` groups, `boost` = percent,
  `force`). Values are computed lazily on read: `preAssign/original → +pre → ×mult → ×penalised (sorted,
  exp(-i²/7.1289)) → +post → clamp min/max attr → round cpu/power`. Also records "affected by" for the GUI.
  `getExtended(..., extraMultipliers, ignoreAfflictors)` recomputes hypotheticals (used by graphs).
- `ItemAttrShortcut.getModifiedItemAttr(key, default=0)` / `ChargeAttrShortcut.getModifiedChargeAttr` are how
  everything reads stats.
- `eos/saveddata/fit.py::Fit.calculateModifiedAttributes(targetFit=None, type=CalcType.LOCAL)` is the
  recursive driver: resets dependent fits → calculates command fits (`CalcType.COMMAND`, populating
  `commandBonuses`) → applies generic `commandLinks` → `clear()` → for each runTime in order iterates
  character+ship, drones, fighters, boosters, implants, modules (rigs/subsystems first), then mode and
  projected items, calling `item.calculateModifiedAttributes(fit, runTime, …)` → `__runCommandBoosts`
  (warfareBuffID switch) → projection effects → marks `__calculated` → recurses into projected fits
  (`CalcType.PROJECTED`). Structures use a restricted item set.
- `Module.calculateModifiedAttributes` decides which effects run from module state
  (`FittingModuleState`: OFFLINE < ONLINE < ACTIVE < OVERHEATED) and effect type.
- Derived stats (DPS, tank, cap sim `eos/capSim.py`, mining, align, lock time) are lazy properties/methods on
  `Fit` with caches cleared in `Fit.clear()`. Shared value types: `eos/utils/stats.py` (`DmgTypes`, `RRTypes`),
  spool logic `eos/utils/spoolSupport.py`, cycle modelling `eos/utils/cycles.py`.
- Constants/enums: `eos/const.py` (`FittingSlot`, `FittingModuleState`, `FittingHardpoint`, `Operator`,
  `CalcType`, `ImplantLocation`, `SpoolType`…).

## service — application layer

- Each service is a lazy singleton (`class X(Singleton)`, `utils/singleton.py`): `Fit.getInstance()`,
  `Market.getInstance()`, `Character`, `Price`, `Port`, `Esi`, `DamagePattern`, `TargetProfile`, `ImplantSets`,
  `Attribute`, `Ammo`, settings classes. Tests swap one with `with Market.override(fake): ...`; new code should
  prefer constructor arguments over `getInstance()`.
- `service/fit.py::Fit`: `getFit(fitID)` (loads, recalcs projected fits, `fill()`s dummy slots, validates
  states), `recalc(fit)` (`fit.clear()` + `calculateModifiedAttributes()`), `fill`, `switchFit`, `newFit`,
  `copyFit` (deepcopy), `deleteFit` (emits `Fit.fitDeleted`), `checkStates`, `commitChanges` / `commit`.
  Per-fit wx undo stacks (100 deep) live in `gui/fitCommands/undoStacks.py` (`MainFrame.command`).
- `service/market.py`: item/group/market-tree lookups, search (worker thread, callback via `runOnMainThread`),
  ship browser worker, recently used. `service/price.py` + `service/marketSources/*`: price fetching thread.
- Prices: `Item.price` → saveddata `eos/saveddata/price.py::Price` (valid 24h, failed fetches retried after
  4h/15min). `Price.getPrices(items, cb)` queues a fetch on `PriceWorkerThread` (skips still-valid prices);
  `waitforthread=True` only waits for someone else's fetch. Fetch triggers: stats price panes on fit change, and
  the market item list prefetching listed items (`ItemView.update` → `prefetchPrices`, tracking `pricePending`;
  its "Item Price" column never asks for delayed text — the list re-renders that column when the fetch
  callback fires). The fitting-view Price column returns
  `False` for invalid prices → `Display` calls `delayedText()` and shows `getPendingText()` (last known price, or ↻).
- `service/port/`: import/export. `Port.importAuto(text)` sniffs format → `eft.py` (EFT text), `dna.py`,
  `esi.py` (JSON), `xml.py` (EVE XML), `muta.py` (mutated items), `multibuy.py`, `efs.py` (stats JSON),
  `shipstats.py`.
- `service/esi.py`, `esiAccess.py`, `server.py`: EVE SSO (PKCE, local callback server) and ESI fittings/skills.
  Tokens encrypted with `config.cipher`. Login UI is `gui.ssoLogin.runSsoLogin()` (dialog → `Esi.completeLogin`);
  results come back as `Esi.loggedIn/loggedOut` signals, which `MainFrame` turns into `GE.SsoLogin/SsoLogout`.
  Token health: `Esi.refresh()` records `EsiTokenStatus` per character (`isLoginRequiredError`: `invalid_grant` /
  `invalid_token` / undecryptable refresh token → NEEDS_LOGIN, anything else → ERROR) and emits
  `Esi.tokenStatusChanged`; the startup check (`startTokenValidation`) emits `tokenValidationFinished(needLogin)`,
  on which `MainFrame.offerLoginAgain` prompts. Logins: any number of login pages may be pending
  (`Esi._pendingLogins`, state → PKCE verifier) and complete in any order; `handleLogin` matches the logged-in
  character by EVE character ID, then name (renames update the name), renewing it in place (keeps links to pyfa
  characters) or adding it. `gui.ssoLogin.openLoginSession()` = "Log In Characters" window: callback server kept
  running (`startServer(keepRunning=True)`), opens the next login page after each login, ticks characters off;
  paste box when the local server isn't used. Opened from "Manage Characters" (`SsoCharacterMgmt`, which shows a
  Login status column) and from the startup prompt. "Add Character" still uses the single `runSsoLogin()` dialog.
- Skills of ESI characters (`service/character.py`): `fetchCharacterSkills()` (shared by the single
  `UpdateAPIThread` and `BulkSkillRefreshThread`); `refreshSkills(charIDs, callback, progress)` /
  `refreshStaleSkills(maxAgeHours)` skip characters whose login needs renewal and emit `Character.skillsRefreshed`,
  on which `MainFrame.onSkillsRefreshed` recalculates fits flown by them (`Fit.recalcFitsWithCharacters`).
  Last fetch times live in settings `pyfaSkillFetchTimes` (not a DB column, to avoid a saveddata migration
  number colliding with upstream's). Auto refresh: `EsiSettings` `skillAutoRefresh` / `skillAutoRefreshHours`
  (ESI preferences), checked 20 s after startup and hourly; manual: Character menu "Refresh Skills of ESI
  Characters" and "Refresh All Skills" in Manage ESI Characters.
- `service/settings.py`: settings persisted as **pickled dicts** in the save dir (`SettingsProvider`), one class
  per area (`NetworkSettings`, `StatViewSettings`, `ContextMenuSettings`, `EOSSettings`, `GraphSettings`,
  `LocaleSettings`, `ThemeSettings`…). Add new keys to the class's defaults dict.
- `service/conversions/`: item rename/merge maps applied on import and in migrations.
- `service/prefetch.py`: runs saveddata migration, creates built-in damage patterns/characters (All 0/All 5).

## gui

- `gui/mainFrame.py::MainFrame` (singleton via `MainFrame.getInstance()`), `gui/app.py::PyfaApp` (locale).
- Translation: GUI uses `_t = wx.GetTranslation` per module; eos uses an identity `_t` so strings are
  extractable. Catalogs in `locale/` compiled by `scripts/compile_lang.py`. (A bare `_` is **not** defined —
  `builtinViewColumns/misc.py:52` and `droneRegen.py:53` use it and would NameError.)
- **Mutations must go through commands**, never edit fits directly from views:
  - `service/fitOps/calc/**` — `Calc*Command(Command)` (pure-Python `service.fitOps.command.Command`, same
    Do/Undo interface as `wx.Command`): atomic model changes on the eos objects, each with an exact `Undo`.
    They call `sFit.recalc` only when needed and expose `needsGuiRecalc`. Usable without wx (import/export).
  - `gui/fitCommands/gui/**` — `Gui*Command(wx.Command)`: user-level action composed of calc commands via
    `InternalCommandHistory` (= `service.fitOps.CommandHistory`: `submit`, `submitBatch` with rollback,
    `undoAll`), then the unit of work `sFit.commitChanges(fitID, recalc=…, fill=…)` (flush → recalc → fill →
    commit; returns placeholders removed by fill, kept for `restoreRemovedDummies` on Undo) or `Fit.commit()`
    for edits without stat impact, then `wx.PostEvent(mainFrame, GE.FitChanged(fitIDs=…))`. GUI commands never
    touch `eos.db` (import contract). Calling `Undo()` of a calc command directly also needs a flush before
    recalculating (module `.owner` is only set on flush) — `commitChanges` does that.
  - Submit from GUI: `self.mainFrame.command.Submit(cmd.GuiXxxCommand(fitID, …))` (per-fit `wx.CommandProcessor`).
  - `service/fitOps/info.py` (re-exported by `service.fitOps`; old path `gui/fitCommands/helpers.py` is a
    shim): `ModuleInfo`, `DroneInfo`, `FighterInfo`, `ImplantInfo`, … snapshot/restore value objects
    (`fromModule()` / `toModule()`), `restoreCheckedStates`, `activeStateLimit`.
  - Export new GUI commands in `gui/fitCommands/__init__.py`.
- Events: `gui/globalEvents.py` (`FitChanged`, `FitRenamed`, `FitRemoved`, `CharChanged`,
  `TargetProfileChanged`, `GraphOptionChanged`, SSO…). Views bind on `mainFrame` and refresh from services.
- Plugin-style registries (import side-effect + `Cls.register()` at module bottom; order of import in the
  package `__init__` = menu/column order):
  - context menus `gui/builtinContextMenus/` (subclass `ContextMenuSingle/Combined/Unconditional`, implement
    `display(callingWindow, srcContext, …)`, `getText`, `activate`),
  - list columns `gui/builtinViewColumns/` (`ViewColumn`), stats panels `gui/builtinStatsViews/`,
    preference pages `gui/builtinPreferenceViews/`, item-stats tabs `gui/builtinItemStatsViews/`,
    addition panes `gui/builtinAdditionPanes/`, ship/market browser parts.
- Main fitting list: `gui/builtinViews/fittingView.py`; tabs `gui/chrome_tabs.py`; dark mode `gui/utils/dark.py`
  + `config.slotColorMap*`.
- Fittings browser `gui/shipBrowser.py`: "stages" 1 groups / 2 ships / 3 fits / 4 search / 5 recent+import,
  driven by `Stage*Selected` events (`gui/builtinShipBrowser/events.py`), card widgets in `lpane`. Optional tree
  mode (`serviceFittingOptions["shipBrowserTreeView"]`, toolbar toggle) swaps stages 1–3 for
  `builtinShipBrowser/shipTree.py` (group → ship → fit, lazy-populated, rebuilt keeping expansion); search and
  recent still use the cards. Stage events received in tree mode reveal the group/ship in the tree.
- Market item list (`gui/builtinMarketBrowser/itemView.py`) columns: Omega, icon, name, Meta
  (`builtinViewColumns/metaInfo.py`), PG, CPU, Item Price. Header click sorts asc → desc → market order
  (`sortItems`, persisted as `marketSortColumn`/`marketSortAscending` in `MarketPriceSettings`). Columns give
  sort keys via `ViewColumn.getSortValue` (None = last) and opt out with `sortable = False`. Don't call
  `BaseName.getText` for sorting — it consumes `marketShortcut` markers. Sort arrow goes into header text
  (`updateSortIndicator`), not `ShowSortIndicator()`, which wipes header images on MSW.
- Slot filter: selecting empty slot(s)/a rack header of one kind in `FittingView` (`updateMarketSlotFilter`)
  calls `MarketBrowser.setSlotFilter(fitID, slot)`; fitted module selection, fit switch, or the "Show all" bar
  button clears it. Compatibility comes from `Market.getSlotCompatibleItems(fit, slot)` — a once-built index
  (bulk `directEffectRequest` / `directAttributeRequest`) mirroring `Module.fits()` static rules + free
  hardpoints (verified identical to brute-force `fits()`; ignores maxGroupFitted and PG/CPU). Tree hides groups
  not in `slotFilter.groupIDs` (`MarketTree.rebuild` keeps expansion); `ItemView.updateItemStore` filters items.
  Setting `marketSlotFilter` (Market & Prices preferences). Selecting exactly one fitted module while the Market
  page is shown jumps the market to its group (`FittingView.jumpMarketToModule`, base item for mutated; setting
  `marketJumpOnModuleSelect`).
- Import cycle: `service.fit` → `service.esi` → `gui.mainFrame` → … → `service.fit`. Standalone scripts must
  `import gui.mainFrame` before `service.fit` (the app's startup order already does).
- Screenshot gotcha: blitting native controls into a 32-bit `wx.Bitmap` loses ClearType text (alpha 0) — use
  `wx.Bitmap(w, h, 24)`.

## graphs

`graphs/data/base/graph.py::FitGraph` (abstract: `name`, `internalName`, `xDefs`, `yDefs`, `inputs`,
`_getters` mapping (x,y) spec → getter class; plot/point caches keyed by fit+target). Each graph lives in
`graphs/data/<name>/` with `graph.py` (defs + `register()`), `getter.py` (`SmoothPointGetter`/`PointGetter`
subclasses), optional `calc/` and `cache/`. GUI in `graphs/gui/` (matplotlib canvas). Cache cleanup driven by
`GraphCacheCleanupReason` events when fits change.

## Conventions & gotchas

- camelCase methods/attributes (legacy, keep consistent within a file); 4-space indent; 120 cols; logbook
  `pyfalog = Logger(__name__)` with `{}`-style lazy args.
- Catch-all handlers re-raise `(KeyboardInterrupt, SystemExit)` first — keep that pattern if you must catch broadly.
- Background threads hand results to the UI with `runOnMainThread` (services) / `wx.CallAfter` (GUI); threads
  that should stop on exit expose
  `.stop()`. Saveddata writes from threads go through `sd_lock`.
- `fit.modules` is a `HandledModuleList` with empty "dummy" modules in free slots; `fill()`/`clearTail()`
  manage them — positions are indices into this list (commands rely on stable positions).
- After changing a fit outside the command path you must `flush` → `recalc` → `fill` → `commit` and post
  `FitChanged`, or the GUI shows stale stats.
- Mutated (abyssal) items: `MutatedMixin`, `getItemWithBaseItemAttribute` expunges items from the session so
  each mutation gets its own object.
- `eos/effects.py` is huge: grep for `class Effect<ID>` rather than reading it; look up effect IDs/names in
  `eve.db` (`dgmeffects`) or `staticdata/`.
- `_development/` holds old pytest fixtures/helpers (they build their own in-memory engines).
