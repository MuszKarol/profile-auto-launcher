#!/usr/bin/env bash
# Builds the macOS installer package from the PyInstaller binaries in dist/.
#
#   packaging/macos/build-pkg.sh 1.1.0rc1 [output.pkg]
#
# The package puts palaunch and palaunchw in /usr/local/bin and then runs the
# same first-run setup as the Windows installer for the signed-in user. It is
# built for the architecture of the machine that builds it, and refuses to
# install on the other one.
set -euo pipefail

version="${1:?usage: build-pkg.sh <version> [output.pkg]}"
arch="$(uname -m)"
out="${2:-palaunch-${version}-macos-${arch}.pkg}"
root="$(cd "$(dirname "$0")/../.." && pwd)"
here="$root/packaging/macos"
identifier="io.github.muszkarol.palaunch"

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
mkdir -p "$work/payload/usr/local/bin" "$work/scripts" "$work/resources"

install -m 755 "$root/dist/palaunch" "$root/dist/palaunchw" "$work/payload/usr/local/bin/"
install -m 755 "$here/postinstall" "$work/scripts/postinstall"
cp "$root/LICENSE" "$work/resources/LICENSE.txt"
cp "$here/welcome.html" "$here/conclusion.html" "$work/resources/"

pkgbuild \
  --root "$work/payload" \
  --scripts "$work/scripts" \
  --identifier "$identifier" \
  --version "$version" \
  --install-location / \
  "$work/palaunch-component.pkg"

sed -e "s/@VERSION@/${version}/g" -e "s/@ARCH@/${arch}/g" -e "s/@ID@/${identifier}/g" \
  "$here/distribution.xml" > "$work/distribution.xml"

productbuild \
  --distribution "$work/distribution.xml" \
  --resources "$work/resources" \
  --package-path "$work" \
  "$out"
echo "built $out"
