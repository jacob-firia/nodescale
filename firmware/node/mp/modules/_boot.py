# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

# Run by the VM before boot.py on every start (TheoryOfOps.md 5.8, 6.3, 8.2):
# mount the file system, then enter the application directory.
import os
import sys
import vfs
import _flashbdev

# progsize=256 is above the flash's word write and divides the 8 KB erase page
# (fs_layout.c grows the file system with the same geometry). A core update
# that moved the file system's end toward the slot leaves one that no longer
# fits, and `fs format` asks for a clean one: either is formatted first
# (fs_layout.h). One that does not mount is formatted too. Every format but the first making
# of a blank one is counted (app.fsFmt) and reported (app.err): the application's files and
# /data go, but its image stays in the slot; a code-only one runs again from it, and app.set brings back the rest.
_bdev = _flashbdev.Flash()
_why = _flashbdev.format_reason()
_fs = None
if not _why:
    try:
        _fs = vfs.VfsLfs2(_bdev, progsize=256)
    except OSError:
        _why = None if _flashbdev.blank() else "it did not mount"
if _fs is None:
    if _why:
        print("fs: %s; formatting the file system" % _why)
        _flashbdev.formatted(_why)
    else:
        print("fs: making the file system")
    vfs.VfsLfs2.mkfs(_bdev, progsize=256)
    _fs = vfs.VfsLfs2(_bdev, progsize=256)
vfs.mount(_fs, "/")

# The application's image at the slot's top, as ROMFS at /apps/app, and its
# rollback copy at /apps/prev (flashbdev.c): the VM imports a bundle's modules
# from flash in place, so their bytecode never takes heap. Its other files are
# in /apps/app.files and /apps/prev.files. Nothing runs from the image yet.
_flashbdev.running(False)
for _i in range(2):
    if _flashbdev.area()[_i]:
        try:
            vfs.mount(vfs.VfsRom(vfs.rom_ioctl(2, _i)), ("/apps/app", "/apps/prev")[_i])
        except OSError:
            pass
del _i


# A path's mode (0x4000 set for a directory), 0 when there is none.
def _mode(path):
    try:
        return os.stat(path)[0]
    except OSError:
        return 0


from nodescale import _bundle


# What the directory holds (bundle.json, written by _install.py), or the
# reason it is not run: (meta, None) or ({...}, (err, why)). A bundle this core
# cannot load (a core update changed the nodescale API or the .mpy version), or one
# whose bundle.json names no CRC-32s or whose files do not match theirs,
# counts as none installed: app.err says why, and app.set fetches it again.
# The safe hold's directory is checked the same way, against its hold.json.
def _check(d, files=None, name="bundle.json"):
    import json
    import binascii
    from _romfs import in_image

    if not _mode(d) & 0x4000:
        return {}, (_bundle.DAMAGED, "its image is missing")
    try:
        with open(d + "/" + name) as f:
            meta = json.load(f)
    except (OSError, ValueError):
        return {}, (_bundle.DAMAGED, "its %s did not read" % name)
    why = _bundle.incompatible(meta.get("api", 0), meta.get("mpy", 0), meta.get("core", []))
    if why:
        return meta, (_bundle.INCOMPATIBLE, why)
    if "crc" not in meta:
        return meta, (_bundle.DAMAGED, "its %s names no CRC-32s" % name)
    buf = bytearray(1024)
    for path, want in meta["crc"].items():
        crc = 0
        try:
            with open((d if in_image(path) else files or d + ".files") + "/" + path, "rb") as f:
                while True:
                    n = f.readinto(buf)
                    if not n:
                        break
                    crc = binascii.crc32(memoryview(buf)[:n], crc)
        except OSError:
            return meta, (_bundle.DAMAGED, path + " is missing")
        if crc != want:
            return meta, (_bundle.DAMAGED, path + " fails its CRC-32")
    return meta, None


# Back to the rollback copy (_install.back()), or to no application.
def _back():
    import _install

    ok = _install.back(_check)
    del _install, sys.modules["_install"]
    return ok


# A bundle waiting to be unpacked (bundle_mgr.c) is written to the image
# (TheoryOfOps.md 6.3). The application in it now is kept as the rollback
# copy when it passed its trial (/apps/active, no /apps/next) and its check.
if _bundle.pending():
    import _install

    # A hold whose bundle passed its trial since the last VM start is settled
    # first: the install below writes its own over /apps/hold.new, and if it
    # then fails its trial, the application it returns to keeps its own hold.
    _install.settle_hold(_mode("/apps/next") != 0)
    _install.run(_mode("/apps/active") and not _mode("/apps/next") and _check("/apps/app")[1] is None, _check)
    del _install, sys.modules["_install"]

# The image runs, on trial after an install (/apps/next, which becomes
# /apps/active once the trial passes: ready(), then its window with no
# failure, bundle_mgr.c). A trial that ended (it failed, or a reset cut it
# short) returns to the copy, so `app rollback` never returns to the failed
# bundle; so does an image that fails its check (app.err says why), unless a
# reset only cut short the move of its files (_install.start()). /apps/dev
# holds .py files put there by hand; they are found first, and run as the
# application when no bundle is installed.
_app = "/apps/app" if _flashbdev.area()[0] else None
_meta, _bad = _check(_app) if _app else ({}, None)
if _bad or _mode("/apps/next") and not _bundle.trial():
    import _install

    _app = "/apps/app" if _install.start(_check, _bundle.trial()) else None
    del _install, sys.modules["_install"]
    _m = _meta
    _meta, _ = _check(_app) if _app else ({}, None)
    if _bad and _meta.get("hash") != _m.get("hash"):
        print("bundle: %s %s not run: %s" % (_m.get("app", ""), _m.get("version", ""), _bad[1]))
        _bundle.lost(_bad[0], _bad[1], _m.get("app", ""), _m.get("version", ""))
    del _m, _
del _bad
# A secure build never runs /apps/dev, nor imports from /lib or the current
# folder (_paths.py).
from _profile import SECURE as _secure
import _paths

_dev = _paths.dev_dir(_secure, _mode(_paths.DEV_DIR) & 0x4000 != 0)

# `app rollback` (bundle_mgr.c): the copy comes back to the image, when its
# bundle loads. It ran here before, so it has no trial. The image it replaces
# is gone, so there is no rolling forward.
_rb = _bundle.rollback()
if _rb:
    _m, _bad = _check("/apps/prev") if _flashbdev.area()[1] else ({}, (0, "no rollback copy"))
    if not _bad and not _back():
        _bad = (0, "the copy did not restore")
    if _bad:
        print("bundle: no rollback: %s" % _bad[1])
        _bundle.rolled_back(False, _bad[1], _m.get("app", ""), _m.get("version", ""))
    else:
        print("bundle: rolled back to %s %s" % (_m.get("app", ""), _m.get("version", "")))
        _bundle.rolled_back(True, "", _m.get("app", ""), _m.get("version", ""))
        _app, _meta = "/apps/app", _m
    del _m, _bad


# What the rollback copy holds, for `app` and `app rollback`: its
# bundle.json alone; the rollback checks it whole.
def _previous(d):
    import json

    try:
        with open(d + "/bundle.json") as f:
            return json.load(f)
    except (OSError, ValueError, TypeError):
        return {}


# The safe hold (AppPartitions.md 10.4), from RAM in /apps/hold, when no
# application runs (none installed, its image taken by a core download or
# damaged, a failed trial with no copy to return to), or when the core asks
# for it (_bundle.hold(): a crash loop). Only one that passes its check
# against this core runs; without it, as without a hold, nothing runs, or the
# application is restarted as before. Never over /apps/dev: someone at work.
# In a crash loop the application stays installed and reported (app.cur), so
# its goal is met and not fetched again; with none, app.cur is empty and the
# goal brings it back. An installed bundle's hold replaces the last one once
# its trial passes (_install.settle_hold()). Not over a rollback: the core
# forgets the loop when it asks for one. Not over a bundle on trial
# (/apps/next): an install ends the loop, and a fix sent to a crash-looping
# node is what must run, even if the core's word that the loop is over comes
# late.
if any(_mode("/apps/hold." + x) for x in ("new", "old", "fix", "put", "prev", "trial")):
    import _install

    _install.settle_hold(_mode("/apps/next") != 0)
    del _install, sys.modules["_install"]
_hold = _hmeta = None
if not _dev and (_app is None or _bundle.hold() and not _rb and not _mode("/apps/next")):
    _m, _bad = _check("/apps/hold", "/apps/hold", "hold.json")
    if not _bad:
        _hold, _hmeta, _app = "/apps/hold", _m, None
        print("bundle: the safe hold runs")
    elif _mode("/apps/hold"):
        print("bundle: the safe hold is not run: %s" % _bad[1])
    del _m, _bad

_prev = _previous("/apps/prev") if _flashbdev.area()[1] else {}
_bundle.previous(_prev.get("app", ""), _prev.get("version", ""))
del _prev, _previous

# The pack and core sets of what runs: /apps/dev's app.json when it is there
# (it is found first), else the bundle's. A bundle that names no pack
# (TheoryOfOps.md 5.3) has its sets read with the keys the repository
# allocated. The networks it was written for come from the same app.json, the
# bundle's own copy for a bundle (one that carries no app.json names none).
def _app_json(d):
    import json

    try:
        with open(d + "/app.json") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


_run = _app_json(_dev) if _dev else None
_nets = _run or (_app_json(_app) if _app else None) or {}
_run = _run or _hmeta or _meta
_bundle.running(_meta.get("app", ""), _meta.get("version", ""), _meta.get("hash", "")[:16], _dev is not None,
                _run.get("pack", ""), _run.get("core", []), _nets.get("networks", []), _hold is not None)

_flashbdev.running(_app is not None)
sys.path.clear()
if _hold:
    # Self-contained: nothing of the application, nor /lib's development copies.
    sys.path.extend((_hold, ".frozen"))
else:
    sys.path.extend(_paths.import_path(_secure, _app, _dev))
os.chdir(_hold or _paths.start_dir(_app, _dev))

del sys.modules["_paths"], sys.modules["_profile"]
del os, sys, vfs, _flashbdev, _why, _bdev, _fs, _mode, _check, _back, _app_json, _app, _dev, _meta, _hold, _hmeta
del _rb
del _run, _nets, _bundle, _secure, _paths
