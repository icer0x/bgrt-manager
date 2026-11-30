#!/bin/sh
set -eu

project_dir=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$project_dir"

command -v dpkg-deb >/dev/null 2>&1 || {
    echo "dpkg-deb is required to build the Debian package." >&2
    exit 1
}
command -v dpkg >/dev/null 2>&1 || {
    echo "dpkg is required to determine the target architecture." >&2
    exit 1
}

version=0.4.0
architecture=${1:-$(dpkg --print-architecture)}
case "$architecture" in
    amd64|i386) ;;
    *)
        echo "Usage: $0 [amd64|i386]" >&2
        exit 2
        ;;
esac
stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT HUP INT TERM

./scripts/build.sh "$architecture" "$stage/usr/bin/bgrt-manager"
install -d -m 0755 "$stage/usr/lib/bgrt-manager/bgrt_manager"
install -m 0644 src/bgrt_manager/__init__.py \
    src/bgrt_manager/app.py \
    src/bgrt_manager/cli.py \
    src/bgrt_manager/system.py \
    "$stage/usr/lib/bgrt-manager/bgrt_manager/"
install -D -m 0755 src/privileged.py "$stage/usr/lib/bgrt-manager/privileged.py"
install -D -m 0644 packaging/debian/bgrt-manager.desktop \
    "$stage/usr/share/applications/bgrt-manager.desktop"
install -D -m 0644 README.md "$stage/usr/share/doc/bgrt-manager/README.md"
install -D -m 0644 packaging/debian/copyright \
    "$stage/usr/share/doc/bgrt-manager/copyright"
install -m 0644 LICENSE "$stage/usr/share/doc/bgrt-manager/LICENSE"
install -D -m 0644 docs/USER_GUIDE.md "$stage/usr/share/doc/bgrt-manager/USER_GUIDE.md"
install -D -m 0644 docs/BUILDING.md "$stage/usr/share/doc/bgrt-manager/BUILDING.md"
install -d -m 0755 "$stage/DEBIAN"
sed -e "s/@VERSION@/$version/" -e "s/@ARCH@/$architecture/" \
    packaging/debian/control.in > "$stage/DEBIAN/control"

find "$stage" -type d -exec chmod 0755 {} +
chmod 0755 "$stage"
output_dir="$project_dir/dist"
mkdir -p "$output_dir"
output="$output_dir/bgrt-manager_${version}_${architecture}.deb"
dpkg-deb --build --root-owner-group "$stage" "$output"
printf 'Built %s\n' "$output"
