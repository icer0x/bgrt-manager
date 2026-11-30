#!/bin/sh
set -eu

project_dir=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$project_dir"

target_arch=${1:-native}
output=${2:-"$project_dir/bgrt-manager"}
compiler=${CXX:-g++}
mkdir -p "$(dirname -- "$output")"

case "$target_arch" in
    native)
        "$compiler" -std=c++17 -O2 -Wall -Wextra -Werror \
            src/native_launcher.cpp -o "$output"
        ;;
    amd64|x86_64|64)
        "$compiler" -m64 -std=c++17 -O2 -Wall -Wextra -Werror \
            src/native_launcher.cpp -o "$output"
        ;;
    i386|i686|32)
        "$compiler" -m32 -std=c++17 -O2 -Wall -Wextra -Werror \
            src/native_launcher.cpp -o "$output"
        ;;
    *)
        echo "Usage: $0 [native|amd64|i386] [output-path]" >&2
        exit 2
        ;;
esac
chmod 0755 "$output"
printf 'Built %s for %s\n' "$output" "$target_arch"
