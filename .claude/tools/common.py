"""Shared by draft.py, check.py and plan.py: where things are, and what Arch's packages are called here."""
import json, os, re, shutil, subprocess, sys, tarfile, tomllib, urllib.parse

REPO = os.path.realpath(os.environ.get('RECIPES', os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')))
WORK = os.path.expanduser('~/.cache/pacdog/agents')
ARCH, SRC, GNUPG = f'{WORK}/arch', f'{WORK}/src', f'{WORK}/gnupg'
MIRROR = 'https://geo.mirror.pkgbuild.com'
GITLAB = 'https://gitlab.archlinux.org/archlinux/packaging/packages'
_old = os.path.expanduser('~/projects/lfs/pacdog/target/debug/pacdog')   # where it is on Arch
PACDOG = os.environ.get('PACDOG') or shutil.which('pacdog') or _old
BUMP = os.environ.get('PACDOG_BUMP') or shutil.which('pacdog-bump') or _old + '-bump'
for d in (ARCH, SRC): os.makedirs(d, exist_ok=True)

def cool():
    """Stay off the fastest cores, behind everything else and at half a core: one busy script is enough to make a laptop hot."""
    if 'AGENT_COOL' not in os.environ and shutil.which('systemd-run') and os.environ.get('XDG_RUNTIME_DIR'):
        os.environ['AGENT_COOL'] = '1'; sys.stdout.flush()
        os.execvp('systemd-run', ['systemd-run', '--user', '--scope', '--quiet', '--collect', f'--unit=agent-{os.getpid()}', '-p', 'CPUQuota=50%', sys.executable, *sys.orig_argv[1:]])
    try:
        f = {n: int(open(f'/sys/devices/system/cpu/cpu{n}/cpufreq/cpuinfo_max_freq').read()) for n in os.sched_getaffinity(0)}
        if len(set(f.values())) > 1: os.sched_setaffinity(0, {n for n, x in f.items() if x == min(f.values())})
        os.nice(10)
    except OSError: pass
cool()

# Names that follow no rule. An empty name means: everything has it, never list it.
NAMES = {
    'gcc-libs': '', 'glibc': '', 'gcc': '', 'libgcc': '', 'libstdc++': '', 'binutils': '', 'fakeroot': '', 'base-devel': '',
    'libgomp': '', 'libatomic': '', 'linux-api-headers': '', 'sh': 'bash', 'awk': 'gawk', 'pkg-config': 'pkgconf',
    'python-yaml': 'pyyaml', 'python-jinja': 'jinja2', 'python-mako': 'mako', 'python-gobject': 'pygobject', 'python-build': '', 'python-installer': '',
    'pam': 'linux-pam', 'fuse3': 'fuse', 'fuse2': 'fuse2', 'systemd-libs': 'systemd', 'util-linux-libs': 'util-linux',
    'libgl': 'mesa', 'libgles': 'mesa', 'libegl': 'mesa', 'libglvnd': 'mesa', 'opengl-driver': 'mesa', 'vulkan-driver': 'mesa', 'vulkan-icd-loader': 'vulkan-loader',
    'gdk-pixbuf2': 'gdk-pixbuf', 'glib2-devel': 'glib2', 'libnghttp2': 'nghttp2', 'libnewt': 'newt', 'libfdk-aac': 'fdk-aac', 'libutf8proc': 'utf8proc',
    'libjpeg': 'libjpeg-turbo', 'xorg-xwayland': 'xwayland', 'xorg-xkbcomp': 'xkbcomp', 'xorg-util-macros': 'util-macros', 'xorg-font-util': 'font-util',
    'ttf-dejavu': 'dejavu-fonts', 'ttf-liberation': 'liberation-fonts', 'ttf-font': 'dejavu-fonts', 'noto-fonts-cjk': 'noto-cjk', 'noto-fonts-emoji': 'noto-emoji',
    'ttf-jetbrains-mono-nerd': 'jetbrains-mono-nerd', 'otf-font-awesome': 'font-awesome', 'docbook-xml': 'docbook', 'docbook-xsl': 'docbook',
    'bash-completion': 'bash', 'ca-certificates-utils': 'ca-certificates', 'zlib-ng': 'zlib', 'cargo': 'rust', 'lib32-gcc-libs': '',
    'libxcrypt-compat': 'libxcrypt', 'adw-gtk-theme': 'adw-gtk3', 'qemu-full': 'qemu', 'gettext': 'gettext', 'git': 'git', 'ncurses': 'ncurses',
    'rubygems': 'ruby', 'ruby-erb': 'ruby', 'ruby-rdoc': 'ruby', 'ruby-rexml': 'ruby', 'ruby-racc': 'ruby', 'ruby-bundled-gems': 'ruby', 'ruby-default-gems': 'ruby', 'ruby-stdlib': 'ruby',
    # Come with Ruby itself.
    **dict.fromkeys(('ruby-abbrev', 'ruby-base64', 'ruby-benchmark', 'ruby-bigdecimal', 'ruby-bundler', 'ruby-csv', 'ruby-debug', 'ruby-drb', 'ruby-getoptlong', 'ruby-irb', 'ruby-logger', 'ruby-matrix', 'ruby-minitest', 'ruby-mutex_m', 'ruby-net-imap', 'ruby-net-smtp', 'ruby-nkf', 'ruby-observer', 'ruby-ostruct', 'ruby-power_assert', 'ruby-prime', 'ruby-pstore', 'ruby-rake', 'ruby-rbs', 'ruby-readline', 'ruby-reline', 'ruby-repl_type_completor', 'ruby-resolv-replace', 'ruby-rinda', 'ruby-rss', 'ruby-syslog', 'ruby-test-unit', 'ruby-typeprof'), 'ruby'),
    'libmpc': 'mpc', 'npm': 'nodejs', 'semver': 'nodejs', 'node-gyp': 'nodejs', 'nodejs-nopt': 'nodejs', 'libblake3': 'b3sum', 'licenses': '', 'pambase': 'linux-pam', 'libmakepkg-dropins': '',
    'dbus-units': 'dbus', 'xorg-server': 'xorg-server', 'xorg-server-common': 'xorg-server', 'python-cairo': 'pycairo', 'kmod': 'kmod', 'iptables-nft': 'iptables', 'xorg-server-devel': 'xorg-server', 'phonon-qt6-backend': '', 'ttf-hack': 'hack-fonts',
}
# Only make sense on Arch, or need something LangHund doesn't have (32-bit libraries).
NEVER = re.compile(r'^(pkgstats|reflector|expac|pacutils|pkgfile|pkgcacheclean|namcap|pyalpm|paccache.*|powerpill|pacolog|archlinux.*|cuda.*|cudnn.*|cccl|nvidia.*|libxnvctrl|egl-gbm|egl-x11|electron\d*|cef|lib32-.*|pacman.*|archlinux-.*|archiso.*|arch-.*|base|base-devel|devtools|llvm\d+.*|linux-(lts|zen|hardened|rt).*|.*-(git|svn)|mkinitcpio.*)$')

def have():
    return {d for d in os.listdir(REPO) if os.path.exists(f'{REPO}/{d}/pkg.toml')}

def toml(name):
    return tomllib.load(open(f'{REPO}/{name}/pkg.toml', 'rb'))

def curl(url, out, limit=40):
    """Download to a file. Only a complete one gets the real name."""
    tmp = f'{out}.{os.getpid()}'
    r = subprocess.run(['curl', '-fsSL', '--retry', '2', '--connect-timeout', '15', '--max-time', str(limit), '-A', 'curl/8', '-o', tmp, url], capture_output=True, text=True)
    if r.returncode == 0:
        # For a package it doesn't know, Arch's GitLab answers with its sign-in page.
        with open(tmp, 'rb') as f: page = url.startswith(GITLAB) and f.read(200).lstrip().lower().startswith(b'<!doctype html')
        if not page: os.replace(tmp, out); return True
    if os.path.exists(tmp): os.remove(tmp)
    return False

_db = None
def db():
    """Arch's core, extra and multilib, by package name."""
    global _db
    if _db is not None: return _db
    o = f'{WORK}/db.json'
    if not os.path.exists(o):
        out = {}
        for r in ('core', 'extra', 'multilib'):
            f = f'{WORK}/{r}.db'
            if not os.path.exists(f) and not curl(f'{MIRROR}/{r}/os/x86_64/{r}.db', f, 120): raise SystemExit(f'cannot download {r}.db')
            t = tarfile.open(f)
            for m in t:
                if not m.name.endswith('/desc'): continue
                d, k = {}, None
                for l in t.extractfile(m).read().decode().splitlines():
                    if re.fullmatch(r'%[A-Z0-9]+%', l): k = l[1:-1]; d[k] = []
                    elif l and k: d[k].append(l)
                out[d['NAME'][0]] = dict(repo=r, base=d['BASE'][0], ver=d['VERSION'][0], desc=d.get('DESC', [''])[0], url=d.get('URL', [''])[0],
                    dep=d.get('DEPENDS', []), mk=d.get('MAKEDEPENDS', []), prov=d.get('PROVIDES', []), size=int(d.get('ISIZE', ['0'])[0]))
        json.dump(out, open(o + '.tmp', 'w')); os.replace(o + '.tmp', o)
    _db = json.load(open(o))
    return _db

def bare(x): return re.split(r'[<>=:]', x)[0]

_prov = None
def provider(x):
    """Which Arch package a dependency such as libfoo.so=1-64 means."""
    global _prov
    x = bare(x)
    if x in db() or x in NAMES: return x
    if _prov is None:
        _prov = {}
        for n, p in db().items():
            for q in p['prov']:
                # openssl and openssl-3 both have a libcrypto.so: the plain name is the current one
                if len(n) < len(_prov.get(bare(q), n + 'x')): _prov[bare(q)] = n
    return _prov.get(x, x)

def name(pkg, known=None):
    """The recipe an Arch package belongs to here, or '' if it's never listed."""
    known = have() if known is None else known
    def one(p):
        if p in NAMES: return NAMES[p]
        if p in known: return p
        for pre in ('python-', 'xorg-'):
            s = p[len(pre):]
            if p.startswith(pre) and s and s not in db(): return s
        return None
    p = provider(pkg)
    n = one(p)
    if n is not None and (n == '' or n in known): return n
    base = db().get(p, {}).get('base', p)
    b = one(base)
    return b if b is not None else base

def srcinfo(base):
    """Arch's .SRCINFO as {key: [values]}; the packages' own values under 'packages'."""
    o = f'{ARCH}/{base}.SRCINFO'
    if not os.path.exists(o) and not curl(f'{GITLAB}/{urllib.parse.quote(base.replace("+", "plus"))}/-/raw/main/.SRCINFO', o): return None
    d, cur = {'packages': {}}, None
    for l in open(o, errors='replace'):
        if ' =' not in l: continue
        k, _, v = l.strip().partition(' = ')
        if not v: continue
        if k == 'pkgname': cur = d['packages'].setdefault(v, {}); continue
        (d if cur is None else cur).setdefault(k, []).append(v)
    return d

def archfile(base, f):
    o = f'{ARCH}/{base}.{f.replace("/", "_").lstrip(".")}'
    if os.path.exists(o) or curl(f'{GITLAB}/{urllib.parse.quote(base.replace("+", "plus"))}/-/raw/main/{urllib.parse.quote(f)}', o): return o
    return None

def expand(u, v):
    p = v.split('.')
    return u.replace('{version}', v).replace('{version_}', v.replace('.', '_')).replace('{major_minor}', '.'.join(p[:2])).replace('{major}', p[0])
