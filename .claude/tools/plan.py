#!/usr/bin/env python3
"""plan.py add GROUP ARCH-PACKAGE... : puts packages without a recipe, and everything they need to run, in batches, dependencies first
   plan.py world GROUP [REPO...]  : the same for all of Arch's repos, the most needed packages first
   plan.py popular GROUP [PERCENT] : the same for what at least PERCENT of Arch's users have installed, the most popular first
   plan.py build GROUP             : what the recipes here need for building and has no recipe yet
   plan.py next [N]              : hands out the next N batches
   plan.py status"""
import sys, os, json, collections
import common as c
Q = f'{c.WORK}/queue.json'
def load(): return json.load(open(Q)) if os.path.exists(Q) else {'batches': [], 'next': 0}
def save(q): json.dump(q, open(Q + '.tmp', 'w'), indent=0); os.replace(Q + '.tmp', Q)
def needs(base, members, known, build=False):
    out = set()
    for p in members[base]:
        for x in c.db()[p]['dep'] + (c.db()[p]['mk'] if build else []):
            y = c.provider(x)
            if y in c.db() and c.name(y, known) not in known and c.name(y, known) != '' and not c.NEVER.match(y): out.add(c.db()[y]['base'])
    return out - {base}
def order(targets, members, known, done):
    """Depth first, so that dependencies come before what needs them."""
    out = []; state = {}
    for t in targets:
        stack = [(t, iter(sorted(needs(t, members, known))))] if t not in state and t not in done else []
        if stack: state[t] = 1
        while stack:
            b, it = stack[-1]
            for n in it:
                if n not in state and n not in done: state[n] = 1; stack.append((n, iter(sorted(needs(n, members, known))))); break
            else: stack.pop(); out.append(b)
    return out
def kind(b):
    for p in ('python-', 'perl-', 'ruby-', 'haskell-', 'r-', 'qt5-', 'qt6-', 'xorg-', 'ttf-', 'otf-', 'texlive-', 'gst-', 'deepin-', 'gnome-', 'plasma-', 'vulkan-'):
        if b.startswith(p): return p
    u = c.db()[b]['url'] if b in c.db() else ''
    return 'kde' if 'kde.org' in u else 'gnome' if 'gnome.org' in u else ''
def batches(bases, size=10):
    """Keeps the order roughly, but puts packages of a kind together: an agent learns as it goes."""
    out = []; window = 60
    for i in range(0, len(bases), window):
        g = collections.defaultdict(list)
        for b in bases[i:i + window]: g[kind(b)].append(b)
        rest = []
        for k, l in g.items():
            full = len(l) // size * size; out += [l[j:j + size] for j in range(0, full, size)]; rest += l[full:]
        out += [rest[j:j + size] for j in range(0, len(rest), size)]
    return out
if __name__ == '__main__':
    a = sys.argv[1:] or ['status']; q = load(); known = c.have(); d = c.db()
    members = collections.defaultdict(list)
    for p, x in d.items(): members[x['base']].append(p)
    done = {b for x in q['batches'] for b in x['bases']}
    ok = lambda p: not c.NEVER.match(p) and d[p]['repo'] != 'multilib' and c.name(p, known) not in known and c.name(p, known) != ''
    if a[0] == 'add':
        t = list(dict.fromkeys(d[p]['base'] for p in a[2:] if p in d and ok(p))); o = order(t, members, known, done)
        print(len(t), 'asked for,', len(o), 'to write')
        if '--print' not in a: q['batches'] += [{'group': a[1], 'bases': b} for b in batches(o)]; save(q)
    elif a[0] == 'world':
        n = collections.Counter(c.provider(x) for p in d.values() for x in p['dep'] + p['mk'])
        t = sorted({d[p]['base'] for p in d if ok(p) and (len(a) < 3 or d[p]['repo'] in a[2:])}, key=lambda b: (-sum(n[m] for m in members[b]), b)); o = order(t, members, known, done)
        print(len(t), 'without a recipe,', len(o), 'to write'); q['batches'] += [{'group': a[1], 'bases': b} for b in batches(o)]; save(q)
    elif a[0] == 'popular':
        import urllib.request
        u = 'https://pkgstats.archlinux.de/api/packages?limit=10000'; least = float(a[2]) if len(a) > 2 else 1
        r = json.load(urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': 'curl/8'}), timeout=60))
        pop = {x['name']: x['popularity'] for x in r['packagePopularities']}; best = {b: max(pop.get(m, 0) for m in ms) for b, ms in members.items()}
        # Haskell programs bring hundreds of small libraries with them, so they wait.
        hs = lambda b: b.startswith('haskell-') or b == 'ghc' or any(x.startswith(('haskell-', 'ghc')) for m in members[b] for x in d[m]['dep'])
        t = sorted({d[p]['base'] for p in d if ok(p)}, key=lambda b: (-best[b], b)); t = [b for b in t if best[b] >= least and not hs(b) and not c.NEVER.match(b)]; o = [b for b in order(t, members, known, done) if not c.NEVER.match(b)]
        print(len(t), 'without a recipe,', len(o), 'to write'); q['batches'] += [{'group': a[1], 'bases': b} for b in batches(o)]; save(q)
    elif a[0] == 'build':
        rev = {}
        for p in d: rev.setdefault(c.name(p, known), d[p]['base'])
        want = {x for r in known for x in c.toml(r).get('makedeps', []) + c.toml(r).get('deps', []) if x not in known}
        for x in sorted(want - rev.keys()): print('unknown name:', x)
        o = order(sorted({rev[x] for x in want if x in rev}), members, known, done); print(len(o), 'to write'); q['batches'] += [{'group': a[1], 'bases': b} for b in batches(o)]; save(q)
    elif a[0] == 'next':
        for _ in range(int(a[1]) if len(a) > 1 else 1):
            if q['next'] >= len(q['batches']): print('nothing left'); break
            b = q['batches'][q['next']]; q['next'] += 1; print(f"batch {q['next']} ({b['group']}): {' '.join(b['bases'])}")
        save(q)
    else: print(f"{q['next']} of {len(q['batches'])} batches handed out;", sum(len(b['bases']) for b in q['batches'][q['next']:]), 'packages left')
