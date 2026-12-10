<!-- SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

# The project's keys

The public keys a gateway installed from this repository trusts. `install.sh` copies this folder
into the gateway's `/opt/nodescale/trust/` on its first run, unless it is given `--release-key`
or `--unsigned`, and then applies the key statements in `statements/`. A repair run never copies
it again, so it never moves a gateway's trust set back. Only public keys are here; no private key
is ever committed.

| File | What it is |
|---|---|
| `release/<name>.pub.pem` | A project release key: it signs gateway release manifests. A release verifies when any one of them signed it |
| `root/<name>.pub.pem` | A root key: it signs only key statements, never a release. Each is held offline; who holds them is in `SECURITY.md` ("Known limits"), and a key statement moves one to a new holder |
| `threshold` | How many root keys must sign a key statement: 2 |
| `refused.txt` | Fingerprints no gateway trusts, one per line; `#` lines are comments |
| `statements/<N>.json` | Key statement N (`nodescale-release-keys/1`): the trust set's next version |
| `statements/<N>.json.sigs` | Its signatures, one line per root key: `<fingerprint> <base64 DER signature>` |

This folder as it stands is trust-set version 0. A change to the release keys, the root keys or
the threshold is never an edit of `release/`, `root/` or `threshold`: it is the next statement in
`statements/`, made and signed with `deploy/sign-keys`, which gateways already installed apply
(`nodescale-gateway update keys`, and every `update check` and `update apply`). A statement needs
2 of the root keys a gateway holds; one that changes the root keys or the threshold also needs
its own new threshold of its new root keys.

## The keys and their fingerprints

A fingerprint is the SHA-256 of the public key's DER form (SubjectPublicKeyInfo), in lowercase
hex. Every key here is a P-256 key written with its point uncompressed, so its DER form is
exactly 91 bytes; a gateway, the installer and `deploy/sign-keys` refuse a compressed key, which
OpenSSL would fingerprint differently. On a gateway, a key a statement adds is stored as
`release/<fingerprint>.pub.pem` or `root/<fingerprint>.pub.pem`, its whole fingerprint.

| Key | File | Fingerprint |
|---|---|---|
| Project release key (Google Cloud KMS, in an HSM, used only by the release workflow) | `release/nodescale-release-kms-v2.pub.pem` | `9afe9665d5a50aaae73830c2c13d8ee022a33a5dab16dd6018286939a97a1b9d` |
| Spare release key (offline) | `release/nodescale-spare-1.pub.pem` | `a2bd29500283bda669f36bac8967b6ee020df875e628d3aa5095b64b02646fad` |
| Root key 1 (offline) | `root/nodescale-root-1.pub.pem` | `db41233049c9d428ba27ea414a35428e6efce8367fd0d5d426a57b16dfd03f9f` |
| Root key 2 (offline) | `root/nodescale-root-2.pub.pem` | `4038294f0ee1e422f74d12c4435ca2d79e99940e08322593b21a665dbb5f5e22` |
| Root key 3 (offline) | `root/nodescale-root-3.pub.pem` | `5539f5d363638d11752546ffbcd67e2bdf003efca872525abd484b85bcdc51cd` |

A firmware signing key joins these only when the project publishes prebuilt firmware images.

All five keys are here: the project release key, the spare release key and the three root keys.
`install.sh` copies them on a default first install; it refuses a tree with fewer than
`threshold` distinct root keys in `root/`, since a trust set without them refuses every key
statement. If the project key is lost or leaks, the spare signs releases meanwhile and two root
keys sign the statement that drops it (`docs/release-signing.md`, "When a key leaks").

## Checking a fingerprint

Compare each fingerprint with the table in `SECURITY.md`, read from the repository's own page,
not from the copy you downloaded: someone who can change the download can change this file too.

```bash
openssl pkey -pubin -in deploy/keys/release/<name>.pub.pem -outform DER | sha256sum
deploy/sign-keys fingerprint deploy/keys/release/<name>.pub.pem     # the same, with Python
nodescale-gateway update keys                                       # on a gateway: every key it trusts
```

`install.sh` prints each project release key's fingerprint as it installs it. If one differs
from `SECURITY.md`, stop, and report it as `SECURITY.md` says.
