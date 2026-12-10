#!/usr/bin/env bash
# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

# site-ca.sh — give a Wi-SUN network credentials of its own: a site CA, the border router's
# certificate under it, and the device certificate the nodes join with.
#
#   deploy/wsbrd/site-ca.sh CONFIG_DIR CA_DIR
#
# CONFIG_DIR is the folder wsbrd's -F file is in (wsbrd/config/ beside compose.yml); the
# entrypoint passes its br_key.pem, br_cert.pem and ca_cert.pem to wsbrd. CA_DIR keeps the CA's
# private key (ca.key) and, in CA_DIR/node/, the node's ca.pem, device.pem and device.key, the
# folder the firmware's tools/wisun_credentials.py builds into a secure node image. Keep CA_DIR
# off the console's mounts: whoever holds ca.key can admit any node to the network.
#
# A network that already has all three files in CONFIG_DIR keeps them, so a re-run changes
# nothing. One with only some of them is refused (exit 1): those are someone's own, and mixing
# them with new ones would form a network no node trusts. With ca.key already in CA_DIR, a new
# border router certificate is issued under that CA, so the nodes keep trusting it.
#
# The certificates follow the Wi-SUN FAN profile wsbrd and the node stack check: P-256 keys,
# ECDSA with SHA-256, the FAN extended key usage, and a critical hardware module name (RFC 4108)
# in the subject alternative name.
#
# Prints one line per file it writes, and never a key.

set -euo pipefail

PROG=site-ca.sh
CONFIG_DIR="${1:?usage: $PROG CONFIG_DIR CA_DIR}"
CA_DIR="${2:?usage: $PROG CONFIG_DIR CA_DIR}"

# No expiry a gateway outlives: nodes have no clock to renew by, and the profile's own example
# chain runs to the end of 9999.
DAYS=36500
# id-kp-wisun-fan-device, which the profile requires beside TLS's client or server usage.
FAN_EKU=1.3.6.1.4.1.45605.1
# The hardware module name's type, one for the border router and one for the nodes, as in
# wisun-br-linux's example chain; the serial number is this site's own.
HW_TYPE_BR=1.3.6.1.4.1.39873.1
HW_TYPE_NODE=1.3.6.1.4.1.39873.2

say() { echo "$PROG: $*"; }

have=0
for f in br_key.pem br_cert.pem ca_cert.pem; do [ ! -e "$CONFIG_DIR/$f" ] || have=$((have + 1)); done
if [ "$have" = 3 ]; then
  say "$CONFIG_DIR has the network's own br_key.pem, br_cert.pem and ca_cert.pem; kept"
  exit 0
fi
if [ "$have" != 0 ]; then
  say "$CONFIG_DIR has some of br_key.pem, br_cert.pem and ca_cert.pem but not all; add the rest from the same CA, or remove them for a new one" >&2
  exit 1
fi

# CONFIG_DIR is the console's to read too (wsbrd.conf); only the keys written into it are 0600.
mkdir -p "$CONFIG_DIR"
umask 077
mkdir -p "$CA_DIR/node"
chmod 700 "$CA_DIR" "$CA_DIR/node"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

newkey() { openssl genpkey -algorithm EC -pkeyopt ec_paramgen_curve:P-256 -out "$1" 2> /dev/null; }

# One leaf: KEY, SUBJECT, TLS usage (clientAuth or serverAuth), hardware type, OUT.
leaf() {
  local key="$1" subject="$2" usage="$3" hwtype="$4" out="$5"
  cat > "$work/ext" <<EOF
keyUsage = critical, digitalSignature, keyAgreement
extendedKeyUsage = critical, $FAN_EKU, $usage
subjectAltName = critical, otherName:1.3.6.1.5.5.7.8.4;SEQUENCE:hmn
authorityKeyIdentifier = keyid
[hmn]
hwType = OID:$hwtype
hwSerialNum = FORMAT:HEX,OCTETSTRING:$(openssl rand -hex 8)
EOF
  openssl req -new -key "$key" -subj "/CN=$subject" -out "$work/csr" 2> /dev/null
  openssl x509 -req -in "$work/csr" -CA "$CA_DIR/ca.pem" -CAkey "$CA_DIR/ca.key" \
    -set_serial "0x$(openssl rand -hex 16)" -days "$DAYS" -sha256 \
    -extfile "$work/ext" -out "$out" 2> /dev/null
}

if [ -e "$CA_DIR/ca.key" ] && [ -e "$CA_DIR/ca.pem" ]; then
  say "issuing under the CA in $CA_DIR"
else
  newkey "$CA_DIR/ca.key"
  openssl req -x509 -new -key "$CA_DIR/ca.key" -subj "/CN=NodeScale site CA $(openssl rand -hex 4)" \
    -days "$DAYS" -sha256 -set_serial "0x$(openssl rand -hex 16)" \
    -addext "basicConstraints = critical, CA:TRUE, pathlen:0" \
    -addext "keyUsage = critical, keyCertSign, cRLSign" \
    -out "$CA_DIR/ca.pem" 2> /dev/null
  say "a new site CA: $CA_DIR/ca.pem (its key, ca.key, stays in $CA_DIR)"
fi

newkey "$work/br.key"
leaf "$work/br.key" "NodeScale border router" serverAuth "$HW_TYPE_BR" "$work/br.pem"
newkey "$work/device.key"
leaf "$work/device.key" "NodeScale node" clientAuth "$HW_TYPE_NODE" "$work/device.pem"

install -m 600 "$work/br.key" "$CONFIG_DIR/br_key.pem"
install -m 644 "$work/br.pem" "$CONFIG_DIR/br_cert.pem"
install -m 644 "$CA_DIR/ca.pem" "$CONFIG_DIR/ca_cert.pem"
say "the border router's credentials: $CONFIG_DIR/br_key.pem, br_cert.pem, ca_cert.pem"

if [ ! -e "$CA_DIR/node/device.key" ]; then
  install -m 600 "$work/device.key" "$CA_DIR/node/device.key"
  install -m 644 "$work/device.pem" "$CA_DIR/node/device.pem"
fi
install -m 644 "$CA_DIR/ca.pem" "$CA_DIR/node/ca.pem"
say "the nodes' credentials: $CA_DIR/node/ (build them into the node image with the firmware's tools/wisun_credentials.py)"
