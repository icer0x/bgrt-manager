# Security policy

## Reporting

Please report security issues privately through the repository's GitHub
Security Advisories feature or contact the maintainer through
https://farhanperdana.com. Do not include passwords, private boot logs, or
unredacted personal data in a public issue.

## Privileged operations

BGRT Manager's root helper changes GRUB/Plymouth configuration and regenerates
boot files. It validates modes and installed theme paths and is invoked through
`sudo` or PolicyKit. Review local source changes before authorizing a helper
from a writable checkout. Never install a package from an untrusted source.

The application does not write firmware variables or the kernel's read-only
BGRT interface.

