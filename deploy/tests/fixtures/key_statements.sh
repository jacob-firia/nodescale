# shellcheck shell=bash
# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

# Key statement fixtures, made at run time with openssl and jq; sourced by test_update.sh,
# test_install.sh and test_key_statements.sh. Nothing here is a key: every key is made in the
# caller's temporary folder and deleted with it.
#
#   ks_init DIR                      keys go in DIR/<name>.pem and DIR/<name>.pub.pem
#   ks_key NAME...                   a P-256 key pair per name (once; a second call keeps it)
#   ks_fp NAME                       its fingerprint (SHA-256 of the DER public key)
#   ks_statement OUT VERSION THRESHOLD --release NAME... --root NAME... [--refused FP...] [--note TEXT]
#                                    a nodescale-release-keys/1 statement
#   ks_sign STATEMENT NAME...        appends "<fp> <base64 DER signature>" to STATEMENT.sigs
#   ks_tree DIR THRESHOLD --release NAME... --root NAME... [--refused FP...]
#                                    a folder laid out like deploy/keys (version 0, no statements)

ks_init() { KS_KEYS="$1"; mkdir -p "$KS_KEYS"; }

ks_key() {
    local k
    for k in "$@"; do
        [ -f "$KS_KEYS/$k.pem" ] && continue
        openssl ecparam -name prime256v1 -genkey -noout -out "$KS_KEYS/$k.pem" 2> /dev/null \
            && openssl pkey -in "$KS_KEYS/$k.pem" -pubout -out "$KS_KEYS/$k.pub.pem" 2> /dev/null \
            || { echo "ks_key: openssl could not make $k" >&2; return 1; }
    done
}

ks_fp() { openssl pkey -pubin -in "$KS_KEYS/$1.pub.pem" -outform DER 2> /dev/null | openssl dgst -sha256 -r | cut -d' ' -f1; }

# ks_args: splits --release/--root/--refused/--note into KS_REL, KS_ROOT, KS_REF, KS_NOTE.
ks_args() {
    local to=""
    KS_REL=() KS_ROOT=() KS_REF=() KS_NOTE=""
    while [ $# -gt 0 ]; do
        case "$1" in
            --release | --root | --refused) to="$1" ;;
            --note) KS_NOTE="$2"; shift ;;
            *)
                case "$to" in
                    --release) KS_REL+=("$1") ;;
                    --root) KS_ROOT+=("$1") ;;
                    --refused) KS_REF+=("$1") ;;
                esac ;;
        esac
        shift
    done
}

# ks_pems NAME...: a JSON array of the keys' PEM text.
ks_pems() {
    local k
    for k in "$@"; do jq -Rs . < "$KS_KEYS/$k.pub.pem"; done | jq -s -c .
}

ks_statement() {
    local out="$1" version="$2" threshold="$3"
    shift 3
    ks_args "$@"
    ks_key "${KS_REL[@]}" "${KS_ROOT[@]}" || return 1
    jq -n --argjson v "$version" --argjson t "$threshold" \
        --argjson rel "$(ks_pems "${KS_REL[@]}")" --argjson root "$(ks_pems "${KS_ROOT[@]}")" \
        --argjson ref "$(printf '%s\n' ${KS_REF[@]+"${KS_REF[@]}"} | jq -R . | jq -s -c 'map(select(length > 0))')" \
        --arg note "$KS_NOTE" '
        {format: "nodescale-release-keys/1", version: $v, release_keys: $rel, root_keys: $root, threshold: $t}
        + (if ($ref | length) > 0 then {refused: $ref} else {} end)
        + (if $note != "" then {note: $note} else {} end)' > "$out"
}

ks_sign() {
    local st="$1" k
    shift
    for k in "$@"; do
        ks_key "$k" || return 1
        printf '%s %s\n' "$(ks_fp "$k")" \
            "$(openssl dgst -sha256 -sign "$KS_KEYS/$k.pem" "$st" | openssl base64 -A)" >> "$st.sigs"
    done
}

ks_tree() {
    local dir="$1" threshold="$2" k
    shift 2
    ks_args "$@"
    mkdir -p "$dir/release" "$dir/root" "$dir/statements"
    for k in ${KS_REL[@]+"${KS_REL[@]}"}; do ks_key "$k" && cp "$KS_KEYS/$k.pub.pem" "$dir/release/$k.pub.pem"; done
    for k in ${KS_ROOT[@]+"${KS_ROOT[@]}"}; do ks_key "$k" && cp "$KS_KEYS/$k.pub.pem" "$dir/root/$k.pub.pem"; done
    echo "$threshold" > "$dir/threshold"
    { echo "# never trusted"; printf '%s\n' ${KS_REF[@]+"${KS_REF[@]}"}; } > "$dir/refused.txt"
}
