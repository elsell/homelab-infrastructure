#!/usr/bin/env bash
# Download OpenBao's external plugins into ./plugins (mounted read-only at /openbao/plugins), verify each release
# tarball's signature with OpenBao's release key, and check the binary's sha256 against the pin below. Then register
# it (admin token): bao plugin register -sha256=<pin> -command=<file> auth aws   (configure.py does this).
set -euo pipefail
cd "$(dirname "$0")"
# name  release-tag  file  sha256-of-binary
PLUGINS=(
  "auth-aws auth-aws-v0.1.2 openbao-plugin-auth-aws_linux_amd64_v1 d9d2e5509627391570b6763fed6d79b27e20b39236db7f6027da188737788f28"
)
KEY_URL=https://openbao.org/assets/openbao-gpg-pub-20240618.asc
KEY_FPR=66D15FDD87287219C8E15478D200CD702853E6D0
work=$(mktemp -d); trap 'rm -rf "$work"' EXIT
export GNUPGHOME="$work/gnupg"; mkdir -m700 "$GNUPGHOME"
curl -fsSL "$KEY_URL" | gpg -q --import
gpg --with-colons --fingerprint | grep -q "fpr:::::::::$KEY_FPR:" || { echo "unexpected OpenBao key" >&2; exit 1; }
install -d -m 0755 plugins
for row in "${PLUGINS[@]}"; do
  read -r name tag file sum <<<"$row"
  base="https://github.com/openbao/openbao-plugins/releases/download/$tag/$file.tar.gz"
  curl -fsSL -o "$work/p.tgz" "$base"; curl -fsSL -o "$work/p.sig" "$base.sig"
  gpg -q --verify "$work/p.sig" "$work/p.tgz"
  tar xzf "$work/p.tgz" -C "$work" "$file"
  echo "$sum  $work/$file" | sha256sum -c --quiet
  install -m 0755 "$work/$file" "plugins/$file"
  echo "$name: plugins/$file ($tag, sha256 $sum)"
done
