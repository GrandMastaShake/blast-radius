#!/usr/bin/env python3
"""Blast Radius: a one-shot ripple walk from an issue text to the files a fix will touch.

Pure Python 3.10+, standard library only, so it can ship as a skill script.

    python -I blast_radius.py --repo /workspace --issue issue.txt [--top 8] [--json]
                              [--no-twin] [--no-docs] [--no-async] [--no-calls]

Steps (see PAPER.md section 3):
  1. seeds   names the issue mentions, resolved against graph nodes and files
  2. ripple  up to two hops over edges built from the checkout with `ast`:
             defined-in, called-by, calls, imported-by, docs-example-used-by-tests, twin-of
  3. rank    score by seed strength x edge weight x hop decay, fold symbols to files
  4. output  at most --top lines, each a file and a one-line reason

Nothing here executes repository code; files are only parsed with `ast`.
"""
from __future__ import annotations

import argparse
import ast
import json
import math
import os
import re
import sys
import time
from collections import defaultdict
from dataclasses import dataclass, field

SKIP_DIRS = {".git", "__pycache__", ".venv", "venv", "node_modules", "build", "dist", ".tox", ".mypy_cache", "site"}
MAX_FILE_BYTES = 1_500_000

# Edge weights (reasons). Tuned by hand; the ablations in bench.py switch kinds off, not weights.
W_DEFINED_IN = 1.00
W_PATH = 1.00
W_TWIN = 0.90
W_DOCS_TESTED = 0.85
W_DOCS_UNTESTED = 0.45
W_LITERAL = 0.80
W_CALLED_BY = 0.55
W_IMPORTED_BY = 0.35
W_CALLS = 0.30
HOP2_DECAY = 0.5
MAX_FANOUT = 15  # callers / importers considered per node before ambiguity damping

STOPWORDS = set("""
the a an and or of to in on for with is are was were be been it this that these those as at by from
if then else when while not no yes but so than too very can could should would will may might must
do does did done have has had having get got set use used using make made new old also into out
error issue bug fix fixed fixes expected actual behaviour behavior currently current version python
file files line lines code test tests like just only some any all none true false return returns
raise raised raises self cls def class import type types value values none null add added adds
remove removed removes change changed changes update updated updates support supported work works
working example examples case cases way call called calls default object objects method methods
function functions module modules package packages param params argument arguments option options
""".split())

CAMEL_RE = re.compile(r"\b([A-Z][a-z0-9]+(?:[A-Z][a-z0-9]+)+)\b")
SNAKE_RE = re.compile(r"\b([a-z_][a-z0-9]*_[a-z0-9_]+)\b")
DOTTED_RE = re.compile(r"\b([A-Za-z_][\w]*(?:\.[A-Za-z_][\w]*)+)\b")
BACKTICK_RE = re.compile(r"`([^`\n]{2,120})`")
PATH_RE = re.compile(r"\b((?:[\w.-]+/)+[\w.-]+\.py)\b")
BARE_PY_RE = re.compile(r"(?<![\w/])([\w-]+\.py)\b")
W_IMPORTS = 0.20
MAX_DOCS_FANOUT = 6   # a name used by more docs examples than this is a library staple, not a ripple
QUOTED_RE = re.compile(r"(?<![\w])[\"']([^\"'\n]{8,120})[\"'](?![\w])")
IDENT_RE = re.compile(r"[A-Za-z_][\w]*")


@dataclass
class Symbol:
    qual: str          # module.Class.method
    name: str          # method
    kind: str          # function | class | method
    file: str          # repo-relative posix path
    lineno: int
    is_async: bool
    skeleton: str      # name(arg,arg) with async/await stripped
    calls: set = field(default_factory=set)   # short names this body calls


@dataclass
class FileNode:
    path: str
    module: str
    is_test: bool
    is_docs: bool
    symbols: list = field(default_factory=list)       # quals
    imports: set = field(default_factory=set)         # module names imported
    imported_names: set = field(default_factory=set)  # short names imported (from X import Y)
    used_names: set = field(default_factory=set)      # Name / Attribute attrs referenced anywhere


class CodeGraph:
    def __init__(self, root: str, include_async: bool = True):
        self.root = os.path.abspath(root)
        self.include_async = include_async
        self.files: dict[str, FileNode] = {}
        self.symbols: dict[str, Symbol] = {}
        self.by_name: dict[str, set[str]] = defaultdict(set)      # short name -> quals
        self.by_name_ci: dict[str, set[str]] = defaultdict(set)   # lowercase short name -> quals
        self.module_to_file: dict[str, str] = {}
        self.callers: dict[str, set[str]] = defaultdict(set)      # short name -> quals that call it
        self.importers: dict[str, set[str]] = defaultdict(set)    # module -> files importing it
        self.name_importers: dict[str, set[str]] = defaultdict(set)  # short name -> files importing that name
        self.docs_tested_by: dict[str, set[str]] = defaultdict(set)  # docs file -> test files importing it
        self.twin_of: dict[str, str] = {}                         # file -> twin file
        self.text: dict[str, bytes] = {}                          # file -> source bytes (literal search)
        self.stem_to_files: dict[str, list] = defaultdict(list)   # basename stem -> files
        self.n_async_dropped = 0
        self.build_seconds = 0.0

    # ----- building -------------------------------------------------------------------------
    def build(self):
        t0 = time.perf_counter()
        for path in self._iter_py():
            self._parse_file(path)
        self._link_twins()
        self._link_docs_tests()
        self.build_seconds = time.perf_counter() - t0
        return self

    def _iter_py(self):
        for dirpath, dirnames, filenames in os.walk(self.root):
            dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS and not d.startswith("."))
            for fn in sorted(filenames):
                if fn.endswith(".py"):
                    full = os.path.join(dirpath, fn)
                    try:
                        if os.path.getsize(full) <= MAX_FILE_BYTES:
                            yield full
                    except OSError:
                        pass

    @staticmethod
    def module_name(rel: str) -> str:
        parts = rel[:-3].split("/")
        if parts and parts[0] == "src":
            parts = parts[1:]
        if parts and parts[-1] == "__init__":
            parts = parts[:-1]
        return ".".join(parts)

    def _parse_file(self, full: str):
        rel = os.path.relpath(full, self.root).replace(os.sep, "/")
        try:
            with open(full, "rb") as fh:
                src = fh.read()
            tree = ast.parse(src, filename=rel)
        except (SyntaxError, ValueError, OSError):
            return
        self.text[rel] = src
        mod = self.module_name(rel)
        parts = rel.split("/")
        is_test = any(p in ("tests", "test") for p in parts[:-1]) or parts[-1].startswith("test_") or parts[-1].endswith("_test.py")
        is_docs = parts[0] in ("docs_src", "docs", "examples", "example")
        node = FileNode(rel, mod, is_test, is_docs)
        self.files[rel] = node
        self.module_to_file.setdefault(mod, rel)
        if not is_test and not is_docs and parts[-1] != "__init__.py":
            self.stem_to_files[parts[-1][:-3].lstrip("_").lower()].append(rel)

        for n in ast.walk(tree):
            if isinstance(n, ast.Import):
                for a in n.names:
                    node.imports.add(a.name)
            elif isinstance(n, ast.ImportFrom):
                base = n.module or ""
                if n.level:
                    pkg = mod.split(".")
                    pkg = pkg[: len(pkg) - n.level + (0 if rel.endswith("__init__.py") else 0)]
                    base = ".".join([*pkg[: max(0, len(mod.split(".")) - n.level)], base]).strip(".")
                if base:
                    node.imports.add(base)
                for a in n.names:
                    node.imported_names.add(a.name)
                    if base:
                        node.imports.add(base + "." + a.name)
            elif isinstance(n, ast.Name):
                node.used_names.add(n.id)
            elif isinstance(n, ast.Attribute):
                node.used_names.add(n.attr)

        self._collect_symbols(tree, mod, rel, node, prefix=mod)

    def _collect_symbols(self, tree, mod, rel, node: FileNode, prefix: str):
        for child in ast.iter_child_nodes(tree):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                self._add_symbol(child, rel, node, prefix, kind="function")
            elif isinstance(child, ast.ClassDef):
                qual = f"{prefix}.{child.name}"
                self._register(Symbol(qual, child.name, "class", rel, child.lineno, False, f"class {child.name}"), node)
                for sub in ast.iter_child_nodes(child):
                    if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        self._add_symbol(sub, rel, node, qual, kind="method")
                    elif isinstance(sub, ast.ClassDef):
                        self._collect_symbols(ast.Module(body=[sub], type_ignores=[]), mod, rel, node, prefix=qual)

    def _add_symbol(self, fn, rel, node, prefix, kind):
        is_async = isinstance(fn, ast.AsyncFunctionDef)
        if is_async and not self.include_async:
            self.n_async_dropped += 1
            return
        args = [a.arg for a in fn.args.posonlyargs + fn.args.args + fn.args.kwonlyargs]
        if fn.args.vararg:
            args.append("*" + fn.args.vararg.arg)
        if fn.args.kwarg:
            args.append("**" + fn.args.kwarg.arg)
        skeleton = f"{fn.name}({','.join(args)})"
        sym = Symbol(f"{prefix}.{fn.name}", fn.name, kind, rel, fn.lineno, is_async, skeleton)
        for n in ast.walk(fn):
            if isinstance(n, ast.Call):
                f = n.func
                if isinstance(f, ast.Name):
                    sym.calls.add(f.id)
                elif isinstance(f, ast.Attribute):
                    sym.calls.add(f.attr)
        self._register(sym, node)

    def _register(self, sym: Symbol, node: FileNode):
        self.symbols[sym.qual] = sym
        self.by_name[sym.name].add(sym.qual)
        self.by_name_ci[sym.name.lower()].add(sym.qual)
        node.symbols.append(sym.qual)
        for c in sym.calls:
            self.callers[c].add(sym.qual)

    def _link_twins(self):
        """Parallel package roots: two top-level package dirs sharing >= 3 identical sub-paths."""
        by_root: dict[str, dict[str, str]] = defaultdict(dict)  # root -> subpath -> file
        for rel in self.files:
            parts = rel.split("/")
            if parts[0] == "src" and len(parts) > 2:
                root, sub = "src/" + parts[1], "/".join(parts[2:])
            elif len(parts) > 1:
                root, sub = parts[0], "/".join(parts[1:])
            else:
                continue
            if self.files[rel].is_test or self.files[rel].is_docs:
                continue
            by_root[root][sub] = rel
        roots = sorted(by_root)
        for i, a in enumerate(roots):
            for b in roots[i + 1:]:
                shared = set(by_root[a]) & set(by_root[b])
                shared.discard("__init__.py")
                if len(shared) >= 3 and _looks_like_twin_names(a, b):
                    for sub in shared:
                        fa, fb = by_root[a][sub], by_root[b][sub]
                        self.twin_of[fa] = fb
                        self.twin_of[fb] = fa

    def _link_docs_tests(self):
        for rel, node in self.files.items():
            for mod in node.imports:
                target = self.module_to_file.get(mod) or self.module_to_file.get(mod.rsplit(".", 1)[0])
                if target is None:
                    continue
                self.importers[target].add(rel)
                if node.is_test and self.files[target].is_docs:
                    self.docs_tested_by[target].add(rel)
            for nm in node.imported_names:
                self.name_importers[nm].add(rel)

    # ----- seeds --------------------------------------------------------------------------------
    @staticmethod
    def clean_issue(issue: str) -> str:
        """Drop PR-template noise: HTML comments, URLs, checklists, emoji, markdown table pipes."""
        issue = re.sub(r"<!--.*?-->", " ", issue, flags=re.S)
        issue = re.sub(r"https?://\S+", " ", issue)
        issue = re.sub(r"^\s*-\s*\[[ x]\].*$", " ", issue, flags=re.M)
        issue = re.sub(r"[^\x00-\x7F]+", " ", issue)
        return issue

    def find_seeds(self, issue: str, max_seeds: int = 40):
        """Return list of (kind, strength, target, label). target is ('sym', qual) or ('file', path)."""
        issue = self.clean_issue(issue)
        title = issue.strip().split("\n", 1)[0]
        title_words = {w.lower() for w in IDENT_RE.findall(title)}
        seeds = []
        seen = set()

        def add(kind, strength, target, label):
            key = (target, label)
            if key in seen:
                return
            seen.add(key)
            if label.lower() in title_words or label.lower().split(".")[-1] in title_words:
                strength = min(1.0, strength * 1.3)   # the title names the thing the fix is about
            seeds.append((kind, strength, target, label))

        # explicit file paths, then bare file names (`_types.py`) that match few basenames
        for m in PATH_RE.finditer(issue):
            p = m.group(1).lstrip("./")
            hits = [f for f in self.files if f == p or f.endswith("/" + p)]
            for f in hits[:3]:
                add("path", W_PATH, ("file", f), p)
        for m in BARE_PY_RE.finditer(issue):
            base = m.group(1)
            hits = [f for f, n in self.files.items() if f.rsplit("/", 1)[-1] == base and not n.is_test]
            if 1 <= len(hits) <= 3:
                for f in hits:
                    add("path", W_PATH * 0.9 / math.sqrt(len(hits)), ("file", f), base)
        # dotted module paths (fastapi.responses) resolve to files
        for d in DOTTED_RE.findall(issue):
            f = self.resolve_module(d)
            if f and not f.endswith("__init__.py"):
                add("path", W_PATH * 0.9, ("file", f), d)

        # backticked code, dotted paths, CamelCase, snake_case
        candidates = []
        for m in BACKTICK_RE.finditer(issue):
            frag = m.group(1)
            for d in DOTTED_RE.findall(frag):
                candidates.append((1.0, d))
            for ident in IDENT_RE.findall(frag):
                if len(ident) >= 3 and ident.lower() not in STOPWORDS:
                    candidates.append((0.95, ident))
        for d in DOTTED_RE.findall(issue):
            if not d.replace(".", "").isdigit() and not d.endswith((".py", ".com", ".org", ".io", ".txt")):
                candidates.append((0.9, d))
        for c in CAMEL_RE.findall(issue):
            candidates.append((0.8, c))
        for s in SNAKE_RE.findall(issue):
            if s.lower() not in STOPWORDS and len(s) >= 5:
                candidates.append((0.65, s))

        # plain words that are symbol names or file stems ("proxy isatty", "empty live", "handle broken pipe")
        plain_seen = set()
        for word in IDENT_RE.findall(issue):
            wl = word.lower()
            if len(word) < 4 or wl in STOPWORDS or wl in plain_seen or wl in self.top_packages:
                continue
            plain_seen.add(wl)
            if word in self.by_name:
                candidates.append((0.7, word))
            elif wl in self.by_name_ci:
                candidates.append((0.5, word))
            files = self.stem_to_files.get(wl, [])
            if 1 <= len(files) <= 3:
                for f in files:
                    add("path", 0.6 / math.sqrt(len(files)), ("file", f), word)
            elif len(wl) >= 5:
                partial = [f for stem, fs in self.stem_to_files.items() if wl in stem for f in fs]
                if 1 <= len(partial) <= 3:
                    for f in partial:
                        add("path", 0.4 / math.sqrt(len(partial)), ("file", f), word)

        for strength, cand in candidates:
            if cand.lower() in self.top_packages or cand.lower() in STOPWORDS:
                continue
            for qual, how, fac in self.resolve(cand):
                s = strength * {"exact": 1.0, "name": 0.95, "suffix": 0.9, "ci": 0.7, "substring": 0.4}[how] * fac
                add("name", s, ("sym", qual), cand)

        # quoted messages -> files holding that literal (bounded)
        n_lit = 0
        for m in QUOTED_RE.finditer(issue):
            lit = m.group(1).strip()
            if len(lit) < 8 or lit.lower() in STOPWORDS or n_lit >= 6:
                continue
            n_lit += 1
            for f in self._files_with_literal(lit)[:4]:
                add("literal", W_LITERAL, ("file", f), lit[:40])

        seeds.sort(key=lambda s: -s[1])
        return seeds[:max_seeds]

    def resolve_module(self, cand: str):
        """A dotted path that names a module (fastapi.responses) resolves to its file."""
        if cand in self.module_to_file:
            return self.module_to_file[cand]
        for mod, f in self.module_to_file.items():
            if mod.endswith("." + cand) and cand.count(".") >= 1:
                return f
        return None

    def resolve(self, cand: str):
        """Resolve a candidate name to (qual, how, factor). factor < 1 when the name is ambiguous."""
        def spread(quals, how):
            quals = sorted(q for q in quals if not self.files[self.symbols[q].file].is_test)
            if not quals:
                return []
            fac = 1.0 / math.sqrt(len(quals)) if len(quals) > 1 else 1.0
            return [(q, how, fac) for q in quals[:12]]

        if cand in self.symbols:
            return [(cand, "exact", 1.0)]
        if "." in cand:
            tail = cand.split(".")
            hits = [q for q in self.symbols if q.endswith("." + cand) or q.endswith("." + ".".join(tail[-2:]))]
            if hits:
                return spread(hits, "suffix")
            cand = tail[-1]
        if cand in self.by_name:
            return spread(self.by_name[cand], "exact" if len(self.by_name[cand]) == 1 else "name")
        if cand.lower() in self.by_name_ci and cand.lower() not in self.top_packages:
            return spread(self.by_name_ci[cand.lower()], "ci")
        if len(cand) >= 7 and cand.lower() not in self.top_packages:
            low = cand.lower()
            hits = [q for n, qs in self.by_name_ci.items() if low in n for q in qs]
            return spread(hits, "substring")[:6]
        return []

    @property
    def top_packages(self):
        if not hasattr(self, "_top"):
            self._top = {m.split(".")[0].lower() for m in self.module_to_file}
        return self._top

    def _files_with_literal(self, lit: str):
        needle = lit.encode("utf8", "ignore")
        return [rel for rel, src in self.text.items() if needle in src and not self.files[rel].is_test]

    # ----- ripple -------------------------------------------------------------------------------
    def ripple(self, seeds, use_twin=True, use_docs=True, use_calls=True, hops=2):
        """Return dict file -> (score, [reasons])."""
        # credits[file][(edge kind, source)] = best score for that edge; a file's score is its best
        # edge plus a fraction of the rest, so ten weak import edges cannot outrank one named file.
        credits: dict[str, dict] = defaultdict(dict)
        file_reasons: dict[str, dict] = defaultdict(dict)

        def credit(f, score, reason, kind, src):
            key = (kind, src)
            if score > credits[f].get(key, 0.0):
                credits[f][key] = score
                file_reasons[f][key] = reason

        frontier = []  # (target, strength, reason_chain)
        for kind, strength, target, label in seeds:
            if target[0] == "sym":
                sym = self.symbols[target[1]]
                credit(sym.file, strength * W_DEFINED_IN, f"defines {sym.qual} (issue names `{label}`)", "seed", label)
                frontier.append((("sym", sym.qual), strength, f"{sym.name}"))
            else:
                credit(target[1], strength, f"issue names this file" if kind == "path" else f"holds the message \"{label}\"", "seed", label)
                frontier.append((("file", target[1]), strength, os.path.basename(target[1])))

        for hop in range(1, hops + 1):
            decay = HOP2_DECAY ** (hop - 1)
            nxt = []
            for target, strength, chain in frontier:
                if target[0] == "sym":
                    sym = self.symbols[target[1]]
                    files_here = [sym.file]
                    # called by (dunder names and very common names are not a ripple signal)
                    if use_calls and not (sym.name.startswith("__") and sym.name.endswith("__")):
                        callers = sorted(q for q in self.callers.get(sym.name, ()) if not self.files[self.symbols[q].file].is_test)
                        damp = 1.0 if len(callers) <= MAX_FANOUT else (MAX_FANOUT / len(callers)) ** 2
                        for q in callers[:40]:
                            cs = self.symbols[q]
                            if cs.qual == sym.qual:
                                continue
                            sc = strength * W_CALLED_BY * decay * damp
                            credit(cs.file, sc, f"{cs.qual} calls {sym.name} (called by)", "called_by", sym.file)
                            nxt.append((("sym", q), sc, f"{chain} <- {cs.name}"))
                        # calls (only functions this body calls that resolve uniquely)
                        for c in sorted(sym.calls):
                            quals = self.by_name.get(c, ())
                            if 1 <= len(quals) <= 3:
                                for q in quals:
                                    cs = self.symbols[q]
                                    if cs.file != sym.file:
                                        credit(cs.file, strength * W_CALLS * decay, f"{sym.name} calls {cs.qual} (calls)", "calls", sym.file)
                    # twin symbol
                    if use_twin:
                        twin_file = self.twin_of.get(sym.file)
                        if twin_file:
                            twin_quals = [q for q in self.files[twin_file].symbols if self.symbols[q].name == sym.name]
                            if twin_quals:
                                credit(twin_file, strength * W_TWIN * decay, f"twin of {sym.file} ({sym.qual.split('.', 1)[-1]})", "twin", sym.file)
                                nxt.append((("sym", twin_quals[0]), strength * W_TWIN * decay, f"{chain} ~ twin"))
                    # docs examples that import this symbol's name (damped when the name is a staple)
                    if use_docs:
                        docs_files = [f for f in sorted(self.name_importers.get(sym.name, ())) if self.files[f].is_docs]
                        damp = 1.0 if len(docs_files) <= MAX_DOCS_FANOUT else (MAX_DOCS_FANOUT / len(docs_files)) ** 2
                        for f in docs_files[:40]:
                            tests = self.docs_tested_by.get(f)
                            w = W_DOCS_TESTED if tests else W_DOCS_UNTESTED
                            t = f", imported by {sorted(tests)[0]}" if tests else ", no test imports it"
                            credit(f, strength * w * decay * damp, f"docs example using {sym.name}{t}", "docs", sym.file)
                    # importers of the symbol's module (non-docs, non-test)
                    for f in sorted(self.importers.get(sym.file, ()))[:MAX_FANOUT]:
                        fn = self.files[f]
                        if not fn.is_test and not fn.is_docs and f != sym.file and sym.name in fn.used_names:
                            credit(f, strength * W_IMPORTED_BY * decay, f"imports {sym.file} and uses {sym.name} (imported by)", "imported_by", sym.file)
                    # modules the symbol's file imports (hop 1 only): where a new helper tends to land
                    if hop == 1:
                        for mod in sorted(self.files[sym.file].imports):
                            tf = self.module_to_file.get(mod) or self.module_to_file.get(mod.rsplit(".", 1)[0])
                            if tf and tf != sym.file and not tf.endswith("__init__.py") and not self.files[tf].is_test:
                                credit(tf, strength * W_IMPORTS * decay, f"imported by {sym.file} (imports)", "imports", sym.file)
                else:
                    f = target[1]
                    if f.endswith("__init__.py"):
                        continue  # a package root imports everything; not a ripple
                    if use_twin and f in self.twin_of:
                        credit(self.twin_of[f], strength * W_TWIN * decay, f"twin of {f}", "twin", f)
                    if hop == 1:
                        for mod in sorted(self.files[f].imports):
                            tf = self.module_to_file.get(mod) or self.module_to_file.get(mod.rsplit(".", 1)[0])
                            if tf and tf != f and not tf.endswith("__init__.py") and not self.files[tf].is_test and not self.files[tf].is_docs:
                                credit(tf, strength * W_IMPORTS * decay, f"imported by {f} (imports)", "imports", f)
                    if use_docs:
                        for t in sorted(self.docs_tested_by.get(f, ()))[:2]:
                            credit(f, strength * 0.2 * decay, f"imported by {t}", "tested", t)
                    importers = sorted(g for g in self.importers.get(f, ()) if not self.files[g].is_test and g != f)
                    lib_imp = [g for g in importers if not self.files[g].is_docs]
                    docs_imp = [g for g in importers if self.files[g].is_docs]
                    damp_lib = 1.0 if len(lib_imp) <= MAX_FANOUT else (MAX_FANOUT / len(lib_imp)) ** 2
                    damp_docs = 1.0 if len(docs_imp) <= MAX_DOCS_FANOUT else (MAX_DOCS_FANOUT / len(docs_imp)) ** 2
                    for g in lib_imp[:40]:
                        credit(g, strength * W_IMPORTED_BY * decay * damp_lib, f"imports {f}", "imported_by", f)
                    if use_docs:
                        for g in docs_imp[:40]:
                            w = W_DOCS_TESTED if self.docs_tested_by.get(g) else W_DOCS_UNTESTED
                            credit(g, strength * w * decay * damp_docs, f"docs example importing {f}", "docs", f)
            frontier = nxt
        out = {}
        for f, edges in credits.items():
            ranked_edges = sorted(edges.items(), key=lambda kv: -kv[1])
            best = ranked_edges[0][1]
            rest = sum(v for _, v in ranked_edges[1:])
            score = best + 0.3 * rest
            out[f] = (score, [(v, file_reasons[f][k]) for k, v in ranked_edges])
        return out

    # ----- output -------------------------------------------------------------------------------
    def rank(self, scored, top=8, include_tests=False):
        rows = []
        for f, (s, reasons) in scored.items():
            if not include_tests and self.files[f].is_test:
                continue
            rows.append((s, f, reasons[0][1] if reasons else ""))
        rows.sort(key=lambda r: (-r[0], r[1]))
        return rows[:top]


def _looks_like_twin_names(a: str, b: str) -> bool:
    """src/httpx vs src/ahttpx, pkg vs pkg_async, v1 vs v2, sync vs async ..."""
    x, y = a.rsplit("/", 1)[-1].lower(), b.rsplit("/", 1)[-1].lower()
    if x == y:
        return False
    for pre in ("a", "async", "async_", "aio", "sync", "sync_"):
        if x == pre + y or y == pre + x or x == y + "_" + pre or y == x + "_" + pre:
            return True
    stripped = {re.sub(r"(_?v?\d+|_?async|_?sync|^a(?=[a-z]))", "", s) for s in (x, y)}
    return len(stripped) == 1


def blast_radius(repo: str, issue: str, top=8, use_twin=True, use_docs=True, use_calls=True,
                 include_async=True, graph: CodeGraph | None = None):
    g = graph or CodeGraph(repo, include_async=include_async).build()
    t0 = time.perf_counter()
    seeds = g.find_seeds(issue)
    scored = g.ripple(seeds, use_twin=use_twin, use_docs=use_docs, use_calls=use_calls)
    rows = g.rank(scored, top=top)
    walk_seconds = time.perf_counter() - t0
    return {
        "seeds": [{"kind": k, "strength": round(s, 3), "target": t[1], "label": l} for k, s, t, l in seeds],
        "map": [{"file": f, "score": round(s, 3), "reason": r} for s, f, r in rows],
        "ranked_all": [f for _, f, _ in sorted(((s, f, r) for f, (s, rs) in scored.items() for r in [rs[0][1] if rs else ""]), key=lambda r: (-r[0], r[1])) if not g.files[f].is_test],
        "n_seeds": len(seeds),
        "build_seconds": round(g.build_seconds, 3),
        "walk_seconds": round(walk_seconds, 4),
        "n_files": len(g.files),
        "n_symbols": len(g.symbols),
        "n_twin_files": len(g.twin_of),
        "n_async_dropped": g.n_async_dropped,
    }


def format_map(result, top=8) -> str:
    if not result["map"]:
        return "BLAST RADIUS: no code names found in the issue; search the words of the issue instead."
    lines = ["BLAST RADIUS (files the fix will likely need to touch, best first):"]
    for i, row in enumerate(result["map"][:top], 1):
        lines.append(f"{i}. {row['file']}  --  {row['reason']}")
    lines.append("Check every listed file before you submit; a fix that touches only the first one is often half a fix.")
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo", required=True)
    ap.add_argument("--issue", required=True, help="path to the issue text, or - for stdin")
    ap.add_argument("--top", type=int, default=8)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--no-twin", action="store_true")
    ap.add_argument("--no-docs", action="store_true")
    ap.add_argument("--no-calls", action="store_true")
    ap.add_argument("--no-async", action="store_true", help="drop async defs from the graph (shipped-graph ablation)")
    a = ap.parse_args(argv)
    issue = sys.stdin.read() if a.issue == "-" else open(a.issue, encoding="utf8", errors="replace").read()
    res = blast_radius(a.repo, issue, top=a.top, use_twin=not a.no_twin, use_docs=not a.no_docs,
                       use_calls=not a.no_calls, include_async=not a.no_async)
    if a.json:
        res.pop("ranked_all", None)
        print(json.dumps(res, indent=1))
    else:
        print(format_map(res, a.top))
    return 0


if __name__ == "__main__":
    sys.exit(main())
