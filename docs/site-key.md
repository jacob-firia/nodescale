<!-- SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

# The site key: backing it up, restoring it, replacing it

Every gateway has a **site key**, an ECDSA P-256 key of its own. It signs each application bundle
an owner uploads, and a node built secure (`NODESCALE_SECURE_BUILD`) installs only a bundle signed
by the site key it was given over its USB cable. This page is for the person who runs a gateway:
what the key protects, where it is, how to keep a copy, and what to do when it is lost.

A gateway whose nodes all run dev builds checks no signature, so its site key protects nothing
yet. Back it up anyway: the day a secure node joins, every node set up from then on trusts it.

## What it protects

- **Covers:** which application code a secure node runs. The node holds the public half, in its
  own flash, and refuses a bundle that is unsigned (`app.err` `UNSIGNED`), signed by another key
  (`BAD_SIGNATURE`), or any bundle at all while it holds no key (`NO_SITE_KEY`). The mesh cannot
  give a node a site key or change one: the `site key` command is USB-only. The rules and their
  tests are in `firmware/docs/Security.md` (sections 6 and 9) and
  `firmware/docs/FirmwareUpdate.md` (4.2).
- **Does not cover:** node firmware images. The bootloaders check a core or radio image against
  the firmware signing key, which never sits on a gateway. Nor data-model writes and settings,
  which the mesh's own credentials gate.

Whoever holds the private half can sign an application every secure node of the site installs.
Keep every copy as safe as the gateway's `.env` and the Wi-SUN site authority (`wsbrd/site-ca/`).

## Where it is

The gateway makes the key the first time it needs it: at the first bundle upload, or when an
owner reads `GET /api/v1/firmware/site-key`. It logs `Made the gateway's site signing key`.

| | |
|---|---|
| On the host | `/var/lib/iot-gateway/data/keys/site.key` |
| In the gateway-server container | `/data/keys/site.key` |
| Format | PKCS#8 PEM, unencrypted |
| Owner and mode | uid 1000 (the container's `iotgw` user), file 0600, folder 0700 |

The folder is `AUTH_KEYS_DIR` when `.env` sets it, else `keys/` beside `AUTH_USERS_FILE`
(`/data/users.json` in `.env.example`); `compose.yml` binds `/data` to
`/var/lib/iot-gateway/data`. The gateway refuses to sign with a key file that anyone but its
owner can read, and says so in its log. It also refuses a key whose private half is published
(the repository's test vectors' keys), with an answer that says to remove `site.key`.

The same folder holds the gateway's other keys: `agent.key`, which signs each person's agent key
(`docs/agents/README.md`), and `agent_tokens.json`, its revocations. Back up the whole folder.

The public half is what a secure node is given. Three ways to read it:

```bash
# on the host: the line to type at a node's USB console
echo "site key $(sudo openssl pkey -in /var/lib/iot-gateway/data/keys/site.key -pubout -outform DER \
  | tail -c 64 | od -An -tx1 -v | tr -d ' \n')"
# on a Thread gateway: the same line, with the Thread network's join line
docker exec gateway-server gw-site-join
# its fingerprint: the SHA-256 of the public key's DER, as the API and sign.py give it
sudo openssl pkey -in /var/lib/iot-gateway/data/keys/site.key -pubout -outform DER | sha256sum
```

An owner can also read `GET /api/v1/firmware/site-key`, which returns the point, the fingerprint
and the join line. At a node's USB console, `site key` with no argument prints the first and last
4 bytes of the key it holds, to compare with the point.

## Back it up

Nothing backs the key up for you. `nodescale-gateway update` copies `.env` and the database
before an update (`updates/<job>/`), not the key folder, and no `nodescale-gateway` command
exports keys. Copy it by hand, once after the key is made and again after any replacement.

Make an encrypted copy with openssl, which every gateway has (it asks for a passphrase twice):

```bash
sudo openssl pkcs8 -topk8 -v2 aes-256-cbc \
  -in /var/lib/iot-gateway/data/keys/site.key -out site.key.enc.pem
sudo openssl pkey -in /var/lib/iot-gateway/data/keys/site.key -pubout -outform DER | sha256sum
```

Write the fingerprint down beside the copy. Then copy the whole folder too, for the agent key
and its revocations, to a place as safe as the encrypted copy:

```bash
sudo tar -C /var/lib/iot-gateway/data -czpf gateway-keys.tgz keys
```

`gateway-keys.tgz` is not encrypted: encrypt it with a tool of your own before it leaves the
gateway, or keep only `site.key.enc.pem`. Keep the copies off the gateway, on media you control,
and the passphrase apart from them. Never commit a copy to a repository.

## Restore it

On the same gateway, or on a new one that replaces it, restore the key before any bundle is
uploaded, so the gateway signs with the key the nodes trust. Stop gateway-server first: it keeps
the key in memory once read, and a running gateway with no key makes a new one at the next
upload.

```bash
cd /opt/nodescale && docker compose stop gateway-server
sudo install -d -o 1000 -g 1000 -m 0700 /var/lib/iot-gateway/data/keys
sudo sh -c 'umask 077; openssl pkcs8 -in site.key.enc.pem -out /var/lib/iot-gateway/data/keys/site.key'
sudo chown 1000:1000 /var/lib/iot-gateway/data/keys/site.key
sudo openssl pkey -in /var/lib/iot-gateway/data/keys/site.key -pubout -outform DER | sha256sum
docker compose start gateway-server
```

From the folder copy instead, with gateway-server stopped:

```bash
sudo tar -C /var/lib/iot-gateway/data -xzpf gateway-keys.tgz
```

Check that the fingerprint matches the one written down, and that `site key` at one node's USB
console shows the first and last bytes of the restored point. The nodes need nothing else.

## If it is lost

When the key file is gone and there is no copy, the gateway makes a new key at the next upload
(or the next read of the site-key route). Then:

- every secure node keeps running the application it has, and its firmware images still update,
  since the firmware key signs them;
- every bundle uploaded from then on is signed by the new key, and every secure node refuses it
  (`BAD_SIGNATURE`);
- bundles already in the library keep their signatures by the lost key, so a node still installs
  those;
- each secure node needs the new key typed at its USB console (`site key <hex>`), which
  means a visit with a cable. Nothing over the mesh can do it.

Nodes running dev builds are not affected.

## Replacing it

There is no command that replaces the site key, and the gateway signs with one key at a time.
Replace it by hand when it may have leaked, or to retire it:

1. Stop gateway-server and move `site.key` out of the key folder (keep it until the last node
   has the new key).
2. Start gateway-server, and read the new key's line (above). Back the new key up.
3. Upload every bundle the site uses again from the console, which replaces each one and signs it
   with the new key.
4. Type the new `site key` line at each secure node's USB console. It takes effect at once.

Until a node has the new key, it refuses every bundle the gateway signs with it. A node that holds
the old key still installs anything the old key signed: there is no way to revoke a site key on a
node other than typing a new one at it.
