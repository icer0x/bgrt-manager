# Contributing

Contributions are welcome under the project's GPL-3.0-or-later license.

## Before opening a pull request

1. Keep changes focused and preserve the GUI and terminal launch paths.
2. Add regression tests for changed behavior.
3. Run:

   ```sh
   PYTHONPATH=src python3 -m unittest discover -s tests -v
   python3 -m compileall -q src tests
   bash -n scripts/*.sh
   ```

4. For packaging changes, build and inspect the affected package. Do not treat
   cross-architecture package creation as proof of runtime support.
5. Document supported distro/architecture limits and user-visible changes.

Do not include generated `build/`, `dist/`, Python bytecode, or local binaries
in source commits. Release packages are built by the documented release
workflow.

