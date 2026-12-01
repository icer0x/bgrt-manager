# BGRT Manager

By Blek — [farhanperdana.com](https://farhanperdana.com)

BGRT Manager is a Linux desktop and terminal utility for inspecting the
firmware-provided ACPI Boot Graphics Resource Table (BGRT) and configuring
Plymouth/GRUB boot appearance.

The application supports three boot display modes:

1. **Plymouth splash** — choose a registered Plymouth theme, including themes
   that request the firmware BGRT image.
2. **BGRT only (quiet boot)** — disable Plymouth while keeping boot messages
   quiet, making the firmware logo visible when firmware and graphics hand-off
   permit it.
3. **Show boot messages** — disable Plymouth and request visible kernel and
   systemd status messages.

BGRT is read-only from Linux. The program does not modify firmware or EFI
variables, and it cannot hide a logo drawn directly by firmware before Linux
starts.

## GUI and terminal

The same `bgrt-manager` launcher selects its interface automatically:

- In a terminal (stdin attached to a TTY), it opens an interactive text menu.
- From a desktop launcher, it opens the GUI.
- Use `--terminal` to explicitly request the terminal interface.

Useful terminal commands:

```sh
bgrt-manager --status
bgrt-manager --list-themes
bgrt-manager --apply --mode messages
bgrt-manager --apply --mode bgrt_only
bgrt-manager --apply --mode plymouth --theme breeze
bgrt-manager --apply --mode plymouth --use-bgrt
```

Non-interactive apply commands ask for confirmation unless `--yes` is passed.
Applying requires administrator authorization and displays progress while GRUB,
Plymouth, and the initramfs are updated.

See the [user guide](docs/USER_GUIDE.md) for all operations, safety details,
troubleshooting, and examples. See [build and release documentation](docs/BUILDING.md)
for dependencies, supported targets, and packaging.

## Download and installation

Prebuilt release bundles and `.deb`/`.rpm` packages are published as GitHub
Release assets when available. Choose an artifact matching both the system
architecture and distribution. The `.tar.gz` bundles include the native
launcher and Python source but still require system Python, PyQt6, Plymouth,
and other runtime tools. See the [architecture compatibility notes](docs/BUILDING.md#architecture-and-runtime-support).

## Development

Run the test suite:

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

Create a source-only archive:

```sh
./scripts/build-source-tarball.sh
```

Build native and 32-bit launchers and all four package variants:

```sh
./scripts/build-all.sh
```

The matrix build requires a C++ compiler, 32-bit multilib development files,
`dpkg-deb`, and RPM build tools. A successful package build does not prove that
the target distribution publishes all runtime dependencies; in particular,
32-bit PyQt6 availability varies by distribution. Read the target-specific
limitations in [docs/BUILDING.md](docs/BUILDING.md) before distributing a
32-bit package.

The project is licensed under [GPL-3.0-or-later](LICENSE). Contributions and
bug reports are welcome; see [CONTRIBUTING.md](CONTRIBUTING.md).

