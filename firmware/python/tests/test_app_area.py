# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The application's area at the slot's top (TheoryOfOps.md 6.3,
app_area.h) on the host:

    python3 -m pytest firmware/python/tests/test_app_area.py

The frozen _romfs.py lays out a ROMFS image byte for byte as MicroPython's own
builder (tools/mpremote/mpremote/romfs.py) does. The frozen _install.py, on a
simulated slot that keeps app_area.c's rules (slot_plan.h's placement, whole
pages erased before a write, a word at a time, the running image refused),
writes a staged bundle to the image at the top: the image reads back as the
bundle's files and a bundle.json with their CRC-32s, /apps/next names the
trial, the application that ran is kept as the rollback copy with its files,
back() returns to it, and a bundle with no room is refused with the
application left whole.
"""

import binascii
import hashlib
import io
import json
import os
import sys
import types

import pytest

HERE = os.path.dirname(__file__)
FW = os.path.normpath(os.path.join(HERE, "..", ".."))
MODULES = os.path.join(FW, "node", "mp", "modules")
MPREMOTE = os.path.join(FW, "micropython", "tools", "mpremote")
sys.path.insert(0, MODULES)
sys.path.insert(0, MPREMOTE)

import _romfs  # noqa: E402
from mpremote.romfs import VfsRomWriter  # noqa: E402

PAGE = 8192
SLOT_PAGES = 80


def reference(tree):
    """MicroPython's own image of @p tree ({name: bytes or subtree})."""
    w = VfsRomWriter()

    def walk(t):
        for name in sorted(t):
            if isinstance(t[name], dict):
                w.opendir(name)
                walk(t[name])
                w.closedir()
            else:
                w.mkfile(name, t[name])

    walk(tree)
    return w.finalise()


def flatten(tree, prefix=""):
    for name, node in tree.items():
        if isinstance(node, dict):
            yield from flatten(node, prefix + name + "/")
        else:
            yield prefix + name, node


def resolve(pieces):
    return b"".join(p if isinstance(p, bytes) else p[0] for p in pieces)


def parse(image):
    """{path: bytes} from a ROMFS image (extmod/vfs_rom.c's records)."""

    def uint(b, i):
        n = 0
        while True:
            v = b[i]
            i += 1
            n = n << 7 | v & 0x7F
            if not v & 0x80:
                return n, i

    def records(b, i, end, prefix, out):
        while i < end:
            kind, i = uint(b, i)
            n, i = uint(b, i)
            nxt = i + n
            if kind in (4, 5):
                ln, j = uint(b, i)
                name = b[j:j + ln].decode()
                j += ln
                if kind == 4:
                    records(b, j, nxt, prefix + name + "/", out)
                else:
                    k, j = uint(b, j)
                    assert k == 2
                    dn, j = uint(b, j)
                    out[prefix + name] = bytes(b[j:j + dn])
            i = nxt

    assert image[:3] == b"\xd2\xcd\x31", "no ROMFS header"
    n, i = uint(image, 3)
    out = {}
    records(image, i, i + n, "", out)
    return out


TREES = [
    {"main.py": b"import app_main\n"},
    {"a.mpy": b"M" * 5, "b": b""},                                   # an odd total and an empty file
    {"app_main.mpy": bytes(range(256)) * 70,                         # lengths past one and two varuint bytes
     "lib": {"nodescale_features": {"__init__.py": b"", "devdrv.py": b"x" * 200}, "lib_m24c02.mpy": b"y" * 130},
     "app.json": b'{"name": "example"}', "Z.txt": b"z"},               # upper case sorts first
]


@pytest.mark.parametrize("tree", TREES)
def test_plan_matches_micropython(tree):
    files = [(path, len(data), data) for path, data in flatten(tree)]
    size, pieces = _romfs.plan(files)
    image = resolve(pieces)
    assert image == reference(tree)
    assert size == len(image)
    assert size % 2 == 0
    assert parse(image) == dict(flatten(tree))


def unix_port():
    """The float32 MicroPython unix port (firmware/python/tools/unix_port.sh):
    $MICROPYTHON, else its build at build/micropython-unix. Skips without it;
    with UNIX_PORT_REQUIRED=1 (CI) fails instead."""
    binary = os.environ.get("MICROPYTHON") or os.path.join(
        FW, "..", "build", "micropython-unix", "ports", "unix", "build-wp2", "micropython")
    if os.path.exists(binary):
        return binary
    msg = "no MicroPython unix port: run firmware/python/tools/unix_port.sh"
    if os.environ.get("UNIX_PORT_REQUIRED") == "1":
        pytest.fail(msg)
    pytest.skip(msg)


@pytest.mark.parametrize("tree", TREES)
def test_plan_runs_under_micropython(tree):
    # The node runs _romfs.py under MicroPython, not CPython: a CPython-only
    # call (such as bytearray.insert) passes every host test and fails the
    # install on a node.
    import subprocess
    files = [(path, len(data), data) for path, data in flatten(tree)]
    script = "\n".join([
        "import sys, binascii",
        "sys.path.insert(0, %r)" % MODULES,
        "import _romfs",
        "size, pieces = _romfs.plan(%r)" % (files,),
        "img = b''.join(p if isinstance(p, bytes) else p[0] for p in pieces)",
        "print(size)",
        "print(binascii.hexlify(img).decode())",
    ])
    out = subprocess.run([unix_port(), "-c", script], capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stdout + out.stderr
    size, image = out.stdout.split()
    assert bytes.fromhex(image) == reference(tree)
    assert int(size) == len(reference(tree))


def test_plan_refuses_a_clash():
    with pytest.raises(ValueError):
        _romfs.plan([("lib", 1, b"x"), ("lib/a", 1, b"y")])
    with pytest.raises(ValueError):
        _romfs.plan([("a", 1, b"x"), ("a", 1, b"y")])


# ------------------------------------------------------------ the installer


def _pages(n):
    return (n + PAGE - 1) // PAGE


class Slot:
    """The slot's top as app_area.c keeps it, through _flashbdev and
    vfs.rom_ioctl (flashbdev.c): the record {image, copy, copy_top} in pages
    from the top, placed by slot_plan.h's rules (ported here), the staged
    bundle's pages from page 0 (low) never written."""

    def __init__(self, pages=SLOT_PAGES, low=0):
        self.flash = bytearray(b"\xff" * (pages * PAGE))
        self.p = pages
        self.low = low
        self.image = self.copy = self.copy_top = 0
        self.busy = False
        self.is_running = False
        self.fail_write = False
        self.mounts = {}

    def reboot(self):
        """A reset: the record and flash stay; RAM goes."""
        self.busy = self.is_running = self.fail_write = False
        self.mounts = {}

    # -- the area
    def _top(self, n):
        return (self.p - n) * PAGE

    def image_bytes(self):
        return bytes(self.flash[self._top(self.image):]) if self.image else b""

    def copy_bytes(self):
        if not self.copy:
            return b""
        at = self._top(self.copy_top + self.copy)
        return bytes(self.flash[at:at + self.copy * PAGE])

    def _area_pages(self, image, copy, copy_top):
        return max(image, copy_top + copy if copy else 0)

    def _program(self, at, data):
        assert self.low * PAGE <= at and at + len(data) <= len(self.flash), "outside the area"
        assert self.flash[at:at + len(data)] == b"\xff" * len(data), "a write to unerased flash"
        self.flash[at:at + len(data)] = data

    def _erase(self, at, n):
        assert self.low * PAGE <= at, "the staged bundle's pages"
        self.flash[at:at + n] = b"\xff" * n

    def _copy(self, dst, src, pages):
        self._erase(dst, pages * PAGE)
        self._program(dst, bytes(self.flash[src:src + pages * PAGE]))

    # -- _flashbdev
    def area(self):
        return (self.image * PAGE, self.copy * PAGE)

    def running(self, flag):
        self.is_running = bool(flag)

    def fits(self, size, copy_running):
        if self.busy or self.is_running:
            return 3
        pages = _pages(size)
        if pages == 0 or pages > self.p - self.low:
            return 2
        if copy_running and self.image and max(self.image, pages) + self.image > self.p - self.low:
            return 5
        return 0

    def place(self, size, copy_running):
        r = self.fits(size, copy_running)
        if r > 1:
            return r
        pages = _pages(size)
        self.busy = True
        if copy_running and self.image:
            top = max(self.image, pages)
            self._copy(self._top(top + self.image), self._top(self.image), self.image)
            self.image, self.copy, self.copy_top = pages, self.image, top
            return 0
        if not copy_running and self.copy and self.copy_top >= pages and \
                self.copy_top + self.copy <= self.p - self.low:
            self.image = pages
            return 0
        had = self.copy or (copy_running and self.image)
        self.image, self.copy, self.copy_top = pages, 0, 0
        return 1 if had else 0

    def restore(self):
        if self.is_running or self.busy:
            return 3
        if not self.copy:
            return 2
        self._copy(self._top(self.copy), self._top(self.copy_top + self.copy), self.copy)
        self.image, self.copy, self.copy_top = self.copy, 0, 0
        return 0

    def drop(self, which):
        if which == 0:
            self.image = 0
        else:
            self.copy = self.copy_top = 0

    def done(self):
        self.busy = False

    # -- vfs
    def rom_ioctl(self, cmd, *args):
        if cmd == 1:
            return 2
        seg = args[0]
        if cmd == 2:
            data = self.image_bytes() if seg == 0 else self.copy_bytes()
            return memoryview(bytearray(data))
        if seg != 0:
            return -1
        writable = self.busy and not self.is_running and self.image
        if cmd == 3:
            offset, n = (0, args[1]) if len(args) == 2 else args[1:]
            n = _pages(n) * PAGE
            if not writable or offset % PAGE or offset + n > self.image * PAGE:
                return -5
            self._erase(self._top(self.image) + offset, n)
            return 4
        if cmd == 4:
            offset, data = args[1], bytes(args[2])
            assert offset % 4 == 0 and len(data) % 4 == 0
            if not writable or offset + len(data) > self.image * PAGE or self.fail_write:
                return -5
            self._program(self._top(self.image) + offset, data)
            return 0
        if cmd == 5:
            return 0
        return -22

    def VfsRom(self, mem):
        # Only the header is checked at mount, as vfs_rom.c does: a torn
        # image mounts, and fails its check when it is read.
        if bytes(mem[:3]) != b"\xd2\xcd\x31":
            raise OSError(19, "ENODEV")
        try:
            return parse(bytes(mem))
        except (IndexError, KeyError, ValueError, AssertionError):
            return {}

    def mount(self, fs, path):
        self.mounts[path] = fs

    def umount(self, path):
        if path not in self.mounts:
            raise OSError(22, "EINVAL")
        del self.mounts[path]


BLOCK = 8192
INLINE = 1022


def ctz_blocks(n):
    """The blocks LittleFS gives a file of @p n bytes outside its directory
    (lfs2.c, lfs2_ctz_index: each block after the first gives up words to its
    skip list)."""
    if n <= INLINE:
        return 0
    off = n - 1
    b = BLOCK - 8
    i = off // b
    if i:
        i = (off - 4 * (bin(i - 1).count("1") + 2)) // b
    return i + 1


def lfs_blocks(files, dirs):
    """The blocks the fake file system takes for @p files (path to its size)
    and @p dirs, the root "" among them: a pair (two blocks) for each
    directory and more past half a block, and each file's CTZ blocks. Its own
    rule, not LittleFS's: the installer counts nothing of it, and the run on
    LittleFS itself is test_a_full_file_system_under_micropython_never_costs_
    the_application."""
    meta = dict.fromkeys(dirs, 0)
    for path, n in list(files.items()) + [(d, None) for d in dirs if d]:
        parent, _, name = path.rpartition("/")
        inline = n is not None and n <= INLINE
        meta[parent] += 4 + len(name) + (4 + n if inline else 12)
    half = BLOCK // 2 - 40
    pairs = sum(1 if m <= half else -(-m // (half // 2)) for m in meta.values())
    return 2 * pairs + sum(ctz_blocks(n) for n in files.values())


class Files:
    """LittleFS as _install.py sees it: files (path to text or bytes) and
    directories, each file's directories made for it. With @p blocks, it
    holds that many and a write past them fails as LittleFS's does (ENOSPC),
    each costing what it does on the node (lfs_blocks()). statvfs() answers
    with the true count."""

    def __init__(self, files=None, blocks=None):
        self.files = dict(files or {})
        self.tick = lambda: None
        self.blocks = blocks
        self.dirs = {""}
        for p in self.files:
            parts = p.split("/")
            for i in range(2, len(parts)):
                self.dirs.add("/".join(parts[:i]))

    def used(self, files=None, dirs=None):
        files = self.files if files is None else files
        dirs = self.dirs if dirs is None else dirs
        return lfs_blocks({p: len(v) for p, v in files.items()}, dirs)

    def _room(self, files=None, dirs=None):
        if self.blocks is not None and self.used(files, dirs) > self.blocks:
            raise OSError(28, "ENOSPC")

    def statvfs(self, path):
        free = (self.blocks or 10 ** 6) - self.used()
        return (BLOCK, BLOCK, self.blocks or 10 ** 6, free, free, 0, 0, 0, 0, 255)

    def stat(self, path):
        if path not in self.files and path not in self.dirs:
            raise OSError(2, "ENOENT")
        size = len(self.files[path]) if path in self.files else 0
        return (0x4000 if path in self.dirs else 0x8000, 0, 0, 0, 0, 0, size, 0, 0, 0)

    def mkdir(self, path):
        assert path.rsplit("/", 1)[0] in self.dirs, "a parent is missing: " + path
        self.fault()
        self._room(dirs=self.dirs | {path})
        self.dirs.add(path)

    # A write that fails (full(n)): each mkdir, rename and file written asks.
    fault = staticmethod(lambda: None)

    # A remove that fails (LittleFS commits a removal to its directory, which
    # can find no room, or meet a bad block): each remove and rmdir asks.
    remove_fault = staticmethod(lambda path: None)

    def remove(self, path):
        self.remove_fault(path)
        del self.files[path]

    def rmdir(self, path):
        assert not any(p.startswith(path + "/") for p in list(self.files) + list(self.dirs)), "not empty"
        self.remove_fault(path)
        self.dirs.remove(path)

    def rename(self, a, b):
        # LittleFS replaces a file; a directory must not be in the way.
        assert b not in self.dirs, "rename over " + b
        self.fault()
        self.files.pop(b, None)
        for p in [p for p in self.files if p == a or p.startswith(a + "/")]:
            self.files[b + p[len(a):]] = self.files.pop(p)
        for d in [d for d in self.dirs if d == a or d.startswith(a + "/")]:
            self.dirs.remove(d)
            self.dirs.add(b + d[len(a):])

    def ilistdir(self, path):
        if path not in self.dirs:
            raise OSError(2, "ENOENT")
        names = {}
        for p in self.files:
            if p.rsplit("/", 1)[0] == path:
                names[p.rsplit("/", 1)[1]] = 0x8000
        for d in self.dirs:
            if d and d.rsplit("/", 1)[0] == path:
                names[d.rsplit("/", 1)[1]] = 0x4000
        # (name, type, inode, size), as LittleFS's ilistdir gives.
        return [(n, t, 0, len(self.files.get(path + "/" + n, b""))) for n, t in names.items()]

    def under(self, d):
        return {p[len(d) + 1:]: v for p, v in self.files.items() if p.startswith(d + "/")}


class Opener:
    """open() on Files: text or bytes, written whole at close."""

    def __init__(self, files):
        self.files = files

    def __call__(self, path, mode="r"):
        fs = self.files
        if "r" in mode and path not in fs.files:
            raise OSError(2, "ENOENT")
        if "w" in mode:
            assert path.rsplit("/", 1)[0] in fs.dirs, "no directory for " + path
        binary = "b" in mode
        buf = io.BytesIO(fs.files[path] if "r" in mode and binary else b"")

        class F:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                if "w" in mode:
                    fs.tick()
                    fs.fault()
                    data = buf.getvalue() if binary else buf.getvalue().decode()
                    # LittleFS writes the new blocks before it lets the old go.
                    fs._room(dict(fs.files, **{path + "\0new": data}))
                    fs.files[path] = data
                return False

            def read(self, n=-1):
                if not binary:
                    return fs.files[path]
                return buf.read(n)

            def readinto(self, b):
                return buf.readinto(b)

            def write(self, s):
                buf.write(s if binary else s.encode())

        return F()


def digest(version):
    """What /apps/next names: the bundle's hash, to 16 digits."""
    return hashlib.sha256(version.encode()).hexdigest()[:16]


def bundle(files, version="1.2.0"):
    """A staged bundle: nodescale._bundle as _install.py reads it."""
    blob = b"".join(files.values())
    table = []
    at = 0
    for path, data in files.items():
        table.append((path, at, len(data)))
        at += len(data)
    outcome = []
    digest = hashlib.sha256(version.encode()).hexdigest()
    b = types.SimpleNamespace(
        info=lambda: ("example", version, digest, table, 15, 6, "generic", ["node"]),
        read=lambda offset, n: blob[offset:offset + n],
        installed=lambda ok, why: outcome.append((ok, why)),
    )
    return b, outcome


def checker(n):
    """_boot.py's _check(d, files) on the simulated node: the image's
    bundle.json, and each file's CRC-32, code in the image and the rest in
    LittleFS (d + ".files", or @p files). As on the node, it sees an image
    only where it is mounted: _boot.py's _check() stats the directory first
    (an install that fails after unmounting both would otherwise find no
    copy, and drop both images)."""

    def check(d, files=None):
        if d not in n.slot.mounts:
            return {}, (1, "its image is missing")
        data = n.slot.image_bytes() if d == "/apps/app" else n.slot.copy_bytes()
        try:
            tree = parse(data)
            meta = json.loads(tree["bundle.json"])
        except Exception:
            return {}, (1, "its bundle.json did not read")
        for path, want in meta["crc"].items():
            got = tree.get(path) if _romfs.in_image(path) else n.fs.files.get((files or d + ".files") + "/" + path)
            if got is None or binascii.crc32(got) != want:
                return meta, (1, path + " fails its CRC-32")
        return meta, None

    return check


class PowerCut(BaseException):
    """A reset: not an Exception, so nothing in the installer catches it."""


@pytest.fixture
def node(monkeypatch):
    """A node: its slot and file system, the installer as _boot.py calls it
    (install(), back(), boot()), and cut(n) to reset it at its nth write."""
    n = types.SimpleNamespace(slot=Slot(), fs=Files())
    n.check = checker(n)
    monkeypatch.setitem(sys.modules, "vfs", types.ModuleType("vfs"))
    monkeypatch.setitem(sys.modules, "_flashbdev", types.ModuleType("_flashbdev"))
    nodescale = types.ModuleType("nodescale")
    monkeypatch.setitem(sys.modules, "nodescale", nodescale)

    def module(files=None, version="1.2.0"):
        b, outcome = bundle(files or {}, version)
        nodescale._bundle = b
        sys.modules.pop("_install", None)
        import _install

        monkeypatch.setattr(_install, "vfs", n.slot)
        monkeypatch.setattr(_install, "_flashbdev", n.slot)
        monkeypatch.setattr(_install, "_bundle", b)
        monkeypatch.setattr(_install, "os", n.fs)
        monkeypatch.setattr(_install, "open", Opener(n.fs), raising=False)
        return _install, outcome

    def mount():
        # What _boot.py mounts at every VM start, before anything runs.
        for i, d in enumerate(("/apps/app", "/apps/prev")):
            if n.slot.area()[i]:
                try:
                    n.slot.mount(n.slot.VfsRom(n.slot.rom_ioctl(2, i)), d)
                except OSError:
                    pass

    def install(files, copy=False, version="1.2.0"):
        m, outcome = module(files, version)
        m.run(copy, n.check)
        return outcome

    def back():
        m, _ = module()
        return m.back(n.check)

    def boot(trial=False):
        """A VM start after a reset, as _boot.py decides what runs: the
        version that runs, or None."""
        n.slot.reboot()
        mount()
        meta, bad = n.check("/apps/app") if n.slot.area()[0] else ({}, None)
        if bad or "/apps/next" in n.fs.files and not trial:
            m, _ = module()
            if not m.start(n.check, trial):
                return None
            meta, bad = n.check("/apps/app")
        assert bad is None, "what runs passes its check"
        return meta.get("version")

    def passed():
        # What nodescale.sys.ready() does at the end of a trial.
        n.fs.files["/apps/active"] = n.fs.files.pop("/apps/next")

    def cut(at):
        """Reset the node at its @p at-th write (flash or file system)."""
        count = [0]

        def tick():
            count[0] += 1
            if count[0] == at:
                raise PowerCut()

        n.fs.tick = tick
        for obj, names in ((n.fs, ("remove", "rmdir", "mkdir", "rename")),
                           (n.slot, ("place", "restore", "drop", "done", "rom_ioctl"))):
            for name in names:
                f = getattr(type(obj), name)

                def wrapped(*a, _f=f, _o=obj, **k):
                    tick()
                    return _f(_o, *a, **k)

                setattr(obj, name, wrapped)

        def uncut():
            n.fs.tick = lambda: None
            for obj, names in ((n.fs, ("remove", "rmdir", "mkdir", "rename")),
                               (n.slot, ("place", "restore", "drop", "done", "rom_ioctl"))):
                for name in names:
                    delattr(obj, name)
            return count[0]

        return uncut

    def settle_hold():
        # What _boot.py does at the next VM start.
        module()[0].settle_hold("/apps/next" in n.fs.files)

    n.install, n.back, n.boot, n.passed, n.cut = install, back, boot, passed, cut
    n.mount = mount
    n.settle_hold = settle_hold
    return n


FILES = {
    "main.py": b"import app_main\n",
    "app_main.mpy": bytes(range(256)) * 40,
    "app.json": b'{"name": "example", "pack": "generic"}',
    "lib/nodescale_features/__init__.py": b"",
    "lib/nodescale_features/devdrv.py": b"SCHEMA = 1\n" * 300,
}


DATA = {
    "chip.bin": bytes(range(256)) * 12 + b"tail",
    "tables/cal.json": b'{"k": 1}',
}
CODE = {p: d for p, d in FILES.items()}
V2 = dict(FILES, **{"app_main.mpy": b"v2" * 6000})
DATA2 = {"chip.bin": b"new chip"}


def test_install_writes_the_image_at_the_top(node):
    assert node.install(dict(FILES, **DATA)) == [(True, "")]
    slot, fs = node.slot, node.fs
    assert fs.files["/apps/next"] == digest("1.2.0")
    got = parse(slot.image_bytes())
    meta = json.loads(got.pop("bundle.json"))
    assert got == CODE, "only code and app.json are in the image"
    assert fs.under("/apps/app.files") == DATA, "the other files are in LittleFS"
    assert meta["crc"] == {p: binascii.crc32(d) for p, d in dict(FILES, **DATA).items()}
    assert (meta["app"], meta["version"], meta["api"], meta["mpy"], meta["pack"], meta["core"]) == (
        "example", "1.2.0", 15, 6, "generic", ["node"])
    assert "/apps/app" in slot.mounts
    assert "/data/example" in fs.dirs
    assert slot.copy == 0 and not slot.busy
    assert slot.flash[:slot._top(slot.image)] == b"\xff" * slot._top(slot.image), "nothing below the image"
    # Byte for byte what MicroPython's builder makes of the same files.
    tree = {}
    for path, data in list(FILES.items()) + [("bundle.json", json.dumps(meta).encode())]:
        at = tree
        for d in path.split("/")[:-1]:
            at = at.setdefault(d, {})
        at[path.split("/")[-1]] = data
    image = reference(tree)
    assert slot.image_bytes()[:len(image)] == image


def test_next_install_keeps_the_one_that_ran_as_the_copy(node):
    node.install(dict(FILES, **DATA))
    node.passed()
    old = node.slot.image_bytes()
    assert node.install(dict(V2, **DATA2), copy=True, version="1.3.0") == [(True, "")]
    slot, fs = node.slot, node.fs
    assert slot.copy_bytes() == old, "the copy is the image that ran"
    assert json.loads(parse(slot.image_bytes())["bundle.json"])["version"] == "1.3.0"
    assert fs.under("/apps/prev.files") == DATA and fs.under("/apps/app.files") == DATA2
    assert fs.files["/apps/next"] == digest("1.3.0") and "/apps/active" not in fs.files
    # Both are mounted again: _boot.py reads the copy's bundle.json at
    # /apps/prev right after the install to tell the core what `app rollback`
    # returns to (unmounted, `app rollback` would answer "no previous
    # bundle" until the next VM start).
    assert "/apps/app" in slot.mounts and "/apps/prev" in slot.mounts
    # The copy lies wholly below the image.
    assert slot.copy_top >= slot.image and slot.copy_top >= slot.copy


def test_back_returns_to_the_copy(node):
    # A failed trial (_boot.py), or `app rollback`: the copy back at the top,
    # with its files, and no copy after.
    node.install(dict(FILES, **DATA))
    node.passed()
    old = node.slot.image_bytes()
    node.install(dict(V2, **DATA2), copy=True, version="1.3.0")
    assert node.back() is True
    slot, fs = node.slot, node.fs
    assert slot.image_bytes() == old and slot.copy == 0
    assert fs.under("/apps/app.files") == DATA and "/apps/prev.files" not in fs.dirs
    assert fs.files["/apps/active"] == "" and "/apps/next" not in fs.files
    assert "/apps/app" in slot.mounts


def test_back_with_no_copy_leaves_no_application(node):
    node.install(dict(FILES, **DATA))
    assert node.back() is False
    slot, fs = node.slot, node.fs
    assert slot.area() == (0, 0)
    assert "/apps/app.files" not in fs.dirs and "/apps/next" not in fs.files
    assert "/apps/app" not in slot.mounts


def test_an_untried_application_is_not_copied(node):
    # _boot.py passes copy=False when the image has not passed its trial (or
    # its check): no copy of it is made, and an older copy stays.
    node.install(FILES)
    node.passed()
    node.install(V2, copy=True, version="1.3.0")    # 1.2.0 copied
    node.install(FILES, copy=False, version="1.4.0")  # 1.3.0 never passed
    slot = node.slot
    assert slot.copy and json.loads(parse(slot.copy_bytes())["bundle.json"])["version"] == "1.2.0"
    assert node.back() is True
    assert json.loads(parse(slot.image_bytes())["bundle.json"])["version"] == "1.2.0"


def test_no_room_for_the_copy_is_refused_and_nothing_changes(node):
    # Writing the new image over the running one with no copy would leave a
    # failed write or a reset nothing to return to: refused, before anything
    # changes.
    node.slot = Slot(pages=4, low=1)
    node.install({"main.py": b"x", "a.mpy": b"\1" * 9000}, version="1.0.0")   # 2 pages
    node.passed()
    node.settle_hold()
    before = kept(node)
    outcome = node.install({"main.py": b"y", "a.mpy": b"\2" * 9000}, copy=True)
    assert outcome[0][0] is False
    assert "no room in the slot to keep the running application as the copy" in outcome[0][1]
    assert kept(node) == before and not node.slot.busy
    assert node.boot() == "1.0.0"


def test_the_slot_answers_before_the_copy_is_given_up_for_files(node):
    # The files fit only without the rollback copy's, and the slot has no
    # room to keep the running image as the copy: refused with the copy
    # whole, not given up for an install that cannot go ahead.
    running(node)
    node.fs.blocks = node.fs.used() + 6
    node.slot.low = node.slot.p - 2 * node.slot.image + 1   # a same-size copy no longer fits
    before = kept(node)
    outcome = node.install(large_app(4), copy=True, version="1.4.0")
    assert outcome[0][0] is False and "keep the running application" in outcome[0][1], outcome
    assert kept(node) == before


def test_no_room_is_refused_and_the_application_stays(node):
    node.slot = Slot(pages=4, low=2)
    node.install({"main.py": b"x"})
    node.passed()
    node.settle_hold()   # _boot.py, before any install
    before = (bytes(node.slot.flash), node.slot.area(), dict(node.fs.files))
    outcome = node.install({"main.py": b"x", "big.mpy": b"\0" * (3 * PAGE)}, copy=True)
    assert outcome[0][0] is False
    assert "its code needs 25 KB: no room in the slot" in outcome[0][1]
    assert (bytes(node.slot.flash), node.slot.area(), dict(node.fs.files)) == before
    assert not node.slot.busy


def test_data_files_do_not_count_against_the_image(node):
    big = {"main.py": b"x", "code.mpy": b"\1" * (80 * 1024), "chip.bin": b"\2" * (46 * 1024)}
    assert node.install(big) == [(True, "")]
    assert node.fs.files["/apps/app.files/chip.bin"] == big["chip.bin"]
    assert "chip.bin" not in parse(node.slot.image_bytes())
    assert node.slot.image == _pages(80 * 1024 + 200)


def test_install_never_writes_the_running_image(node):
    # The core refuses a write to the image while it runs (as it would an
    # application's own vfs.rom_ioctl): the install fails cleanly.
    node.install(dict(FILES, **DATA))
    node.passed()
    old = node.slot.image_bytes()
    node.slot.running(True)
    outcome = node.install(dict(V2, **DATA2), copy=False)
    assert outcome[0][0] is False and "the image is busy" in outcome[0][1]
    assert node.slot.flash[node.slot._top(len(old) // PAGE):] == old, "the running image is untouched"
    assert "/apps/next" not in node.fs.files


def test_install_refuses_its_own_bundle_json(node):
    outcome = node.install({"main.py": b"x", "bundle.json": b"{}"})
    assert outcome[0][0] is False
    assert "bundle.json" in outcome[0][1]
    assert node.slot.area() == (0, 0)


def test_a_failed_write_returns_to_the_copy(node):
    # A flash error after the copy was made: the install fails, and the
    # application that ran is back, with its files.
    node.install(dict(FILES, **DATA))
    node.passed()
    old = node.slot.image_bytes()
    node.slot.fail_write = True
    outcome = node.install(dict(V2, **DATA2), copy=True, version="1.3.0")
    assert outcome[0][0] is False and "write failed" in outcome[0][1]
    assert node.slot.image_bytes() == old and node.slot.copy == 0
    assert node.fs.under("/apps/app.files") == DATA
    assert node.fs.files["/apps/active"] == "" and "/apps/next" not in node.fs.files


def test_a_failed_trial_returns_to_the_copy_at_the_next_start(node):
    node.install(dict(FILES, **DATA))
    node.passed()
    node.install(dict(V2, **DATA2), copy=True, version="1.3.0")
    assert node.boot(trial=True) == "1.3.0"     # on trial
    assert node.boot(trial=False) == "1.2.0"    # it ended without ready()
    assert node.fs.under("/apps/app.files") == DATA


def test_a_trial_that_passed_keeps_running(node):
    node.install(dict(FILES, **DATA))
    node.passed()
    node.install(dict(V2, **DATA2), copy=True, version="1.3.0")
    node.passed()
    assert node.boot() == "1.3.0"


def _until_uncut(node, prepare, act):
    """Cut power at the 1st, 2nd, ... write of act() until one runs whole;
    after each cut, start the node again and return what runs."""
    outcomes = []
    at = 1
    while True:
        node.slot, node.fs = Slot(), Files()
        node.check = checker(node)
        prepare()
        uncut = node.cut(at)
        try:
            act()
            uncut()
            return outcomes
        except PowerCut:
            uncut()
        outcomes.append((at, node.boot()))
        at += 1


def test_a_reset_anywhere_in_an_install_leaves_the_application_that_ran(node):
    def prepare():
        node.install(dict(FILES, **DATA))
        node.passed()

    outcomes = _until_uncut(node, prepare, lambda: node.install(dict(V2, **DATA2), copy=True, version="1.3.0"))
    assert len(outcomes) > 10
    # The install never got its trial: what runs is the application that ran,
    # with its own files.
    assert all(v == "1.2.0" for at, v in outcomes), outcomes


def test_a_reset_anywhere_in_a_return_to_the_copy_finishes_it(node):
    def prepare():
        node.install(dict(FILES, **DATA))
        node.passed()
        node.install(dict(V2, **DATA2), copy=True, version="1.3.0")
        node.slot.reboot()

    def ended():
        m = node.boot(trial=False)
        assert m == "1.2.0"

    outcomes = _until_uncut(node, prepare, ended)
    assert len(outcomes) > 3
    assert all(v == "1.2.0" for at, v in outcomes), outcomes


def test_a_reset_anywhere_in_a_rollback_runs_one_whole_application(node):
    def prepare():
        node.install(dict(FILES, **DATA))
        node.passed()
        node.install(dict(V2, **DATA2), copy=True, version="1.3.0")
        node.passed()
        node.slot.reboot()
        node.mount()    # _boot.py, before `app rollback` runs

    outcomes = _until_uncut(node, prepare, node.back)
    assert len(outcomes) > 3
    # Either the rollback had not yet begun, or it is finished: never neither.
    assert all(v in ("1.2.0", "1.3.0") for at, v in outcomes), outcomes
    assert outcomes[-1][1] == "1.2.0"


# ------------------------------------------------ a full file system

# A large application as a node holds it: its safe hold and chip.bin,
# another chip's 55 KB firmware image, in LittleFS beside the code in the
# image.
HOLD = {
    "hold/main.py": b"h" * 16, "hold/app_main.mpy": b"h" * 390, "hold/busops.mpy": b"h" * 251,
    "hold/accelsns.mpy": b"h" * 1217, "hold/sensors.mpy": b"h" * 3728, "hold/nvkeys.mpy": b"h" * 140,
    "hold/devhold.mpy": b"h" * 1108, "hold/devsock.mpy": b"h" * 974,
    "hold/nodescale_features/__init__.mpy": b"h" * 40, "hold/nodescale_features/devdrv.mpy": b"h" * 900,
}


def large_app(n):
    """Bundle @p n of the large application: its code, its hold and its chip.bin."""
    return dict(FILES, **HOLD, **{"app_main.mpy": bytes([n]) * 9000, "chip.bin": bytes([n]) * (55 * 1024)})


def running(node, blocks=None):
    """A large application that passed its trial (1.3.0) over a copy that did
    (1.2.0), each hold settled; then a file system of @p blocks."""
    node.fs.dirs |= {"/data", "/lib"}
    node.install(large_app(2), version="1.2.0")
    node.passed()
    node.settle_hold()
    node.install(large_app(3), copy=True, version="1.3.0")
    node.passed()
    node.settle_hold()
    node.fs.blocks = blocks


def kept(node):
    """What a failed install must leave: both images, the record, and every
    file of the application and of its copy (/data aside: the application's
    own, never touched by an install)."""
    return (bytes(node.slot.flash), node.slot.area(), node.slot.copy_top,
            {p: v for p, v in node.fs.files.items() if not p.startswith("/data/")},
            {d for d in node.fs.dirs if not d.startswith("/data/")})


def test_room_only_without_the_copy_gives_up_the_copy(node):
    # 43 blocks of 8 KB, 6 of them free beside the running application's
    # chip.bin and its copy's. An install that failed here with "the file
    # system is full" would leave no application and no copy. The
    # copy's files make the room: the copy is given up first, and the
    # application that ran becomes the new copy. Its hold is the one already
    # there, so it is not written twice.
    running(node)
    node.fs.blocks = node.fs.used() + 6
    outcome = node.install(large_app(4), copy=True, version="1.4.0")
    assert outcome == [(True, "; the rollback copy was given up for room")]
    assert "/apps/hold.new" not in node.fs.dirs, "the same hold, not written again"
    assert parse(node.slot.copy_bytes())["app_main.mpy"] == bytes([3]) * 9000, "the one that ran is the copy"
    assert node.fs.files["/apps/prev.files/chip.bin"] == bytes([3]) * (55 * 1024)
    assert node.fs.files["/apps/app.files/chip.bin"] == bytes([4]) * (55 * 1024)
    assert node.boot(trial=True) == "1.4.0"


# A hold as a node holds it, and the same hold in a later bundle, whose
# devsock.mpy changed.
FIELD_HOLD = {
    "hold/main.py": b"h" * 16, "hold/app_main.mpy": b"h" * 390, "hold/busops.mpy": b"h" * 251,
    "hold/accelsns.mpy": b"h" * 1217, "hold/sensors.mpy": b"h" * 3728, "hold/nvkeys.mpy": b"h" * 140,
    "hold/devhold.mpy": b"h" * 1108, "hold/devsock.mpy": b"h" * 974,
    "hold/nodescale_features/__init__.mpy": b"h" * 47, "hold/nodescale_features/devdrv.mpy": b"h" * 1002,
}
LATER_HOLD = dict(FIELD_HOLD, **{"hold/devsock.mpy": b"s" * 1032})


def test_the_copy_goes_to_repair_a_damaged_hold_and_the_outcome_says_both(node):
    # The hold is the safety net: with room for its repair only once the
    # copy's files go, the copy goes first, and the outcome names both (the
    # copy's note never writes over the repair's).
    running(node)
    hold = next(p for p in node.fs.files if p.startswith("/apps/hold/") and not p.endswith("hold.json"))
    whole = node.fs.files[hold]
    node.fs.files[hold] = b"rot"
    node.fs.blocks = node.fs.used() + 6           # 6 free: the repair fits only without the copy
    outcome = node.install(large_app(4), copy=True, version="1.4.0")
    assert outcome == [(True, "; the rollback copy was given up for room"
                              "; the safe hold was damaged and is written again")], outcome
    assert node.fs.files[hold] == whole
    assert parse(node.slot.copy_bytes())["app_main.mpy"] == bytes([3]) * 9000, "the one that ran is the copy"


def test_no_room_even_without_the_copy_is_refused_and_nothing_changes(node):
    # A new hold too (another bundle's), on the same 6 free blocks: it fits
    # in neither way, so nothing is touched, the copy included.
    running(node)
    node.fs.blocks = node.fs.used() + 6
    before = kept(node)
    bigger = dict(large_app(4), **{"hold/devhold.mpy": b"H" * 5000})
    outcome = node.install(bigger, copy=True, version="1.4.0")
    assert outcome[0][0] is False
    assert "no room in the file system" in outcome[0][1], outcome
    assert kept(node) == before, "refused before anything changed"
    assert not node.slot.busy and "/apps/app" in node.slot.mounts and "/apps/prev" in node.slot.mounts
    assert node.boot() == "1.3.0"


LFS_SCRIPT = r'''
import binascii, json, os, sys, vfs
sys.path.insert(0, MODULES)
sys.path.insert(0, STUBS)
import nodescale, _flashbdev
import _install

BS = 8192
traffic = [0, 0]     # bytes programmed, blocks erased


class Ram:
    def __init__(self, n):
        self.d = bytearray(b"\xff" * (BS * n))
        self.n = n

    def readblocks(self, b, buf, off=0):
        buf[:] = self.d[b * BS + off:b * BS + off + len(buf)]

    def writeblocks(self, b, buf, off=None):
        if off is None:
            self.d[b * BS:(b + 1) * BS] = b"\xff" * BS
            off = 0
        self.d[b * BS + off:b * BS + off + len(buf)] = buf
        traffic[0] += len(buf)

    def ioctl(self, op, arg):
        if op == 4:
            return self.n
        if op == 5:
            return BS
        if op == 6:
            self.d[arg * BS:(arg + 1) * BS] = b"\xff" * BS
            traffic[1] += 1
        return 0


def free():
    return os.statvfs("/")[3]


def write(root, files):
    for path, data in files:
        parts = (root + "/" + path).split("/")
        for i in range(2, len(parts)):
            d = "/".join(parts[:i])
            try:
                os.stat(d)
            except OSError:
                os.mkdir(d)
        with open(root + "/" + path, "wb") as f:
            f.write(data)


def tree(d="/"):
    out = {}
    for e in os.ilistdir(d):
        p = (d if d != "/" else "") + "/" + e[0]
        if e[1] & 0x4000:
            out[p] = None
            out.update(tree(p))
        else:
            with open(p, "rb") as f:
                out[p] = binascii.crc32(f.read())
    return out


class Placed(Exception):
    pass


# The slot, as far as run() goes: place() is where LittleFS's part is over.
class Slot:
    def __init__(self, copy):
        self.copy = copy
        self.at_place = None

    def area(self):
        return [True, self.copy]

    def fits(self, size, copy):
        return 0

    def place(self, size, copy):
        self.at_place = (free(), tree())
        raise Placed()

    def drop(self, i):
        if i == 1:
            self.copy = False

    def done(self):
        pass


class Bundle:
    def __init__(self, files):
        self.blob = b"".join(d for _, d in files)
        self.files = []
        at = 0
        for p, d in files:
            self.files.append((p, at, len(d)))
            at += len(d)
        self.outcome = None

    def info(self):
        return "example", "0.2.0", "ab" * 32, self.files, 1, 6, "example", "1.4"

    def read(self, offset, n):
        return self.blob[offset:offset + n]

    def installed(self, ok, why):
        self.outcome = (ok, why)


def hmeta(files):
    return {"api": 1, "mpy": 6, "pack": "example", "core": "1.4",
            "crc": {p[5:]: binascii.crc32(d) for p, d in files if p.startswith("hold/")}}


def data(n, k):
    return bytes([k]) * n


CODE = [("main.py", data(800, 1)), ("app_main.mpy", data(9000, 2)), ("lib/a.mpy", data(4000, 3))]
OLD_HOLD = [("hold/" + p, data(n, 4)) for p, n in FIELD_HOLD]
NEW_HOLD = [("hold/" + p, data(n, 5)) for p, n in LATER_HOLD]
CHIP = [("chip.bin", data(55068, 6))]


# A node's file system (28 of 43 blocks used): the running application's
# chip.bin and hold, no copy; with @p copy, a copy's files as well.
def laid_out(copy, hold=OLD_HOLD, filler=0):
    try:
        vfs.umount("/")
    except OSError:
        pass
    bd = Ram(43)
    vfs.VfsLfs2.mkfs(bd, progsize=256)
    vfs.mount(vfs.VfsLfs2(bd, progsize=256), "/")
    for d in ("/apps", "/data", "/data/slotcheck", "/data/example", "/lib", "/apps/app.files"):
        os.mkdir(d)
    write("/apps", [("active", b""), ("app.files/chip.bin", CHIP[0][1])])
    write("/apps/hold", [(p[5:], d) for p, d in hold] + [("hold.json", json.dumps(hmeta(hold)).encode())])
    if copy:
        write("/apps/prev.files", [("chip.bin", data(55068, 7)), ("t.json", data(300, 7))])
    # A file a block for each of @p filler: one free level after another.
    write("/lib", [("f%02d" % i, data(4000, 8)) for i in range(filler)])


def run(bundle, copy, filler):
    laid_out(copy, filler=filler)
    if bundle is REPAIR:
        with open("/apps/hold/devhold.mpy", "wb") as f:
            f.write(b"rot")
    level, before = free(), tree()
    slot = Slot(copy)
    b = Bundle(bundle)
    _install._flashbdev = slot
    _install._bundle = b
    traffic[0] = traffic[1] = 0
    _install.run(False, None)
    return level, before, slot, b.outcome, free(), tree()


REPAIR = CODE + OLD_HOLD
# Many small files in one directory: LittleFS splits it, so the write takes
# more than the least counted, and runs out part way.
TABLES = [("tables/t%02d.json" % i, data(900, 9)) for i in range(12)]
CASES = (("later", CODE + NEW_HOLD), ("chip", CODE + CHIP + NEW_HOLD), ("tables", CODE + TABLES + OLD_HOLD),
         ("repair", REPAIR))
laid_out(True)
with_copy = free()
laid_out(False)
print("listing", 43 - free(), free(), free() - with_copy)
copy_blocks = free() - with_copy
for name, bundle in CASES:
    rows = []
    for copy in (False, True):
        laid_out(copy)
        top = free()
        for filler in range(top + 1):
            level, before, slot, outcome, after, now = run(bundle, copy, filler)
            ok, why = outcome
            gave = "the rollback copy was given up" in why
            placed = slot.at_place is not None
            fixed = "is written again" in why
            done = fixed if bundle is REPAIR else placed
            # Nothing of what runs is touched before the slot: the running
            # application's files and hold (but a repair), its marks, the rest.
            for p, v in before.items():
                if p.startswith("/apps/prev.files") or fixed and p.startswith("/apps/hold/"):
                    continue
                assert now.get(p) == v, (name, copy, level, p, outcome)
            for p in now:
                assert not p.startswith(("/apps/new.files", "/apps/hold.new", "/apps/hold.put", "/apps/hold.fix")), p
            if gave:
                assert copy and not slot.copy and not any(p.startswith("/apps/prev.files") for p in now)
            else:
                assert all(now.get(p) == v for p, v in before.items() if p.startswith("/apps/prev.files"))
            # A copy is never given up for a write that then fails.
            assert done or not gave, (name, level, why)
            if bundle is REPAIR:
                assert fixed or "the safe hold is damaged and there is no room to write it again" in why, why
                if fixed:
                    assert now["/apps/hold/devhold.mpy"] == binascii.crc32(dict(OLD_HOLD)["hold/devhold.mpy"])
            if placed:
                assert why.startswith("Placed"), why
            else:
                assert why.startswith("no room in the file system"), why
            if not fixed:
                # What a write left is gone: the free blocks as they were, and
                # the copy's, if it went.
                assert after == level + (copy_blocks if gave else 0), (name, copy, level, after, outcome)
            took = level + (copy_blocks if gave else 0) - slot.at_place[0] if placed else -1
            rows.append((copy, level, done, gave, took, traffic[0], traffic[1], why.replace(" ", "_")))
    # A copy is given up only where the write without one does not fit at the
    # same free blocks (the install's, or a repair's), and there always, but
    # where what it surely frees could not make the room (it is kept).
    fits = {lv: p for c, lv, p, g, t, pb, eb, w in rows if not c}
    for c, lv, p, g, t, pb, eb, w in rows:
        if c and lv in fits:
            assert g == (not fits[lv]) or not g and ("at_least" in w or "copy_kept" in w), (name, lv, p, g, w)
    for r in rows:
        print(name, *r)
'''


def test_a_full_file_system_under_micropython_never_costs_the_application(tmp_path):
    # _install.run() itself on the unix port's LittleFS, mounted as _boot.py
    # mounts it (8 KB blocks, 43 of them, progsize 256, mtime on), laid out
    # as a node's is (28 blocks used, 15 free), then filled a block at a time
    # to every free level: a later bundle (a new hold), one with a chip.bin, one whose files LittleFS splits across pairs (it takes more
    # than the least the installer counts, so a write runs out part way), and
    # a damaged hold's repair; each with no copy and with one. The script
    # checks each run: nothing that runs is touched before the slot, what a
    # failed write left is gone with the free blocks as they were, and the
    # copy is given up exactly where the write without it found no room.
    import subprocess
    (tmp_path / "nodescale.py").write_text("_bundle = None\n")
    (tmp_path / "_flashbdev.py").write_text("")
    script = ("MODULES = %r\nSTUBS = %r\nFIELD_HOLD = %r\nLATER_HOLD = %r\n"
              % (MODULES, str(tmp_path), [(p[5:], len(d)) for p, d in FIELD_HOLD.items()],
                 [(p[5:], len(d)) for p, d in LATER_HOLD.items()]) + LFS_SCRIPT)
    out = subprocess.run([unix_port(), "-X", "heapsize=16M", "-c", script], capture_output=True, text=True,
                         timeout=300)
    assert out.returncode == 0, out.stdout + out.stderr
    lines = [line.split() for line in out.stdout.splitlines() if not line.startswith("bundle:")]
    assert lines[0] == ["listing", "28", "15", "9"], "the node's listing, laid out again, uses what the node does"
    rows = {}
    for name, copy, level, done, gave, took, *_ in lines[1:]:
        rows.setdefault((name, copy == "True"), {})[int(level)] = (done == "True", gave == "True", int(took))
    # The later bundle's install: 15 free, no copy, and it takes 10.
    assert rows["later", False][15] == (True, False, 10)
    assert [lv for lv, (done, _, _) in rows["later", False].items() if done] == list(range(15, 9, -1))
    # Where the split runs a write out part way, it was tried and refused.
    assert any(not done for lv, (done, _, _) in rows["tables", False].items() if lv >= 4)
    assert all(gave for lv, (done, gave, _) in rows["tables", True].items())
    assert rows["repair", True][1] == (True, True, 3)
    # A copy whose files surely free too little is kept, and the install is
    # refused: the bundle with chip.bin needs 17 at least, 6 free and the
    # copy's 9, so giving up the copy would not make the room.
    assert rows["chip", True][6] == (False, False, -1)
    assert rows["later", True][0] == (False, False, -1)


def test_with_room_the_copy_stays_until_the_slot_is_placed(node):
    # Room for the new files beside both: nothing of the copy is given up,
    # and a new hold goes to hold.new, named only once the slot is placed.
    running(node)
    node.fs.blocks = node.fs.used() + 40
    bigger = dict(large_app(4), **{"hold/devhold.mpy": b"H" * 5000})
    assert node.install(bigger, copy=True, version="1.4.0") == [(True, "")]
    assert node.fs.files["/apps/hold.new/devhold.mpy"] == b"H" * 5000
    assert "/apps/hold.new/hold.json" in node.fs.files and "/apps/new.files" not in node.fs.dirs
    node.passed()
    node.settle_hold()
    assert node.fs.files["/apps/hold/devhold.mpy"] == b"H" * 5000


def test_a_full_file_system_at_any_write_never_costs_the_application(node):
    # Like the reset at every write: the file system is full from the 1st,
    # 2nd, ... write of an install (ENOSPC), until one runs whole. Before the
    # slot is touched it stays full until the copy goes: what was written
    # goes, the write is tried again as it was and fails too, then the copy
    # (whose files make room) is given up and the write tried again, which
    # goes through. Past the slot, one write fails, and the application that
    # ran is back, with its files. Either way the application that ran never
    # goes without a whole one in its place.
    at = 1
    before_place = 0
    while True:
        node.slot, node.fs = Slot(), Files()
        node.check = checker(node)
        running(node)
        count = [0]
        placed = [False]

        def fault():
            count[0] += 1
            placed[0] |= node.slot.busy
            full = count[0] > at and not placed[0] and "/apps/prev.files" in node.fs.dirs
            if count[0] == at or full:
                raise OSError(28, "ENOSPC")

        node.fs.fault = fault
        # A new hold too, so its writes are among those that fail.
        outcome = node.install(dict(large_app(4), **{"hold/devhold.mpy": b"H" * 5000}), copy=True, version="1.4.0")
        node.fs.fault = lambda: None
        if count[0] < at:
            assert outcome == [(True, "")], outcome
            break
        assert not node.slot.busy
        if outcome[0][0]:
            assert outcome == [(True, "; the rollback copy was given up for room")], (at, outcome)
            assert not any(p.startswith("/apps/new.files/") for p in node.fs.files), at
            # The one that ran is the copy now; the one below it went for room.
            assert parse(node.slot.copy_bytes())["app_main.mpy"] == bytes([3]) * 9000, at
            assert node.boot(trial=True) == "1.4.0", at
            before_place += 1
        else:
            assert outcome[0][1] == "the file system is full", (at, outcome)
            # Past the slot: the application that ran is back at the top
            # with its files (the copy below it was given up for it).
            assert parse(node.slot.image_bytes())["app_main.mpy"] == bytes([3]) * 9000, at
            assert node.fs.files["/apps/app.files/chip.bin"] == bytes([3]) * (55 * 1024), at
            assert node.boot() == "1.3.0", at
        at += 1
    # Every file-system write of the new bundle comes before the slot is
    # touched: only the trial's own marks and the files' renames come after.
    assert at > 10 and before_place >= at - 9, (before_place, at)


def test_a_write_that_finds_no_room_once_is_tried_again_with_the_copy_kept(node):
    # LittleFS can refuse a write for room with blocks free
    # (those freed since its lookahead last scanned), and the next write
    # finds them. One ENOSPC at any write of the bundle's files and hold
    # costs nothing: the write is tried again as it was, and the copy stays.
    at = 1
    retried = 0
    while True:
        node.slot, node.fs = Slot(), Files()
        node.check = checker(node)
        running(node)
        copy = node.slot.copy_bytes()
        count = [0]

        placed = [False]

        def fault():
            count[0] += 1
            placed[0] |= node.slot.busy
            if count[0] == at and not placed[0]:
                raise OSError(28, "ENOSPC")

        node.fs.fault = fault
        outcome = node.install(dict(large_app(4), **{"hold/devhold.mpy": b"H" * 5000}), copy=True, version="1.4.0")
        node.fs.fault = lambda: None
        if placed[0] and count[0] >= at or count[0] < at:
            break
        if outcome[0][0]:
            # Tried again as it was: the one that ran is the copy now, and
            # nothing was given up.
            assert outcome == [(True, "")], (at, outcome)
            assert parse(node.slot.copy_bytes())["app_main.mpy"] == bytes([3]) * 9000, at
            assert node.boot(trial=True) == "1.4.0", at
            retried += 1
        else:
            # A metadata write outside the files' (the hold's renames, the
            # trial's marks): refused, with the slot and the copy untouched.
            assert outcome == [(False, "the file system is full")], (at, outcome)
            assert node.slot.copy_bytes() == copy, at
            assert node.boot() == "1.3.0", at
        at += 1
    assert retried >= at - 6, (retried, at)


def test_a_full_file_system_with_no_copy_is_refused_and_nothing_changes(node):
    # The same faults with no copy to give up: full from each write before
    # the slot, the install is refused and the file system is as it was.
    at = 1
    refused = 0
    while True:
        node.slot, node.fs = Slot(), Files()
        node.check = checker(node)
        node.install(large_app(3), version="1.3.0")
        node.passed()
        node.settle_hold()
        files, dirs = dict(node.fs.files), set(node.fs.dirs)
        count = [0]

        placed = [False]

        def fault():
            count[0] += 1
            placed[0] |= node.slot.busy
            if count[0] == at or count[0] > at and not placed[0]:
                raise OSError(28, "ENOSPC")

        node.fs.fault = fault
        outcome = node.install(dict(large_app(4), **{"hold/devhold.mpy": b"H" * 5000}), version="1.4.0")
        node.fs.fault = lambda: None
        if count[0] < at:
            assert outcome == [(True, "")], outcome
            break
        if outcome[0][1] == "no room in the file system":
            assert not outcome[0][0]
            assert node.fs.files == files and node.fs.dirs == dirs, at
            refused += 1
        else:
            # Past the slot: back to the one that ran (no copy: none at all).
            assert outcome == [(False, "the file system is full")], (at, outcome)
        assert node.boot() in ("1.3.0", None), at
        at += 1
    assert at > 10 and refused >= at - 9, (refused, at)


def test_a_reset_in_an_install_never_settles_an_untried_hold(node):
    # Code and a new hold, no files in
    # LittleFS, the same pages as the image that runs. A reset after place()
    # but before the image is erased leaves the old image whole at the top;
    # start() takes it for a return to the copy and runs it, and _boot.py's
    # settle_hold() would then make the new bundle's hold /apps/hold although
    # that bundle never had its trial. hold.json is named only once the image
    # is verified.
    def code(n, devhold=b"h" * 1108):
        return dict(dict(FILES, **HOLD), **{"app_main.mpy": bytes([n]) * 9000, "hold/devhold.mpy": devhold})

    bad = []
    at = 1
    while True:
        node.slot, node.fs = Slot(), Files()
        node.check = checker(node)
        node.fs.dirs |= {"/data", "/lib"}
        node.install(code(2), version="1.2.0")
        node.passed()
        node.settle_hold()
        node.install(code(3), copy=True, version="1.3.0")
        node.passed()
        node.settle_hold()
        uncut = node.cut(at)
        try:
            node.install(code(4, b"H" * 5000), copy=True, version="1.4.0")
            uncut()
            break
        except PowerCut:
            uncut()
        runs = node.boot()
        node.settle_hold()          # _boot.py, after start()
        if node.fs.files.get("/apps/hold/devhold.mpy") != b"h" * 1108:
            bad.append((at, runs))
        at += 1
    assert at > 10
    assert not bad, "an untried hold became /apps/hold after a reset at (write, what runs): %r" % bad


@pytest.mark.parametrize("errno", [28, 5])
def test_a_remove_that_fails_anywhere_in_an_install_never_costs_the_application(node, errno):
    # Each remove and rmdir of an install fails in turn (the file system
    # full, or an I/O error), one per install, the copy and a new hold
    # beside the application that ran. The install reports once, and the next
    # start runs a whole application: the new one on trial if it was written,
    # else the one that ran, with its files; the hold that runs is a whole
    # one, the old or the new.
    at = 1
    while True:
        node.slot, node.fs = Slot(), Files()
        node.check = checker(node)
        running(node)
        count = [0]

        def fault(path):
            count[0] += 1
            if count[0] == at:
                raise OSError(errno, "EIO" if errno == 5 else "ENOSPC")

        node.fs.remove_fault = fault
        outcome = node.install(dict(large_app(4), **{"hold/devhold.mpy": b"H" * 5000}), copy=True, version="1.4.0")
        node.fs.remove_fault = lambda path: None
        if count[0] < at:
            assert outcome == [(True, "")], outcome
            break
        assert len(outcome) == 1, (at, outcome)
        assert not node.slot.busy, at
        if outcome[0][0]:
            assert node.boot(trial=True) == "1.4.0", (at, outcome)
            node.passed()
            assert node.boot() == "1.4.0", at
            assert node.fs.files["/apps/app.files/chip.bin"] == bytes([4]) * (55 * 1024), at
        else:
            assert node.boot() == "1.3.0", (at, outcome)
            assert node.fs.files["/apps/app.files/chip.bin"] == bytes([3]) * (55 * 1024), at
        node.settle_hold()
        assert node.fs.files.get("/apps/hold/devhold.mpy") in (b"h" * 1108, b"H" * 5000), at
        assert "/apps/hold/hold.json" in node.fs.files, at
        at += 1
    assert at > 3, at


@pytest.mark.parametrize("errno", [28, 5])
@pytest.mark.parametrize("faults", [1, 2])
def test_a_remove_that_fails_anywhere_in_a_return_to_the_copy_runs_a_whole_application(node, errno, faults):
    # A trial that ended, and each remove and rmdir of the return to the copy
    # failing in turn, once (LittleFS refusing a commit that the next try
    # makes), or twice in a row (the try after it fails too). Once, the
    # return is tried again from the top and the application that ran before
    # the install runs, whole. Twice, no image runs (the safe hold would),
    # and the next start finishes the return. The error never ends _boot.py
    # with no application and no safe hold until the next VM start.
    at = 1
    while True:
        node.slot, node.fs = Slot(), Files()
        node.check = checker(node)
        running(node)
        node.install(dict(large_app(4), **{"hold/devhold.mpy": b"H" * 5000}), copy=True, version="1.4.0")
        assert node.boot(trial=True) == "1.4.0"
        count = [0]

        def fault(path):
            count[0] += 1
            if at <= count[0] < at + faults:
                raise OSError(errno, "EIO" if errno == 5 else "ENOSPC")

        node.fs.remove_fault = fault
        first = node.boot()
        node.fs.remove_fault = lambda path: None
        if count[0] < at:
            assert first == "1.3.0"
            break
        if faults == 1:
            assert first == "1.3.0", at
        else:
            assert first in ("1.3.0", None), at
            assert node.boot() == "1.3.0", (at, first)
        assert node.fs.files["/apps/app.files/chip.bin"] == bytes([3]) * (55 * 1024), at
        node.settle_hold()
        assert node.fs.files.get("/apps/hold/devhold.mpy") == b"h" * 1108, at
        at += 1
    assert at > 10, at
