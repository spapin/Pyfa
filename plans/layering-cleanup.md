# Plan: fix leaky abstractions / layering

Status: phases 0-6 done (2026-11-29); phase 6 continues opportunistically. Work happens on `Joepopo-Edit`; each phase is a self-contained, shippable PR.

| Phase | State |
|---|---|
| 0 Safety net | done: 9 golden stat scenarios, 15 fit-op round-trip tests, 5 import contracts (33 allowlisted violations), CI `checks.yml` |
| 1 Pure helpers | done: `utils.round`, `utils.numberFormatter` (shims left), `utils.i18n` hook (wx translator installed by `gui/__init__`), graph EHP mode passed in by graph window; allowlist 33 → 22 |
| 2 Fit ops out of GUI | done: 59 operations + info objects moved to `service/fitOps` on a pure `Command`/`CommandHistory`; `makeRoom()` takes a snapshot callback (eos no longer imports gui); `gui/fitCommands/helpers.py` shim; allowlist 22 → 13. Fixed EFS export crashes found by new tests |
| 3 Unit of work | done: `Fit.commitChanges()` / `Fit.commit()` replace 166 flush/recalc/fill/commit blocks in 83 GUI commands (scripted, every block matched one of 3 shapes); new contract: GUI commands don't import `eos.db`; unused `DeferRecalc` removed. FitChanged posting stays in GUI commands (GUI → GUI is fine); a service-level signal comes with phase 4's event hook |
| 4 Services ↛ GUI | done: `utils.events` (`Signal`, `runOnMainThread`; wx plugged in by `gui/__init__`), ESI login UI moved to `gui.ssoLogin.runSsoLogin`, ESI/fit services emit signals, undo stacks in `gui/fitCommands/undoStacks.py`, language list provided by GUI. Services import no gui/wx, import cycle gone; allowlist 13 → 2 |
| 5 Bootstrap/config | done: slot colours → `gui/utils/slotColors.py` (config.py has no wx), `eos.db.init()` (import has no side effects; sessions bound on init, idempotent), `eos.config.configure()`, migration gets backup paths passed in; allowlist 2 → 1 (permanent). Engine + services + tests run without wx (subprocess tests), CI dropped wx/xvfb. Verified real startup incl. stale-DB rebuild on a copy of the tree |
| 6 Singletons | mechanism done: `utils.singleton.Singleton` (`getInstance`, `override()` for tests, `resetInstance`); all 25 service singletons converted (EOSSettings' nested class left as is). Remaining: GUI singletons, and moving call sites to constructor injection when touched |

## Target layering

```
gui        wx views, dialogs, wx.Command "Gui*" commands, per-fit undo stacks, theme colors
  ↓
graphs     graphs/gui (wx)  →  graphs/data (pure: no wx, no gui)
  ↓
service    application logic: fit operations (+ undo-able ops), import/export, ESI, prices, settings
  ↓          no gui imports; no wx except through one UI-dispatch hook
eos        engine + models + persistence: no service / gui / wx / root config
  ↓
utils      pure helpers (formatting, i18n shim, events)
```

Rule of thumb: a module may import only from its own layer or below. Upward communication goes through
callbacks / events that the upper layer subscribes to.

## What leaks today (measured)

| # | Leak | Evidence | Why it hurts |
|---|------|----------|--------------|
| L1 | **Domain fit operations live in the GUI.** 59 `Calc*Command` classes in `gui/fitCommands/calc` are pure model edits with undo, but subclass `wx.Command` and sit under `gui/`. Their value objects (`ModuleInfo`, `DroneInfo`, `ImplantInfo`, `BoosterInfo`…, `activeStateLimit`) are in `gui/fitCommands/helpers.py`. | `service/port/efs.py` imports 3 calc commands; `service/port/{dna,eft,esi,xml}.py` import `activeStateLimit`; `eos/effectHandlerHelpers.py` imports `ModuleInfo/ImplantInfo/BoosterInfo` (eos → gui!). 168 files use `InternalCommandHistory` (a `wx.CommandProcessor`). | Can't import/export fits or test fit editing without wx; engine depends on GUI package. |
| L2 | **Unit of work duplicated in GUI commands.** Each `Gui*Command` does `eos.db.flush() → sFit.recalc() → sFit.fill() → eos.db.commit() → wx.PostEvent(FitChanged)`. | 74 of 83 GUI command files repeat it; 94 `gui/fitCommands` files touch `eos.db` directly; `DeferRecalc` batches by monkeypatching `Fit.recalc`. | Persistence/recalc rules scattered in ~90 places; easy to forget a step (stale stats, uncommitted data). |
| L3 | **Services drive the UI.** `service/esi.py` imports `gui.mainFrame`, `gui.ssoLogin`, `gui.globalEvents`, `gui.esiFittings`; shows `wx.MessageDialog`; posts wx events. Services call `wx.CallAfter` (10×, in character/esi/market/price/update). `service/fit.py` owns per-fit `wx.CommandProcessor` undo stacks. | Import cycle `service.fit → service.character → service.esi → gui.mainFrame → … → service.fit` — standalone scripts must import `gui.mainFrame` first. | Services unusable headless; cycles make import order load-bearing. |
| L4 | **Calculation reads GUI state.** `graphs/data/fitShieldRegen/graph.py` reads `MainFrame.getInstance().statsPane…showEffective`. 8 `graphs/data` modules import wx for `_t`. `service/port/shipstats.py` imports `gui.utils.numberFormatter` (which is pure). | | Graph data can't be computed or tested without a live main window. |
| L5 | **Global/implicit configuration.** `config.py` imports `wx` (slot colours) and `eos.const`; `eos.db` creates engines and runs SQL **at import time** from `eos.config` globals set by `config.defPaths()`; `eos.config.settings` is a dict injected from `service.settings`; `eos/db/migration.py` imports root `config`; `eos/modifiedAttributeDict.py` imports DB queries. 11 modules outside `eos/db` import sessions directly. | | Import order is part of the API; tests build their own engines by copy-paste (`_development/helpers.py`). |
| L6 | **Singletons everywhere.** 28 `getInstance()` classes, ~1000 call sites (gui 948, service 69, graphs 28). | | Hidden dependencies; can't substitute fakes in tests. |

## Phases

Order = payoff ÷ risk. Phase 0 is a prerequisite for everything else.

### Phase 0 — Safety net (small)
1. Add `pytest` and `import-linter` to the `dev` dependency group.
2. Golden-value tests for the engine: ~10 reference fits (frigate, T3C, capital, structure, with
   projected/command fits) asserting EHP, DPS/volley, cap stability, speed, lock range. Generated once from
   current master, stored as JSON.
3. Fit-operation tests driving the current calc commands (add/remove/swap/replace module, charges, drones,
   implants with slot replacement, projected system effects) including `Undo`.
4. `import-linter` contracts (`.importlinter`) encoding the target layering, with every **current** violation
   listed under `ignore_imports`. The list is the burn-down chart: each phase deletes entries, never adds.
5. CI job: `ruff` (changed files) + `pytest` + `lint-imports`, headless (`xvfb-run` on Linux only where wx is needed).

**Done when:** CI green; contracts pass with the allowlist.

### Phase 1 — Pure helpers down to `utils` (small, low risk) — fixes part of L4
1. Move `gui/utils/numberFormatter.py` → `utils/numberFormatter.py`; leave a re-export shim in `gui/utils`.
2. Add `utils/i18n.py`: `_t(text)` that calls `wx.GetTranslation` when wx is importable/initialised, identity
   otherwise (eos already uses an identity `_t`). Replace `_t = wx.GetTranslation` in the 16 service/graphs modules.
3. `fitShieldRegen`: GUI passes `isEffective` (graph frame already knows the stats pane setting) instead of the
   graph reaching into `MainFrame`.

**Done when:** `graphs.data` and `service.port.shipstats` have no gui/wx imports; allowlist shrinks.

### Phase 2 — Move fit operations out of the GUI (medium) — fixes L1
1. New package `service/fitOps/`:
   - `command.py`: pure-Python `Command` (Do/Undo, same interface as `wx.Command`) and `CommandHistory`
     (submit / submitBatch with rollback / undoAll) replacing `InternalCommandHistory`. Behaviour must match
     `wx.CommandProcessor` for the subset we use (Phase 0 tests guard this).
   - `info.py`: `ModuleInfo`, `DroneInfo`, `FighterInfo`, `ImplantInfo`, `BoosterInfo`, `CargoInfo`,
     `activeStateLimit`, `restoreCheckedStates`, `restoreRemovedDummies`… moved from `gui/fitCommands/helpers.py`.
   - `calc/…`: the 59 calc commands, re-based on the pure `Command`. Mechanical move, keep class names.
2. `gui/fitCommands/helpers.py` and `gui/fitCommands/calc/__init__` become re-export shims (one release), so
   GUI commands and third-party patches keep working.
3. `eos/effectHandlerHelpers.py` `makeRoom()` returns `(position, removedObject)` instead of building `*Info`;
   the three calling calc commands convert with `*Info.fromX()`. Removes eos → gui.
4. `service/port/*` import from `service.fitOps`.

**Done when:** no `gui` import in `eos/` or `service/port/`; calc ops testable without wx.

### Phase 3 — One unit of work for fit changes (medium) — fixes L2
1. `service.fit.Fit.applyChanges(fitIDs, recalc=True)` (or `with sFit.change(*fitIDs):`) = flush → recalc →
   fill → commit, returning what is needed for undo (e.g. removed dummies). Nested `change()` blocks batch into
   one recalc, replacing the `DeferRecalc` monkeypatch.
2. Fit-change notification: service emits `fitsChanged(fitIDs, action, typeID)` via the Phase 4 event hook;
   GUI translates to `GE.FitChanged`.
3. Rewrite the 74 GUI commands to: build calc command(s) → `history.submit` → `sFit.applyChanges(...)`.
   Do it per folder (module, drone, fighter, …), each step covered by Phase 0 tests.

**Done when:** `gui/fitCommands/gui` no longer touches `eos.db`; `DeferRecalc` removed.

### Phase 4 — Services stop calling into the GUI (medium) — fixes L3, removes the import cycle
1. `utils/events.py`: tiny observer (`Signal.connect/emit`) plus a `uiDispatch(fn, *args)` hook, defaulting to
   direct call; GUI installs `wx.CallAfter` at startup. Replace the 10 `wx.CallAfter` calls in services.
2. ESI: move the login dialog flow (`SsoLogin` dialog, error `MessageDialog`, `ESIExceptionHandler`) to
   `gui/`. Service exposes `startLogin()`, `completeLogin(payload)`, raises typed errors, and emits
   `ssoLogin` / `ssoLogout` signals that `mainFrame` turns into `GE.SsoLogin/SsoLogout`.
3. Per-fit undo stacks (`Fit.getCommandProcessor`) move to `MainFrame` (they hold GUI commands).
4. `service/settings.py` locale helpers that need `wx.Translations` move to `gui/` (or take the translations
   object as an argument).

**Done when:** no `gui` imports and only `prereqsCheck` uses wx in `service/`; `import service.fit` works in a
plain Python shell.

### Phase 5 — Explicit engine/bootstrap configuration (larger, riskier) — fixes L5
1. Split `config.py`: GUI-only parts (slot colour maps, `errColor`) → `gui/utils/colors.py`. `config.py` keeps
   paths, version, logging; drops `wx` and `eos.const` imports.
2. `eos.db.init(gamedataUrl, saveddataUrl, debug=False)` creates engines/sessions; module import does nothing.
   Accessors (`get_saveddata_session()` like the existing gamedata one) replace module-level
   `saveddata_session` imports in the 11 outside modules. `pyfa.py`, `db_update.py`, scripts and tests call
   `init()` explicitly; delete the copy-pasted engine setup in `_development/helpers.py`.
3. `eos.configure(settings=…, lang=…)` replaces poking `eos.config.settings` from `config.defPaths()`.
4. `eos/db/migration.py` gets the backup path as an argument instead of importing root `config`.
5. `ModifiedAttributeDict`: attribute-info lookup injected (set by `eos.db.init`) instead of a module import —
   optional, only if it unblocks pure engine tests.

**Done when:** importing any `eos` module has no side effects; tests use in-memory DBs via `init()`.

### Phase 6 — Tame singletons (ongoing, opportunistic) — L6
No big bang. `getInstance()` stays as the accessor but resolves through a small registry
(`service/registry.py`) that tests can override (`registry.override(Market, fake)`); new code takes
dependencies as constructor arguments. Convert classes when touched by other phases.

## Sequencing & effort (rough)

| Phase | Size | Depends on | Risk |
|---|---|---|---|
| 0 Safety net | 2–3 days | — | low |
| 1 Pure helpers | ½ day | 0 | low |
| 2 Fit ops out of GUI | 2–3 days (mostly mechanical) | 0 | medium: undo semantics |
| 3 Unit of work | 3–4 days | 2 | medium: missed recalc/commit |
| 4 Services ↛ GUI | 2 days | 1 | medium: ESI login flow (manual test needed) |
| 5 Bootstrap/config | 2–3 days | 4 | high: import-order assumptions, packaging (PyInstaller, AppImage) |
| 6 Singletons | ongoing | 0 | low |

## Ground rules while doing this
- Behaviour-preserving refactors only; feature work stays separate.
- Every move leaves a re-export shim for one release, so upstream merges stay manageable (we track
  `pyfa-org/Pyfa` on `master` and merge into `Joepopo-Edit`). Big mechanical moves (Phase 2) cause merge
  conflicts with upstream changes to the same files, so time them right after syncing `master`.
- The import-linter allowlist only shrinks.
- Manual smoke check per phase: launch app, add/remove/undo modules, import EFT, open graphs, ESI login (phase 4).

## Out of scope (tracked separately)
Settings pickle → JSON; `eos/effects.py` size/startup cost; god-files (`Fit`, `Module`, `chrome_tabs`); bare
`except:`; `utils/stopwatch.py` unimportable (`time.clock`); pre-existing NameErrors (`_` in `builtinViewColumns/misc.py`, `droneRegen.py`).
