#!/bin/sh
set -eu

project_dir=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$project_dir"

version=0.4.0
mkdir -p dist
./scripts/build.sh amd64 "$project_dir/bgrt-manager"
./scripts/build.sh i386 "$project_dir/bgrt-manager-i386"

stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT HUP INT TERM

for architecture in amd64 i386; do
    bundle="$stage/bgrt-manager-$architecture"
    install -d -m 0755 "$bundle/src/bgrt_manager"
    launcher="$project_dir/bgrt-manager"
    if [ "$architecture" = i386 ]; then
        launcher="$project_dir/bgrt-manager-i386"
    fi
    install -m 0755 "$launcher" "$bundle/bgrt-manager"
    install -m 0644 src/bgrt_manager/__init__.py \
        src/bgrt_manager/app.py \
        src/bgrt_manager/cli.py \
        src/bgrt_manager/system.py \
        "$bundle/src/bgrt_manager/"
    install -m 0755 src/privileged.py "$bundle/src/privileged.py"
    install -m 0644 README.md LICENSE \
        docs/USER_GUIDE.md docs/BUILDING.md \
        "$bundle/"
    tar -czf "dist/bgrt-manager_${version}_${architecture}.tar.gz" \
        -C "$stage" "bgrt-manager-$architecture"
done

printf 'Built x86_64/i386 launchers and portable source bundles in dist/.\n'
