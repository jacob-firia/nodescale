# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The safe hold (AppPartitions.md 10.4): the installer writes a bundle's
hold/ to /apps/hold once its trial passes, and _boot.py runs it from RAM when
no application can run or when the core asks (a crash loop).

_boot.py itself runs here, under CPython, on test_app_area.py's simulated node
(its slot and LittleFS), with the ROMFS images mounted over the file system as
the node's VFS does. What MicroPython does differently is for a node on the
bench to show.

    python3 -m pytest -q firmware/python/tests/test_safe_hold.py
"""

import binascii
import builtins
import io
import json
import os
import sys
import types

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from test_app_area import DATA, FILES, MODULES, V2, PowerCut, bundle, node, parse  # noqa: E402,F401

BOOT = os.path.join(MODULES, "_boot.py")

HOLD = {
    "hold/main.py": b"import app_main\n",
    "hold/app_main.mpy": b"H1" * 900,
    "hold/devsock.mpy": b"S" * 700,
    "hold/nodescale_features/devctl.mpy": b"T" * 300,
}
HOLD2 = dict(HOLD, **{"hold/app_main.mpy": b"H2" * 950})
HOLD3 = dict(HOLD, **{"hold/app_main.mpy": b"H3" * 980})


class View:
    """The VFS as _boot.py sees it: LittleFS, with each ROMFS image mounted
    over it read-only (/apps/app, /apps/prev)."""

    def __init__(self, n):
        self.n = n
        self.cwd = "/"

    def _mount(self, path):
        for m, tree in self.n.slot.mounts.items():
            if path == m or path.startswith(m + "/"):
                return tree, path[len(m) + 1:]
        return None, None

    def stat(self, path):
        tree, rel = self._mount(path)
        if tree is None:
            return self.n.fs.stat(path)
        if rel == "" or any(p.startswith(rel + "/") for p in tree):
            return (0x4000,)
        if rel in tree:
            return (0x8000,)
        raise OSError(2, "ENOENT")

    def chdir(self, path):
        self.cwd = path

    def open(self, path, mode="r"):
        tree, rel = self._mount(path)
        if tree is None:
            return Opener(self.n.fs)(path, mode)
        if "w" in mode or rel not in tree:
            raise OSError(2, "ENOENT")
        return io.BytesIO(tree[rel]) if "b" in mode else io.StringIO(tree[rel].decode())

    def __getattr__(self, name):
        return getattr(self.n.fs, name)


class Opener:
    """test_app_area's open() on Files, with readinto for _check's CRC loop."""

    def __init__(self, fs):
        self.fs = fs

    def __call__(self, path, mode="r"):
        if "r" in mode:
            if path not in self.fs.files:
                raise OSError(2, "ENOENT")
            data = self.fs.files[path]
            if "b" in mode:
                return io.BytesIO(data if isinstance(data, bytes) else data.encode())
            return io.StringIO(data if isinstance(data, str) else data.decode())
        from test_app_area import Opener as Writer
        return Writer(self.fs)(path, mode)


class Bundle:
    """nodescale._bundle as _boot.py calls it."""

    DAMAGED = 13
    INCOMPATIBLE = 5

    def __init__(self, trial=False, hold=False, api=15):
        self._trial, self._hold, self.api = trial, hold, api
        self.ran = None
        self.lost_ = []

    def pending(self):
        return False

    def trial(self):
        return self._trial

    def rollback(self):
        return False

    def hold(self):
        return self._hold

    def incompatible(self, api, mpy, core):
        return "needs nodescale API %d; this core has %d" % (api, self.api) if api > self.api else None

    def lost(self, err, why, app, version):
        self.lost_.append((err, why))

    def previous(self, app, version):
        pass

    def running(self, *args):
        self.ran = args


def run_boot(n, monkeypatch, pending=None, **kw):
    """Run _boot.py on the node after a reset, with @p pending (files,
    version) a bundle waiting for it to install. Returns (_bundle, sys.path,
    cwd, printed lines)."""
    n.slot.reboot()
    view = View(n)
    b = Bundle(**kw)
    if pending:
        staged, b.outcome = bundle(*pending)
        b.pending = lambda: True
        b.info, b.read, b.installed = staged.info, staged.read, staged.installed
    nodescale = types.ModuleType("nodescale")
    nodescale._bundle = b
    fake_sys = types.SimpleNamespace(path=[], modules={})
    flash = types.SimpleNamespace(
        Flash=lambda: None, format_reason=lambda: None, blank=lambda: False,
        formatted=lambda why: None, running=n.slot.running, area=n.slot.area,
        done=n.slot.done, place=n.slot.place, fits=n.slot.fits, restore=n.slot.restore, drop=n.slot.drop)
    def rom(mem):
        # A half-written image: the parse's own error, as OSError (_boot.py
        # catches that at the mount; a node's would fail at a later read).
        try:
            return n.slot.VfsRom(mem)
        except (IndexError, KeyError, ValueError):
            raise OSError(22, "EINVAL")

    vfs = types.SimpleNamespace(VfsLfs2=lambda *a, **k: "lfs", mount=n.slot.mount, umount=n.slot.umount,
                                VfsRom=rom, rom_ioctl=n.slot.rom_ioctl)
    printed = []

    def importer(name, globals=None, locals=None, fromlist=(), level=0):
        if name == "os":
            return view
        if name == "sys":
            return fake_sys
        if name == "vfs":
            return vfs
        if name == "_flashbdev":
            return flash
        if name == "nodescale":
            return nodescale
        if name == "_profile":
            # The build's frozen profile: a development build, as these nodes run.
            fake_sys.modules[name] = types.SimpleNamespace(SECURE=False)
            return fake_sys.modules[name]
        if name == "_paths":
            import _paths
            fake_sys.modules[name] = _paths
            return _paths
        if name == "_install":
            sys.modules.pop("_install", None)
            monkeypatch.setitem(sys.modules, "nodescale", nodescale)
            monkeypatch.setitem(sys.modules, "vfs", vfs)
            monkeypatch.setitem(sys.modules, "_flashbdev", flash)
            import _install
            _install.os, _install.vfs, _install._flashbdev, _install._bundle = n.fs, vfs, flash, b
            _install.open = Opener(n.fs)
            fake_sys.modules["_install"] = _install
            return _install
        return __import__(name, globals, locals, fromlist, level)

    bi = dict(vars(builtins), __import__=importer, open=view.open,
              print=lambda *a: printed.append(" ".join(str(x) for x in a)))
    with open(BOOT) as f:
        code = compile(f.read(), BOOT, "exec")
    exec(code, {"__builtins__": bi, "__name__": "_boot"})
    return b, fake_sys.path, view.cwd, printed


def hold_installed(n, hold=HOLD, files=None, version="1.2.0"):
    out = n.install(dict(files or FILES, **hold), version=version)
    assert out == [(True, "")]
    n.passed()
    n.settle_hold()


# ------------------------------------------------------------ the installer


def test_install_writes_the_hold_to_littlefs(node):
    hold_installed(node)
    fs = node.fs
    assert fs.under("/apps/hold") == dict(
        {p[5:]: d for p, d in HOLD.items()},
        **{"hold.json": fs.files["/apps/hold/hold.json"]})
    meta = json.loads(fs.files["/apps/hold/hold.json"])
    assert (meta["api"], meta["mpy"], meta["pack"], meta["core"]) == (15, 6, "generic", ["node"])
    assert meta["crc"] == {p[5:]: binascii.crc32(d) for p, d in HOLD.items()}
    image = parse(node.slot.image_bytes())
    assert not [p for p in image if p.startswith("hold")], "the hold is not in the image"
    assert not [p for p in fs.under("/apps/app.files") if p.startswith("hold")]
    assert not [p for p in json.loads(image["bundle.json"])["crc"] if p.startswith("hold")]
    assert "/apps/hold.new" not in fs.dirs and "/apps/hold.old" not in fs.dirs


def test_the_next_install_replaces_the_hold_and_one_without_removes_it(node):
    hold_installed(node)
    hold_installed(node, HOLD2, V2, "1.3.0")
    assert node.fs.under("/apps/hold")["app_main.mpy"] == HOLD2["hold/app_main.mpy"]
    hold_installed(node, {}, FILES, "1.4.0")
    assert "/apps/hold" not in node.fs.dirs and not node.fs.under("/apps/hold")


def test_the_new_hold_waits_for_its_trial(node, monkeypatch):
    hold_installed(node)
    assert node.install(dict(V2, **HOLD2), copy=True, version="1.3.0") == [(True, "")]
    run_boot(node, monkeypatch, trial=True)     # on trial: the last hold stays
    assert node.fs.under("/apps/hold")["app_main.mpy"] == HOLD["hold/app_main.mpy"]
    node.passed()
    run_boot(node, monkeypatch)
    assert node.fs.under("/apps/hold")["app_main.mpy"] == HOLD2["hold/app_main.mpy"]
    assert "/apps/hold.new" not in node.fs.dirs


def test_a_failed_trial_keeps_the_last_hold(node, monkeypatch):
    hold_installed(node)
    assert node.install(dict(V2, **HOLD2), copy=True, version="1.3.0") == [(True, "")]
    b, _, cwd, _ = run_boot(node, monkeypatch, trial=False)     # the trial ended: back to the copy
    assert b.ran[:2] == ("example", "1.2.0") and cwd == "/apps/app"
    assert node.fs.under("/apps/hold")["app_main.mpy"] == HOLD["hold/app_main.mpy"]
    assert "/apps/hold.new" not in node.fs.dirs


def test_a_bundle_without_a_hold_removes_it_only_once_its_trial_passes(node, monkeypatch):
    hold_installed(node)
    assert node.install(V2, copy=True, version="1.3.0") == [(True, "")]
    run_boot(node, monkeypatch, trial=True)
    assert node.fs.under("/apps/hold")
    run_boot(node, monkeypatch, trial=False)    # it failed: the hold stays
    assert node.fs.under("/apps/hold")
    node.slot.reboot()                          # installed again, before anything runs
    assert node.install(V2, copy=True, version="1.3.0") == [(True, "")]
    node.passed()
    run_boot(node, monkeypatch)
    assert "/apps/hold" not in node.fs.dirs and not node.fs.under("/apps/hold")


def _hold_now(n):
    return n.fs.under("/apps/hold").get("app_main.mpy")


def test_a_passed_trials_hold_survives_the_next_install(node, monkeypatch):
    """1.3.0 passes its trial and 1.4.0 arrives before the VM starts again:
    when 1.4.0 fails its trial, the node is back on 1.3.0 with 1.3.0's hold."""
    hold_installed(node)
    assert node.install(dict(V2, **HOLD2), copy=True, version="1.3.0") == [(True, "")]
    node.passed()                                   # no VM start between: its hold is not settled
    b, _, cwd, _ = run_boot(node, monkeypatch, pending=(dict(FILES, **HOLD3), "1.4.0"), trial=True)
    assert b.outcome == [(True, "")] and b.ran[:2] == ("example", "1.4.0")
    b, _, cwd, _ = run_boot(node, monkeypatch, trial=False)    # 1.4.0's trial failed
    assert b.ran[:2] == ("example", "1.3.0") and cwd == "/apps/app"
    assert _hold_now(node) == HOLD2["hold/app_main.mpy"]
    assert "/apps/hold.new" not in node.fs.dirs


def test_a_passed_trials_hold_survives_the_next_install_with_no_hold_before(node, monkeypatch):
    """The field's case: no /apps/hold yet. The hold of the bundle that passed
    is the one kept, never the failed bundle's."""
    assert node.install(dict(FILES, **HOLD)) == [(True, "")]
    node.passed()                                   # no VM start between: no /apps/hold at all
    b, _, _, _ = run_boot(node, monkeypatch, pending=(dict(V2, **HOLD3), "1.3.0"), trial=True)
    assert b.ran[:2] == ("example", "1.3.0")
    b, _, cwd, _ = run_boot(node, monkeypatch, trial=False)    # 1.3.0's trial failed
    assert b.ran[:2] == ("example", "1.2.0") and cwd == "/apps/app"
    assert _hold_now(node) == HOLD["hold/app_main.mpy"]


def test_with_no_hold_before_a_failed_trials_hold_is_kept(node, monkeypatch):
    assert node.install(dict(FILES, **HOLD)) == [(True, "")]   # never passed: no copy kept
    b, path, cwd, out = run_boot(node, monkeypatch, trial=False)
    assert node.slot.area() == (0, 0) and cwd == "/apps/hold"


def test_the_hold_stays_when_the_application_is_lost(node):
    hold_installed(node)
    node.slot.drop(0)             # a core download took the image
    assert node.back() is False   # no copy: no application
    assert node.fs.under("/apps/hold")


def _hold_is_whole(n, *holds):
    """/apps/hold is one of @p holds (or none, when None is among them), whole."""
    got = n.fs.under("/apps/hold")
    got.pop("hold.json", None)
    want = [None if h is None else {p[5:]: d for p, d in h.items()} for h in holds]
    assert (got or None) in want, sorted(got)


def test_a_reset_anywhere_in_an_install_leaves_one_whole_hold(node, monkeypatch):
    at = 1
    while True:
        node.slot.__init__()
        node.fs.__init__()
        hold_installed(node)
        uncut = node.cut(at)
        try:
            node.install(dict(V2, **HOLD2), copy=True, version="1.3.0")
        except PowerCut:
            pass
        done = uncut() < at
        node.passed() if "/apps/next" in node.fs.files and done else None
        b, _, _, _ = run_boot(node, monkeypatch)
        _hold_is_whole(node, HOLD, HOLD2)
        assert "/apps/hold.new" not in node.fs.dirs and "/apps/hold.old" not in node.fs.dirs
        if done:
            break
        at += 1
    assert at > 20, "the cut reached every write"


def test_a_reset_anywhere_in_a_repair_leaves_the_hold_repaired_or_as_it_was(node, monkeypatch):
    """A reset while an install repairs the hold leaves it whole, or damaged
    as it was for the next install to find: never a mix, never none."""
    at = 1
    while True:
        node.slot.__init__()
        node.fs.__init__()
        hold_installed(node)
        node.fs.files["/apps/hold/devsock.mpy"] = b"rot"
        damaged = dict(HOLD, **{"hold/devsock.mpy": b"rot"})
        uncut = node.cut(at)
        try:
            node.install(dict(V2, **HOLD), copy=True, version="1.3.0")
        except PowerCut:
            pass
        done = uncut() < at
        run_boot(node, monkeypatch, trial=False)
        _hold_is_whole(node, HOLD, damaged)
        assert "/apps/hold.new" not in node.fs.dirs and "/apps/hold.old" not in node.fs.dirs
        if done:
            break
        at += 1
    assert at > 10, "the cut reached every write"


def _on_trial_with_a_damaged_hold(node):
    """1.2.0 passed with HOLD; 1.3.0 is on trial with HOLD2 waiting in
    hold.new; then /apps/hold is damaged."""
    hold_installed(node)
    assert node.install(dict(V2, **HOLD2), copy=True, version="1.3.0") == [(True, "")]
    node.fs.files["/apps/hold/devsock.mpy"] = b"rot"


def test_a_reset_anywhere_in_a_repair_on_trial_never_loses_the_hold(node, monkeypatch):
    """A repair while a bundle is on trial, cut between its renames, would
    leave no /apps/hold, since a start on trial settles nothing. The repair is
    finished at the next start whatever the trial, and the trial's
    own hold.new is the trial's to settle."""
    damaged = dict(HOLD, **{"hold/devsock.mpy": b"rot"})
    at = 1
    while True:
        node.slot.__init__()
        node.fs.__init__()
        _on_trial_with_a_damaged_hold(node)
        uncut = node.cut(at)
        try:
            node.install(dict(FILES, **HOLD), version="1.4.0")
        except PowerCut:
            pass
        done = uncut() < at
        run_boot(node, monkeypatch, trial=True)
        _hold_is_whole(node, HOLD, damaged)
        assert "/apps/hold.fix" not in node.fs.dirs and "/apps/hold.old" not in node.fs.dirs
        if done:
            break
        at += 1
    assert _hold_now(node) == HOLD["hold/app_main.mpy"] and "devsock.mpy" in node.fs.under("/apps/hold")
    _hold_is_whole(node, HOLD)


@pytest.mark.parametrize("on", [True, False], ids=["the trial goes on", "the reset ended it"])
@pytest.mark.parametrize("hold", [HOLD3, HOLD], ids=["a new hold", "the same hold"])
def test_a_reset_anywhere_in_an_install_beside_a_trial_never_leaves_it_without_its_hold(node, monkeypatch, hold, on):
    """An install writes its hold to hold.put and swaps it
    in by renames, the trial's hold.new set aside as hold.prev until the image
    that ran is erased. A reset at any step either leaves the bundle on trial
    still on trial (@p on), with its own hold waiting whole, or ends its trial
    (the core's trial() false after a reset) and returns to the copy. At none
    is the untried bundle made the active one (/apps/next naming the new
    bundle while the image is still the one on trial would make start() take
    it for a return to the copy cut short), nor its hold
    settled, nor anything of the install's left."""
    at = 1
    kept = 0
    while True:
        node.slot.__init__()
        node.fs.__init__()
        hold_installed(node)
        assert node.install(dict(V2, **HOLD2), copy=True, version="1.3.0") == [(True, "")]
        waiting = node.fs.under("/apps/hold.new")
        trial = node.fs.files["/apps/next"]
        uncut = node.cut(at)
        try:
            node.install(dict(FILES, **hold), version="1.4.0")
        except PowerCut:
            pass
        done = uncut() < at

        def on_trial():
            try:
                return parse(node.slot.image_bytes())["app_main.mpy"] == V2["app_main.mpy"]
            except Exception:
                return False

        whole = on_trial()
        run_boot(node, monkeypatch, trial=on)
        ran = on_trial()
        # A trial that goes on runs whenever the reset left its image whole.
        assert ran == (whole and on), (at, whole, ran)
        if ran:
            # The bundle on trial is in the image: still on trial, named so,
            # with its own hold, and never the active one.
            assert on, at
            assert node.fs.files.get("/apps/next") == trial and "/apps/active" not in node.fs.files, at
            assert node.fs.under("/apps/hold.new") == waiting, at
            kept += 1
        assert "/apps/hold.put" not in node.fs.dirs and "/apps/hold.prev" not in node.fs.dirs, at
        assert "/apps/hold.trial" not in node.fs.files, at
        # Never the trial's hold settled for a bundle that did not pass.
        _hold_is_whole(node, HOLD)
        if done:
            break
        at += 1
    assert at > 10 and (kept >= 5 if on else kept == 0), (at, kept)


def test_a_refused_install_keeps_the_trials_hold_and_still_repairs(node, monkeypatch):
    """An install refused for room keeps the hold.new of the bundle on
    trial, so it never passes with the older hold. A refusal changes
    nothing but the repair of a damaged hold, which it says."""
    _on_trial_with_a_damaged_hold(node)
    waiting = node.fs.under("/apps/hold.new")
    node.fs.blocks = node.fs.used() + 12    # room for the repair, not for 1.4.0's files
    big = dict(FILES, **HOLD, **{"data.bin": b"d" * (120 * 1024)})
    out = node.install(big, version="1.4.0")
    assert out[0][0] is False and "no room in the file system" in out[0][1], out
    assert out[0][1].endswith("; the safe hold was damaged and is written again"), out
    assert node.fs.under("/apps/hold.new") == waiting, "the trial's hold is still waiting"
    _hold_is_whole(node, HOLD)
    node.passed()                            # 1.3.0's trial passes after all
    run_boot(node, monkeypatch)
    assert _hold_now(node) == HOLD2["hold/app_main.mpy"]


def test_a_reset_anywhere_in_an_install_without_a_hold_leaves_the_old_or_none(node, monkeypatch):
    at = 1
    while True:
        node.slot.__init__()
        node.fs.__init__()
        hold_installed(node)
        uncut = node.cut(at)
        try:
            node.install(V2, copy=True, version="1.3.0")
        except PowerCut:
            pass
        done = uncut() < at
        run_boot(node, monkeypatch)
        _hold_is_whole(node, HOLD, None)
        if done:
            break
        at += 1


# ---------------------------------------------------------- the boot choice


def test_the_application_runs_and_not_the_hold(node, monkeypatch):
    hold_installed(node)
    b, path, cwd, _ = run_boot(node, monkeypatch)
    assert b.ran[:2] == ("example", "1.2.0") and b.ran[7] is False
    assert cwd == "/apps/app" and "/apps/hold" not in path


def test_no_application_runs_the_hold(node, monkeypatch):
    hold_installed(node)
    node.slot.drop(0)             # a core download took the image
    b, path, cwd, out = run_boot(node, monkeypatch)
    assert path == ["/apps/hold", ".frozen"], "nothing of the application, nor /lib"
    assert cwd == "/apps/hold"
    app, version, hash_, dev, pack, core, nets, hold = b.ran
    assert (app, version, hash_, hold) == ("", "", "", True), "app.cur stays empty"
    assert (pack, core) == ("generic", ["node"]), "the hold's pack and core sets"
    assert "bundle: the safe hold runs" in out


def test_a_failed_trial_with_no_copy_runs_the_hold(node, monkeypatch):
    assert node.install(dict(FILES, **HOLD)) == [(True, "")]   # never passed: no copy kept
    b, path, cwd, out = run_boot(node, monkeypatch, trial=False)
    assert node.slot.area() == (0, 0)
    assert cwd == "/apps/hold" and b.ran[7] is True


def test_a_damaged_image_runs_the_hold(node, monkeypatch):
    hold_installed(node)
    code = FILES["app_main.mpy"]
    at = bytes(node.slot.flash).index(code) + len(code) // 2
    node.slot.flash[at] ^= 0xFF      # a bit gone in the image
    b, path, cwd, _ = run_boot(node, monkeypatch)
    assert cwd == "/apps/hold" and b.ran[7] is True


def test_an_image_whose_bundle_json_names_no_crcs_is_damaged(node, monkeypatch):
    """bundle.json without "crc" fails the check as a file that fails its
    CRC-32 does: the image is not run, app.err says why, and the hold runs."""
    hold_installed(node)
    flash = bytes(node.slot.flash)
    at = flash.index(b'"crc": {')
    assert flash.count(b'"crc": {') == 1
    node.slot.flash[at:at + 5] = b'"xrc"'     # the same length: bundle.json still reads
    b, path, cwd, out = run_boot(node, monkeypatch)
    assert cwd == "/apps/hold" and b.ran[7] is True
    assert b.lost_ == [(Bundle.DAMAGED, "its bundle.json names no CRC-32s")]
    assert "bundle: example 1.2.0 not run: its bundle.json names no CRC-32s" in out


def test_a_hold_whose_hold_json_names_no_crcs_is_not_run(node, monkeypatch):
    hold_installed(node)
    meta = json.loads(node.fs.files["/apps/hold/hold.json"])
    del meta["crc"]
    node.fs.files["/apps/hold/hold.json"] = json.dumps(meta)
    node.slot.drop(0)
    b, path, cwd, out = run_boot(node, monkeypatch)
    assert cwd == "/" and b.ran[7] is False
    assert "bundle: the safe hold is not run: its hold.json names no CRC-32s" in out


def test_the_core_asks_for_the_hold_over_an_application(node, monkeypatch):
    hold_installed(node)
    b, path, cwd, _ = run_boot(node, monkeypatch, hold=True)
    assert cwd == "/apps/hold" and b.ran[7] is True
    assert node.slot.area()[0], "the image stays installed"
    # And reported as installed (app.cur), so its goal is met, not fetched again.
    assert b.ran[:2] == ("example", "1.2.0")
    assert b.ran[4:6] == ("generic", ["node"]), "the hold's pack and core sets"


def test_a_bundle_on_trial_runs_though_the_core_still_asks_for_the_hold(node, monkeypatch):
    """A fix sent to a crash-looping node: the core's word that the loop is
    over can come after the VM restarts for the install. The bundle on trial
    runs, never the hold, or its trial would time out."""
    hold_installed(node)
    b, _, _, _ = run_boot(node, monkeypatch, pending=(dict(V2, **HOLD2), "1.3.0"), trial=True, hold=True)
    assert b.ran[:2] == ("example", "1.3.0") and b.ran[7] is False
    b, _, cwd, _ = run_boot(node, monkeypatch, trial=True, hold=True)   # a VM restart mid-trial
    assert cwd == "/apps/app" and b.ran[7] is False


def test_asked_for_a_hold_there_is_none_the_application_runs(node, monkeypatch):
    node.install(dict(FILES))
    node.passed()
    b, path, cwd, _ = run_boot(node, monkeypatch, hold=True)
    assert cwd == "/apps/app" and b.ran[7] is False


def test_a_hold_that_fails_its_check_is_not_run(node, monkeypatch):
    hold_installed(node)
    node.fs.files["/apps/hold/devsock.mpy"] = b"rot"
    node.slot.drop(0)
    b, path, cwd, out = run_boot(node, monkeypatch)
    assert cwd == "/" and b.ran[7] is False
    assert "bundle: the safe hold is not run: devsock.mpy fails its CRC-32" in out


@pytest.mark.parametrize("damage", [
    lambda fs: fs.files.__setitem__("/apps/hold/devsock.mpy", b"rot"),           # cut short
    lambda fs: fs.files.__setitem__("/apps/hold/devsock.mpy",                    # same length, other bytes
                                    bytes(b ^ 1 for b in fs.files["/apps/hold/devsock.mpy"])),
    lambda fs: fs.files.pop("/apps/hold/devsock.mpy"),                          # gone
], ids=["short", "flipped", "missing"])
def test_an_install_repairs_a_damaged_hold_whatever_its_trial_does(node, monkeypatch, damage):
    """The next bundle carries the same hold, so its hold.json matches: the
    install must still find the damage, write the hold again at once (it is
    the running application's own) and say so, and a failed trial then
    leaves the repaired hold, not the damaged one."""
    hold_installed(node)
    damage(node.fs)
    out = node.install(dict(V2, **HOLD), copy=True, version="1.3.0")
    assert out == [(True, "; the safe hold was damaged and is written again")]
    whole = {p[5:]: d for p, d in HOLD.items()}
    assert {p: d for p, d in node.fs.under("/apps/hold").items() if p != "hold.json"} == whole
    b, _, cwd, _ = run_boot(node, monkeypatch, trial=False)    # its trial failed: back to 1.2.0
    assert b.ran[:2] == ("example", "1.2.0")
    assert {p: d for p, d in node.fs.under("/apps/hold").items() if p != "hold.json"} == whole
    node.slot.drop(0)
    node.slot.drop(1)
    b, _, cwd, out = run_boot(node, monkeypatch)
    assert cwd == "/apps/hold", out


def test_a_hold_this_core_cannot_run_is_not_run(node, monkeypatch):
    hold_installed(node)
    node.slot.drop(0)
    b, path, cwd, out = run_boot(node, monkeypatch, api=14)
    assert cwd == "/" and b.ran[7] is False
    assert any("not run: needs nodescale API 15" in line for line in out)


def test_apps_dev_is_never_held(node, monkeypatch):
    hold_installed(node)
    node.slot.drop(0)
    node.fs.files["/apps/dev/main.py"] = "print(1)"
    node.fs.dirs.add("/apps/dev")
    b, path, cwd, _ = run_boot(node, monkeypatch, hold=True)
    assert cwd == "/apps/dev" and b.ran[7] is False


# ------------------------------------------------------------- the builder


def _app(tmp_path, hold_carry, files):
    app = tmp_path / "demo"
    app.mkdir(parents=True)
    (app / "app.json").write_text(json.dumps(dict({"name": "demo", "version": "1.0.0", "api": 15,
                                                    "pack": "demo", "lib": ["busops.py"]}, **hold_carry)))
    for path, text in files.items():
        (app / path).parent.mkdir(parents=True, exist_ok=True)
        (app / path).write_text(text)
    return str(tmp_path)


def _bundle_tool():
    sys.path.insert(0, os.path.join(HERE, "..", "tools"))
    import bundle
    return bundle


def test_the_builder_makes_the_hold_self_contained(tmp_path):
    bundle = _bundle_tool()
    apps = _app(tmp_path, {"hold": {"modules": ["link.py"], "lib": ["busops.py", "sht4x.py"]}}, {
        "main.py": "from nodescale_features import envsns, pwr\nimport link\n",
        "link.py": "x = 1\n",
        "hold/main.py": "from nodescale_features import envsns\nimport link, busops\n",
    })
    meta, files = bundle.collect("demo", {}, apps)
    paths = [p for p, _ in files]
    held = sorted(p for p in paths if p.startswith("hold/"))
    assert held == ["hold/busops.py", "hold/link.py", "hold/main.py",
                    "hold/nodescale_features/__init__.py", "hold/nodescale_features/envsns.py", "hold/sht4x.py"]
    # The application's own features are its own sources', not the hold's.
    assert "lib/nodescale_features/pwr.py" in paths and "lib/nodescale_features/envsns.py" in paths
    assert "lib/sht4x.py" not in paths, "a hold's lib is the hold's alone"


def test_the_builder_refuses_a_hold_without_main(tmp_path):
    bundle = _bundle_tool()
    apps = _app(tmp_path, {}, {"main.py": "pass\n", "hold/other.py": "pass\n"})
    with pytest.raises(SystemExit, match="hold/ has no main.py"):
        bundle.collect("demo", {}, apps)
    apps2 = _app(tmp_path / "b", {"hold": {"modules": ["x.py"]}}, {"main.py": "pass\n"})
    with pytest.raises(SystemExit, match="no hold/main.py"):
        bundle.collect("demo", {}, apps2)


def test_no_hold_file_may_be_named_hold_json(tmp_path):
    bundle = _bundle_tool()
    apps = _app(tmp_path, {}, {"main.py": "pass\n", "hold/main.py": "pass\n", "hold/hold.json": "{}"})
    with pytest.raises(SystemExit, match="hold.json"):
        bundle.build("demo", source=True, out_dir=str(tmp_path), apps=apps)
