#!/bin/sh
set -eu

project_dir=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$project_dir"

./scripts/build-binaries.sh
./scripts/build-deb.sh amd64
./scripts/build-deb.sh i386
./scripts/build-rpm.sh x86_64
./scripts/build-rpm.sh i686

printf 'Build matrix completed. Review dist/ and validate each target runtime.\n'
