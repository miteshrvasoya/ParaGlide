"""python -m airhail_core import openapi.json | check airhail.json | try airhail.json "..." """

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import appconfig, intents, protocol
from .openapi import Importer, SpecError, merge


def load(path: str):
    text = Path(path).read_text(encoding="utf-8-sig")
    if path.lower().endswith((".yaml", ".yml")):
        try:
            import yaml
        except ImportError:
            raise SystemExit("Reading YAML needs PyYAML (pip install pyyaml), or save the file as JSON.") from None
        return json.loads(json.dumps(yaml.safe_load(text), default=str))
    return json.loads(text)


def report(config) -> bool:
    errors, warnings = appconfig.check(config)
    for e in errors:
        print(f"  error    {e}")
    for w in warnings:
        print(f"  warning  {w}")
    return not errors


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    p = argparse.ArgumentParser(prog="airhail-config", description="Work with airhail.json")
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="find mistakes in a airhail.json")
    c.add_argument("file")
    t = sub.add_parser("try", help="see what a sentence would do, without the language model")
    t.add_argument("file")
    t.add_argument("sentence")
    i = sub.add_parser("import", help="write a airhail.json from an OpenAPI file")
    i.add_argument("spec", help="openapi.json, .yaml, or a Swagger 2 file")
    i.add_argument("--out", default="airhail.json")
    i.add_argument("--include", action="append", default=[], metavar="'POST /orders*'",
                   help="take only these (repeat). Needed for anything that changes data")
    i.add_argument("--exclude", action="append", default=[], metavar="'/admin*'")
    i.add_argument("--base", help="where the API starts, if the file says otherwise")
    i.add_argument("--list", action="store_true", help="only show what would be taken")
    args = p.parse_args(argv)
    try:
        if args.cmd == "import":
            return run_import(args)
        config = load(args.file)
        ok = report(config)
        if args.cmd == "check":
            print("There are mistakes to fix." if not ok else f"{args.file} is fine.")
            return 0 if ok else 1
        if not ok:
            return 1
        m = intents.match(args.sentence, protocol.normalize_manifest(appconfig.manifest_of(config)))
        if m:
            print(f"instant: {json.dumps(m.calls[0], ensure_ascii=False)}")
        else:
            print("the language model would decide")
        return 0
    except (OSError, json.JSONDecodeError, SpecError) as e:
        print(f"Couldn't do that: {e}")
        return 1


def run_import(args) -> int:
    config, lines = Importer(load(args.spec)).run(args.include, args.exclude)
    if args.base:
        config["api"]["base"] = args.base
    width = min(60, max((len(a) for a, _ in lines), default=0))
    for what, became in lines:
        print(f"  {what:<{width}}  {became}")
    out = Path(args.out)
    if out.exists() and not args.list:
        config = merge(load(str(out)), config)
        print(f"{out} exists: only new endpoints are added, your changes stay.")
    ok = report(config)
    if args.list:
        return 0
    if not ok:
        print("Nothing was written.")
        return 1
    out.write_text(json.dumps(config, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Wrote {out}. Now give things the names your users say (title, keywords), and add your screens.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
