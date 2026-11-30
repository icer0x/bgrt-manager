Name:           bgrt-manager
Version:        0.4.0
Release:        1%{?dist}
Summary:        Configure Linux boot display and Plymouth BGRT usage
License:        GPL-3.0-or-later
URL:            https://farhanperdana.com
Source0:        %{name}-%{version}.tar.gz
BuildRequires:  gcc-c++
Requires:       python3 >= 3.10
Requires:       python3-pyqt6
Requires:       plymouth
Requires:       polkit
Requires:       coreutils
Requires:       dracut
Requires:       grub2-tools

%description
BGRT Manager detects EFI/ACPI BGRT and shows the selected Plymouth theme.
It can configure Plymouth, quiet BGRT-only boot, or visible boot messages
through GRUB. Firmware BGRT data remains read-only.

%prep
%autosetup -n %{name}-%{version}

%build
%{__cxx} -std=c++17 -O2 -Wall -Wextra -Werror \
    src/native_launcher.cpp -o bgrt-manager

%install
install -D -m 0755 bgrt-manager %{buildroot}%{_bindir}/bgrt-manager
install -d -m 0755 %{buildroot}%{_prefix}/lib/bgrt-manager/bgrt_manager
install -m 0644 src/bgrt_manager/__init__.py \
    src/bgrt_manager/app.py \
    src/bgrt_manager/cli.py \
    src/bgrt_manager/system.py \
    %{buildroot}%{_prefix}/lib/bgrt-manager/bgrt_manager/
install -m 0755 src/privileged.py %{buildroot}%{_prefix}/lib/bgrt-manager/privileged.py
install -D -m 0644 packaging/debian/bgrt-manager.desktop \
    %{buildroot}%{_datadir}/applications/bgrt-manager.desktop
install -D -m 0644 README.md %{buildroot}%{_docdir}/%{name}/README.md
install -D -m 0644 LICENSE %{buildroot}%{_docdir}/%{name}/LICENSE
install -D -m 0644 docs/USER_GUIDE.md %{buildroot}%{_docdir}/%{name}/USER_GUIDE.md
install -D -m 0644 docs/BUILDING.md %{buildroot}%{_docdir}/%{name}/BUILDING.md
chmod 0755 %{buildroot}%{_prefix}/lib/bgrt-manager \
    %{buildroot}%{_prefix}/lib/bgrt-manager/bgrt_manager

%files
%{_bindir}/bgrt-manager
%{_prefix}/lib/bgrt-manager/
%{_datadir}/applications/bgrt-manager.desktop
%{_docdir}/%{name}/

%changelog
* Mon Nov 30 2026 Blek - 0.4.0-1
- Prepare GPL release and multilib packages
