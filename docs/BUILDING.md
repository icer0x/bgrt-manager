# Build, package, and architecture support

## Project layout

```text
src/bgrt_manager/       GUI, terminal UI, and system discovery
src/privileged.py       restricted root helper
src/native_launcher.cpp native ELF launcher
scripts/                binary/package build entry points
packaging/debian/       Debian package metadata and desktop entry
packaging/rpm/          RPM spec
tests/                  unit and regression tests
docs/                   user and build documentation
```

The ELF executable is a small architecture-specific launcher; the Python
application and PyQt6 are runtime dependencies installed by the package.

## Build prerequisites

On Debian/Ubuntu, install the native and 32-bit compiler toolchains, PyQt6 for
testing, Debian package tools, and RPM build tools:

```sh
sudo apt install g++ g++-multilib python3-pyqt6 dpkg-dev rpm
```

Build tools on Fedora/RHEL-family systems typically include `gcc-c++`,
`glibc-devel`, `glibc-devel.i686` (for i686), `rpm-build`, and `rpm`.

## Test before packaging

Run tests and syntax checks first:

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -v
python3 -m compileall -q src tests
bash -n scripts/build.sh scripts/build-binaries.sh \
  scripts/build-deb.sh scripts/build-rpm.sh scripts/build-all.sh \
  scripts/build-source-tarball.sh
```

## Build launchers

```sh
./scripts/build.sh amd64                 # writes ./bgrt-manager
./scripts/build.sh i386 ./bgrt-manager-i386
./scripts/build-binaries.sh              # builds both
```

`bgrt-manager-i386` must run beside the shared `src/` tree in a source checkout,
or be packaged with the matching Python files. `build-binaries.sh` writes
architecture-specific `.tar.gz` bundles to `dist/`; each bundle has the
launcher, required Python source, license, and user documentation in one
directory. It is not a self-contained Python runtime and still needs the
system dependencies described in the user guide. Debian/RPM packages install
the launcher under `/usr/bin` and the Python application under
`/usr/lib/bgrt-manager`.

## Create and use a source tarball

Create a source-only archive in `dist/`:

```sh
./scripts/build-source-tarball.sh
```

The archive includes the application, native launcher source, tests,
documentation, packaging metadata, and build scripts. It excludes Git history,
prebuilt launchers, packages, and generated caches. After extraction, install
the prerequisites above, run the tests, then build the launchers or packages:

```sh
tar -xzf dist/bgrt-manager-0.4.0-source.tar.gz
cd bgrt-manager-0.4.0-source
PYTHONPATH=src python3 -m unittest discover -s tests -v
./scripts/build-binaries.sh
```

The native executable is a small C++ launcher; application logic remains
Python and requires the documented Python/PyQt6 runtime dependencies.

## Build installer packages

```sh
./scripts/build-deb.sh amd64
./scripts/build-deb.sh i386
./scripts/build-rpm.sh x86_64
./scripts/build-rpm.sh i686
./scripts/build-all.sh
```

Artifacts are written to `dist/`. Debian architecture names are `amd64` and
`i386`; RPM names are `x86_64` and `i686`. The build scripts use `-m64`/`-m32`
for the launcher and keep the package architecture metadata aligned with the
selected target. Building i686 from x86_64 requires multilib development
libraries. No installer is built by `scripts/build.sh` or
`scripts/build-binaries.sh`.

The RPM script checks for the compiler and performs the target compile, then
uses `rpmbuild --nodeps` so it can build on Debian/Ubuntu hosts whose installed
packages are not recorded in an RPM database. The RPM spec still declares
`BuildRequires` for native RPM-based build hosts. Inspect package `Requires`
and validate dependencies on the target distribution before deployment.

## Architecture and runtime support

The current build host is Ubuntu 26.04 x86_64. Its configured repositories
provide native amd64 PyQt6 but do not provide `python3-pyqt6:i386`. Therefore:

- amd64 binary and package artifacts can be built and smoke-tested on this host.
- i386 ELF launchers can be cross-compiled with multilib, and i386 package
  archives can be created with matching architecture metadata.
- An i386 package is only installable on a target distribution that provides
  32-bit Python, PyQt6/Qt6, Plymouth, and the declared system dependencies.
  Package creation alone does not establish that runtime stack availability.
- Fedora/RHEL i686 availability varies by release; verify that its enabled
  repositories contain 32-bit Python/PyQt6 before deploying the package.
- 32-bit builds have to be smoke-tested on a matching 32-bit runtime (or a
  configured emulator/chroot) before calling them runtime-certified.

Do not use the x86-64 package on i386 or vice versa. The launcher is a native
ELF executable even though most application logic is Python.

## Package runtime dependencies

The `.deb` declares Python 3.10+, PyQt6, Plymouth, `pkexec` (with `sudo` as an
alternative), GRUB, and either
`initramfs-tools` or `dracut`. The RPM spec declares the corresponding Fedora/
RHEL package names, including `python3-pyqt6`, `polkit`, GRUB tools, and dracut.
These dependencies should be checked against the exact target release; distro
package names and 32-bit availability are not uniform.

## GitHub Actions

`.github/workflows/build.yml` runs tests and builds the x86-64/i386 launchers
and `.deb`/`.rpm` artifacts on Ubuntu. The workflow validates package metadata
and publishes the bundles and packages as workflow artifacts; it does not
create a GitHub Release or upload packages to a repository.

## Package installation examples

```sh
sudo apt install ./dist/bgrt-manager_0.4.0_amd64.deb
sudo apt install ./dist/bgrt-manager_0.4.0_i386.deb
sudo dnf install ./dist/bgrt-manager-0.4.0-1.x86_64.rpm
sudo dnf install ./dist/bgrt-manager-0.4.0-1.i686.rpm
```

The i386/i686 examples are valid only when the target system supports that
architecture and has all dependencies available.

