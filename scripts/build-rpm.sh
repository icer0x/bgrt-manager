#!/bin/sh
set -eu

project_dir=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$project_dir"

command -v rpmbuild >/dev/null 2>&1 || {
    echo "rpmbuild is required. Install the RPM build tools on the target distro." >&2
    exit 1
}
command -v rpm >/dev/null 2>&1 || {
    echo "rpm is required to determine the target architecture." >&2
    exit 1
}
compiler=${CXX:-g++}
compiler_program=${compiler%% *}
command -v "$compiler_program" >/dev/null 2>&1 || {
    echo "A C++ compiler is required to build the RPM." >&2
    exit 1
}

version=0.4.0
architecture=${1:-$(rpm --eval '%{_arch}')}
case "$architecture" in
    x86_64)
        target_arch=x86_64
        cxx=$compiler
        ;;
    i686)
        target_arch=i686
        cxx=$compiler
        case "$cxx" in
            *-m32*) ;;
            *) cxx="$cxx -m32" ;;
        esac
        ;;
    *)
        echo "Usage: $0 [x86_64|i686]" >&2
        exit 2
        ;;
esac
topdir="$project_dir/build/rpmbuild"
mkdir -p "$topdir/BUILD" "$topdir/BUILDROOT" "$topdir/RPMS" \
    "$topdir/SOURCES" "$topdir/SPECS" "$topdir/SRPMS" "$topdir/rpmdb"
archive="$topdir/SOURCES/bgrt-manager-${version}.tar.gz"

tar -czf "$archive" \
    --transform="s,^\\./,bgrt-manager-$version/," \
    --exclude='./build' \
    --exclude='./dist' \
    --exclude='./bgrt-manager' \
    --exclude='./bgrt-manager-i386' \
    --exclude='./.git' \
    --exclude='*/__pycache__' \
    .
# The compiler is verified above; --nodeps permits building on Debian/Ubuntu,
# where RPM build dependencies are not registered in the RPM database.
rpmbuild --nodeps -bb \
    --target "$target_arch" \
    --define "_topdir $topdir" \
    --define "_dbpath $topdir/rpmdb" \
    --define "__cxx $cxx" \
    packaging/rpm/bgrt-manager.spec

mkdir -p "$project_dir/dist"
rpm_file=$(find "$topdir/RPMS/$target_arch" -maxdepth 1 -type f \
    -name "bgrt-manager-${version}-*.${target_arch}.rpm" -print -quit)
if [ -z "$rpm_file" ]; then
    echo "rpmbuild completed without producing an RPM for $target_arch." >&2
    exit 1
fi
cp -f "$rpm_file" "$project_dir/dist/"
printf 'RPM output is under %s/dist/\n' "$project_dir"
