#!/usr/bin/env bash
# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

# Key statements against their rules: `nodescale-gateway update keys --from` on a trust set, for
# each case a chain the rules accept or refuse. Every key is made for the run with openssl, in a
# temporary folder deleted with it (fixtures/key_statements.sh); none is committed.
#
#     bash deploy/tests/test_key_statements.sh
#
# Where deploy/sign-keys is there and python3 has the cryptography package, each case also runs
# `sign-keys verify --trust <tree> --statements <tree>/statements` and checks the two agree: both
# accept (and sign-keys prints the shell's final version and every release and root key's
# fingerprint) or both refuse. Without them that part is skipped, and the test says so.
# Each check's condition is a string check() evaluates, so its $ expands there.
# shellcheck disable=SC2016,SC2034
set -uo pipefail
TESTS="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DEPLOY="$(dirname "$TESTS")"
CMD="$DEPLOY/host/nodescale-gateway"
SIGN_KEYS="$DEPLOY/sign-keys"
# shellcheck source-path=SCRIPTDIR source=fixtures/key_statements.sh
. "$TESTS/fixtures/key_statements.sh"
command -v openssl > /dev/null && command -v jq > /dev/null || { echo "test_key_statements: needs openssl and jq"; exit 1; }
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
fails=0 n=0 agreed=0
check() { if eval "$2"; then echo "ok   $1"; else echo "FAIL $1"; fails=$((fails + 1)); [ -z "${out:-}" ] || sed 's/^/      | /' <<< "$out" | tail -n 8; fi; }
ks_init "$tmp/keys"
ks_key r1 r2 r3 r4 r5 r6 a b c x

py=""
if [ -x "$SIGN_KEYS" ] && python3 -I -c "import cryptography" 2> /dev/null; then
  py=1
else
  echo "skip: the sign-keys cross-check (needs deploy/sign-keys and python3 with cryptography)"
fi

# case_ <name>: a fresh tree (roots r1 r2 r3, threshold 2, no release key, version 0) in T, and a
# gateway folder G whose trust set is that tree, as install.sh copies it.
case_() {
  n=$((n + 1)); echo "== $1"
  T="$tmp/$1/tree" G="$tmp/$1/gw" S="$tmp/$1/tree/statements"
  ks_tree "$T" 2 --root r1 r2 r3
  mkdir -p "$G/trust"; : > "$G/.env"
  cp -R "$T/release" "$T/root" "$T/threshold" "$T/refused.txt" "$G/trust/"; echo 0 > "$G/trust/version"
}
snap() { (cd "$G/trust" 2> /dev/null && find . -type f -exec cksum {} + | sort); }
# keys: apply the tree's chain; out and rc. Then shown: `update keys`.
keys() {
  before="$(snap)"
  out="$(NODESCALE_DIR="$G" "$CMD" update keys --from "$T" 2>&1)"; rc=$?
  shown="$(NODESCALE_DIR="$G" "$CMD" update keys 2>&1)"
}
fp() { ks_fp "$1"; }
has_release() { local k; for k in "$@"; do grep -qx "release key: $(fp "$k")" <<< "$shown" || return 1; done; }
release_count() { grep -c '^release key: [0-9a-f]' <<< "$shown"; }
version_is() { grep -qx "version: $1" <<< "$shown"; }
unchanged() { [ "$(snap)" = "$before" ] && [ -z "$(ls -d "$G"/trust.* 2> /dev/null)" ]; }
refused_bad() { [ "$rc" = 3 ] && grep -q "refused (bad_key_statement)" <<< "$out" && grep -q "$1" <<< "$out" && unchanged; }
# shell_set: the shell's final set in sign-keys verify's lines: version, threshold, the sorted
# release and root fingerprints, the refused count.
shell_set() {
  sed -n 's/^version: /version /p; s/^threshold: /threshold /p' <<< "$shown"
  sed -n 's/^release key: \([0-9a-f]\{64\}\)$/release \1/p' <<< "$shown" | sort
  sed -n 's/^root key: \([0-9a-f]\{64\}\)$/root \1/p' <<< "$shown" | sort
  sed -n 's/^refused: \([0-9]*\) key(s)$/refused \1/p' <<< "$shown"
}
# agree: sign-keys verify reaches the same answer as the shell: both refuse, or both print the
# same final set.
agree() {
  [ -n "$py" ] || return 0
  local pout prc
  pout="$(python3 -I "$SIGN_KEYS" verify --trust "$T" --statements "$S" 2> "$tmp/py.err")"; prc=$?
  pout="$(grep -v '^sign-keys:' <<< "$pout")"
  if [ "$rc" = 0 ]; then
    [ "$prc" = 0 ] || { echo "      | sign-keys refused what the shell accepted: $(cat "$tmp/py.err")"; return 1; }
    [ "$pout" = "$(shell_set)" ] || { diff <(shell_set) <(echo "$pout") | sed 's/^/      | /'; return 1; }
  else
    [ "$prc" = 1 ] || { echo "      | sign-keys did not refuse (exit $prc) what the shell refused: $pout"; return 1; }
  fi
  agreed=$((agreed + 1))
}
done_case() { check "sign-keys verify agrees" 'agree'; }

case_ valid
ks_statement "$S/1.json" 1 2 --release a --root r1 r2 r3 --note "the project key"; ks_sign "$S/1.json" r1 r2
keys
check "a statement signed by 2 of 3 roots: applied, version 1, its release key trusted" \
  '[ "$rc" = 0 ] && version_is 1 && has_release a && [ "$(release_count)" = 1 ] && grep -q "the project key" <<< "$out"'
check "files named by the whole fingerprint, 0644 in 0755 folders" \
  '[ -f "$G/trust/release/$(fp a).pub.pem" ] && [ "$(ls "$G/trust/release")" = "$(fp a).pub.pem" ] && [ "$(stat -c %a "$G/trust/release" 2> /dev/null || stat -f %Lp "$G/trust/release")" = 755 ] &&
   [ "$(stat -c %a "$G/trust/version" 2> /dev/null || stat -f %Lp "$G/trust/version")" = 644 ]'
keys
check "run again: nothing to apply, exit 0, nothing changed" '[ "$rc" = 0 ] && grep -q "no key statement to apply" <<< "$out" && unchanged'
done_case

case_ chain-of-2
ks_statement "$S/1.json" 1 2 --release a --root r1 r2 r3; ks_sign "$S/1.json" r1 r3
ks_statement "$S/2.json" 2 2 --release a b --root r1 r2 r3; ks_sign "$S/2.json" r2 r3
keys
check "two statements in order: version 2, both release keys" '[ "$rc" = 0 ] && version_is 2 && has_release a b && [ "$(release_count)" = 2 ]'
done_case

case_ wrong-version
ks_statement "$S/1.json" 2 2 --release a --root r1 r2 r3; ks_sign "$S/1.json" r1 r2
keys
check "1.json that says version 2: refused, nothing changed" 'refused_bad "its version is 2"'
done_case

case_ skipped-version
ks_statement "$S/2.json" 2 2 --release a --root r1 r2 r3; ks_sign "$S/2.json" r1 r2
keys
check "only 2.json, no 1.json: the chain ends at 1, nothing applied" '[ "$rc" = 0 ] && version_is 0 && [ "$(release_count)" = 0 ] && unchanged'
ks_statement "$S/1.json" 1 2 --release b --root r1 r2 r3; ks_sign "$S/1.json" r1 r2
mv "$S/2.json" "$S/3.json"; mv "$S/2.json.sigs" "$S/3.json.sigs"
keys
check "1.json and 3.json: 1 applied, the chain ends at the missing 2" '[ "$rc" = 0 ] && version_is 1 && has_release b && [ "$(release_count)" = 1 ]'
done_case

case_ one-of-three
ks_statement "$S/1.json" 1 2 --release a --root r1 r2 r3; ks_sign "$S/1.json" r1
keys
check "signed by 1 of 3 roots: refused" 'refused_bad "signed by 1 of the held root keys; it needs 2"'
done_case

case_ no-sigs
ks_statement "$S/1.json" 1 2 --release a --root r1 r2 r3
keys
check "no .sigs file: refused" 'refused_bad "signed by 0 of the held root keys"'
done_case

case_ same-root-twice
ks_statement "$S/1.json" 1 2 --release a --root r1 r2 r3; ks_sign "$S/1.json" r1 r1
keys
check "one root's line twice counts once: refused" 'refused_bad "signed by 1 of the held root keys"'
done_case

case_ unknown-signer
ks_statement "$S/1.json" 1 2 --release a --root r1 r2 r3; ks_sign "$S/1.json" x r1
keys
check "an unknown signer counts for nothing: 1 root and x, refused" 'refused_bad "signed by 1 of the held"'
ks_sign "$S/1.json" r2
printf '# a comment\n\nnot-a-fingerprint c2lnbmF0dXJl\n' >> "$S/1.json.sigs"
keys
check "with r2 too, the unknown line, a comment and a malformed line ignored: applied" '[ "$rc" = 0 ] && version_is 1 && has_release a'
done_case

case_ bad-sig
ks_statement "$S/1.json" 1 2 --release a --root r1 r2 r3
printf '%s %s\n' "$(fp r2)" "$(printf 'other bytes' | openssl dgst -sha256 -sign "$tmp/keys/r2.pem" | openssl base64 -A)" > "$S/1.json.sigs"
printf '%s %s\n' "$(fp r3)" "not*base64" >> "$S/1.json.sigs"
ks_sign "$S/1.json" r1
keys
check "a root's signature over other bytes, and one that is not base64, ignored: 1 good, refused" 'refused_bad "signed by 1 of the held"'
ks_sign "$S/1.json" r3
keys
check "a bad line does not stop a good one for another root: applied" '[ "$rc" = 0 ] && version_is 1'
done_case

case_ changed-after-signing
ks_statement "$S/1.json" 1 2 --release a --root r1 r2 r3; ks_sign "$S/1.json" r1 r2 r3
printf ' ' >> "$S/1.json"
keys
check "a statement changed after signing: refused" 'refused_bad "signed by 0 of the held"'
done_case

case_ root-change
ks_statement "$S/1.json" 1 2 --release a --root r4 r5 r6; ks_sign "$S/1.json" r1 r2 r3
keys
check "new roots signed only by the old ones: refused (both old and new sign a root change)" \
  'refused_bad "changes the root keys or the threshold, and is signed by 0 of its new root keys; it needs 2"'
ks_sign "$S/1.json" r4
keys
check "and 1 of the new: still refused" 'refused_bad "signed by 1 of its new root keys"'
ks_sign "$S/1.json" r5
keys
check "with 2 of the new too: applied, the new roots held" \
  '[ "$rc" = 0 ] && version_is 1 && grep -qx "root key: $(fp r4)" <<< "$shown" && ! grep -qx "root key: $(fp r1)" <<< "$shown"'
ks_statement "$S/2.json" 2 2 --release b --root r4 r5 r6; ks_sign "$S/2.json" r1 r2 r3
keys
check "then the old roots alone count for nothing" 'refused_bad "signed by 0 of the held"'
done_case

case_ threshold-change
ks_statement "$S/1.json" 1 3 --release a --root r1 r2 r3; ks_sign "$S/1.json" r1 r2
keys
check "a threshold raised to 3, signed by 2: refused (the new threshold signs too)" 'refused_bad "it needs 3"'
ks_sign "$S/1.json" r3
keys
check "signed by all 3: applied, threshold 3" '[ "$rc" = 0 ] && grep -qx "threshold: 3" <<< "$shown"'
done_case

case_ overlap-roots
ks_statement "$S/1.json" 1 2 --release a --root r1 r2 r4; ks_sign "$S/1.json" r1 r2
keys
check "one root replaced, signed by 2 roots in both sets: applied" '[ "$rc" = 0 ] && version_is 1 && grep -qx "root key: $(fp r4)" <<< "$shown"'
done_case

case_ refused-in-statement
ks_statement "$S/1.json" 1 2 --release a c --root r1 r2 r3 --refused "$(fp c)"; ks_sign "$S/1.json" r1 r2
keys
check "a release key the statement itself refuses: refused" 'refused_bad "release_keys\[1\] ($(fp c)) is a refused key"'
done_case

case_ refused-held
echo "$(fp a) # leaked" >> "$G/trust/refused.txt"; cp "$G/trust/refused.txt" "$T/refused.txt"
ks_statement "$S/1.json" 1 2 --release a --root r1 r2 r3; ks_sign "$S/1.json" r1 r2
keys
check "a release key on the held refused list: refused" 'refused_bad "is a refused key"'
done_case

case_ refused-root
ks_statement "$S/1.json" 1 2 --release a --root r1 r2 r4 --refused "$(fp r4)"; ks_sign "$S/1.json" r1 r2 r4
keys
check "a root key the statement refuses: refused" 'refused_bad "root_keys\[2\]"'
done_case

case_ revoke
ks_statement "$S/1.json" 1 2 --release a b --root r1 r2 r3; ks_sign "$S/1.json" r1 r2
ks_statement "$S/2.json" 2 2 --release b --root r1 r2 r3 --refused "$(fp a)" --note "a leaked"; ks_sign "$S/2.json" r2 r3
keys
check "a statement that drops and refuses a key: applied, the key gone and refused" \
  '[ "$rc" = 0 ] && version_is 2 && has_release b && [ "$(release_count)" = 1 ] && grep -qx "refused: 1 key(s)" <<< "$shown" && grep -q "$(fp a)" "$G/trust/refused.txt"'
done_case

case_ private-key
ks_statement "$S/1.json" 1 2 --release a --root r1 r2 r3
jq --rawfile k "$tmp/keys/a.pem" '.release_keys = [$k]' "$S/1.json" > "$S/x" && mv "$S/x" "$S/1.json"
ks_sign "$S/1.json" r1 r2
keys
check "a private key in a statement: refused" 'refused_bad "the statement holds a private key"'
done_case

case_ not-p256
openssl ecparam -name secp384r1 -genkey -noout -out "$tmp/keys/p384.pem" 2> /dev/null
openssl pkey -in "$tmp/keys/p384.pem" -pubout -out "$tmp/keys/p384.pub.pem" 2> /dev/null
ks_statement "$S/1.json" 1 2 --release p384 --root r1 r2 r3; ks_sign "$S/1.json" r1 r2
keys
check "a P-384 key: refused" 'refused_bad "not an uncompressed ECDSA P-256 public key"'
done_case

# compressed <name> <from>: <name>.pub.pem is <from>'s public key with its point compressed (59
# bytes of DER, where the uncompressed form has 91), and <name>.pem a copy of <from>'s private key.
compressed() {
  cp "$tmp/keys/$2.pem" "$tmp/keys/$1.pem"
  openssl ec -in "$tmp/keys/$2.pem" -pubout -conv_form compressed -out "$tmp/keys/$1.pub.pem" 2> /dev/null
}
compressed ac a
compressed r1c r1
n=$((n + 1)); echo "== compressed-fixture"
check "the compressed fixture is the same key in 59 bytes" \
  '[ "$(openssl pkey -pubin -in "$tmp/keys/ac.pub.pem" -outform DER | wc -c | tr -d " ")" = 59 ] &&
   [ "$(openssl pkey -pubin -in "$tmp/keys/ac.pub.pem" -pubout | openssl ec -pubin -conv_form uncompressed 2> /dev/null)" = "$(cat "$tmp/keys/a.pub.pem")" ]'

case_ compressed-release
ks_statement "$S/1.json" 1 2 --release ac --root r1 r2 r3; ks_sign "$S/1.json" r1 r2
keys
check "a release key written compressed: refused" 'refused_bad "release_keys\[0\] is not one PEM public key, or not an uncompressed ECDSA P-256 public key"'
done_case

case_ compressed-root-twice
# r1 and r1 compressed are one key: listed as two roots, the shell would have counted r1 twice.
ks_statement "$S/1.json" 1 2 --release a --root r1 r1c r2; ks_sign "$S/1.json" r1 r2
keys
check "a root key listed again in its compressed form: refused" 'refused_bad "root_keys\[1\]"'
done_case

case_ version-not-digits
# jq reads 1.0 and 2e0 as whole numbers, and Python's JSON reads them as floats; both refuse.
ks_statement "$S/1.json" 1 2 --release a --root r1 r2 r3
sed 's/"version": 1,/"version": 1.0,/' "$S/1.json" > "$S/x" && mv "$S/x" "$S/1.json"
ks_sign "$S/1.json" r1 r2
keys
check "a version written 1.0: refused" 'grep -q "\"version\": 1.0," "$S/1.json" && refused_bad "written as whole numbers in digits"'
done_case

case_ threshold-not-digits
ks_statement "$S/1.json" 1 2 --release a --root r1 r2 r3
sed 's/"threshold": 2/"threshold": 2e0/' "$S/1.json" > "$S/x" && mv "$S/x" "$S/1.json"
ks_sign "$S/1.json" r1 r2
keys
check "a threshold written 2e0: refused" 'grep -q "\"threshold\": 2e0" "$S/1.json" && refused_bad "written as whole numbers in digits"'
done_case

case_ bad-shape
# shape <label> <jq filter> [ks_statement's key arguments]: a statement changed by the filter,
# signed by all three roots, refused.
shape() {
  local label="$1" filter="$2"
  shift 2
  rm -f "$S/1.json" "$S/1.json.sigs"
  if [ $# -gt 0 ]; then ks_statement "$S/1.json" 1 2 "$@"; else ks_statement "$S/1.json" 1 2 --release a --root r1 r2 r3; fi
  jq "$filter" "$S/1.json" > "$S/x" && mv "$S/x" "$S/1.json"
  ks_sign "$S/1.json" r1 r2 r3
  keys
  check "$label: refused" '[ "$rc" = 3 ] && grep -q "refused (bad_key_statement)" <<< "$out" && unchanged'
  done_case
}
shape "another format" '.format = "nodescale-release-keys/2"'
shape "a threshold above the root keys' number" '.threshold = 4'
shape "threshold 0" '.threshold = 0'
shape "a threshold that is not whole" '.threshold = 1.5'
shape "a threshold in a string" '.threshold = "2"'
shape "a version in a string" '.version = "1"'
shape "version true" '.version = true'
shape "no release key" '.release_keys = []'
shape "5 release keys" '.' --release a b c x r6 --root r1 r2 r3
shape "6 root keys" '.' --release a --root r1 r2 r3 r4 r5 r6
shape "a release key listed twice" '.release_keys += .release_keys'
shape "no root_keys" 'del(.root_keys)'
shape "a refused entry that is not 64 lowercase hex" '.refused = ["ABC"]'
shape "an uppercase refused fingerprint" ".refused = [\"$(fp x | tr a-f A-F)\"]"
shape "a note that is not text" '.note = 5'
shape "not an object" '[.]'

case_ refused-held-root
# r3 is held but refused: its signature does not count.
echo "$(fp r3) lost" >> "$G/trust/refused.txt"; cp "$G/trust/refused.txt" "$T/refused.txt"
ks_statement "$S/1.json" 1 2 --release a --root r1 r2 r4; ks_sign "$S/1.json" r1 r3 r4
keys
check "a held root key on the refused list counts for nothing: 1 of 2, refused" 'refused_bad "signed by 1 of the held root keys"'
ks_sign "$S/1.json" r2
keys
check "with r2: applied, r3 gone" '[ "$rc" = 0 ] && version_is 1 && ! grep -q "$(fp r3)" <<< "$(grep "^root key" <<< "$shown")"'
done_case

case_ threshold-0
# A trust folder whose threshold is 0 would take a statement no one signed: it is refused.
echo 0 > "$G/trust/threshold"
ks_statement "$S/1.json" 1 1 --release a --root r1
keys
check "a held threshold of 0: no statement applies" 'refused_bad "no threshold of 1 or more"'

case_ all-or-nothing
ks_statement "$S/1.json" 1 2 --release a --root r1 r2 r3; ks_sign "$S/1.json" r1 r2
ks_statement "$S/2.json" 2 2 --release b --root r1 r2 r3; ks_sign "$S/2.json" r1
keys
check "1 valid, 2 not: refused, and 1 is not applied either (version 0)" 'refused_bad "key statement 2.json" && version_is 0 && [ "$(release_count)" = 0 ]'
done_case

case_ interrupted-swap
# A run cut off between the two renames: the trust set is gone, the complete new one aside.
ks_statement "$S/1.json" 1 2 --release a --root r1 r2 r3; ks_sign "$S/1.json" r1 r2
keys
mv "$G/trust" "$G/trust.new.999999"; cp -R "$G/trust.new.999999" "$G/trust.old.999998"
keys
check "the next run puts the new set in place and removes the leftovers" \
  '[ "$rc" = 0 ] && version_is 1 && grep -q "put back the trust set" <<< "$out" && [ -z "$(ls -d "$G"/trust.* 2> /dev/null)" ]'

case_ live-swap
# Another run, alive, between its two renames: its new set is not moved into place, nor removed.
sleep 60 & live=$!
ks_statement "$S/1.json" 1 2 --release a --root r1 r2 r3; ks_sign "$S/1.json" r1 r2
keys
mv "$G/trust" "$G/trust.new.$live"
out="$(NODESCALE_DIR="$G" "$CMD" update keys 2>&1)"
check "a live run's trust.new is left where it is" \
  '[ ! -e "$G/trust" ] && [ -d "$G/trust.new.$live" ] && ! grep -q "put back" <<< "$out"'
kill "$live" 2> /dev/null; wait "$live" 2> /dev/null
out="$(NODESCALE_DIR="$G" "$CMD" update keys 2>&1)"
check "once that run is gone, the next run puts it in place" '[ -d "$G/trust" ] && grep -q "put back the trust set" <<< "$out"'

case_ locked
# A trust set is written only under the updater's lock: while another run holds it, a statement
# to apply is refused (busy) and nothing changes.
sleep 60 & live=$!
mkdir -p "$G/updates/.lock"
echo "$live $(bash -c "$(sed -n '/^boot_id() {/,/^}/p' "$CMD"); boot_id")" > "$G/updates/.lock/owner"
ks_statement "$S/1.json" 1 2 --release a --root r1 r2 r3; ks_sign "$S/1.json" r1 r2
keys
check "a statement to apply while another run holds the lock: refused (busy), nothing changed" \
  '[ "$rc" = 3 ] && grep -q "refused (busy)" <<< "$out" && unchanged && [ -d "$G/updates/.lock" ]'
kill "$live" 2> /dev/null; wait "$live" 2> /dev/null
keys
check "once it is gone: applied, and the lock released" '[ "$rc" = 0 ] && version_is 1 && [ ! -e "$G/updates/.lock" ]'

case_ owner-key
cp "$tmp/keys/x.pub.pem" "$G/release-key.pub.pem"
ks_statement "$S/1.json" 1 2 --release a --root r1 r2 r3; ks_sign "$S/1.json" r1 r2
keys
check "with an owner key: statements are not applied, exit 0, said so" \
  '[ "$rc" = 0 ] && grep -q "owner key is trusted" <<< "$out" && unchanged && grep -q "^mode: owner key" <<< "$shown"'
n=$((n + 1)); echo "== no-trust-set"
rm -rf "$G/trust" "$G/release-key.pub.pem"
out="$(NODESCALE_DIR="$G" "$CMD" update keys --from "$T" 2>&1)"; rc=$?
check "no trust set: refused (untrusted)" '[ "$rc" = 3 ] && grep -q "refused (untrusted)" <<< "$out" && [ ! -e "$G/trust" ]'
out="$(NODESCALE_DIR="$G" "$CMD" update keys 2>&1)"
check "update keys says none" 'grep -q "^mode: none" <<< "$out"'

if [ -n "$py" ]; then
  echo "test_key_statements: $n case(s), $fails failed; sign-keys verify agreed on $agreed"
else
  echo "test_key_statements: $n case(s), $fails failed; sign-keys cross-check skipped"
fi
[ "$fails" -eq 0 ]
