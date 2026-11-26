#!/usr/bin/env bash
set -euo pipefail

if [[ "${1:-}" != --install || "$#" != 1 ]]; then
    echo "Usage: bash environment/install-openfoam.sh --install"
    echo "Updates apt configuration and installs the pinned package using sudo."
    exit 2
fi

lock="$(dirname "${BASH_SOURCE[0]}")/openfoam-lock.json"
lock_get() {
    python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))[sys.argv[2]])' "$lock" "$1"
}

package="$(lock_get debian_package)"
version="$(lock_get package_version)"
arch="$(lock_get architecture)"
codename="$(lock_get ubuntu_codename)"
release="$(lock_get ubuntu_version)"
expected_sha256="$(lock_get package_sha256)"
. /etc/os-release
if [[ "$ID" != ubuntu || "$VERSION_ID" != "$release" || "${VERSION_CODENAME:-}" != "$codename" || "$(dpkg --print-architecture)" != "$arch" ]]; then
    echo "This lock applies to Ubuntu $release ($codename), $arch." >&2
    exit 1
fi

work="$(mktemp -d)"
trap 'rm -f -- "$work/openfoam.asc" "$work/avid-openfoam.list" "$work/${package}_${version}_${arch}.deb"; rmdir -- "$work"' EXIT
python3 - "$work/openfoam.asc" <<'PY'
import pathlib
import sys
import urllib.request

with urllib.request.urlopen("https://dl.openfoam.org/gpg.key", timeout=60) as response:
    key = response.read()
if not key.startswith(b"-----BEGIN PGP PUBLIC KEY BLOCK-----"):
    raise SystemExit("Unexpected OpenFOAM repository key format")
pathlib.Path(sys.argv[1]).write_bytes(key)
PY

source_path=/etc/apt/sources.list.d/avid-openfoam.list
key_path=/etc/apt/keyrings/avid-openfoam.asc
# These project-specific names avoid modifying other repository definitions.
printf 'deb [arch=%s signed-by=%s] http://dl.openfoam.org/ubuntu %s main\n' \
    "$arch" "$key_path" "$codename" > "$work/avid-openfoam.list"
for target in "$source_path" "$key_path"; do
    if [[ -e "$target" ]] && ! cmp -s "$target" "$work/$(basename "$target")"; then
        if [[ "$target" != "$key_path" ]] || ! cmp -s "$target" "$work/openfoam.asc"; then
            echo "Existing $target differs. Inspect it before continuing." >&2
            exit 1
        fi
    fi
done
sudo install -d -m 0755 /etc/apt/keyrings
sudo install -m 0644 "$work/openfoam.asc" "$key_path"
sudo install -m 0644 "$work/avid-openfoam.list" "$source_path"
sudo apt-get update
(
    cd "$work"
    apt-get download "$package=$version"
    filename="${package}_${version}_${arch}.deb"
    printf '%s  %s\n' "$expected_sha256" "$filename" | sha256sum -c -
    sudo apt-get install --no-install-recommends "./$filename"
)
[[ "$(dpkg-query -W -f='${Version}' "$package")" == "$version" ]]
printf 'Installed %s=%s. Activate with: source /opt/openfoam13/etc/bashrc\n' "$package" "$version"
