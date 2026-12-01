#!/bin/sh
set -eu

project_dir=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$project_dir"

command -v python3 >/dev/null 2>&1 || {
    echo "python3 is required to read the project version." >&2
    exit 1
}
command -v tar >/dev/null 2>&1 || {
    echo "tar is required to create the source archive." >&2
    exit 1
}

version=$(PYTHONPATH="$project_dir/src" python3 -c \
    'from bgrt_manager import __version__; print(__version__)')
archive_name="bgrt-manager-${version}-source"
output_dir="$project_dir/dist"
output="$output_dir/${archive_name}.tar.gz"
temporary_output="$output.tmp.$$"
mkdir -p "$output_dir"
trap 'rm -f "$temporary_output"' EXIT HUP INT TERM

tar -C "$project_dir" -czf "$temporary_output" \
    --transform="s,^,${archive_name}/," \
    --exclude='*/__pycache__' \
    --exclude='*.pyc' \
    --exclude='*.pyo' \
    .gitattributes \
    .gitignore \
    .github \
    CONTRIBUTING.md \
    LICENSE \
    README.md \
    SECURITY.md \
    docs \
    packaging \
    requirements.txt \
    scripts \
    src \
    tests

mv -f "$temporary_output" "$output"
printf 'Created source archive: %s\n' "$output"
