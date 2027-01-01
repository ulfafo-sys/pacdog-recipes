#!/usr/bin/env python3
"""draft.py ARCH-PACKAGE... : drafts recipes from Arch's build files, which are only ever read as text.

Downloads the sources, compares them with Arch's checksums, adds signatures and keys that check out, and
turns Arch's build functions into a draft 'build' that still has to be read and fixed."""
import sys, os, re, json, shlex, shutil, hashlib, subprocess, tempfile, tarfile, zipfile, concurrent.futures as cf
import common as c

SUMS = {'sha256sums': hashlib.sha256, 'b2sums': hashlib.blake2b, 'sha512sums': hashlib.sha512, 'sha384sums': hashlib.sha384, 'sha1sums': hashlib.sha1, 'md5sums': hashlib.md5}
STRONG = ('b2sums', 'sha512sums', 'sha256sums', 'sha384sums')

def digest(path, h):
    d = h()
    with open(path, 'rb') as f:
        while b := f.read(1 << 20): d.update(b)
    return d.hexdigest()

def git_archive(url, tag):
    """What a git source becomes as a downloadable archive: (url, file name or None)."""
    u = re.sub(r'\.git/?$', '', url.replace('git://', 'https://').rstrip('/')); repo = u.rsplit('/', 1)[1]
    short = re.sub(r'^.*/', '', tag); short = short[1:] if re.match(r'v\d', short) else short
    if 'code.qt.io/qt/' in u and re.fullmatch(r'v\d+\.\d+\.\d+', tag):
        return f'https://download.qt.io/official_releases/qt/{".".join(short.split(".")[:2])}/{short}/submodules/{repo}-everywhere-src-{short}.tar.xz', None
    if 'github.com/' in u: return f'{u}/archive/{tag}/{repo}-{short}.tar.gz', None
    if re.search(r'https://(gitlab\.|invent\.kde\.org|code\.videolan\.org|salsa\.debian\.org|source\.puri\.sm|dev\.gnupg)', u): return f'{u}/-/archive/{tag}/{repo}-{tag.replace("/", "-")}.tar.gz', None
    if 'codeberg.org/' in u or 'gitea' in u or 'git.sr.ht/' in u: return f'{u}/archive/{tag}.tar.gz', f'{repo}-{short}.tar.gz'
    if 'git.kernel.org/' in u: return f'{u}.git/snapshot/{repo}-{tag}.tar.gz', None
    return None, None

def contents(f):
    """{path without the top folder: checksum} of an archive."""
    out = {}
    with tarfile.open(f) as t:
        for m in t:
            p = m.name.split('/', 1)
            if m.isfile() and len(p) == 2: out[p[1]] = hashlib.sha256(t.extractfile(m).read()).hexdigest()
    return out

def same_as_git(url, kind, ref, algo, want, tarball, work):
    """Whether a downloaded archive holds exactly the files Arch's checksum of the git tree stands for."""
    g = f'{work}/git'; env = dict(os.environ, GIT_TERMINAL_PROMPT='0', GIT_CONFIG_GLOBAL='/dev/null')
    run = lambda *a: subprocess.run(['git', *a], capture_output=True, env=env, timeout=150)
    try:
        run('init', '-q', '--bare', g)
        if run('-C', g, 'fetch', '-q', '--depth', '1', url, f'refs/tags/{ref}:refs/tags/{ref}' if kind == 'tag' else ref).returncode: return 'the git repo could not be read'
        o = f'{work}/git.tar'
        with open(o, 'wb') as f: subprocess.run(['git', '-C', g, '-c', 'core.abbrev=no', 'archive', '--format', 'tar', ref], stdout=f, env=env, timeout=150)
        if digest(o, SUMS[algo]) != want:
            at = subprocess.run(['git', '-C', g, 'show', f'{ref}:.gitattributes'], capture_output=True, text=True, env=env).stdout
            return "Arch's checksum can't be compared, git puts details of the clone into the files" if 'export-subst' in at else "Arch's checksum doesn't match the tag (calculated in an older way, or the tag was moved)"
        p = f'{work}/prefixed.tar'
        with open(p, 'wb') as f: subprocess.run(['git', '-C', g, 'archive', '--format', 'tar', '--prefix=x/', ref], stdout=f, env=env, timeout=150)
        a, b = contents(p), contents(tarball)
        diff = [k for k in a.keys() | b.keys() if a.get(k) != b.get(k)]
        return '' if not diff else f'{len(diff)} files differ from git: {" ".join(sorted(diff)[:4])}'
    except (subprocess.TimeoutExpired, tarfile.TarError, EOFError, OSError) as e: return f'not compared with git ({type(e).__name__})'

def verify(data, sig, keys):
    """The fingerprint of the key that signed it, if one of the keys did."""
    with tempfile.TemporaryDirectory() as h:
        os.chmod(h, 0o700); ring = f'{h}/ring.gpg'
        for k in keys:
            subprocess.run(['gpg', '--homedir', h, '--batch', '--quiet', '--yes', '--dearmor', '-o', f'{h}/k', k], capture_output=True)
            if os.path.exists(f'{h}/k'):
                with open(ring, 'ab') as f: f.write(open(f'{h}/k', 'rb').read())
        if not os.path.exists(ring): return None
        for d in (data, None):
            if d is None:   # kernel.org signs the .tar, not the .tar.xz
                if not re.search(r'\.tar\.(xz|gz|bz2|zst)$', data): break
                d = f'{h}/tar'; tool = {'xz': 'xz', 'gz': 'gzip', 'bz2': 'bzip2', 'st': 'zstd'}[data.rsplit('.', 1)[1].replace('zst', 'st')]
                with open(d, 'wb') as f: subprocess.run([tool, '-dc', data], stdout=f, stderr=subprocess.DEVNULL)
            r = subprocess.run(['gpgv', '--homedir', h, '--keyring', ring, '--status-fd', '1', sig, d], capture_output=True, text=True, errors='replace')
            m = re.search(r'VALIDSIG (?:\S+ ){9}([0-9A-F]{40})', r.stdout)
            # pacdog takes an expired key only for what was signed before it expired.
            e = re.search(r'KEYEXPIRED (\d+)', r.stdout); w = re.search(r'VALIDSIG \S+ \S+ (\d+)', r.stdout)
            if m and ('REVKEYSIG' in r.stdout or 'EXPKEYSIG' in r.stdout and e and int(w[1]) >= int(e[1])): m = None
            if r.returncode == 0 and m: return m[1]
    return None

def template(u, v):
    parts = v.split('.')
    u = u.replace(v, '{version}') if len(v) > 1 else u
    if len(parts) >= 3: u = re.sub(r'(?<=/)' + re.escape('.'.join(parts[:2])) + r'(?=/)', '{major_minor}', u)
    if len(parts) >= 2 and '_' not in v: u = u.replace(v.replace('.', '_'), '{version_}')
    return u

def update(base, v, urls):
    """[update] from Arch's .nvchecker.toml, else from the source's address."""
    import tomllib
    f = c.archfile(base, '.nvchecker.toml'); n = {}
    if f:
        try: n = next(iter(tomllib.load(open(f, 'rb')).values()), {})
        except (tomllib.TOMLDecodeError, AttributeError): n = {}
    odd = [f'{k} = {n[k]!r}' for k in ('include_regex', 'exclude_regex', 'use_latest_release', 'use_max_release') if n.get(k)]
    o = {}; s = n.get('source'); g = n.get('git', '')
    hub = re.match(r'https://github\.com/([^/]+/[^/]+?)(?:\.git)?/?$', g)
    lab = re.match(r'https://((?:gitlab\.[^/]+)|invent\.kde\.org|code\.videolan\.org)/(.+?)(?:\.git)?/?$', g)
    if s == 'github' and n.get('github'): o = dict(source='github', repo=n['github'])
    elif s == 'git' and hub: o = dict(source='github', repo=hub[1])
    elif s == 'git' and lab: o = dict(source='gitlab', host=lab[1], repo=lab[2])
    elif s == 'git' and g: o = dict(source='git', url=g)
    elif s == 'gitlab' and n.get('gitlab'): o = dict(source='gitlab', repo=n['gitlab']) | ({'host': n['host']} if n.get('host') else {})
    elif s == 'pypi': o = dict(source='pypi', package=n.get('pypi', base))
    elif s == 'cratesio': o = dict(source='crates', package=n.get('cratesio', base))
    elif s == 'regex' and n.get('url') and n.get('regex'): o = dict(source='regex', url=n['url'], regex=n['regex'])
    elif s == 'cpan' and n.get('cpan'): o = dict(source='regex', url=f"https://fastapi.metacpan.org/v1/release/{n['cpan']}", regex=r'"archive"\s*:\s*"%s-v?([\d.]+)\.t'%re.escape(n['cpan']).replace('\\-','-'))
    elif s == 'gems' and n.get('gems'): o = dict(source='regex', url=f"https://rubygems.org/api/v1/versions/{n['gems']}/latest.json", regex=r'"version"\s*:\s*"([\d.]+)"')
    for u in urls:
        if o: break
        m = re.match(r'https://github\.com/([^/]+/[^/]+)/', u)
        if m: o = dict(source='github', repo=m[1])
        m = re.match(r'https://files\.pythonhosted\.org/packages/source/./([^/]+)/', u)
        if m: o = dict(source='pypi', package=m[1])
        m = re.match(r'https://ftp\.gnu\.org/(?:pub/)?gnu/([^/]+)/', u)
        if m: o = dict(source='gnu-ftp', package=m[1])
        m = re.match(r'https://download\.gnome\.org/sources/([^/]+)/', u)
        if m: o = dict(source='gitlab', host='gitlab.gnome.org', repo=f'GNOME/{m[1]}', ignore=['alpha', 'beta', 'rc'])
    for u in urls:
        if o: break
        m = re.match(r'https://download\.kde\.org/stable/(frameworks|plasma)/(?!5\.\d+/)[\d.]+/([\w-]+?)-[\d.]+\.tar', u)
        if m: o = dict(source='gitlab', host='invent.kde.org', repo=f'{m[1]}/{m[2]}', prefix='v', ignore=['rc', 'beta']); break
        m = re.match(r'https://download\.kde\.org/stable/frameworks/5[\d.]*/(?:portingAids/)?([\w-]+?)-[\d.]+\.tar', u)
        if m: o = dict(source='git', url=f'https://invent.kde.org/frameworks/{m[1]}.git', prefix='v', ignore=['v6.', '5.24', '-rc', '-beta']); break
        if u.startswith('https://download.kde.org/stable/release-service/'): o = dict(source='regex', url='https://download.kde.org/stable/release-service/', regex=r'href="(\d\d\.\d\d\.\d)/"'); break
        m = re.match(r'https://download\.qt\.io/.*/submodules/(\w+)-everywhere', u)
        if m: o = dict(source='github', repo=f'qt/{m[1]}', prefix='v', ignore=['alpha', 'beta', 'rc']); break
    if o.get('source') in ('github', 'gitlab', 'git') and 'ignore' not in o:
        for k in ('prefix', 'from_pattern', 'to_pattern'):
            if n.get(k): o[k] = n[k]
        if 'prefix' not in o and 'from_pattern' not in o:
            for u in urls:
                m = re.search(r'/(?:download|archive|tags)/(?:refs/tags/)?([^/]*?)' + re.escape(v), u)
                if m and m[1]: o['prefix'] = m[1]; break
        if n.get('exclude_regex') and 'ignore' not in o:
            w = [x for x in re.split(r'[|()]', n['exclude_regex'].replace('.*', '')) if re.fullmatch(r'[\w.-]{2,}', x)]
            if w: o['ignore'] = w
    return o, odd

def functions(text, wanted):
    """The bodies of prepare, build and package*, as written."""
    out = []
    for m in re.finditer(r'^(?:function\s+)?([\w.+-]+)\s*\(\)\s*\{\n(.*?)^\}', text, re.S | re.M):
        if m[1] in ('prepare', 'build') or m[1].startswith('package') or (m[1].startswith('_') and m[1] != '_'): out.append((m[1], m[2]))
    return out

def rewrite(body, base, name, local, dirs=()):
    body = re.sub(r'(?ms)^\s*(?:pkgdesc|depends|optdepends|provides|conflicts|replaces|license|options|groups|install|backup|arch)\+?=(?:\([^)]*\)|[^\n(]*)$', '', body)
    b = re.sub(r'\$\{?pkgdir\}?', '$PKGDIR', body); b = re.sub(r'\$\{?srcdir\}?', '$SRCDIR', b)
    b = re.sub(r'\$\{pkgver\}|\$pkgver\b', '$VERSION', b); b = re.sub(r'\$\{pkg(?:name|base)\}|\$pkg(?:name|base)\b', name, b)
    for f in local: b = re.sub(r'''(?:"?\$SRCDIR"?/|(?:\.\./)+|(?<=[\s"'<]))''' + re.escape(f) + r'(?=["\s]|$)', f'$RECIPEDIR/{f}', b, flags=re.M)
    here = '(?:' + '|'.join([re.escape(x) for x in sorted({base, name, *dirs}, key=len, reverse=True)] + [r'[\w.+-]+-v?\$VERSION']) + ')'
    b = re.sub(r'(?m)^\s*(?:cd|pushd) ["\']?(?:\$SRCDIR/)?' + here + r'["\']?/?\s*(?:&&\s*)?$', '', b)
    b = re.sub(r'(?m)(\b(?:cd|pushd|-d|-C)|-S) ?["\']?(?:\$SRCDIR/)?' + here + r'/', r'\1 ', b)
    b = re.sub(r' -S ?["\']?(?:\$SRCDIR/)?' + here + r'["\']?(?=\s)', '', b)
    b = re.sub(r'\$SRCDIR/["\']?' + here + r'["\']?/', '', b)
    out = []
    for l in b.split('\n'):
        s = l.strip()
        if 'share/licenses' in s and s.startswith('install') and not s.endswith('\\'): continue
        if s.startswith('#') and ('http' not in s): continue
        if re.match(r'git (-C \S+ )?(cherry-pick|submodule|config|checkout)\b', s) and not s.endswith('\\'): continue
        if 'compileall' in s or ('libalpm' in s and not s.endswith('\\')): continue
        l = re.sub(r'^  ?(?=\S)', '', l.replace('\t', '  '))
        l = re.sub(r'\barch-meson (\S+) (\S+)', lambda m: 'meson setup ' + m[2] + ('' if 'VERSION' in m[1] or m[1].strip('"') in ('.', '..', base, name, *dirs) else ' ' + m[1]) + ' --prefix=/usr --buildtype=release --wrap-mode=nofallback --auto-features=enabled', l)
        l = re.sub(r'\bmeson compile -C (\S+)', r'ninja -C \1', l)
        l = re.sub(r'\bmeson install -C (\S+) --destdir[ =]"?\$PKGDIR"?', r'DESTDIR="$PKGDIR" ninja -C \1 install', l)
        l = re.sub(r'CMAKE_BUILD_TYPE=(?:None|RelWithDebInfo)|CMAKE_BUILD_TYPE=[\'"](?:None|Release)[\'"]', 'CMAKE_BUILD_TYPE=Release', l)
        if re.search(r'python3? -m build\b', l): l = 'pip3 wheel -w dist --no-cache-dir --no-build-isolation --no-deps "$PWD"'
        if re.search(r'python3? -m installer\b', l): l = f'pip3 install --root "$PKGDIR" --ignore-installed --no-index --no-deps --find-links dist {name}'
        out.append(l)
    return re.sub(r'\n{2,}', '\n', '\n'.join(out)).strip('\n')

def member(f, want):
    """The file with this name that's nearest the top of an archive."""
    try:
        with tarfile.open(f) as t:
            ms = [m for m in t if m.isfile() and m.name.rsplit('/', 1)[-1] == want]
            return t.extractfile(min(ms, key=lambda m: m.name.count('/'))).read() if ms else None
    except (tarfile.TarError, EOFError): return None

def draft(pkg, known):
    notes = []; note = notes.append
    base = c.db().get(pkg, {}).get('base', pkg); name = c.name(pkg, known) or pkg
    d = c.srcinfo(base)
    if not d: return name, ['no build files at Arch']
    if c.NEVER.match(pkg): return name, ['never: only makes sense on Arch, or needs 32-bit libraries']
    if name in known and not os.path.exists(f'{c.REPO}/{name}/.draft'): return name, [f'there is a recipe already: {name}']
    v = d['pkgver'][0]; pf = c.archfile(base, 'PKGBUILD'); text = open(pf, errors='replace').read() if pf else ''
    R = f'{c.REPO}/{name}'; S = f'{c.SRC}/{name}'; os.makedirs(R, exist_ok=True); os.makedirs(S, exist_ok=True); open(f'{R}/.draft', 'w').write('')
    srcs = d.get('source', []) + d.get('source_x86_64', [])
    algo = next((k for k in STRONG if k in d), next((k for k in SUMS if k in d), None))
    sums = (d.get(algo, []) + d.get(f'{algo}_x86_64', [])) if algo else []
    keep, sigs, local, patches, urls, hooks, gits = [], {}, [], [], [], [], []
    for i, s in enumerate(srcs):
        want = sums[i] if i < len(sums) else 'SKIP'; fn, u = s.split('::', 1) if '::' in s else (None, s)
        if '://' not in u and not u.startswith('git+'):
            o = c.archfile(base, u)
            if not o: note(f'missing at Arch: {u}'); continue
            if want != 'SKIP' and digest(o, SUMS[algo]) != want: note(f"CHECKSUM DIFFERS, left out: {u}"); continue
            b = os.path.basename(u)
            if b.endswith(('.sig', '.asc', '.install')): continue
            if b.endswith('.hook') or 'libalpm' in open(o, errors='replace').read(20000): hooks.append(b); continue
            if b.endswith(('.patch', '.diff')): os.makedirs(f'{R}/patches', exist_ok=True); patches.append(b); shutil.copy(o, f'{R}/patches/{len(patches):02}-{b}')
            else: local.append(b); shutil.copy(o, f'{R}/{b}')
            continue
        if re.match(r'(git|git\+https?)(://|\+)', u) or u.startswith('git+'):
            m = re.match(r'(?:git\+)?([^#?]+)(?:\?\w+)?(?:#(tag|commit|branch)=([^?]+))?(?:\?\w+)?$', u)
            g, kind, ref = m[1], m[2], m[3]; gits.append(g)
            if kind == 'commit' and not re.fullmatch(r'[0-9a-f]{40}', ref): kind = 'tag'
            if not ref: note(f'git source without a version (a submodule?): {g}'); continue
            a, rename = git_archive(g, ref)
            if not a: note(f'git source, find a release archive yourself: {g} {kind} {ref}'); continue
            f = rename or a.rsplit('/', 1)[1]; o = f'{S}/{f}'
            if not os.path.exists(o) and not c.curl(a, o, 900): note(f'DOWNLOAD FAILED: {a}'); continue
            if want == 'SKIP' or algo not in STRONG: why = 'Arch has no checksum for it'
            else:
                with tempfile.TemporaryDirectory(dir=c.WORK) as w: why = same_as_git(g, kind, ref, algo, want, o, w)
            note(f'{f}: ' + ('same files as Arch uses' if not why else 'NOT CONFIRMED: ' + why))
            keep.append((a, rename, o, None)); urls.append(a)
            try:
                if (sub := member(o, '.gitmodules')): note(f'{f} leaves out git submodules: ' + ' '.join(re.findall(r'url\s*=\s*(\S+)', sub.decode(errors='replace')))[:400])
            except OSError: pass
            continue
        if not u.startswith(('http://', 'https://', 'ftp://')): note(f'source of a kind pacdog has no support for: {s}'); continue
        f = fn or u.split('?')[0].rstrip('/').rsplit('/', 1)[1]
        if re.search(r'\.(sig|asc|sign)$', f): sigs[f] = u; continue
        o = f'{S}/{f}'
        if not os.path.exists(o) and not c.curl(u, o, 1800): note(f'DOWNLOAD FAILED: {u}'); continue
        if want == 'SKIP': note(f'{f}: NOT CONFIRMED: Arch has no checksum for it')
        elif digest(o, SUMS[algo]) != want: note(f"{f}: CHECKSUM DIFFERS from Arch's, don't use it without finding out why")
        elif algo not in STRONG: note(f'{f}: only an {algo[:-4]} checksum at Arch')
        keep.append((u, fn if fn and fn != u.rsplit('/', 1)[1] else None, o, want)); urls.append(u)
    # Commits Arch picks from the project's repo become patches
    prep = next((b for f, b in functions(text, ()) if f == 'prepare'), '')
    if 'cherry-pick' in prep and gits:
        u = re.sub(r'\.git/?$', '', gits[0]); whole = '\n'.join(l for l in text.split('\n') if not l.lstrip().startswith('#'))
        for h in dict.fromkeys(re.findall(r'\b[0-9a-f]{40}\b', re.sub(r'(?s)(sha|b2|md5)\w*sums(_\w+)?=\(.*?\)', '', whole))):
            if h in whole.split('source=(', 1)[-1].split(')', 1)[0]: continue
            a = f'{u}/commit/{h}.patch?full_index=1' if 'github.com' in u else f'{u}/-/commit/{h}.patch'; p = f'{S}/{h}.patch'
            if not os.path.exists(p) and not c.curl(a, p): note(f'commit not found: {a}'); continue
            os.makedirs(f'{R}/patches', exist_ok=True); patches.append(h); shutil.copy(p, f'{R}/patches/{len(patches):02}-{h[:10]}.patch')
        note('commits Arch picks are in patches/; remove the ones the release already has')
    if 'git revert' in prep: note('Arch reverts commits in prepare(), see its PKGBUILD')
    if hooks: note('pacman hooks left out: ' + ' '.join(hooks))
    # Signatures, with the keys Arch trusts
    keyfiles = []
    for k in d.get('validpgpkeys', []):
        k = k.upper().replace(' ', ''); kf = c.archfile(base, f'keys/pgp/{k}.asc')
        if kf: keyfiles.append((k, kf))
    signed, used = {}, set()
    for f, u in sigs.items():
        so = f'{S}/{f}'
        data = next((o for _, _, o, _ in keep if os.path.basename(o) == re.sub(r'\.(sig|asc|sign)$', '', f) or re.sub(r'\.(xz|gz|bz2|zst)$', '', os.path.basename(o)) == re.sub(r'\.(sig|asc|sign)$', '', f)), None)
        if not data or not (os.path.exists(so) or c.curl(u, so)): note(f'signature not used: {u}'); continue
        by = verify(data, so, [k for _, k in keyfiles])
        if by and any(by == k for k, _ in keyfiles): signed[data] = u; used.add(by)
        else: note(f'signature of {os.path.basename(data)} NOT CONFIRMED with the keys Arch lists')
    for k, kf in keyfiles:
        if k in used: os.makedirs(f'{R}/keys', exist_ok=True); shutil.copy(kf, f'{R}/keys/{k}.asc')
    # Dependencies
    def names(l): return sorted({n for n in (c.name(x, known) for x in l) if n and n != name})
    own = set(d['packages']); pk = [p for p in d['packages'].values()]
    deps = [x for x in d.get('depends', []) + [y for p in pk for y in p.get('depends', [])] if c.bare(x) not in own]
    deps, mk = names(deps), [x for x in names(d.get('makedepends', [])) if x != 'git']
    mk = [x for x in mk if x not in deps]
    opt = [x.split(':')[0] for x in d.get('optdepends', []) + [y for p in pk for y in p.get('optdepends', [])]]
    if opt: note('optional at Arch: ' + ' '.join(dict.fromkeys(opt))[:300])
    if len(own) > 1: note('Arch splits this into: ' + ' '.join(own)[:300])
    # The recipe
    lic = [x for x in d.get('license', ['?'])]; first = next((o for _, _, o, _ in keep), None); extra = []
    for f, key in (('Cargo.lock', 'crates'), ('go.sum', 'modules')):
        b = member(first, f) if first else None
        if not b or (f == 'go.sum' and not re.search(r'\bgo\b', ' '.join(d.get('makedepends', [])))) or (f == 'Cargo.lock' and not re.search(r'cargo|rust', ' '.join(d.get('makedepends', [])))): continue
        if f == 'Cargo.lock': open(f'{R}/Cargo.lock', 'wb').write(b); extra.append('crates = "Cargo.lock"')
        else:
            p = f'{S}/go.sum'; open(p, 'wb').write(b); r = subprocess.run([c.BUMP, '--go-modules', p], capture_output=True, text=True)
            if r.returncode: note('go modules failed: ' + r.stderr.strip()[-200:])
            else: open(f'{R}/go.modules', 'w').write(r.stdout); extra.append('modules = "go.modules"')
    if re.search(r'\b(npm|yarn|pnpm|mvn|gradle|nuget|dotnet|composer|bundle install)\b', text): note('uses a package manager that downloads things, which the build sandbox has no network for')
    rows = [('name', json.dumps(name)), ('version', json.dumps(v)), ('release', '1'), ('summary', json.dumps(d.get('pkgdesc', [pk[0].get('pkgdesc', [''])[0] if pk else ''])[0], ensure_ascii=False)), ('url', json.dumps(d.get('url', [''])[0])), ('license', json.dumps(lic)), ('deps', json.dumps(deps))]
    if mk: rows.append(('makedeps', json.dumps(mk)))
    bk = sorted({b for x in [d] + pk for b in x.get('backup', [])})
    if bk: rows.append(('backup', json.dumps(bk)))
    rows += [tuple(e.split(' = ')) for e in extra]
    w = max(len(k) for k, _ in rows); t = [f'{k:<{w}} = {x}' for k, x in rows]
    for u, rn, o, _ in keep:
        t += ['', '[[source]]', f'url    = {json.dumps(template(u, v))}'] + ([f'name   = {json.dumps(template(rn, v))}'] if rn else []) + [f'sha256 = "{digest(o, hashlib.sha256)}"']
        if o in signed: t.append(f'sig    = {json.dumps(template(signed[o], v))}')
        if not re.search(r'\.(tar(\.\w+)?|tgz|tbz2?|txz|zip|crate|gem)$', o) or re.search(r'\.(patch|diff)$', o): t.append('extract = false')
        if o.endswith('.gem'): t.append('extract = false') if t[-1] != 'extract = false' else None
    up, odd = update(base, v, urls)
    if odd: note("Arch's version check also has: " + ', '.join(odd))
    if up:
        w = max(len(k) for k in up); q = lambda x: f"'{x}'" if isinstance(x, str) and '\\' in x and "'" not in x else json.dumps(x)
        t += ['', '[update]'] + [f'{k:<{w}} = {q(x)}' for k, x in up.items()]
    else: note('no [update] found, write one')
    open(f'{R}/pkg.toml', 'w').write('\n'.join(t) + '\n')
    b = ['#!/bin/bash', '# DRAFT: read, fix and remove this line.']
    if patches: b += ['for patch in "$RECIPEDIR"/patches/*; do', '    patch -Np1 -i "$patch"', 'done']
    top = re.sub(r'(?ms)^(?:function\s+)?[\w.+-]+\s*\(\)\s*\{\n.*?^\}', '', text)
    used_vars = [m for m in re.findall(r'(?m)^(_\w+)=[^(\n]*$', top) if re.search(r'\$\{?' + m + r'\b', text)]
    for m in used_vars: b.append(rewrite(re.search(rf'(?m)^{m}=.*$', top)[0], base, name, []))
    for fn, body in functions(text, own): b += [f'#--- {fn}', rewrite(body, base, name, local, {re.sub(r'(-v?[\d.]+)?\.(tar\.\w+|tgz|zip)$', '', os.path.basename(o)) for _, _, o, _ in keep} | {re.sub(r'\.(tar\.\w+|tgz|zip)$', '', os.path.basename(o)) for _, _, o, _ in keep})]
    open(f'{R}/build', 'w').write('\n'.join(b) + '\n'); os.chmod(f'{R}/build', 0o755)
    lost = [x for x in deps + mk if x not in known]
    if lost: note('no recipe yet for: ' + ' '.join(lost))
    return name, notes

if __name__ == '__main__':
    known = c.have(); ns = [a for a in sys.argv[1:] if a[0] != '-']
    def one(p):
        try: return draft(p, known)
        except Exception as e: return p, [f'DRAFT FAILED: {type(e).__name__}: {e}']
    with cf.ThreadPoolExecutor(4) as ex:
        for n, notes in ex.map(one, ns):
            print(f'## {n}'); [print('-', x) for x in notes]
