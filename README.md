# Recipes for pacdog

Linux From Scratch (systemd), parts of Beyond Linux From Scratch, and other programs such as Neovim,
Flatpak and QEMU, one recipe per package. These have hardly any files of their own and pull in the rest:

| Package | What you get |
|---|---|
| `base` | all of LFS except the kernel, which is `linux` |
| `laptop` | firmware, NetworkManager, Bluetooth, power profiles, sudo, SSH, git, btrfs |
| `hyprland-desktop` | Hyprland with sound, screen sharing, file dialogs, a terminal and a launcher |

The tag `lfs-13.1` marks the exact versions from the 13.1 book. After that, versions follow the
development books of LFS and BLFS, and the kernel follows the newest stable release. What isn't in the
books follows upstream's releases.

One directory per package:

    zlib/
      pkg.toml      name, version, sources, dependencies
      build         bash script that builds and installs into $PKGDIR
      check         optional: runs the tests, if the option `tests` is on
      keys/*.asc    upstream's signing keys, if it signs
      *.patch       anything else the build needs

Check them all for mistakes with `pacdog --repo . -Bl`, and build one with `pacdog --repo . -B zlib`.

## Recipes nobody has built yet

Most recipes have been built and tried. The ones listed in `unbuilt` haven't: agents wrote them from Arch's build
files, and only their downloads, signatures, patches and options have been checked. Some will fail the first time.
Once one builds and works, take its name off the list.

`.claude/agents/recipe-writer.md` has the agents' instructions, and `.claude/tools` what they use:

| Tool | What it does |
|---|---|
| `draft.py NAME...` | drafts recipes from Arch's build files, which are only read as text |
| `peek.py NAME` | shows a source's build options without unpacking it |
| `check.py NAME...` | checks everything that can be checked without building |
| `plan.py` | keeps the queue of packages without a recipe, dependencies first |

## pkg.toml

```toml
name    = "curl"
version = "8.21.0"
release = 1                       # goes up when the recipe changes and the version doesn't
summary = "Command line tool and library for transferring data with URLs"
url     = "https://curl.se"
license = ["curl"]
deps    = ["openssl", "zlib", "zstd"]
makedeps = []                     # only needed for building
backup  = ["etc/foo.conf"]        # config files the user may edit

[[source]]
url    = "https://curl.se/download/curl-{version}.tar.xz"
sha256 = "..."
sig    = "https://curl.se/download/curl-{version}.tar.xz.asc"

[update]                          # how pacdog-bump finds new versions
source = "github"
repo   = "curl/curl"
prefix = "curl-"
```

URLs can use `{version}`, `{version_}` (`8_21_0`), `{major}` and `{major_minor}`.

Programs written in Rust name upstream's `Cargo.lock`, with a copy of it in the recipe:
`crates = "Cargo.lock"`. pacdog downloads the crates it lists, and cargo finds them by itself.
pacdog-bump replaces the copy.

Programs written in Go do the same with `modules = "go.modules"`, a list of checksums. The first one
comes from upstream's `go.sum`: `pacdog-bump --go-modules go.sum > go.modules`.

## build

It starts in the unpacked source, in a sandbox without network where only the build directory is
writable. Any failing command stops it. It gets `$PKGDIR`, `$SRCDIR`, `$RECIPEDIR`, `$NAME`,
`$VERSION`, `$JOBS`, the usual `CFLAGS` and friends, and `$PACDOG_OPT_<NAME>` as `1` or `0` for every
option. `make` runs in parallel by itself. Libraries go to `/usr/lib`, programs to `/usr/bin`.

## Conventions

- **glibc and the toolchain are never listed** as dependencies. Everything needs them.
- **List every library a package links to.** pacdog warns if one is missing.
- **Before adding a key,** compare its fingerprint with a second source, such as upstream's website or
  `validpgpkeys` in Arch's PKGBUILD. The key that made the signature proves nothing by itself.
- **If a signature fails after an update,** upstream may have extended or replaced its key. Get the
  new one, and check the fingerprint again.
- **The toolchain moves with LFS releases.** `linux-api-headers`, `glibc`, `binutils` and `gcc` belong
  together, so don't bump one by itself.
- **Differences from the book** have a comment in `build`. The notable ones: `/lib64` is a symlink to
  `usr/lib`, time zones are their own package (`tzdata`), and `filesystem` has the files from chapters 7
  and 9.
- **Turn off what isn't a dependency.** Most build scripts use every library they can find, so the same
  recipe would give different packages on different systems.
- **System users** come from a file in `usr/lib/sysusers.d`, with the numbers from the BLFS book.
- **New services** are off, unless a system is set up from scratch. The recipe's comment says how to turn
  them on. Sound is different: PipeWire starts with every login.
- **Some versions go together:** `nss` and `ca-certificates`, `git` and its man pages, the `vulkan-*` and
  `spirv-*` packages, and everything from Hyprland.
- **The GStreamer packages** (`gstreamer`, `gst-plugins-*`, `gst-libav`) also need the same version, and
  `yt-dlp` asks for one exact version of its YouTube scripts. Its build stops if they don't match.
- **If a source from gitlab.freedesktop.org fails its checksum,** the server may just have packed it
  again, with other compression or another folder name. Compare the contents with an older copy, or the
  output of `git get-tar-commit-id` with the release's tag, before changing the checksum.
- **There is no separate `libtinfo`.** `libncursesw` includes it, so change `-ltinfo` to `-lncursesw`.
- **Two packages are called slang.** `slang` is the S-Lang library, `shader-slang` the shader compiler
  kitty is built with. The second one lives in `/usr/lib/shader-slang`.
- **Mesa provides OpenGL by itself,** without libglvnd. If a program looks for `libOpenGL` or
  `OpenGL::OpenGL`, make it use `libGL` or `OpenGL::GL`.
- **A list that is made from the running system** is wrong in a package. `ca-certificates` shows how to
  make it from the package's own files, and stops if it comes out empty.
- **Tcl and Expect go together.** Expect needs a patch that is made for one version of Tcl.
- **A new Python version** (3.15 to 3.16) needs a higher `release` for every Python module whose own
  version stays the same. Modules are installed for one version of Python only.
- **The kernel's configuration** is `linux/config`: only what differs from the defaults. The kernel is
  always `/boot/vmlinuz-linux`, so the boot loader's menu stays valid after an upgrade.
