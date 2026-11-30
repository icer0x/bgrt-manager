# BGRT Manager user guide

## What the application changes

BGRT Manager reads the Linux EFI/ACPI BGRT interface, the active Plymouth
alternative, `/etc/plymouth/plymouthd.conf`, and GRUB's
`/etc/default/grub`. Applying a selection updates the relevant GRUB boot
arguments, regenerates GRUB configuration, and—when using Plymouth—selects a
registered Plymouth theme, updates its config, and rebuilds the initramfs.

It does not write the firmware BGRT table, EFI variables, or firmware settings.
Changes affect the next boot and require administrator authorization.

## Choosing an interface

The `bgrt-manager` command detects whether standard input is attached to a
terminal:

```sh
bgrt-manager
bgrt-manager --terminal
```

The first command opens the interactive text menu in a terminal and the GUI
when launched from a desktop. `--terminal` explicitly requests the text menu.
The same binary and application source support both interfaces.

The terminal shows EFI/BGRT status, BGRT metadata and its image path, the
configured boot mode, and registered themes. It cannot render the bitmap
preview; use the GUI to inspect the image itself.

## GUI controls and terminal modes

### Plymouth splash

Plymouth displays a graphical or text splash. The GUI lets you select a
non-BGRT theme or enable **Use firmware BGRT image** when a registered BGRT
theme is available. The terminal theme list includes registered alternatives
and identifies which themes request the firmware background.

Only themes registered with the system's `default.plymouth` alternative are
offered. Merely having a theme directory installed does not guarantee that the
distribution can select it or include it in the initramfs.

### BGRT only (quiet boot)

This mode requests a quiet boot, disables Plymouth through the kernel command
line, and leaves firmware in control of whether its BGRT is visible. It is
best-effort: Linux cannot force firmware to display the image.

### Show boot messages

This mode disables Plymouth, removes quiet/splash arguments, and requests that
kernel and systemd status messages be visible. Firmware may still display a
logo before Linux starts.

## Terminal commands

Inspect the machine and list selectable themes:

```sh
bgrt-manager --status
bgrt-manager --list-themes
```

Apply a boot mode:

```sh
bgrt-manager --apply --mode messages
bgrt-manager --apply --mode bgrt_only
bgrt-manager --apply --mode plymouth --theme breeze
bgrt-manager --apply --mode plymouth --use-bgrt
```

For `--mode plymouth`, `--theme` selects a registered non-BGRT theme and
`--use-bgrt` selects a registered theme that requests the firmware background.
Do not pass both. If neither is specified, the current non-BGRT theme is kept
when possible; otherwise the first registered non-BGRT option is selected.

Commands confirm before applying unless `--yes` is supplied. `--yes` skips the
application confirmation, but the selected authorization frontend may still
prompt. The CLI uses `sudo` when available and falls back to `pkexec`.

## Authorization and helper trust

Applying runs a restricted helper as root. The packaged helper is installed
root-owned under `/usr/lib/bgrt-manager`. Running from a source checkout uses
the helper in that checkout and warns before elevation. Only authorize a local
helper if you trust the source and have reviewed any local modifications.

The application makes one authorization request for an apply operation. The
helper validates the requested mode and theme, uses system theme-management
tools, writes GRUB/Plymouth settings, regenerates the affected boot files, and
attempts rollback when an update fails.

## Firmware and boot display limitations

The BGRT kernel interface is read-only. Plymouth themes may preserve the
firmware framebuffer even if they do not explicitly request BGRT. Conversely,
the firmware can draw its logo before Linux starts. Therefore:

- **BGRT only** means “disable the Linux splash and keep boot quiet,” not “force
  firmware to display BGRT.”
- **Show boot messages** can remove Linux quiet/splash flags but cannot erase a
  pre-Linux firmware logo.
- Actual screen appearance depends on firmware behavior, the graphics
  framebuffer hand-off, and the selected theme.

## Requirements and supported systems

The GUI needs Python 3.10 or later and PyQt6. Plymouth, PolicyKit, GRUB, and an
initramfs generator are needed to apply changes. Supported command families
include:

- Debian/Ubuntu: `update-alternatives`, `update-grub`, and
  `update-initramfs`.
- Fedora/RHEL-family systems: `alternatives` or `plymouth-set-default-theme`,
  `grub2-mkconfig`, and `dracut`.

The exact package names and availability vary by release and architecture.
Refer to [build and runtime support](BUILDING.md#architecture-and-runtime-support).

## Troubleshooting

### Apply is disabled

Check the displayed explanation. Typical causes include missing GRUB config or
update command, missing `pkexec`/helper, no available Plymouth theme, or no
initramfs tool. If the selected mode and theme already match current settings,
select another value to create a change.

### A theme is installed but not listed

The dropdown intentionally shows registered Plymouth alternatives, not every
theme directory. A theme must be registered with the distribution's theme
manager and supported by its initramfs hook before the app can safely select
it.

### Boot appearance did not change

Applying changes updates configuration for the next boot; it does not change
the current splash. Reboot after a successful operation. Check the GRUB
configuration and initramfs update output if the next boot still differs.

### Firmware logo remains in messages mode

That image may be drawn by firmware before Linux starts. Linux cannot remove a
firmware-owned logo through the read-only BGRT interface; check firmware setup
options if the device provides a logo/splash toggle.

