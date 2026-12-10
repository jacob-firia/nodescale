# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

# Run by _boot.py when nodescale._bundle.pending() (TheoryOfOps.md 6.3): write
# the bundle staged in the slot as a ROMFS image into the application's area at
# the slot's top (app_area.h), check it reads back as the image, and name it a
# trial in /apps/next. The VM then starts it under the trial; bundle_mgr.c
# decides the rest. /data is never touched.
#
# The image holds the bundle's code and app.json (_romfs.in_image), and
# bundle.json: the bundle's api and mpy, which _boot.py checks against the
# running core at every start (a core update may change them), and each file's
# CRC-32, which _boot.py checks too. The VM imports from the image in place, so
# a module's bytecode stays in flash (flashbdev.c). Every other file the bundle
# carries (shipped data, another chip's firmware image) is written to LittleFS in
# /apps/app.files/, the application's working directory.
#
# The rollback: when the application that ran has passed its trial and its
# check, the core copies its image below the new one first, and its files move
# to /apps/prev.files. back() returns to it: after a failed trial, a failed
# install, or `app rollback`. /apps/next names the bundle on trial by its hash,
# so start() tells a trial that ended from a return to the copy a reset cut
# short.
#
# The safe hold (hold/ in the bundle, AppPartitions.md 10.4) goes to
# /apps/hold, which _boot.py runs from RAM when no application can run. It is
# the last bundle's to pass its trial, kept when the application is lost (that
# is when it runs), and replaced whole: the install writes it to
# /apps/hold.new, its hold.json last (by a rename), and settle_hold() swaps it
# in by renames once the trial has passed, so a reset leaves the old hold or
# the new one, never a mix. A failed trial discards it (back()), and the hold
# that ran before stays.
import binascii
import json
import os
import vfs
from nodescale import _bundle
import _flashbdev
import _romfs

_CHUNK = 1024


def _exists(path):
    try:
        os.stat(path)
        return True
    except OSError:
        return False


def _makedirs(path):
    at = ""
    for part in path.split("/")[1:]:
        at += "/" + part
        if not _exists(at):
            os.mkdir(at)


def _rmtree(path):
    try:
        entries = list(os.ilistdir(path))
    except OSError:
        return
    for e in entries:
        p = path + "/" + e[0]
        if e[1] & 0x4000:
            _rmtree(p)
        else:
            os.remove(p)
    os.rmdir(path)


# Copy n bytes of the bundle from offset into the file dst, and read it back.
def _copy(dst, offset, n):
    with open(dst, "wb") as f:
        at = 0
        while at < n:
            k = min(_CHUNK, n - at)
            f.write(_bundle.read(offset + at, k))
            at += k
    with open(dst, "rb") as f:
        at = 0
        while at < n:
            k = min(_CHUNK, n - at)
            if f.read(k) != _bundle.read(offset + at, k):
                raise OSError("read-back mismatch in " + dst)
            at += k


# The image's bytes, in chunks of at most _CHUNK. A file's token is its offset
# in the slot, or its bytes (bundle.json, made here).
def _chunks(pieces):
    for p in pieces:
        if isinstance(p, bytes):
            yield p
            continue
        offset, n = p
        if isinstance(offset, bytes):
            yield offset
            continue
        at = 0
        while at < n:
            k = min(_CHUNK, n - at)
            yield _bundle.read(offset + at, k)
            at += k


def _crc(offset, n):
    crc = 0
    at = 0
    while at < n:
        k = min(_CHUNK, n - at)
        crc = binascii.crc32(_bundle.read(offset + at, k), crc)
        at += k
    return crc


def _check(code, what):
    if not isinstance(code, int) or code < 0:
        raise OSError("the image's %s failed (%s)" % (what, code))
    return code


# Write the image from offset 0, whole words at a time (the last padded with
# 0xFF, as erased flash reads).
def _write(size, pieces, name):
    _check(vfs.rom_ioctl(3, 0, 0, size), "erase")
    # The image that ran is gone from here, and with it the bundle on trial
    # whose hold run() set aside: no reset comes back to it now.
    _remove(_HOLD_PREV + "/hold.json")
    _rmtree(_HOLD_PREV)
    _remove(_HOLD_TRIAL)
    # On trial from here (@p name): a reset at any later point returns to the
    # copy (start()). Not before the erase: while the image
    # that ran is whole, /apps/next names its own bundle if it is on trial,
    # or nothing, so start() never takes an untried image for a return to the
    # copy, and a trial's hold set aside comes back (_unswap()).
    with open("/apps/next", "w") as f:
        f.write(name)
    _remove("/apps/active")
    buf = bytearray(_CHUNK)
    fill = 0
    at = 0
    for data in _chunks(pieces):
        i = 0
        while i < len(data):
            k = min(_CHUNK - fill, len(data) - i)
            buf[fill:fill + k] = data[i:i + k]
            fill += k
            i += k
            if fill == _CHUNK:
                _check(vfs.rom_ioctl(4, 0, at, buf), "write")
                at += fill
                fill = 0
    if fill:
        while fill % 4:
            buf[fill] = 0xFF
            fill += 1
        _check(vfs.rom_ioctl(4, 0, at, memoryview(buf)[:fill]), "write")
    _check(vfs.rom_ioctl(5, 0), "write")


# The image reads back as written.
def _verify(pieces):
    seg = vfs.rom_ioctl(2, 0)
    at = 0
    for data in _chunks(pieces):
        if bytes(seg[at:at + len(data)]) != data:
            raise OSError("the image does not read back as written")
        at += len(data)


def _umount(path):
    try:
        vfs.umount(path)
    except OSError:
        pass


def _remove(path):
    if _exists(path):
        os.remove(path)


# The image at /apps/app and its copy at /apps/prev, as _boot.py mounts them.
def _mount():
    for i in (0, 1):
        d = ("/apps/app", "/apps/prev")[i]
        _umount(d)
        if _flashbdev.area()[i]:
            try:
                vfs.mount(vfs.VfsRom(vfs.rom_ioctl(2, i)), d)
            except OSError:
                pass


_HOLD = "/apps/hold"
_HOLD_NEW = "/apps/hold.new"
_HOLD_PUT = "/apps/hold.put"
_HOLD_PREV = "/apps/hold.prev"
_HOLD_TRIAL = "/apps/hold.trial"
_HOLD_OLD = "/apps/hold.old"
_HOLD_FIX = "/apps/hold.fix"


# A repair of /apps/hold (run()): the same hold, written whole to
# /apps/hold.fix, its hold.json last, then swapped in by renames. It is the
# hold /apps/hold already is, so it is finished whatever a trial does, and it
# never touches /apps/hold.new (an earlier bundle's, on trial). A reset leaves
# the damaged hold or the repaired one; a part of a fix is dropped.
def _fix_hold():
    if not _exists(_HOLD_FIX + "/hold.json"):
        _rmtree(_HOLD_FIX)
        return
    if _exists(_HOLD):
        _rmtree(_HOLD_OLD)
        os.rename(_HOLD, _HOLD_OLD)
    os.rename(_HOLD_FIX, _HOLD)
    _rmtree(_HOLD_OLD)


def settle_hold(trial):
    """A repair a reset cut short is finished first (_fix_hold()). Then, with
    no trial pending (@p trial false), the bundle's hold replaces
    /apps/hold: a whole /apps/hold.new (its hold.json is there only once the
    rest is), or none when its hold.json says the bundle carries none. A swap
    a reset cut short is finished, and what is left goes: a part of a new
    hold, and the old one, which may be part deleted. On trial, nothing
    else changes but what an install a reset cut short left: the hold it was
    writing goes, and a bundle on trial gets its own back (_unswap())."""
    _rmtree(_HOLD_PUT)
    _unswap()
    if _exists(_HOLD_FIX):
        _fix_hold()
    if _exists(_HOLD):
        _rmtree(_HOLD_OLD)    # what a finished swap left
    if trial:
        return
    new = _HOLD_NEW + "/hold.json"
    if _exists(new):
        _rmtree(_HOLD_OLD)
        if _exists(_HOLD):
            os.rename(_HOLD, _HOLD_OLD)
        with open(new) as f:
            none = json.load(f).get("none")
        if not none:
            os.rename(_HOLD_NEW, _HOLD)
    _drop_hold()
    _rmtree(_HOLD_OLD)


# Whether /apps/hold's files read back as the bundle's hold: each at its
# length and CRC-32 (@p hold the bundle's (path, offset, n), @p crcs theirs).
def _whole(hold, crcs):
    buf = bytearray(_CHUNK)
    for path, _, n in hold:
        crc = 0
        got = 0
        try:
            with open(_HOLD + "/" + path, "rb") as f:
                while True:
                    k = f.readinto(buf)
                    if not k:
                        break
                    crc = binascii.crc32(memoryview(buf)[:k], crc)
                    got += k
        except OSError:
            return False
        if got != n or crc != crcs[path]:
            return False
    return True


# The rollback copy, given up for room: its image and its files.
def _give_up_copy():
    _umount("/apps/prev")
    _flashbdev.drop(1)
    _rmtree("/apps/prev.files")


# A new hold that will not be used, or its part: hold.json first, so what is
# left is never taken for a whole one.
def _drop_hold():
    _remove(_HOLD_NEW + "/hold.json")
    _rmtree(_HOLD_NEW)


def _text(path):
    try:
        with open(path) as f:
            return f.read()
    except OSError:
        return ""


# A hold.new set aside while an install swaps its own in (run()), back while
# the bundle it is the hold of is still on trial (/apps/next names it, as
# /apps/hold.trial does): the install never named its own, which it does
# only after the erase (_write()). Otherwise it goes: a hold whose bundle
# never passed its trial is never settled.
def _unswap():
    if _exists(_HOLD_PREV):
        if _text(_HOLD_TRIAL) == _text("/apps/next"):
            _drop_hold()
            os.rename(_HOLD_PREV, _HOLD_NEW)
        else:
            _remove(_HOLD_PREV + "/hold.json")
            _rmtree(_HOLD_PREV)
    _remove(_HOLD_TRIAL)


# The bundle's hold (its hold/ files, without the prefix) to /apps/hold.put,
# all but its hold.json: run() names it /apps/hold.new once the rest is
# written, and hold.tmp hold.json once the image is written and read back, so
# a reset before then leaves a part, which settle_hold() drops.
def _hold(hold, meta):
    _makedirs(_HOLD_PUT)
    for path, offset, n in hold:
        dst = _HOLD_PUT + "/" + path
        _makedirs(dst.rsplit("/", 1)[0])
        _copy(dst, offset, n)
    with open(_HOLD_PUT + "/hold.tmp", "w") as f:
        f.write(json.dumps(meta))


# ------------------------------------------------ room in the file system
#
# The install does not predict what LittleFS takes: how its directories split
# depends on its tags and on when it compacts, which nothing here can know
# (a model of it runs low). It writes, and a write the file
# system has no room for raises ENOSPC (errno 28) before the slot is touched,
# so the install cleans up and, with a rollback copy whose files would make
# room, gives the copy up and tries once more (run()). Only a bundle that
# cannot fit at all is refused before it writes: one needing more than the
# free blocks and every block the copy's files could give back (a hold.new
# on trial stays until the write is whole). Both sides are counted so they can only err towards trying: what an
# install takes at least (each file's CTZ blocks, each directory one pair) and
# what a removal gives back at most (a pair for every entry: LittleFS drops a
# pair left empty, lfs2_dir_relocatingcommit). os.statvfs() gives the free
# blocks (lfs2_fs_size: firmware/patches, upstream counted every directory
# twice).
_INLINE = 1022     # the least of the cache, LFS2_ATTR_MAX and a block's eighth


def _full(e):
    return isinstance(e, OSError) and e.errno == 28


# A file's CTZ blocks: none when it is small enough to sit in its directory.
def _ctz(n, bs):
    if n <= _INLINE:
        return 0
    off = n - 1
    i = off // (bs - 8)
    if i:
        i = (off - 4 * (bin(i - 1).count("1") + 2)) // (bs - 8)
    return i + 1


# The blocks @p files (path, offset, size) take written under a new
# directory, at least: their CTZ blocks and a pair for each directory.
def _least(files, bs):
    dirs = {""}
    total = 0
    for path, _, n in files:
        total += _ctz(n, bs)
        d = path.rpartition("/")[0]
        while d not in dirs:
            dirs.add(d)
            d = d.rpartition("/")[0]
    return total + 2 * len(dirs)


# The blocks removing the tree at @p path gives back, at least (@p most
# false: each file's CTZ blocks and a pair for each directory) or at most.
def _freed(path, bs, most):
    def walk(d):
        n = 0
        total = 0
        for e in os.ilistdir(d):
            n += 1
            if e[1] & 0x4000:
                total += walk(d + "/" + e[0])
            else:
                total += _ctz(e[3], bs)
        return total + 2 * (max(1, n) if most else 1)

    try:
        return walk(path)
    except OSError:
        return 0


# Why @p least blocks cannot fit even with every block the rollback copy's
# files could give back, or None.
def _hopeless(least, bs):
    most = os.statvfs("/")[3] + _freed("/apps/prev.files", bs, True)
    if least > most:
        return "no room in the file system (%d blocks at least, %d free at most)" % (least, most)
    return None


# @p write, and with no room for it, what it wrote goes (@p clean) and it is
# tried again as it was: LittleFS can find no room with blocks free, those
# freed since its lookahead last scanned, and the write that failed made it
# scan again. With no room still, if the rollback copy's
# files surely make the room it takes at least (@p least), the copy is given
# up and the write tried once more; otherwise the copy is kept, and the
# outcome says so (a copy is never given up for a retry that cannot use
# it). Any other error cleans up too. Returns whether it is
# written and the outcome's note.
def _attempt(write, clean):
    try:
        write()
        return True
    except Exception as e:
        clean()
        if not _full(e):
            raise
    return False


def _try(write, clean, least, bs):
    if _attempt(write, clean) or _attempt(write, clean):
        return True, ""
    if not _exists("/apps/prev.files"):
        return False, ""
    if least > os.statvfs("/")[3] + _freed("/apps/prev.files", bs, False):
        return False, ", the rollback copy kept"
    _give_up_copy()
    gave = "; the rollback copy was given up for room"
    try:
        return _attempt(write, clean), gave
    except OSError as e:
        raise OSError(str(e) + gave)


# place()'s outcomes (app_area_result_t) past "done".
_PLACE = ("no room in the slot", "the image is busy", "a flash error",
          "no room in the slot to keep the running application as the copy")


# place()'s or fits()'s answer @p r for an image of @p size bytes, raised when
# it refuses.
def _slot(r, size):
    if r > 1:
        raise OSError("its code needs %d KB: %s" % ((size + 1023) // 1024, _PLACE[r - 2]))


def settle(check):
    """Each image's files where its check finds them: a reset can cut short
    their move between /apps/app.files and /apps/prev.files (run(), back())."""
    for d, own, other in (("/apps/app", "/apps/app.files", "/apps/prev.files"),
                          ("/apps/prev", "/apps/prev.files", "/apps/app.files")):
        if check(d)[1] and _exists(other) and not check(d, other)[1]:
            _rmtree(own)
            os.rename(other, own)


def back(check):
    """The application that ran before, back from its rollback copy, or, with
    no copy that passes its check (or one that cannot be restored), no
    application: the image and its files go. True if the copy is back. Nothing
    may run from the image. Each step is safe to cut: start() finishes it.
    The failed bundle's hold goes too, unless there is no other: a hold that
    never had its trial beats none."""
    _flashbdev.done()
    _rmtree(_NEW)
    # Chosen, not missed: with no /apps/hold
    # (a node's first bundle with a hold), the failed bundle's hold is kept
    # and settled though it never had its trial. The hold runs only when no
    # application can, and only if it passes its check against this core;
    # a hold that may be wrong beats none, which leaves the outputs as the
    # failed application left them.
    if _exists(_HOLD):
        _drop_hold()
    # check() finds an image only where it is mounted, and a failed run()
    # unmounted both: without this the copy looks missing, and is dropped
    # with the image.
    _mount()
    settle(check)
    copy = _flashbdev.area()[1] and not check("/apps/prev")[1]
    _umount("/apps/app")
    _umount("/apps/prev")
    if copy and _flashbdev.restore() == 0:
        _rmtree("/apps/app.files")
        if _exists("/apps/prev.files"):
            os.rename("/apps/prev.files", "/apps/app.files")
        with open("/apps/active", "w"):
            pass
        _remove("/apps/next")
        vfs.mount(vfs.VfsRom(vfs.rom_ioctl(2, 0)), "/apps/app")
        return True
    _flashbdev.drop(0)
    _flashbdev.drop(1)
    _rmtree("/apps/app.files")
    _rmtree("/apps/prev.files")
    _remove("/apps/active")
    _remove("/apps/next")
    return False


def start(check, trial):
    """At a VM start whose image fails its check, or after a trial that ended
    (/apps/next, not @p trial): finish what a reset cut short, and return to
    the copy when the image is still the bundle whose trial ended, or fails
    its check. True if the image runs.

    A file-system error on the way (a remove or rename LittleFS could not
    commit) stops it where a reset would, so it is tried once more from the
    top, the images mounted again as _boot.py mounts them; a second one runs
    no image (the safe hold runs, if there is one), and the next VM start
    finishes it. Raised, it ended _boot.py with no application and no hold.
    On trial the second is raised as before: a hold run in the trial's place
    could call ready() and pass it over an image that failed its check."""
    for again in (False, True):
        try:
            if again:
                _mount()
            return _start(check, trial)
        except OSError as e:
            print("bundle: the return to the copy stopped: %s%s" % (e, "" if again else "; tried once more"))
            if again and trial:
                raise
    return False


def _start(check, trial):
    settle(check)
    if _exists("/apps/next") and not trial:
        with open("/apps/next") as f:
            name = f.read()
        if check("/apps/app")[0].get("hash", "")[:16] == name:
            print("bundle: the trial ended; back to the previous application")
            return back(check)
        # Gone already: a return to the copy that a reset cut short.
        os.rename("/apps/next", "/apps/active")
    if _flashbdev.area()[0] and not check("/apps/app")[1]:
        return True
    return back(check)


_NEW = "/apps/new.files"


def run(copy, check):
    """Install the staged bundle. @p copy: the application in the image passed
    its trial and its check, so it is kept as the rollback copy. @p check is
    _boot.py's.

    A failed install never costs the application that runs: everything the
    bundle puts in LittleFS is written first (its files to /apps/new.files,
    its hold to /apps/hold.new), before the slot is touched. With no room for
    it (ENOSPC), what was written goes; if the rollback copy has files, the
    copy is given up and the write tried once more, and the outcome says so.
    A bundle that cannot fit even so is refused before it writes. From
    place() on, a failure returns to the application that ran (back())."""
    app, version, digest, files, api, mpy, pack, core = _bundle.info()
    placed = False
    held = False
    note = ""
    try:
        _makedirs("/apps")
        # What a reset left of an install that never reached the slot.
        _rmtree(_NEW)
        _rmtree(_HOLD_PUT)
        entries = []
        crcs = {}
        hcrcs = {}
        hold = []
        rest = []
        for path, offset, n in files:
            if path == "bundle.json":
                raise ValueError("it carries a bundle.json, which is the installer's own")
            crc = _crc(offset, n)
            if path.startswith("hold/"):
                hold.append((path[5:], offset, n))
                hcrcs[path[5:]] = crc
                continue
            crcs[path] = crc
            if _romfs.in_image(path):
                entries.append((path, n, offset))
            else:
                rest.append((path, offset, n))
        meta = json.dumps({"app": app, "version": version, "hash": digest, "api": api, "mpy": mpy, "pack": pack,
                           "core": core, "crc": crcs}).encode()
        entries.append(("bundle.json", len(meta), meta))
        size, pieces = _romfs.plan(entries)
        # The hold's hold.json; a hold the same as /apps/hold (most bundles
        # carry the last one's) is not written twice, if its files read back
        # whole. One that does not is the hold /apps/hold already is,
        # damaged: it is repaired first (_fix_hold()), whatever the trial
        # does and whether or not the install goes on.
        hmeta = {"api": api, "mpy": mpy, "pack": pack, "core": core, "crc": hcrcs} if hold else {"none": True}
        try:
            with open(_HOLD + "/hold.json") as f:
                same = json.load(f) == hmeta
        except (OSError, ValueError):
            same = False
        bs = os.statvfs("/")[0]
        if same and not _whole(hold, hcrcs):
            hjson = json.dumps(hmeta)

            def fix():
                _makedirs(_HOLD_FIX)
                for path, offset, n in hold:
                    dst = _HOLD_FIX + "/" + path
                    _makedirs(dst.rsplit("/", 1)[0])
                    _copy(dst, offset, n)
                with open(_HOLD_FIX + "/hold.json", "w") as f:
                    f.write(hjson)

            _rmtree(_HOLD_FIX)
            # The hold is the safety net: the rollback copy goes for its
            # repair when only that makes the room, never the application.
            done, gave = False, ""
            least = _least(hold + [("hold.json", 0, len(hjson))], bs)
            if not _hopeless(least, bs):
                done, gave = _try(fix, lambda: _rmtree(_HOLD_FIX), least, bs)
            kept = gave.startswith(",")
            if not kept:
                note += gave
            if done:
                _fix_hold()
                note += "; the safe hold was damaged and is written again"
            else:
                note += "; the safe hold is damaged and there is no room to write it again" + (gave if kept else "")
        # The slot's room: nothing else has changed yet, the rollback copy
        # included, if it has none.
        _slot(_flashbdev.fits(size, copy), size)
        made = [d for d in ("/data", "/data/" + app) if not _exists(d)]

        def put():
            if not same:
                _hold(hold, hmeta)
            for path, offset, n in rest:
                dst = _NEW + "/" + path
                _makedirs(dst.rsplit("/", 1)[0])
                _copy(dst, offset, n)
            _makedirs(_NEW)
            _makedirs("/data/" + app)

        def clean():
            _rmtree(_NEW)
            _rmtree(_HOLD_PUT)
            for d in reversed(made):
                try:
                    os.rmdir(d)
                except OSError:
                    pass

        least = _least(rest, bs) + 2 * len(made)
        if not same:
            least += _least(hold + [("hold.tmp", 0, len(json.dumps(hmeta)))], bs)
        # A hold.new already there (the last install's, on trial) stays until
        # the write is whole: a refusal leaves it be.
        why = _hopeless(least, bs)
        if why:
            raise OSError(why)
        done, gave = _try(put, clean, least, bs)
        if not done:
            raise OSError("no room in the file system" + gave)
        # Appended to the outcome as it stands (bundle_mgr.c), whatever fails
        # after.
        note += gave
        # From here the bundle's hold replaces any earlier one's in hold.new,
        # by renames: that one (a bundle's on trial) is set aside as
        # hold.prev until the slot is placed, and comes back if a reset or a
        # refusal comes first (_unswap()).
        # Only once hold.new is this bundle's does a refusal drop it, so a
        # failed rename never drops the trial's own.
        if _exists(_HOLD_NEW):
            with open(_HOLD_TRIAL, "w") as f:
                f.write(_text("/apps/next"))
            os.rename(_HOLD_NEW, _HOLD_PREV)
        if not same:
            os.rename(_HOLD_PUT, _HOLD_NEW)
            held = True
        # place() writes only the copy, below the image: the application
        # stays whole until here if there is no room.
        r = _flashbdev.place(size, copy)
        _slot(r, size)
        placed = True
        _umount("/apps/app")
        _umount("/apps/prev")
        # The copy's files are the ones that ran; with no copy kept, any older
        # copy's files go too.
        if r == 0 and copy:
            _rmtree("/apps/prev.files")
            if _exists("/apps/app.files"):
                os.rename("/apps/app.files", "/apps/prev.files")
        elif not _flashbdev.area()[1]:
            _rmtree("/apps/prev.files")
        _rmtree("/apps/app.files")
        os.rename(_NEW, "/apps/app.files")
        _write(size, pieces, digest[:16])
        _verify(pieces)
        # The hold is named only now: before the image is the new one, a
        # reset can leave the old image whole, which start() takes for a
        # return to the copy, and the next start would settle a hold whose
        # bundle never had its trial.
        if _exists(_HOLD_NEW + "/hold.tmp"):
            os.rename(_HOLD_NEW + "/hold.tmp", _HOLD_NEW + "/hold.json")
        _flashbdev.done()
        # _boot.py names the copy for `app` and `app rollback` from here.
        _mount()
    except Exception as e:
        try:
            # A place() that refused has let the area go (app_area.c).
            if placed:
                back(check)
            else:
                _rmtree(_NEW)
                _rmtree(_HOLD_PUT)
                # A refusal leaves an earlier bundle's hold.new (on trial) be.
                if held:
                    _drop_hold()
                _unswap()
        except Exception:
            pass
        why = str(e) or type(e).__name__
        if isinstance(e, OSError) and e.errno == 28:
            why = "the file system is full"
        why += note
        print("bundle: %s %s not installed: %s" % (app, version, why))
        _bundle.installed(False, why)
        return
    print("bundle: %s %s written, %d files, %d B of code" % (app, version, len(files), size))
    _bundle.installed(True, note)
