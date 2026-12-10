#!/usr/bin/env bash
# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

# wsbrd/site-ca.sh: a Wi-SUN network's own credentials, with openssl and no Docker.
#
#   - A new network gets a site CA, the border router's key and certificate under it, and the
#     nodes' device certificate, each in the Wi-SUN FAN profile (P-256, the FAN usage, a
#     critical hardware module name); the keys are 0600 and the CA's folder 0700.
#   - No two runs make the same CA, and nothing it makes is the published example chain.
#   - A network with all three of its own files keeps them; one with only some is refused.
#   - With the CA kept, a new border router certificate chains to the same CA.
#   - No key is printed.
#
#     bash deploy/tests/test_site_ca.sh
# shellcheck disable=SC2016,SC2034
set -uo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CA_SH="$here/../wsbrd/site-ca.sh"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
fails=0
check() { if eval "$2"; then echo "ok   $1"; else echo "FAIL $1"; fails=$((fails + 1)); fi; }
mode() { stat -c '%a' "$1" 2> /dev/null || stat -f '%Lp' "$1"; }
ext() { openssl x509 -in "$1" -noout -ext "$2" 2> /dev/null; }
# der_ext <cert> <extension>: the extension's value as DER hex, after "critical " when it is.
# Read from the DER, not -text: OpenSSL 3.0 prints the FAN usage as a bare OID and the
# hardware module name as "<unsupported>", where later versions print their names.
der_ext() {
  openssl x509 -in "$1" -outform DER | openssl asn1parse -inform DER | awk -v n=":$2" '
    !f && substr($0, length($0) - length(n) + 1) == n { f = 1; next }
    f && /BOOLEAN *:255/ { printf "critical " ; next }
    f && /OCTET STRING/ { sub(/.*HEX DUMP\]:/, ""); print; exit }'
}
# The OIDs, DER-encoded: the FAN usage (1.3.6.1.4.1.45605.1), TLS server and client
# authentication, the hardware module name's type (RFC 4108), the P-256 curve.
FAN=06092B0601040182E42501 TLS_Server=06082B06010505070301 TLS_Client=06082B06010505070302
HMN=06082B06010505070804

C="$TMP/a/config" A="$TMP/a/ca"
mkdir -p "$C"
out="$(bash "$CA_SH" "$C" "$A" 2>&1)"; code=$?
check "a new network: exit 0" '[ "$code" = 0 ]'
check "the border router's and the nodes' certificates chain to the site CA" \
  'openssl verify -CAfile "$C/ca_cert.pem" "$C/br_cert.pem" "$A/node/device.pem" > /dev/null'
check "the CA wsbrd trusts is the one the nodes get, and the CA's own" \
  'cmp -s "$C/ca_cert.pem" "$A/ca.pem" && cmp -s "$A/node/ca.pem" "$A/ca.pem"'
check "the CA is a CA, and no leaf is" \
  'ext "$A/ca.pem" basicConstraints | grep -q "CA:TRUE" && ! ext "$C/br_cert.pem" basicConstraints | grep -q "CA:TRUE"'
for leaf in "$C/br_cert.pem:Server" "$A/node/device.pem:Client"; do
  f="${leaf%%:*}" usage="${leaf#*:}"
  check "$(basename "$f"): P-256, the FAN usage with TLS $usage, a critical hardware module name" \
    'openssl x509 -in "$f" -outform DER | openssl asn1parse -inform DER | grep -q ":prime256v1" &&
     eku="$(der_ext "$f" "X509v3 Extended Key Usage")" && san="$(der_ext "$f" "X509v3 Subject Alternative Name")" &&
     [ "${eku#critical }" != "$eku" ] && [[ $eku == *$FAN* ]] && want="TLS_$usage" && [[ $eku == *${!want}* ]] &&
     [ "${san#critical }" != "$san" ] && [[ $san == *$HMN* ]]'
done
check "each key matches its certificate" \
  '[ "$(openssl pkey -in "$C/br_key.pem" -pubout)" = "$(openssl x509 -in "$C/br_cert.pem" -noout -pubkey)" ] &&
   [ "$(openssl pkey -in "$A/node/device.key" -pubout)" = "$(openssl x509 -in "$A/node/device.pem" -noout -pubkey)" ]'
check "the keys are 0600, the CA's folders 0700, wsbrd.conf's folder left readable" \
  '[ "$(mode "$C/br_key.pem")" = 600 ] && [ "$(mode "$A/ca.key")" = 600 ] && [ "$(mode "$A/node/device.key")" = 600 ] &&
   [ "$(mode "$A")" = 700 ] && [ "$(mode "$A/node")" = 700 ] && [ "$(mode "$C")" != 700 ]'
check "no key is printed" '! grep -q "PRIVATE KEY" <<< "$out"'

mkdir -p "$TMP/b/config"
bash "$CA_SH" "$TMP/b/config" "$TMP/b/ca" > /dev/null 2>&1
check "two networks get two CAs" '! cmp -s "$A/ca.pem" "$TMP/b/ca/ca.pem"'
names="$(for f in "$C"/*.pem "$A"/*.pem "$A"/node/*.pem; do openssl x509 -in "$f" -noout -subject -issuer 2> /dev/null; done)"
check "nothing it makes is the example chain's: no Wi-SUN Demo subject or issuer" \
  'grep -q "NodeScale site CA" <<< "$names" && ! grep -q "Wi-SUN Demo" <<< "$names"'

before="$(cat "$C/br_cert.pem")"
out="$(bash "$CA_SH" "$C" "$A" 2>&1)"; code=$?
check "all three present: exit 0, kept unchanged" '[ "$code" = 0 ] && [ "$(cat "$C/br_cert.pem")" = "$before" ] && grep -q "kept" <<< "$out"'

ca="$(cat "$A/ca.pem")" node="$(cat "$A/node/device.pem")"
rm "$C/br_key.pem" "$C/br_cert.pem" "$C/ca_cert.pem"
bash "$CA_SH" "$C" "$A" > /dev/null 2>&1; code=$?
check "with the CA kept: a new border router certificate under the same CA, the nodes' kept" \
  '[ "$code" = 0 ] && [ "$(cat "$A/ca.pem")" = "$ca" ] && [ "$(cat "$C/br_cert.pem")" != "$before" ] &&
   openssl verify -CAfile "$A/ca.pem" "$C/br_cert.pem" > /dev/null && [ "$(cat "$A/node/device.pem")" = "$node" ]'

rm "$C/br_key.pem"
key_before="$(cat "$C/br_cert.pem")"
out="$(bash "$CA_SH" "$C" "$A" 2>&1)"; code=$?
check "only some present: exit 1, saying so, nothing written" \
  '[ "$code" = 1 ] && grep -q "some of br_key.pem" <<< "$out" && [ ! -e "$C/br_key.pem" ] && [ "$(cat "$C/br_cert.pem")" = "$key_before" ]'

out="$(bash "$CA_SH" 2>&1)"; code=$?
check "no arguments: a usage error" '[ "$code" != 0 ] && grep -q "usage" <<< "$out"'

echo "test_site_ca: $fails failed"
[ "$fails" -eq 0 ]
