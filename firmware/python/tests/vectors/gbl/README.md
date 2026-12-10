<!-- SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

# GBL test vectors

The files `test_gbl_oracle.py` checks `tools/gbl.py` against, made by `make_vectors.sh` with
the vendor's Commander and its own signing, so the oracle is not checked only against `sign.py`.

| File | What it is | The oracle says |
|---|---|---|
| `tiny.s37` | a 1 KB core at 0x08006000 with application properties, unsigned | (the source) |
| `signed.gbl` | the core signed for secure boot, in a GBL signed by the test key | accepted |
| `unsigned.gbl` | the unsigned core in an unsigned GBL | refused: unsigned |
| `wrong-key.gbl` | `signed.gbl`'s core in a GBL signed by another key | refused: GBL signature |
| `core-wrong-key.gbl` | a core signed by another key, in a GBL the test key signed | refused: secure boot |
| `core-unsigned.gbl` | the unsigned core, in a GBL the test key signed | refused: secure boot |
| `test-key.pem`, `test-key.pub.pem` | the test key | |

`test-key.pem` is a private key, committed on purpose so the vectors can be remade and checked.
It is public, so it must never sign anything that ships: its fingerprint is in
`tools/signing-denylist.txt`, the list of keys the production signing profile refuses.
