# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Host fakes of the core's Python API, for an application's tests on
CPython or the MicroPython unix port.

    import fakes
    f = fakes.install()          # nodescale.dm, .nv, .sys, .net, .port, .cli, micropython
    import main                  # the application imports the fakes
    f.sys.advance(1000)          # a settable clock
    f.dm.write(envsns, envsns.SAMPLE_INTERVAL, 30)   # the gateway writes; on_written runs

These are the repository's own test harness, a set of objects a test drives
directly. An application developer outside the repository tests on the SDK's
fakes instead (``sdk/src/nodescale_sdk/fakes/``, behind ``nodescale app
test``), which follow the same stubs.

Each fake follows its stub in ``firmware/python/stubs/nodescale/`` and the core's
behaviour behind it, so a test that passes here does what the node does:

- ``dm`` refuses what the core refuses (an unregistered set, an application
  writing a gateway's ``RW_NV`` setting, a core set it did not take over;
  an ``RW`` command it may reset, as on ``API_VERSION`` 13) and
  keeps the alarm quartet exactly as ``firmware/core/data_model.c`` does
  (``data_model_alarm_set``, ``apply_alarm_ack``). Access comes from the
  data model in ``shared/``, the same one the generated modules come from.
- ``sys`` has a clock the test sets: ``uptime_ms`` from 0, and ``utc()``
  ``None`` until :meth:`FakeSys.set_utc`, as on a node not yet synced; in
  milliseconds since 1970, as ``modnodescale.c``'s ``sys_utc`` and the stub.
- ``nv`` is a dict with the core's size limit.
- ``port`` sends each request to a handler the test gives (a simulated
  header board).

:func:`feature` gives any set's generated module: the framework's, and a
pack's once its data-model fragment is added with :func:`use_fragment`
(``bundle.py`` generates a pack's into a bundle, never into ``python/gen``).
The framework names no pack: a pack's tests add their own fragment, before
anything reads the data model, in their conftest.
"""

import copy
import errno
import os
import sys
import time
import types

HERE = os.path.dirname(os.path.abspath(__file__))
PYTHON = os.path.normpath(os.path.join(HERE, ".."))
REPO = os.path.normpath(os.path.join(PYTHON, "..", ".."))
SHARED = os.path.join(REPO, "shared")
GEN = os.path.join(PYTHON, "gen")

if SHARED not in sys.path:
    sys.path.insert(0, SHARED)
from feature_encoder import PropAccess, PropType  # noqa: E402

ALARM_STATE_NO_ALARM = 0
ALARM_STATE_ALARM = 1
ALARM_STATE_RETURNED_TO_NORMAL = 3

_registry = None


def _model():
    """The data model, as bundle.py generates its modules from."""
    global _registry
    if _registry is None:
        import features_desc
        _registry = features_desc.get_registry()
    return _registry


def _micropython():
    mod = sys.modules.get("micropython")
    if mod is None:
        mod = types.ModuleType("micropython")
        mod.const = lambda x: x
        sys.modules["micropython"] = mod
    _ticks()             # the modules' interval arithmetic imports time's ticks at load
    return mod


def use_fragment(path):
    """Add a pack's data-model fragment (its pack.yaml's ``dataModel.fragment``), so
    :func:`feature` and the dm fake know the pack's sets. Call it before anything reads
    the data model: features_desc refuses a fragment registered after its first use."""
    if SHARED not in sys.path:
        sys.path.insert(0, SHARED)
    import features_desc
    features_desc.register_fragment(features_desc.load_fragment_file(os.path.abspath(path)))


_features = {}


def feature(name):
    """The generated module of feature set ``name`` (``nodescale_features.<name>``),
    from shared/ as ``bundle.py`` generates it. Also put in sys.modules, so
    ``from nodescale_features import <name>`` finds it."""
    if name in _features:
        return _features[name]
    _micropython()
    if os.path.exists(os.path.join(GEN, "nodescale_features", name + ".py")):
        # The committed module, as bundle.py takes it.
        if GEN not in sys.path:
            sys.path.insert(0, GEN)
        import importlib
        _features[name] = importlib.import_module("nodescale_features." + name)
        return _features[name]
    fs = _model().features.get(name)
    if fs is None:
        raise KeyError("no feature set %r in shared/" % name)
    from feature_codegen import FeatureCodegen   # beside features_desc, on the path _model() set
    src = FeatureCodegen(_model()).generate_mpy_module(fs)
    mod = types.ModuleType("nodescale_features." + name)
    exec(compile(src, "<nodescale_features.%s>" % name, "exec"), mod.__dict__)
    if GEN not in sys.path:
        sys.path.insert(0, GEN)
    import nodescale_features as pkg      # the committed package: core sets stay importable
    setattr(pkg, name, mod)
    sys.modules["nodescale_features." + name] = mod
    _features[name] = mod
    return mod


class _Batch:
    def __init__(self, dm):
        self._dm = dm

    def __enter__(self):
        self._dm.batch_depth += 1
        return self

    def __exit__(self, *exc):
        self._dm.batch_depth -= 1


class FakeDm:
    """nodescale.dm. Values are kept per set by property key."""

    # dm.validate's refusals the core makes itself (API 15), app.wrRefused's codes.
    REFUSED_ERROR = 253
    REFUSED_BUSY = 254
    REFUSED_NO_APP = 255
    MAX_GROUPS = 4

    def __init__(self):
        self.registered = {}          # set name -> "new" | "taken"
        self.values = {}              # set name -> {key: value}
        self.callbacks = {}           # set name -> callback
        self.batch_depth = 0
        self.writes = []              # (set name, key, value) the application made
        self.groups = {}              # set name -> [(keys, callback)], dm.validate's groups
        self.refused = {}             # (set name, keys) -> (the candidate last refused, its code)
        self.calls = []               # ("register" | "validate", set name, batch_depth)
        self._refusals = 0            # app.wrRefused's sequence
        self._batch = _Batch(self)

    # -- what the data model says of a set
    @staticmethod
    def _fs(s):
        return _model().features[s.NAME]

    def _prop(self, s, key):
        for p in self._fs(s).properties:
            if p.key == key:
                return p
        raise ValueError("%s has no property %d" % (s.NAME, key))

    def _need(self, s):
        """The set is present: registered by the application, or a core set
        (the core registers its own at boot, so an application reads, say,
        node.lat without registering it; modnodescale_dm.c's set_of())."""
        if s.NAME not in self.registered:
            if not self._is_core(s.NAME):
                raise ValueError("%s is not registered" % s.NAME)
            self.registered[s.NAME] = "core"
            vals = self.values.setdefault(s.NAME, {})
            for p in self._fs(s).properties:
                vals.setdefault(p.key, self._init(s, p))

    def _init(self, s, p):
        """What features.c assigns at boot (the registry's own resolution)."""
        t = int(p.prop_type)
        if t in (8, 9, 10):            # FLOAT_ARRAY, UINT8_ARRAY, UINT64_ARRAY
            return []
        if t == 11:                    # BYTE_STRING
            return b""
        if t == 12:                    # TEXT
            return ""
        try:
            v = _model()._resolve_init(p, self._fs(s))
        except Exception:              # a symbol of the C image (a version, say)
            v = 0.0 if t == 7 else 0
        return bool(v) if t == 0 else v

    # -- the API
    # The sets the core image compiles in (wp2_fg25_app_cmake/CMakeLists.txt,
    # --sets): data_model_register() refuses only these. The core pack's other
    # sets (tagctl) are an application's to register, as lib/tags.py does.
    COMPILED = ("node", "pwr", "thrdnet", "app")

    @staticmethod
    def _is_core(name):
        return name in FakeDm.COMPILED

    def register(self, s, take_over=False):
        if s.SCHEMA is None or self._is_core(s.NAME):
            if not (take_over and s.NAME == "pwr"):
                raise ValueError("%s: the core owns it" % s.NAME)
            how = "taken"
        elif take_over:
            raise ValueError("%s: take_over names a set that is not the core's" % s.NAME)
        elif self.registered.get(s.NAME) in ("new", "same"):
            return "same"
        else:
            how = "new"
        self.calls.append(("register", s.NAME, self.batch_depth))
        self.registered[s.NAME] = how
        vals = self.values.setdefault(s.NAME, {})
        for p in self._fs(s).properties:
            if p.key not in vals:
                vals[p.key] = self._init(s, p)
        return how

    def get(self, s, prop):
        self._need(s)
        self._prop(s, prop)
        return self.values[s.NAME].get(prop)

    def set(self, s, prop, value):
        self._need(s)
        p = self._prop(s, prop)
        if self.registered[s.NAME] not in ("new", "taken"):
            raise ValueError("the core owns %s" % s.NAME)
        # As modnodescale_dm.c (API 13): an RW command may be reset once acted
        # on; only RW_NV configuration is the gateway's alone.
        if p.access & PropAccess.WRITE and p.access & PropAccess.NV:
            raise ValueError("%s.%s is the gateway's to write" % (s.NAME, p.name))
        self.values[s.NAME][prop] = value
        self.writes.append((s.NAME, prop, value))

    def batch(self):
        return self._batch

    def _quartet(self, s):
        keys = {}
        for p in self._fs(s).properties:
            if p.name in ("alarm", "alarms_active", "alarms_rtn", "alarms_ack"):
                keys[p.name] = p.key
        if not all(n in keys for n in ("alarm", "alarms_active", "alarms_rtn")):
            raise ValueError("%s has no alarm quartet" % s.NAME)
        return keys

    def _settle(self, s, k):
        v = self.values[s.NAME]
        v[k["alarm"]] = (ALARM_STATE_ALARM if v[k["alarms_active"]]
                         else ALARM_STATE_RETURNED_TO_NORMAL if v[k["alarms_rtn"]]
                         else ALARM_STATE_NO_ALARM)

    def alarm_set(self, s, alarm_id, active):
        """data_model_alarm_set(): a clear moves the bit to alarms_rtn."""
        self._need(s)
        if not 0 <= alarm_id < 64:
            raise ValueError("alarm id %d out of range" % alarm_id)
        k = self._quartet(s)
        v = self.values[s.NAME]
        for n in ("alarms_active", "alarms_rtn"):
            v[k[n]] = v[k[n]] or 0
        bit = 1 << alarm_id
        if active:
            v[k["alarms_active"]] |= bit
            v[k["alarms_rtn"]] &= ~bit
        elif v[k["alarms_active"]] & bit:
            v[k["alarms_active"]] &= ~bit
            v[k["alarms_rtn"]] |= bit
        self._settle(s, k)

    def on_written(self, s, callback):
        self._need(s)
        if callback is not None and not callable(callback):
            raise TypeError("callback must be callable or None")
        if callback is None:
            self.callbacks.pop(s.NAME, None)
        else:
            self.callbacks[s.NAME] = callback

    def validate(self, s, callback, props=None):
        """dm.validate (API 15): a group of RW_NV scalars the application
        approves as a whole before a gateway write to it takes effect."""
        self._need(s)
        if self._is_core(s.NAME) or self.registered[s.NAME] == "core":
            raise ValueError("%s: the core owns it" % s.NAME)
        if callback is not None and not callable(callback):
            raise TypeError("callback must be callable or None")
        scalars = [p.key for p in self._fs(s).properties
                   if p.access & PropAccess.WRITE and p.access & PropAccess.NV and p.prop_type < PropType.FLOAT_ARRAY]
        keys = tuple(scalars if props is None else props)
        if not keys:
            raise ValueError("%s: an empty group" % s.NAME)
        for k in keys:
            self._prop(s, k)
            if k not in scalars:
                raise ValueError("%s: property %d is not an RW_NV scalar" % (s.NAME, k))
        self.calls.append(("validate", s.NAME, self.batch_depth))
        mine = self.groups.setdefault(s.NAME, [])
        same = [g for g in mine if set(g[0]) == set(keys)]
        if callback is None:
            if not same:
                raise ValueError("%s: no such group" % s.NAME)
            mine.remove(same[0])
        elif same:
            mine[mine.index(same[0])] = (same[0][0], callback)
        else:
            for other, _ in mine:
                if set(other) & set(keys):
                    raise ValueError("%s: a property is in another group" % s.NAME)
            if sum(len(g) for g in self.groups.values()) >= self.MAX_GROUPS:
                raise ValueError("4 groups already exist")
            mine.append((keys, callback))
        self.refused.pop((s.NAME, same[0][0] if same else keys), None)

    def _refuse(self, s, code):
        """app.wrRefused: the set's key, the code, a sequence number."""
        self._refusals = (self._refusals + 1) & 0xFFFF
        app = feature("app")
        self._need(app)
        self.values["app"][app.WR_REFUSED] = s.KEY << 24 | code << 16 | self._refusals

    # -- the test's side: the gateway (or the console's `dm`) writes
    def write(self, s, prop, value):
        """A gateway write of one property: see write_many()."""
        return self.write_many(s, {prop: value})

    def write_many(self, s, values):
        """One gateway poll's writes to a set ({key: value}): only
        gateway-written properties; alarms_ack is applied as the core applies
        it. A write touching a validated group is held aside and the group's
        callback asked (candidate, current); accepted, the group applies whole;
        refused, it keeps its values, app.wrRefused records it, and the same
        candidate is refused again without asking. Writes outside every
        group apply at once. Then the set's on_written callback runs, unless
        everything written was refused. Returns the last refusal's code, or
        None."""
        self._need(s)
        for prop in values:
            p = self._prop(s, prop)
            if not p.access & PropAccess.WRITE:
                raise ValueError("%s.%s is not gateway-written" % (s.NAME, p.name))
        cur = self.values[s.NAME]
        plain = dict(values)
        applied = False
        code = None
        for keys, check in self.groups.get(s.NAME, []):
            touched = [k for k in keys if k in values]
            if not touched:
                continue
            for k in touched:
                del plain[k]
            current = {k: cur[k] for k in keys}
            candidate = dict(current)
            candidate.update((k, values[k]) for k in touched)
            if candidate == current:
                applied = True                      # leaves the group as it is: no question
                continue
            was = self.refused.get((s.NAME, keys))
            if was is not None and was[0] == candidate:
                code = was[1]                       # remembered: refused again, not asked
                continue
            try:
                verdict = check(dict(candidate), dict(current))
                if verdict is not None and not (isinstance(verdict, int) and 1 <= verdict <= 239):
                    verdict = self.REFUSED_ERROR
            except Exception:
                verdict = self.REFUSED_ERROR
            if verdict is None:
                cur.update(candidate)
                self.refused.pop((s.NAME, keys), None)
                applied = True
            else:
                self.refused[(s.NAME, keys)] = (candidate, verdict)
                self._refuse(s, verdict)
                code = verdict
        for prop, value in plain.items():
            p = self._prop(s, prop)
            cur[prop] = value
            applied = True
            if p.name == "alarms_ack" and value:
                k = self._quartet(s)
                cur[k["alarms_rtn"]] = (cur[k["alarms_rtn"]] or 0) & ~value
                cur[prop] = 0
                self._settle(s, k)
        cb = self.callbacks.get(s.NAME)
        if applied and cb is not None:
            cb(s)
        return code

    def nv_props(self, s):
        """The keys of the set's RW_NV properties (the firmware never writes
        them: the gateway's configuration, TheoryOfOps.md 5.5)."""
        return [p.key for p in self._fs(s).properties if p.access & PropAccess.NV]


class FakeNv:
    """nodescale.nv: a dict, with the core's limits."""

    KEYS = 256
    MAX_SIZE = 254

    def __init__(self):
        self.store = {}
        # A trial of another pack's application: its records are kept apart,
        # from an empty store, until the trial passes (nv_stage.c).
        self.staged = None

    def foreign_trial(self):
        self.staged = {}

    def trial_passed(self):
        """The old pack's records go and the trial's move in."""
        self.store, self.staged = self.staged, None

    def trial_failed(self):
        self.staged = None

    def _records(self):
        return self.store if self.staged is None else self.staged

    def get(self, key):
        if not 0 <= key < self.KEYS:
            raise ValueError("nv key %d out of range" % key)
        v = self._records().get(key)
        return None if v is None else bytes(v)

    def put(self, key, value):
        if not 0 <= key < self.KEYS:
            raise ValueError("nv key %d out of range" % key)
        if not isinstance(value, (bytes, bytearray, memoryview)):
            raise TypeError("nv value must be bytes-like")
        if not 0 < len(value) <= self.MAX_SIZE:
            raise ValueError("nv value of %d bytes: 1 to %d" % (len(value), self.MAX_SIZE))
        self._records()[key] = bytes(value)

    def delete(self, key):
        self._records().pop(key, None)

    def keys(self):
        return sorted(self.store)


class FullNv:
    """Any of the tests' nodescale.nv stores, made to fill. While ``full``, a
    put() that would change a record, and a delete() of one that exists,
    raise OSError(EIO) and write nothing, as the core's nodescale.nv does on a
    full store or near another pack's trial reserve (modnodescale_nv.c); a put()
    of the value a key already holds, and a delete() of a key with none, go
    through as they do there. ``refused`` counts the writes refused."""

    def __init__(self, store, full=True):
        self.inner = store
        self.full = full
        self.refused = 0

    def get(self, key):
        return self.inner.get(key)

    def put(self, key, value):
        if self.full and self.inner.get(key) != bytes(value):
            self.refused += 1
            raise OSError(errno.EIO, "EIO")
        self.inner.put(key, value)

    def delete(self, key):
        if self.full and self.inner.get(key) is not None:
            self.refused += 1
            raise OSError(errno.EIO, "EIO")
        self.inner.delete(key)


class AppRestart(BaseException):
    """What FakeSys.restart_app() raises: the VM would start the app again."""


class FakeSys:
    """nodescale.sys with a clock the test drives."""

    DEBUG, INFO, WARNING, ERROR, CRITICAL = 10, 20, 30, 40, 50

    def __init__(self):
        self.now_ms = 0
        self._utc_base = None         # utc at uptime 0, once synced
        self.logs = []                # (level, text)
        self.is_ready = False
        self.cause = "power_on"
        self.version = {"core": "test", "app": "test"}
        self.uid = b"\x00\x01\x02\x03\x04\x05\x06\x07"

    # the test's side
    def advance(self, ms):
        self.now_ms += int(ms)

    def set_utc(self, utc_ms):
        """The core's UTC synced to utc_ms (milliseconds since 1970) now;
        None unsyncs it."""
        self._utc_base = None if utc_ms is None else int(utc_ms) - self.now_ms

    # the API
    def ready(self):
        self.is_ready = True

    def uptime_ms(self):
        return self.now_ms

    def utc(self):
        if self._utc_base is None:
            return None
        return self._utc_base + self.now_ms      # ms, as the core's sys.utc()

    def utc_s(self):
        """Seconds since 2026-01-01 UTC, as the core's sys.utc_s()."""
        u = self.utc()
        return None if u is None else u // 1000 - UTC_EPOCH_S

    def reset_cause(self):
        return self.cause

    def versions(self):
        return dict(self.version)

    def unique_id(self):
        return self.uid

    def restart_app(self):
        raise AppRestart()

    def log(self, level, fmt, *args):
        self.logs.append((level, fmt % args if args else fmt))


class FakeNet:
    """nodescale.net: the test sets the state and fires the change callback, and
    says when the gateway was heard (advertised(), requested()); the status
    word and both contact clocks age on ``clock`` (FakeSys's uptime), as the
    core's do (modnodescale_net.c: gateway_status(out) None until an advertisement
    since boot, each contact clock counting from boot until first heard,
    both filling the caller's list of 2)."""

    def __init__(self, clock=lambda: 0):
        self._state = "down"
        self._kind = "wisun"
        self._registered = False
        self._cb = None
        self._clock = clock
        self._word = None             # the last advertisement's status word
        self._adv_ms = 0              # when the last advertisement arrived (boot until one does)
        self._req_ms = 0              # when the last request arrived

    # The core's readers fill a list of 2 the caller keeps (API 16), each age
    # held at the small-int cap, 2**30 - 1 ms (modnodescale_net.c).
    _AGE_CAP = (1 << 30) - 1

    @staticmethod
    def _fill(out, a, b):
        if len(out) != 2:
            raise ValueError("requested length 2 but object has length %d" % len(out))
        out[0], out[1] = a, b
        return out

    def gateway_status(self, out):
        if self._word is None:
            return None
        return self._fill(out, self._word, min(self._clock() - self._adv_ms, self._AGE_CAP))

    def contact(self, out):
        now = self._clock()
        return self._fill(out, min(now - self._adv_ms, self._AGE_CAP),
                          min(now - self._req_ms, self._AGE_CAP))

    def advertised(self, word=0):
        """An advertisement arrived now, carrying the status word."""
        self._word = word
        self._adv_ms = self._clock()

    def requested(self):
        """A gateway request (a poll or a command) arrived now."""
        self._req_ms = self._clock()

    def state(self):
        return self._state

    def kind(self):
        return self._kind

    def registered(self):
        return self._registered

    def on_change(self, callback):
        self._cb = callback

    # the test's side
    def change(self, state=None, registered=None):
        if state is not None:
            self._state = state
        if registered is not None:
            self._registered = registered
        if self._cb is not None:
            self._cb(self._state, self._registered)


def _fill(slot, v):
    if isinstance(v, (list, tuple)) and type(slot) is list and len(slot) == len(v):
        for i, x in enumerate(v):
            slot[i] = _fill(slot[i], x)
        return slot
    if isinstance(v, (bytes, bytearray)):
        if type(slot) is bytearray and len(slot) == len(v):
            slot[:] = v
            return slot
        return bytearray(v)
    # A new object, as the C decodes one: never the handler's own, which a
    # later fill would then write into.
    return copy.deepcopy(v)


class FakePort:
    """nodescale.port: each call goes to handler(name, args) -> reply list, which
    raises OSError as the port does when the far side does not answer."""

    def __init__(self, handler=None):
        self.handler = handler
        self.is_open = False
        self.calls = []
        self._cb = None

    def open(self, baud=921600):
        self.is_open = True

    def close(self):
        self.is_open = False

    def call(self, name, args=(), timeout_ms=1000):
        self.calls.append((name, list(args)))
        if self.handler is None:
            raise OSError("the port is not open, or the coprocessor is not answering")
        return self.handler(name, list(args))

    def call_into(self, out, name, args=(), timeout_ms=1000):
        """call(), the results decoded into out in place as
        modnodescale_port.c's fill() does: a list of a result's length item by
        item, a bytearray of its length; anything else replaced, a byte
        string as a bytearray."""
        results = self.call(name, args, timeout_ms)
        if len(out) != len(results):
            raise ValueError("out: not an item a result")
        for i, v in enumerate(results):
            out[i] = _fill(out[i], v)
        return out

    def on_event(self, callback):
        self._cb = callback

    # the test's side
    def event(self, name, args):
        if self._cb is not None:
            self._cb(name, args)


class FakeCli:
    def __init__(self):
        self.commands = {}

    def register(self, name, handler, help=""):
        self.commands[name] = handler

    def run(self, line):
        name, _, rest = line.partition(" ")
        return self.commands[name](rest)


TICKS_PERIOD = 1 << 30       # MicroPython's ticks period (py/mphal.h's MICROPY_PY_TIME_TICKS_PERIOD)
UTC_EPOCH_S = 1767225600     # nodescale.sys.utc_s()'s zero, 2026-01-01 UTC (modnodescale.c)


def ticks_add(t, d):
    """time.ticks_add as the node computes it: modulo the period."""
    return (t + d) & (TICKS_PERIOD - 1)


def ticks_diff(a, b):
    """time.ticks_diff as the node computes it: signed, in [-period/2, period/2)."""
    half = TICKS_PERIOD >> 1
    return ((a - b + half) & (TICKS_PERIOD - 1)) - half


def _ticks():
    """MicroPython's ticks functions on CPython, faithful to the wrap, so a
    test that crosses it finds what the node would."""
    if not hasattr(time, "ticks_ms"):
        time.ticks_ms = lambda: int(time.monotonic() * 1000) & (TICKS_PERIOD - 1)
        time.ticks_diff = ticks_diff
        time.ticks_add = ticks_add
        time.sleep_ms = lambda ms: None


def _micropython_time():
    """MicroPython's time and asyncio names on CPython."""
    _ticks()
    import asyncio
    if not hasattr(asyncio, "sleep_ms"):
        asyncio.sleep_ms = lambda ms: asyncio.sleep(ms / 1000.0)
    if not hasattr(asyncio, "ThreadSafeFlag"):
        asyncio.ThreadSafeFlag = _ThreadSafeFlag


class _ThreadSafeFlag:
    """MicroPython's asyncio.ThreadSafeFlag: set() from anywhere, and wait()
    returns once it is set, clearing it."""

    def __init__(self):
        self._set = False

    def set(self):
        self._set = True

    def clear(self):
        self._set = False

    async def wait(self):
        import asyncio
        while not self._set:
            await asyncio.sleep(0.01)
        self._set = False


def install(port_handler=None):
    """Fresh fakes in sys.modules as ``nodescale`` and its modules, with
    MicroPython's names on CPython. Returns the ``nodescale`` namespace, whose
    attributes are the fakes (``f.dm``, ``f.sys``, ...)."""
    _micropython()
    _micropython_time()
    if GEN not in sys.path:
        sys.path.insert(0, GEN)
    nodescale = types.ModuleType("nodescale")
    nodescale.__path__ = []
    nodescale.dm = FakeDm()
    nodescale.nv = FakeNv()
    nodescale.sys = FakeSys()
    nodescale.net = FakeNet(nodescale.sys.uptime_ms)
    nodescale.port = FakePort(port_handler)
    nodescale.cli = FakeCli()
    sys.modules["nodescale"] = nodescale
    for name in ("dm", "nv", "sys", "net", "port", "cli"):
        sys.modules["nodescale." + name] = getattr(nodescale, name)
    return nodescale
