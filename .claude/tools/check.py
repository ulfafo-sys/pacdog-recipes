#!/usr/bin/env python3
"""check.py RECIPE... : everything about a recipe that can be checked without building it."""
import sys, os, re, io, glob, shutil, subprocess, tarfile, tempfile, hashlib, concurrent.futures as cf
import common as c, peek
from draft import digest, verify
PACDOG, BUMP = c.PACDOG, c.BUMP
WRONG = [(r'# ?DRAFT|^#---', 'still has marks of the draft'), (r'\$\{?(pkgdir|srcdir|pkgver|pkgname|pkgbase|pkgrel|CARCH|CHOST)\b', "a variable of Arch's makepkg"), (r'^\s*local\b', "'local' only works in functions"),
    (r'\b(curl|wget)\s+(-|"?\$|"?https?:)|\b(git clone|git submodule|npm (ci|install)|cargo fetch|go mod download|pip3? download)\b', 'the build has no network'), (r'/usr/local|DESTDIR=\$PKGDIR(?=\s)', "/usr/local, or $PKGDIR without quotes"), (r'libalpm|arch-meson|makepkg', 'only exists on Arch'), (r'sbindir[= ]/?(usr/)?bin\b', 'programs for root stay in /usr/sbin'),
    (r'\bsudo\b|\bsystemctl\b', 'a build only writes to $PKGDIR'), (r'ssl/certs/ca-certificates\.crt', 'the certificates are in /etc/pki/tls/certs/ca-bundle.crt'), (r'share/licenses', 'licences are not installed here'), (r'CMAKE_BUILD_TYPE=(None|Debug)', 'use Release'), (r'\b(ctest|meson test|make check|make test)\b', 'tests go in the file check')]
def options(name, build):
    """Options in the build script that the sources don't know."""
    given = {'meson': set(re.findall(r'(?<!\w)-D ?([\w:.-]+)=', build)) if 'meson setup' in build else set(), 'cmake': set(re.findall(r'(?<!\w)-D ?(\w+)(?::\w+)?=', build)) if re.search(r'\bcmake\b', build) else set(),
        'conf': set(re.findall(r'--((?:enable|disable|with|without)-[\w-]+)', build)) if 'configure' in build else set()}
    if not any(given.values()): return []
    text, mo = io.StringIO(), set()
    for f in peek.archives(name):
        for p, t in peek.walk(f, lambda p: bool(peek.BUILD.search(p)) or p.endswith(('.cpp.in', '.h.in', '.gradle', '.pri', '.json')) and p.count('/') < 3 or 'waf' in p and p.endswith('.py')):
            text.write(t); mo |= {k for k, _ in peek.meson_options(t)} if 'meson' in p else set()
    t = text.getvalue(); out = []
    builtin = {'b_lto', 'b_ndebug', 'b_pie', 'b_lundef', 'c_args', 'cpp_args', 'c_std', 'cpp_std', 'c_link_args', 'cpp_link_args', 'default_library', 'werror', 'warning_level', 'optimization', 'debug', 'strip', 'prefix', 'libdir', 'sysconfdir', 'localstatedir', 'sharedstatedir', 'libexecdir', 'sbindir', 'bindir', 'datadir', 'mandir', 'auto_features', 'buildtype', 'pkg_config_path'}
    out += [f'-D {x}' for x in given['meson'] - given['cmake'] - mo if mo and x not in builtin and ':' not in x and not x.startswith('python.')]
    out += [f'-D {x}' for x in given['cmake'] if not x.startswith(('CMAKE_', 'BUILD_', 'KDE_', 'QT_', 'FETCHCONTENT', 'PLUGIN_')) and x not in t and not (x.startswith('FEATURE_') and x[8:].replace('_', '-') in t)]
    for x in given['conf']:
        k = re.sub(r'^(enable|disable|with|without)-', '', x)
        if k not in ('static', 'shared', 'gnu-ld', 'pic', 'dependency-tracking', 'silent-rules', 'maintainer-mode', 'rpath', 'nls') and not re.search(r'\b' + re.escape(k).replace('\\-', '[-_]') + r'\b', t): out.append('--' + x)
    return out
def patches(name, R):
    ps = sorted(glob.glob(f'{R}/patches/*')); a = peek.archives(name); out = []
    b = open(f'{R}/build').read() if os.path.exists(f'{R}/build') else ''
    if 'patch -Np1' in b or 'patch -p1' in b:
        t = c.toml(name); v = t['version']; ps += [f"{c.SRC}/{name}/{f}" for f in (c.expand(s.get('name') or s['url'].split('?')[0].rsplit('/', 1)[1], v) for s in t.get('source', []) if s.get('url')) if f.endswith(('.patch', '.diff'))]
    if not ps or not a: return out
    if 'patches/*' not in b: out += [f'not used: patches/{os.path.basename(p)}' for p in ps if p.startswith(R) and os.path.basename(p) not in b]
    first = next((s for s in c.toml(name)['source'] if s.get('url')), {'url': 'x/x'}); f = next((x for x in a if os.path.basename(x) == c.expand(first.get('name') or first['url'].rsplit('/', 1)[1], c.toml(name)['version'])), a[0])
    if f.endswith('.zip') or os.path.getsize(f) > 250e6: return out + ['patches not tried']
    with tempfile.TemporaryDirectory(dir=c.WORK) as w:
        with tarfile.open(f) as t: t.extractall(w, filter=lambda m, p: m if (m.isfile() or m.isdir()) and not m.name.startswith('/') and '..' not in m.name.split('/') else None)
        top = [x for x in os.listdir(w)]; d = f'{w}/{top[0]}' if len(top) == 1 else w
        for p in ps:
            r = subprocess.run(['patch', '-d', d, '-Rp1' if 'revert' in os.path.basename(p) else '-Np1', '--batch', '-i', p], capture_output=True, text=True, errors='replace')
            if r.returncode: out.append(f'does not apply: {os.path.basename(p)}: {" ".join(r.stdout.split())[-160:]}')
    return out
def scm(n, t, b):
    """setuptools-scm and hatch-vcs read the version from git, which an archive from GitHub doesn't have."""
    if not {'setuptools-scm', 'hatch-vcs'} & set(t.get('makedeps', [])) or 'PRETEND_VERSION' in b: return []
    for f in peek.archives(n):
        try:
            with tarfile.open(f) as a:
                for m in a:
                    if m.name.count('/') == 1 and m.name.endswith('/PKG-INFO'): return []
                    if m.name.endswith('.git_archival.txt') and re.search(rb'describe-name: [^$\s]', a.extractfile(m).read()): return []
        except tarfile.ReadError: continue
        return ['the sources carry no version: build needs export SETUPTOOLS_SCM_PRETEND_VERSION=$VERSION']
    return []
def one(n):
    R, out, info = f'{c.REPO}/{n}', [], []
    try: t = c.toml(n)
    except Exception as e: return n, [f'pkg.toml: {e}'], []
    if t.get('name') != n: out.append("the name isn't the folder's")
    known = c.have(); v = t['version']; text = open(f'{R}/pkg.toml').read(); b = open(f'{R}/build').read() if os.path.exists(f'{R}/build') else ''
    if not b and t.get('source'): out.append('no build script')
    if b and not os.access(f'{R}/build', os.X_OK): out.append('build is not executable')
    r = subprocess.run(['bash', '-n', f'{R}/build'], capture_output=True, text=True) if b else None
    if r and r.returncode: out.append('build: ' + r.stderr.strip()[-200:])
    out += scm(n, t, b)
    for var in ('CPPFLAGS', 'RUSTFLAGS', 'USER', 'LANG'):
        if re.search(r'\$' + var + r'\b|\$\{' + var + r'\}', b) and not re.search(r'(?m)^\s*(export )?' + var + '=', b): out.append(f'pacdog does not set ${var}, and the build stops there: use ${{{var}:-}}')
    if re.search(r'(?m)^(url|name)\s*= ".*\.zip"', text) and not re.search(r'bsdtar|unzip|7z', b): out.append('pacdog does not unpack zip files: use bsdtar, and libarchive in makedeps')
    for l in b.splitlines():
        if l.lstrip().startswith('#'): continue
        if re.search(r'^\s*(chown|chgrp) |\binstall [^#]*\s-[a-zA-Z]*[og] ?[0-9a-z]+ ', l): out.append(f'a build runs as a normal user, so owners and groups go under [perms]: {l.strip()[:80]}')
        if re.search(r'\bchmod [^#"]*([ugo]*\+[rwx]*s\b|\b[2467][0-7]{3}\b)|\binstall [^#]*-[a-zA-Z]*m ?0?[2467][0-7]{3}\b', l) and not t.get('perms'): out.append(f'setuid and setgid go under [perms]: {l.strip()[:80]}')
    for i, l in enumerate(b.splitlines(), 1):
        for w, why in WRONG:
            if re.search(w, l) and not (l.strip().startswith('#') and 'DRAFT' not in l and not l.startswith('#---')): out.append(f'build:{i}: {why}: {l.strip()[:80]}')
    if 'PKGDIR' not in b and t.get('source'): out.append('build never installs to $PKGDIR')
    if 'meson setup' in b and 'wrap-mode=nofallback' not in b: out.append('meson needs --wrap-mode=nofallback')
    for f in re.findall(r'\$\{?RECIPEDIR\}?"?/([\w.+@/-]+)', b):
        if not os.path.exists(f'{R}/{f}'): out.append(f'build uses a file the recipe lacks: {f}')
    for f in os.listdir(R):   # a .toml is a hook for pacdog
        if not (f.endswith('.toml') and f in re.sub(r'\{([^}]*)\}\.toml', lambda m: ' '.join(x + '.toml' for x in m[1].split(',')), b)) and f not in ('pkg.toml', 'build', 'check', 'keys', 'patches', 'Cargo.lock', 'go.modules', '.draft') and f not in b + text + (open(f'{R}/check').read() if os.path.exists(f'{R}/check') else '') and not re.search(r'RECIPEDIR\}?"?/[\w.-]*\*', b): out.append(f'never used: {f}')
    if len(t.get('summary', '')) > 90 or not t.get('summary'): out.append('summary is missing or too long')
    for d in t.get('deps', []) + t.get('makedeps', []):
        if d in ('glibc', 'gcc', 'binutils', 'linux-api-headers'): out.append(f'never list {d}')
        elif d not in known: info.append(f'no recipe yet: {d}')
    keys = glob.glob(f'{R}/keys/*.asc')
    for s in t.get('source', []):
        if not s.get('url'): continue
        u = c.expand(s['url'], v); f = f"{c.SRC}/{n}/{c.expand(s.get('name') or u.split('?')[0].rsplit('/', 1)[1], v)}"
        if '{' in u: out.append(f'url has an unknown field: {u}')
        os.makedirs(os.path.dirname(f), exist_ok=True)
        if not os.path.exists(f) and not c.curl(u, f, 900): out.append(f'cannot be downloaded: {u}'); continue
        if digest(f, hashlib.sha256) != s.get('sha256'): out.append(f'sha256 differs: {os.path.basename(f)} has {digest(f, hashlib.sha256)}')
        if s.get('sig'):
            g = f + '.sig'
            if not c.curl(c.expand(s['sig'], v), g): out.append('signature cannot be downloaded'); continue
            if not verify(f, g, keys): out.append(f'signature of {os.path.basename(f)} is not by a key in keys/, or the key there had expired')
    if keys and not any('sig' in s for s in t.get('source', [])): out.append('keys without a signature')
    out += [f'the sources know no such option: {x}' for x in options(n, b)]
    p = patches(n, R); info += [x for x in p if x == 'patches not tried']; out += [x for x in p if x != 'patches not tried']
    if t.get('source') and 'update' not in t: info.append('no [update]: say why in a comment')
    return n, out, info
if __name__ == '__main__':
    ns = sys.argv[1:] or sys.exit(__doc__); bad = 0
    lint = subprocess.run([PACDOG, '--repo', c.REPO, '-B', '-l', *ns], capture_output=True, text=True); lint = (lint.stdout + lint.stderr).splitlines()
    env = dict(os.environ, NO_COLOR='1')
    try: up = subprocess.run([BUMP, '--repo', c.REPO, '--print', *ns], capture_output=True, text=True, timeout=90, env=env); up = (up.stdout + up.stderr).splitlines()
    except subprocess.TimeoutExpired: up = ['looking for new versions took too long']
    with cf.ThreadPoolExecutor(4) as ex:
        for n, out, info in ex.map(one, ns):
            rx = re.compile(rf'(^|\s|{re.escape(c.REPO)}/|\./){re.escape(n)}(?=[\s:/]|$)')  # not OTHER/build for the recipe build
            out += [l for l in lint if rx.search(l) and 'no recipe for its dependency' not in l and not re.search(r'\b0 problems', l)]; v = [l.strip() for l in up if rx.search(l) and ' core:' not in l]; out += [f'[update]: {l}' for l in v if 'found no version' in l]; info += ['version check: ' + l for l in v if 'found no version' not in l]
            if not out and os.path.exists(f'{c.REPO}/{n}/.draft'): os.remove(f'{c.REPO}/{n}/.draft')
            if re.search(r'(?m)^license\s*=\s*\[\s*(\]|.*"\?")', open(f'{n}/pkg.toml').read()): out.append('the licence is unknown: look in the sources')
            bad += bool(out); print(f'{"PROBLEM" if out else "ok"} {n}'); [print('  -', x) for x in out]; [print('   ', x) for x in info]
    sys.exit(bool(bad))
