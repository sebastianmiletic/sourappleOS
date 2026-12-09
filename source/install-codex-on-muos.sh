#!/bin/sh
set -eu

version=0.174.0
package=${1:?Pass the path to the Codex ARM64 package}
expected=9f1bb312a958178ac3e08a1cadb39a9f1a7eaa8db49de69108e53c4500a5e90a
install_dir="/opt/codex/$version"
launcher="/usr/local/bin/codex"

if [ "$(uname -m)" != aarch64 ] || [ ! -d /opt/muos ] || [ "$(id -u)" != 0 ]; then
    printf '%s\n' 'This installer requires a root shell on 64-bit MustardOS.' >&2
    exit 1
fi

checksum=$(sha256sum < "$package")
if [ "${checksum%% *}" != "$expected" ]; then
    printf '%s\n' 'The Codex package does not match its official SHA-256.' >&2
    exit 1
fi

mkdir -p /opt/codex /usr/local/bin
if [ ! -d "$install_dir" ]; then
    staging=$(mktemp -d /opt/codex/.install.XXXXXX)
    trap 'rm -rf "$staging"' EXIT HUP INT TERM
    chmod 755 "$staging"
    /bin/bash -o pipefail -c 'gzip -dc "$1" | tar -xf - -C "$2"' codex-install "$package" "$staging"
    chown -R root:root "$staging"
    "$staging/bin/codex" --version
    mv "$staging" "$install_dir"
fi

"$install_dir/bin/codex" --version
if [ -e "$launcher" ] || [ -L "$launcher" ]; then
    if [ "$(readlink "$launcher" || true)" != "$install_dir/bin/codex" ]; then
        printf '%s\n' "The existing $launcher was kept. Use $install_dir/bin/codex."
        exit 0
    fi
else
    ln -s "$install_dir/bin/codex" "$launcher"
fi
"$launcher" --version
