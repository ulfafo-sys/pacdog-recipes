# What the agents noticed about recipes that haven't been built

For whoever builds them first. Delete a line when it's dealt with.

- **gtk4, webkitgtk-6.0, foliate:** they need introspection data from `pango`, `gdk-pixbuf`, `harfbuzz` and `libsoup3`, which those recipes turn off, and OpenGL in `gst-plugins-base` (`-D gl=disabled` there). Turn these on first.
- **webkitgtk-6.0:** playing media may need `gst-plugins-good`.
- **cups:** install `cups-filters` with it to print. Neither lists the other, because that would be a circle.
- **libsasl:** without Kerberos, LDAP and SQL, because those need it themselves.
- **openldap, krb5:** the servers are off, see the comments in their builds.
- **poppler:** no Qt libraries. Turn Qt 6 on if a program needs it.
- **samba:** no Active Directory domain controller.
- **partimage:** old code from 2010, the most likely one of its batch to fail.
- **js140:** no profile-guided build. Not sure that it builds without network.
- **qt5-base:** its long list of options is untested.
- **tdb, tevent:** `libbsd` and `libxcrypt` are in their deps in case the build uses them.
- **kguiaddons:** check that the package has its QML module.
- **v4l-utils:** no remote control decoders in BPF, because `llvm` is built without the BPF target.
- **libyuv:** comes from Debian's server, which drops old versions.
- **Not confirmed by Arch's checksum** (from the project's own site or repo): partclone, gpgmepp, poppler, libcupsfilters, cifs-utils, libtorrent-rasterbar, screen, graphene, qt5-base, qt5-translations, libpcap, libbpf, iso-codes, libde265, enchant.
- **kiconthemes:** needs the CMake files of `breeze-icons`; check that its package has them.
- **kdeconnect:** `sshfs` is only needed to browse the phone's files. Build it again with every new Qt.
- **sonnet:** checks spelling with `hunspell` only.
- **sysprof:** needs `libdw` from elfutils, and `libelf` only has libelf. Let `libelf` build libdw as well first.
- **gjs, libmanette:** gjs has its tests cut out of `meson.build`, because they need a git submodule. libmanette isn't confirmed by Arch's checksum.
- **libfakekey:** has no recipe, because its source couldn't be downloaded. `kdeconnect` lists it.
