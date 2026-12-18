#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11.5,<3.14"
# dependencies = [
#     "estnltk==1.7.5",
#     "compress-fasttext==0.1.5",
#     "scikit-learn==1.9.1",
# ]
# ///
"""Estonian spelling, morphology and style checks (EstNLTK, Vabamorf,
Estonian WordNet, fastText), from estonian-mcp without its MCP server.

    uv run estonian.py <tool> [TEXT|WORD] [options]   one tool, JSON out
    uv run estonian.py proofread [TEXT] [--json]      the usual checks at once
    uv run estonian.py setup [--check]                one-time data download

TEXT or WORD comes from the argument, or from stdin when it is missing or
"-". Results are compact JSON on stdout; errors are JSON on stderr, exit 1.
Tools never touch the network; only `setup` downloads.
"""
from __future__ import annotations

import argparse
import inspect
import json
import logging
import math
import os
import re
import sys
import typing
from pathlib import Path

CACHE = Path.home() / ".cache" / "estnltk-mcp"
NLTK_DIR = CACHE / "nltk_data"
RESOURCES_DIR = CACHE / "estnltk_resources"
FASTTEXT_PATH = CACHE / "fasttext-et-medium"
FASTTEXT_URL = (
    "https://github.com/silly-geese/estonian-mcp/releases/download/"
    "v0.1.0-models/fasttext-et-medium"
)
FASTTEXT_MD5 = "3690ee9983fc95740a61125fd58ed385"

# The checks upstream asks an agent to run on every Estonian text it writes,
# plus the cheap mechanical ones. Each takes the text alone.
PROOFREAD_DEFAULT = (
    "spell_check", "check_translationese", "check_capitalization",
    "check_compounds", "check_punctuation", "check_numbers",
    "check_abbreviation_hyphenation", "check_object_case", "check_redundancy",
)
# iOS format specifiers (%@, %1$@, %lld, %.1f) and {name}-style slots.
PLACEHOLDER = re.compile(r"%(?:\d+\$)?(?:@|l{0,2}[diu]|\.?\d*f)|\{[^{}\n]*\}")


def _use_cache_dirs() -> None:
    """Keep downloaded data out of uv's disposable script environment.
    EstNLTK and NLTK otherwise store it inside site-packages, which uv
    rebuilds whenever the dependencies change."""
    if not os.environ.get("ESTNLTK_RESOURCES"):
        RESOURCES_DIR.mkdir(parents=True, exist_ok=True)
        os.environ["ESTNLTK_RESOURCES"] = str(RESOURCES_DIR)
    os.environ.setdefault("NLTK_DATA", str(NLTK_DIR))


def _emit(value: object) -> None:
    def clean(x: object) -> object:
        if isinstance(x, float) and not math.isfinite(x):
            return None
        if isinstance(x, dict):
            return {k: clean(v) for k, v in x.items()}
        if isinstance(x, (list, tuple, set, frozenset)):
            return [clean(v) for v in x]
        return x

    print(json.dumps(clean(value), ensure_ascii=False, separators=(",", ":"), default=str))


def _fail(message: str, code: int = 1) -> typing.NoReturn:
    sys.stderr.write(json.dumps({"error": message}, ensure_ascii=False) + "\n")
    sys.exit(code)


def _read_input(value: str | None, *, word: bool) -> str:
    if value is None or value == "-":
        if sys.stdin.isatty():
            _fail("give the input as an argument or on stdin", 2)
        value = sys.stdin.read()
        value = value[:-1] if value.endswith("\n") else value
    return value.strip() if word else value


def _glossary(core, args: argparse.Namespace) -> list[str] | None:
    terms = list(args.glossary or [])
    for path in args.glossary_file or []:
        text = Path(path).expanduser().read_text(encoding="utf-8-sig")
        terms += [t for line in text.splitlines() if (t := line.split("#", 1)[0].strip())]
    if args.glossary_lemmas:
        # A glossary may list a term in the plural (väsimusmärgid); the
        # tools match lemmas, so add each one-word term's lemma.
        terms += sorted({lemma for t in terms if " " not in t for lemma in core._lemmas_of(t)})
    return terms or None


# ---------------------------------------------------------------------------
# setup: the one step that uses the network (port of fetch_resources.py)
# ---------------------------------------------------------------------------

def _md5(path: Path) -> str:
    import hashlib
    h = hashlib.md5(usedforsecurity=False)
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _punkt_ok() -> bool:
    try:
        from nltk.tokenize.punkt import PunktTokenizer
        return len(PunktTokenizer(lang="estonian").tokenize("Kooli maja on suur. Teine lause siin.")) == 2
    except Exception:
        return False


def _wordnet_present() -> bool:
    """Unpacked WordNet on disk. A Wordnet() probe would fetch EstNLTK's
    resource index and offer to download, so --check only looks."""
    root = Path(os.environ["ESTNLTK_RESOURCES"]) / "wordnet"
    return root.is_dir() and any(any(d.glob("*.db")) for d in root.iterdir() if d.is_dir())


def _wordnet_ok() -> bool:
    if not _wordnet_present():
        return False
    try:
        from estnltk.wordnet import Wordnet
        return bool(Wordnet()["kasutama"])
    except Exception:
        return False


def _fasttext_target() -> Path:
    return Path(os.environ.get("ESTNLTK_MCP_FASTTEXT_PATH") or FASTTEXT_PATH)


def _fasttext_ok() -> bool:
    target = _fasttext_target()
    return target.is_file() and _md5(target) == FASTTEXT_MD5


def _status() -> dict:
    return {
        "punkt_tab": _punkt_ok(),
        "wordnet": _wordnet_present(),
        "fasttext": _fasttext_ok(),
        "nltk_data": os.environ["NLTK_DATA"],
        "estnltk_resources": os.environ["ESTNLTK_RESOURCES"],
        "fasttext_path": str(_fasttext_target()),
    }


def _download() -> None:
    if not os.environ.get("SSL_CERT_FILE"):
        # uv's Pythons have no CA store of their own.
        import certifi
        os.environ["SSL_CERT_FILE"] = certifi.where()
    if not _punkt_ok():
        import nltk
        target = Path(os.environ["NLTK_DATA"].split(os.pathsep)[0])
        target.mkdir(parents=True, exist_ok=True)
        print(f"punkt_tab: downloading to {target}")
        nltk.download("punkt_tab", download_dir=str(target), quiet=True)
    if not _wordnet_ok():
        print(f"wordnet: downloading (~26 MB) to {os.environ['ESTNLTK_RESOURCES']}")
        from estnltk.downloader import download
        download("wordnet")
    if not _fasttext_ok():
        import urllib.request
        target = _fasttext_target()
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.parent / (target.name + ".partial")
        print(f"fasttext: downloading (~33 MB) to {target}")
        with urllib.request.urlopen(FASTTEXT_URL, timeout=300) as r:
            tmp.write_bytes(r.read())
        if _md5(tmp) != FASTTEXT_MD5:
            tmp.unlink(missing_ok=True)
            print("fasttext: checksum mismatch, discarded")
        else:
            tmp.replace(target)


def _setup(check_only: bool) -> int:
    if not check_only:
        import contextlib
        with contextlib.redirect_stdout(sys.stderr):  # stdout stays JSON
            _download()
    status = _status()
    _emit(status)
    return 0 if all(status[k] for k in ("punkt_tab", "wordnet", "fasttext")) else 1


# ---------------------------------------------------------------------------
# tools
# ---------------------------------------------------------------------------

def _params(core, fn) -> list[tuple[str, type, object, str]]:
    """(name, base type, default, description) per tool parameter."""
    hints = typing.get_type_hints(fn, vars(core), include_extras=True)
    out = []
    for name, p in inspect.signature(fn).parameters.items():
        hint = hints[name]
        meta = getattr(hint, "__metadata__", ())
        field = next((m for m in meta if isinstance(m, core.Field)), None)
        base = typing.get_args(hint)[0] if meta else hint
        out.append((name, base, p.default, field.description if field else ""))
    return out


def _add_tool_parser(sub, core, name: str, fn) -> None:
    doc = inspect.cleandoc(fn.__doc__ or "")
    p = sub.add_parser(name, help=doc.split("\n\n")[0].replace("\n", " "), description=doc,
                       formatter_class=argparse.RawDescriptionHelpFormatter)
    for pname, base, default, desc in _params(core, fn):
        flag = "--" + pname.replace("_", "-")
        if pname in ("text", "word"):
            p.add_argument(pname, nargs="?", help=f"{desc} Omit or '-' to read stdin.")
        elif base is bool:
            p.add_argument(flag, action=argparse.BooleanOptionalAction, default=default, help=desc)
        elif base is int:
            p.add_argument(flag, type=int, default=default, help=f"{desc} Default {default}.")
        elif pname == "suggest_cutoff":
            p.add_argument(flag, type=float, default=default, help=desc)
        elif pname == "glossary":
            p.add_argument(flag, action="append", metavar="TERM", help=desc + " Repeatable.")
            p.add_argument("--glossary-file", action="append", metavar="PATH",
                           help="One term per line, '#' starts a comment. Repeatable.")
            p.add_argument("--glossary-lemmas", action="store_true",
                           help="Also add the lemma of each one-word glossary term (for terms listed in the plural).")
        else:
            raise SystemExit(f"estonian.py: no CLI mapping for {name}({pname}: {base})")


def _call(core, name: str, kwargs: dict) -> object:
    fn, _ = core.mcp.tools[name]
    try:
        return fn(**kwargs)
    except Exception as e:  # the same refusals the MCP server returned as errors
        _fail(f"{name}: {e}")


def _has_findings(result: object) -> bool:
    if isinstance(result, list):
        return bool(result)
    if isinstance(result, dict) and "issues" in result:
        return bool(result["issues"])
    return True


def _mask(text: str) -> str:
    """Stand-ins for format placeholders, so spell_check reads a sentence:
    a name for %@ and {name}, a number for %lld and %.1f."""
    return PLACEHOLDER.sub(lambda m: "Liisa" if m.group().endswith(("@", "}")) else "3", text)


def _proofread(core, args: argparse.Namespace) -> object:
    checks = [c.strip() for c in args.checks.split(",") if c.strip()]
    for c in checks:
        fn = core.mcp.tools.get(c, (None,))[0]
        if fn is None or [p[0] for p in _params(core, fn) if p[2] is inspect.Parameter.empty] != ["text"]:
            _fail(f"proofread: {c!r} is not a tool that takes only text", 2)
    words = list(args.ignore or [])
    for path in args.ignore_file or []:
        text = Path(path).expanduser().read_text(encoding="utf-8-sig")
        words += [w for line in text.splitlines() if (w := line.split("#", 1)[0].strip())]
    ignore = tuple(w.lower() for w in words)

    def run(text: str) -> dict:
        found = {}
        for c in checks:
            result = _call(core, c, {"text": text})
            if c == "spell_check" and ignore:
                result = [r for r in result if not r["text"].lower().startswith(ignore)]
            if _has_findings(result):
                found[c] = result
        return found

    def check(text: str) -> dict:
        masked = _mask(text) if args.placeholders else text
        found = run(masked)
        if found and masked != text:
            return {"text": text, "checked_as": masked, "findings": found}
        return {"text": text, "findings": found} if found else {}

    raw = _read_input(args.text, word=False)
    if not args.json:
        return {**(check(raw) or {"findings": {}}), "checks": checks}
    try:
        doc = json.loads(raw)
    except json.JSONDecodeError as e:
        _fail(f"proofread --json: stdin is not JSON ({e})", 2)
    items = dict(_string_leaves(doc))
    out = {key: result for key, text in items.items() if text.strip() and (result := check(text))}
    return {"strings_checked": len(items), "with_findings": out, "checks": checks}


def _string_leaves(node: object, path: str = ""):
    """(dotted path, string) for every string in a JSON document."""
    if isinstance(node, str):
        yield path, node
    elif isinstance(node, dict):
        for k, v in node.items():
            yield from _string_leaves(v, f"{path}.{k}" if path else str(k))
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from _string_leaves(v, f"{path}.{i}" if path else str(i))


def main() -> None:
    _use_cache_dirs()
    if sys.argv[1:2] == ["setup"]:
        p = argparse.ArgumentParser(prog="estonian.py setup",
                                    description="Download punkt_tab, Estonian WordNet and the fastText model once.")
        p.add_argument("--check", action="store_true", help="Report what is installed, download nothing.")
        sys.exit(_setup(p.parse_args(sys.argv[2:]).check))

    logging.basicConfig(level=logging.WARNING, stream=sys.stderr)
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import estonian_core as core

    parser = argparse.ArgumentParser(prog="estonian.py", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True, metavar="<tool>")
    sub.add_parser("setup", help="One-time download of punkt_tab, WordNet and fastText (--check: status only).")
    pr = sub.add_parser("proofread", help="Run several text checks in one process; only checks with findings are listed.")
    pr.add_argument("text", nargs="?", help="Estonian text. Omit or '-' to read stdin.")
    pr.add_argument("--checks", default=",".join(PROOFREAD_DEFAULT),
                    help="Comma-separated tool names. Default: %(default)s.")
    pr.add_argument("--json", action="store_true",
                    help="stdin is JSON; every string in it is checked alone, keyed by its dotted path.")
    pr.add_argument("--ignore", action="append", metavar="WORD",
                    help="Drop spell_check hits starting with WORD (any case), e.g. a brand and its case forms. Repeatable.")
    pr.add_argument("--ignore-file", action="append", metavar="PATH",
                    help="Words to ignore as with --ignore, one per line, '#' starts a comment. Repeatable.")
    pr.add_argument("--placeholders", action="store_true",
                    help="App strings: replace %%@, %%1$@ and {name} with a name, %%lld and %%.1f with a number before checking.")
    for name, (fn, _) in core.mcp.tools.items():
        _add_tool_parser(sub, core, name, fn)
    args = parser.parse_args()

    core._load_domain_vocab(public=False)
    if args.command == "proofread":
        _emit(_proofread(core, args))
        return
    fn, _ = core.mcp.tools[args.command]
    kwargs = {}
    for pname, *_ in _params(core, fn):
        if pname in ("text", "word"):
            kwargs[pname] = _read_input(getattr(args, pname), word=pname == "word")
        elif pname == "glossary":
            kwargs[pname] = _glossary(core, args)
        else:
            kwargs[pname] = getattr(args, pname)
    _emit(_call(core, args.command, kwargs))


if __name__ == "__main__":
    main()
