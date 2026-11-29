#!/usr/bin/env bash
# Builds the Debian/Ubuntu package from the PyInstaller binaries in dist/.
#
#   packaging/linux/build-deb.sh 1.1.0rc1 [output.deb]
#
# The binaries go to /usr/bin, the menu entry and icons to /usr/share. Per-user
# setup (sample profiles, login item) stays with `palaunch install`, which a
# package must not do on its own: dpkg runs as root, not as the person.
set -euo pipefail

version="${1:?usage: build-deb.sh <version> [output.deb]}"
out="${2:-palaunch-${version}-linux-x86_64.deb}"
root="$(cd "$(dirname "$0")/../.." && pwd)"
here="$root/packaging/linux"

# Debian sorts 1.1.0~rc1 before 1.1.0; PEP 440's 1.1.0rc1 would sort after it.
deb_version="$(printf '%s' "$version" | sed -E 's/(a|b|rc)([0-9]+)$/~\1\2/')"

stage="$(mktemp -d)"
trap 'rm -rf "$stage"' EXIT
chmod 755 "$stage"

install -Dm755 "$root/dist/palaunch" "$stage/usr/bin/palaunch"
install -Dm755 "$root/dist/palaunchw" "$stage/usr/bin/palaunchw"
install -Dm644 "$here/profile-auto-launcher.desktop" \
  "$stage/usr/share/applications/profile-auto-launcher.desktop"
install -Dm644 "$root/assets/icon.svg" \
  "$stage/usr/share/icons/hicolor/scalable/apps/profile-auto-launcher.svg"
install -Dm644 "$root/assets/icon.png" \
  "$stage/usr/share/icons/hicolor/256x256/apps/profile-auto-launcher.png"
install -Dm644 "$root/LICENSE" "$stage/usr/share/doc/profile-auto-launcher/copyright"
install -Dm644 "$root/README.md" "$stage/usr/share/doc/profile-auto-launcher/README.md"
install -Dm644 "$root/CHANGELOG.md" "$stage/usr/share/doc/profile-auto-launcher/CHANGELOG.md"

size_kb="$(du -sk "$stage/usr" | cut -f1)"
install -d -m755 "$stage/DEBIAN"
sed -e "s/@VERSION@/${deb_version}/" -e "s/@SIZE@/${size_kb}/" \
  "$here/control" > "$stage/DEBIAN/control"

dpkg-deb --root-owner-group --build "$stage" "$out"
echo "built $out (package version ${deb_version})"
