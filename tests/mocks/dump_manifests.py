"""Save what each pilot mock tells AirHail (its manifest), so command tests need no browser.

    python tests/mocks/dump_manifests.py          rewrite tests/mocks/*.manifest.json
    python tests/mocks/dump_manifests.py --check  say whether they are up to date

Run it after changing a mock's airhail-setup.js. Needs Playwright and Edge or Chrome.
"""

import json
import socket
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
MOCKS = {"pharmacy": "/mocks/pharmacy/", "broker": "/mocks/broker/"}


def live_manifests() -> dict:
    import uvicorn
    from playwright.sync_api import sync_playwright

    from airhail_server.app import create_app
    from airhail_server.config import Settings

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    app = create_app(Settings(stt=False, llm=False), llm=None, log=lambda m: None)
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(0.05)
    out = {}
    with sync_playwright() as p:
        for channel in ("msedge", "chrome"):
            try:
                browser = p.chromium.launch(channel=channel, headless=True)
                break
            except Exception:
                browser = None
        if browser is None:
            raise SystemExit("needs Edge or Chrome")
        for name, path in MOCKS.items():
            page = browser.new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(f"http://127.0.0.1:{port}{path}")
            page.wait_for_function("window.pg && pg.state === 'idle'")
            m = page.evaluate("pg.manifest()")
            assert not errors, errors
            names = m.pop("vocabulary", None) or []
            (HERE / f"{name}.vocabulary.json").write_text(json.dumps(names, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
            out[name] = m
            page.close()
        browser.close()
    server.should_exit = True
    return out


def main() -> int:
    live = live_manifests()
    changed = []
    for name, m in live.items():
        text = json.dumps(m, indent=1, ensure_ascii=False, sort_keys=True) + "\n"
        file = HERE / f"{name}.manifest.json"
        if "--check" in sys.argv:
            if not file.is_file() or file.read_text(encoding="utf-8") != text:
                changed.append(name)
        else:
            file.write_text(text, encoding="utf-8")
            print("wrote", file.name)
    if changed:
        print("out of date:", ", ".join(changed), "- run python tests/mocks/dump_manifests.py")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
