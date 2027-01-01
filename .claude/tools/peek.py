#!/usr/bin/env python3
"""peek.py RECIPE             : the top of each source archive, and the options and optional libraries of its build system
   peek.py RECIPE FILE        : prints a file from the sources (the path without the top folder)
   peek.py RECIPE -g REGEX    : searches the files of the build system and the documentation at the top
Reads archives without unpacking them, and never runs anything from them."""
import sys, os, re, tarfile, zipfile
import common as c
BUILD = re.compile(r'(^|/)(meson\.options|meson_options\.txt|meson\.build|CMakeLists\.txt|configure(\.ac|\.in)?|[\w.-]+\.(cmake|m4)|Makefile(\.\w+)?|makefile|GNUmakefile|setup\.(py|cfg)|pyproject\.toml|Cargo\.toml|build\.rs|wscript(_\w+)?)$')
TOP = re.compile(r'^(README|INSTALL|BUILD|HACKING)[\w.]*$', re.I)
def archives(name):
    d = f'{c.SRC}/{name}'
    return sorted(f'{d}/{f}' for f in (os.listdir(d) if os.path.isdir(d) else []) if re.search(r'\.(tar(\.\w+)?|tgz|tbz2?|txz|zip|crate)$', f) and not f.endswith(('.asc', '.sig', '.sign')))
def walk(f, want):
    """(path without the top folder, text) of the files that are wanted."""
    try:
        if f.endswith('.zip'):
            with zipfile.ZipFile(f) as z:
                for n in z.namelist():
                    p = n.split('/', 1)[-1]
                    if not n.endswith('/') and (want(p) or want(n)): yield p, z.read(n).decode(errors='replace')
        else:
            with tarfile.open(f) as t:
                for m in t:
                    p = m.name.removeprefix('./').split('/', 1)[-1]
                    if m.isfile() and want(p): yield p, t.extractfile(m).read().decode(errors='replace')
    except (tarfile.TarError, zipfile.BadZipFile, EOFError, OSError) as e: print(f'{os.path.basename(f)}: cannot be read: {e}')
def listing(f):
    try:
        names = zipfile.ZipFile(f).namelist() if f.endswith('.zip') else [m.name + ('/' if m.isdir() else '') for m in tarfile.open(f)]
    except (tarfile.TarError, zipfile.BadZipFile, EOFError, OSError): return []
    return sorted({re.sub(r'^([^/]+/[^/]+).*', r'\1', n.removeprefix('./')) for n in names})
def meson_options(t): return [(m[1], m[2]) for m in re.finditer(r"option\s*\(\s*'([^']+)'(.*?)\)\s*(?=\n|$)", t, re.S)]
def value(body):
    m = re.search(r"value\s*:\s*('[^']*'|\[[^\]]*\]|\w+)", body); return m[1].strip("'") if m else ('auto' if 'feature' in body else '')
if __name__ == '__main__':
    if len(sys.argv) < 2: sys.exit(__doc__)
    name, *a = sys.argv[1:]
    for f in archives(name):
        if a and a[0] == '-g':
            r = re.compile(a[1]); n = 0
            for p, t in walk(f, lambda p: BUILD.search(p) and not p.endswith('/configure') or TOP.match(p)):
                for i, l in enumerate(t.splitlines(), 1):
                    if r.search(l): print(f'{p}:{i}: {l.strip()[:200]}'); n += 1
                    if n > 80: sys.exit('... more')
        elif a:
            for p, t in walk(f, lambda p: p == a[0]): print('\n'.join(x[:300] for x in t.splitlines()[:int(a[1]) if len(a) > 1 else 300]))
        else:
            l = listing(f); print(f'# {os.path.basename(f)}: top folder {l[0].split("/")[0] if l else "?"}\n{" ".join(x.split("/", 1)[-1] for x in l)[:900]}')
            opts, found, top = [], set(), []
            for p, t in walk(f, lambda p: p in ('meson.options', 'meson_options.txt', 'configure.ac', 'configure.in', 'pyproject.toml') or p.endswith(('CMakeLists.txt', '.cmake')) and p.count('/') < 3):
                if 'meson' in p: opts += [f'{k}={value(b)}' for k, b in meson_options(t)]
                elif p.startswith('configure'): opts += sorted({('--enable-' if x == 'ENABLE' else '--with-') + k for x, k in re.findall(r'AC_ARG_(ENABLE|WITH)\s*\(\s*\[?([\w-]+)', t)}); found |= set(re.findall(r'PKG_CHECK_(?:MODULES|EXISTS)\s*\(\s*\[?[\w-]*\]?\s*,?\s*\[?([^\],)]{2,60})', t))
                elif p == 'pyproject.toml': top.append(re.sub(r'\n(?!\[build-system|requires|build-backend|\s|\]).*', '', t[t.find('[build-system]'):][:400]))
                else:
                    opts += [f'{m[1]}={m[2]}' for m in re.finditer(r'(?mi)^\s*(?:cmake_dependent_)?option\s*\(\s*(\w+)\s+"[^"]*"\s+(\w+)', t)]
                    found |= {m[1] for m in re.finditer(r'(?i)(?:find_package|pkg_(?:check|search)_modules?)\s*\(\s*(\w+)([^)]*)\)', t) if 'REQUIRED' not in m[2]}
            if top: print('build-system:', ' '.join(top[0].split())[:400])
            if opts: print('options:', ' '.join(dict.fromkeys(opts))[:2500])
            if found: print('looks for, without insisting:', ' '.join(sorted(x.strip() for x in found))[:900])
