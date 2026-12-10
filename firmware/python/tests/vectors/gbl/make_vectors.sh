#!/usr/bin/env bash
# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

#
# make_vectors.sh: remake the GBL test vectors in this folder with the vendor's Commander.
#
#   COMMANDER=<commander> ./make_vectors.sh          (or commander on PATH)
#
# The vectors are signed by Commander's own signing (--keyfile, --sign), not by sign.py, so
# test_gbl_oracle.py checks gbl.py against a third program. ECDSA signatures are random, so a
# remake changes every signed file; commit them together. test-key.pem is kept: it is the
# denylisted test key (its fingerprint is in tools/signing-denylist.txt). The other key is a
# throwaway made here and deleted.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
CMD="${COMMANDER:-$(command -v commander || true)}"
[[ -n "$CMD" ]] || { echo "make_vectors: set COMMANDER or put commander on PATH" >&2; exit 1; }

# tiny.s37: a 1 KB core at 0x08006000, the reference core's start: a vector table whose word 13
# points at application properties (an MCU application, not signed), a spin loop, a string.
python3 - <<'PY'
import struct
start = 0x08006000
img = bytearray(b"\xff" * 0x400)
reset = start + 0x201
struct.pack_into("<II", img, 0, 0x20001000, reset)
for word in range(2, 16):
    struct.pack_into("<I", img, word * 4, reset)
struct.pack_into("<I", img, 13 * 4, start + 0x100)
props = bytes.fromhex("13b779fac925ddb7adf3cfe0f1b614b8")   # application properties magic
props += struct.pack("<III", 0x201, 0, 0)                     # struct version, no signature yet
props += struct.pack("<III", 0x10, 0x00010000, 0)             # MCU application, version, caps
props += b"nodescale tests\x00" + struct.pack("<II", 0, 0)    # product id (16 bytes), no certificate
img[0x100 : 0x100 + len(props)] = props
img[0x200:0x204] = bytes.fromhex("fee7fee7")                  # b . (spin)
msg = b"NodeScale GBL oracle test vector\n"
img[0x220 : 0x220 + len(msg)] = msg

def record(kind, address, data):
    body = struct.pack(">I", address) + data
    n = len(body) + 1
    return f"S{kind}{n:02X}{body.hex().upper()}{(~(n + sum(body))) & 0xFF:02X}"

lines = ["S0030000FC"]
lines += [record(3, start + o, bytes(img[o : o + 16])) for o in range(0, len(img), 16)]
lines.append(record(7, reset, b""))
open("tiny.s37", "w").write("\n".join(lines) + "\n")
PY

work=$(mktemp -d ./.make-XXXXXX)
trap 'rm -rf "$work"' EXIT
openssl ecparam -name prime256v1 -genkey -noout -out "$work/other.pem"
[[ -f test-key.pem ]] || openssl ecparam -name prime256v1 -genkey -noout -out test-key.pem
openssl ec -in test-key.pem -pubout -out test-key.pub.pem 2>/dev/null

run() { out=$("$CMD" "$@" 2>&1); if grep -q ERROR <<<"$out"; then echo "$out" >&2; exit 1; fi; }
run convert tiny.s37 --secureboot --keyfile test-key.pem -o "$work/core.s37"
run convert tiny.s37 --secureboot --keyfile "$work/other.pem" -o "$work/core-other.s37"
run gbl create signed.gbl --app "$work/core.s37" --sign test-key.pem --compress lzma
run gbl create unsigned.gbl --app tiny.s37 --compress lzma
run gbl create wrong-key.gbl --app "$work/core.s37" --sign "$work/other.pem" --compress lzma
run gbl create core-wrong-key.gbl --app "$work/core-other.s37" --sign test-key.pem --compress lzma
run gbl create core-unsigned.gbl --app tiny.s37 --sign test-key.pem --compress lzma
echo "make_vectors: tiny.s37 and five GBLs written"
