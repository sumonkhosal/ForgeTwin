"""Run: python -m industrial_twin [--host 127.0.0.1] [--port 8765]."""
from __future__ import annotations
import argparse
import logging
from pathlib import Path
from .api.server import TwinHTTPServer
from .core.runtime import Runtime


def main():
    parser = argparse.ArgumentParser(description="ForgeTwin industrial engineering workstation (simulated, not safety rated)")
    parser.add_argument("--host", default="127.0.0.1", help="Default loopback only; remote binding requires --token-file")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--db", default=str(Path.home() / ".industrial_twin" / "pilot.sqlite3"))
    parser.add_argument("--token-file", help="File with bearer token for authenticated API calls, mandatory for non-loopback")
    parser.add_argument("--paused", action="store_true", help="Start simulator paused")
    parser.add_argument("--open-browser", action="store_true", help="Open the local workbench in your default browser")
    parser.add_argument("--interval", type=float, default=0.6, help="Wall-clock interval per 1-second virtual step")
    args = parser.parse_args()
    if args.port < 1 or args.port > 65535 or args.interval < 0.05:
        parser.error("Invalid port or interval")
    token = None
    if args.token_file:
        token = Path(args.token_file).read_text(encoding="utf-8").strip()
        if len(token) < 24:
            parser.error("token-file must hold a secret of at least 24 characters")
    if args.open_browser and args.host not in ("127.0.0.1", "localhost", "::1"):
        parser.error("--open-browser is available only for loopback deployments")
    if args.host not in ("127.0.0.1", "localhost", "::1") and not token:
        parser.error("Non-loopback bind requires --token-file and an HTTPS reverse proxy")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    runtime = Runtime(args.db, auto_start=not args.paused, tick_interval=args.interval)
    try:
        httpd = TwinHTTPServer((args.host, args.port), runtime, token)
        print(f"\nForgeTwin Unified Studio\n  Open application: http://{args.host}:{args.port}/app\n  (All standalone module routes and /home remain available on the same server.)\nLocal synthetic engineering research only. No real machine control. Press Ctrl+C to exit.\n", flush=True)
        if token:
            print("REMOTE WARNING: Serve only behind a properly configured HTTPS/authentication proxy. The built-in server does NOT provide TLS.", flush=True)
        if args.open_browser:
            import webbrowser
            try:
                webbrowser.open_new_tab(f"http://{args.host}:{args.port}/app")
            except Exception:
                print("Browser auto-open unavailable. Open the address above manually.", flush=True)
        try:
            httpd.serve_forever(poll_interval=0.3)
        finally:
            httpd.server_close()
    except KeyboardInterrupt:
        pass
    finally:
        runtime.close()

if __name__ == "__main__":
    main()
