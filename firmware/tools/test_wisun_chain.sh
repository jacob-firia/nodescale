#!/usr/bin/env bash
# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

#
# test_wisun_chain.sh <folder>: write a throwaway Wi-SUN credential chain for
# tests into <folder>, in the layout NODESCALE_WISUN_CREDENTIALS takes:
#
#   ca.pem       a P-256 CA (basicConstraints CA:true)
#   device.pem   a device certificate the CA signed
#   device.key   the device's private key
#
# Every run makes a new chain, so a test owns its folder and deletes it when
# it ends (mktemp -d, then rm -rf in a trap). It is a test fixture: an image
# built with it is never flashed, and it is not how an owner makes the chain
# their border router and nodes use.
#
# Runs on bash 3.2 (macOS's /bin/bash) with LibreSSL or OpenSSL.
set -euo pipefail

[[ $# -eq 1 ]] || { sed -n '3,9p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//' >&2; exit 2; }
out="$1"
mkdir -p "$out"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

printf '%s\n' '[ca]' 'basicConstraints=critical,CA:true' 'keyUsage=critical,keyCertSign,cRLSign' \
    '[dev]' 'basicConstraints=critical,CA:false' 'keyUsage=critical,digitalSignature,keyAgreement' \
    > "$work/ext.cnf"

openssl ecparam -name prime256v1 -genkey -noout -out "$work/ca.key" 2>/dev/null
openssl req -new -x509 -key "$work/ca.key" -subj "/CN=test Wi-SUN CA" -days 2 \
    -sha256 -extensions ca -config <(printf '%s\n' '[req]' 'distinguished_name=dn' '[dn]'; cat "$work/ext.cnf") \
    -out "$out/ca.pem" 2>/dev/null

openssl ecparam -name prime256v1 -genkey -noout -out "$work/dev-ec.key" 2>/dev/null
openssl pkcs8 -topk8 -nocrypt -in "$work/dev-ec.key" -out "$out/device.key"
openssl req -new -key "$out/device.key" -subj "/CN=test Wi-SUN node" -out "$work/dev.csr" 2>/dev/null
openssl x509 -req -in "$work/dev.csr" -CA "$out/ca.pem" -CAkey "$work/ca.key" -CAcreateserial \
    -CAserial "$work/ca.srl" -days 2 -sha256 -extfile "$work/ext.cnf" -extensions dev \
    -out "$out/device.pem" 2>/dev/null

openssl verify -CAfile "$out/ca.pem" "$out/device.pem" >/dev/null
