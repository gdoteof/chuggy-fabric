#!/usr/bin/env bash
# Seal a finished dump.sh run: tar $DUMP_DIR, encrypt it with age to every
# recipient in $RECIPIENTS, and write `<stamp>.tar.age` into $SEALED_DIR, the
# only directory the upload step mounts. The plaintext is removed once the
# copy is whole.
#
# A recipients file with no age public key in it is refused: the private keys
# are held offline, and recipients.txt carries only their public halves.
set -o errexit -o nounset -o pipefail

: "${AGE:?}" "${RECIPIENTS:?}" "${DUMP_DIR:?}" "${SEALED_DIR:?}"
umask 077

refuse() { echo "encrypt: $*" >&2; exit 1; }

grep -q '^age1' "$RECIPIENTS" || refuse "$RECIPIENTS names no age recipient"
[ -s "$DUMP_DIR/databases" ] || refuse "$DUMP_DIR holds no finished dump"
stamp=$(cat "$DUMP_DIR/stamp")
[[ $stamp =~ ^[0-9]{8}T[0-9]{6}Z$ ]] || refuse "the dump's stamp '$stamp' is not a UTC second"
[ -z "$(ls -A "$SEALED_DIR")" ] || refuse "$SEALED_DIR is not empty"

tar -C "$DUMP_DIR" -cf - . |
  "$AGE" --encrypt --recipients-file "$RECIPIENTS" --output "$SEALED_DIR/.$stamp.part"
mv "$SEALED_DIR/.$stamp.part" "$SEALED_DIR/$stamp.tar.age"
find "$DUMP_DIR" -mindepth 1 -delete
echo "encrypt: $stamp.tar.age, $(stat -c %s "$SEALED_DIR/$stamp.tar.age") bytes"
