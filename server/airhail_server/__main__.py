"""python -m airhail_server  ->  voice server + sample app at http://127.0.0.1:8780"""

from __future__ import annotations

import argparse

from .config import Settings, load_env


def new_key(name: str) -> int:
    import re
    import secrets

    from .auth import new_secret
    key = f"pk_{re.sub(r'[^a-z0-9]+', '_', name.lower()).strip('_') or 'app'}_{secrets.token_hex(4)}"
    print("Add these to the server's .env (put your app's address after the key):\n\n"
          f"AIRHAIL_SERVER_KEYS={key}=https://app.example.com\n"
          f"AIRHAIL_SERVER_SECRETS={key}={new_secret()}\n\n"
          "The key goes in your web page. The secret goes only in your app's backend: "
          "never in a page, and never in Git.")
    return 0


from pathlib import Path

ROOT_PORTAL = Path(__file__).resolve().parents[2] / "portal" / "out"


def new_admin(key: str) -> int:
    import secrets

    from .admin import hash_password
    password = secrets.token_urlsafe(12)
    print(f"Customer portal password for {key} (it isn't shown again; sign in at /portal):\n\n  {password}\n\n"
          "Add this to the server's .env and restart it. For several apps, separate them with ;\n\n"
          f"AIRHAIL_SERVER_ADMINS={key}={hash_password(password)}\n")
    return 0


def new_operator() -> int:
    import secrets

    from .admin import hash_password
    password = secrets.token_urlsafe(12)
    print(f"Operator password (it isn't shown again). Sign in to the team dashboard at /admin with the name 'operator':\n\n  {password}\n\n"
          "Add this to the server's .env and restart it. The operator makes apps, keys and allowed\n"
          "addresses in the dashboard. It is the most powerful password of the server.\n\n"
          f"AIRHAIL_SERVER_OPERATOR={hash_password(password)}\n")
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="airhail-server",
                                description="AirHail voice server for apps using the web SDK")
    p.add_argument("--host", default="127.0.0.1",
                   help="address to listen on (default: this computer only)")
    p.add_argument("--port", type=int, default=8780)
    p.add_argument("--no-stt", action="store_true", help="don't load the speech model")
    p.add_argument("--no-llm", action="store_true", help="instant commands only")
    p.add_argument("--no-demo", action="store_true", help="don't serve the sample app")
    p.add_argument("--new-key", metavar="NAME", help="print a new app key and its secret, then exit")
    p.add_argument("--new-admin", metavar="KEY",
                   help="print a new dashboard password for an app key, then exit")
    p.add_argument("--new-operator", action="store_true",
                   help="print a new operator password (manages apps and keys in the dashboard), then exit")
    p.add_argument("--sample-stats", action="store_true",
                   help="show invented numbers in the dashboard, and save none")
    args = p.parse_args(argv)
    if args.new_key:
        return new_key(args.new_key)
    if args.new_admin:
        return new_admin(args.new_admin)
    if args.new_operator:
        return new_operator()
    load_env()
    settings = Settings.from_env(host=args.host, port=args.port, stt=not args.no_stt,
                                 llm=not args.no_llm, demo=not args.no_demo)
    problems = settings.problems()
    if problems:
        print("Not starting:\n  - " + "\n  - ".join(problems)
              + "\nSee docs/integration-guide.md, \"Run the voice server\".")
        return 2
    import uvicorn

    from .app import create_app
    from .config import DEV_KEYS
    stats, password, operator_password = None, None, None
    dev = next((k for k in settings.keys if k in DEV_KEYS), None)
    if dev and dev not in settings.admins:
        # Trying it out on this computer: a password for this run only.
        import secrets

        from .admin import hash_password
        password = secrets.token_urlsafe(9)
        settings.admins = {**settings.admins, dev: hash_password(password)}
    if dev and not settings.operator:
        # Also only for this run, so apps and keys can be tried out on this computer.
        import secrets

        from .admin import hash_password
        operator_password = secrets.token_urlsafe(9)
        settings.operator = hash_password(operator_password)
    if args.sample_stats:
        from .metrics import Stats, fill_with_samples
        stats = Stats(sample=True)
        for key in settings.keys:
            fill_with_samples(stats, key)
    app = create_app(settings, stats=stats)
    print(f"AirHail voice server: http://{args.host}:{args.port}  "
          f"(sample app at /demo, SDK at /sdk/airhail.js)")
    if password:
        print(f"Customer portal: http://{args.host}:{args.port}/portal/\n"
              f"  app key {dev}, password {password} (new at each start)", flush=True)
        if operator_password:
            print(f"Team dashboard (apps and keys): http://{args.host}:{args.port}/admin\n"
                  f"  name operator, password {operator_password}", flush=True)
    else:
        if settings.admins:
            print(f"Customer portal: http://{args.host}:{args.port}/portal/")
        if settings.operator:
            print(f"Team dashboard: http://{args.host}:{args.port}/admin")
    if operator_password and not password:
        print(f"  operator password {operator_password} (new at each start)", flush=True)
    if (settings.admins or password) and not (ROOT_PORTAL / "index.html").is_file():
        print("  (the portal isn't built: cd portal; npm ci; npm run build)", flush=True)
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning",
                ws_max_size=settings.max_message_kb * 1024)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
