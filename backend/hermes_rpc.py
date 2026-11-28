#!/usr/bin/env python3
"""Bounded canonical Hermes RPC bridge; observation never starts a gateway.

Run with the installed Hermes PM environment's Python so its websockets dependency
is available. This helper does not install packages, mutate Hermes source, or call
ensure_gateway_runtime. Only the two explicit delegation actions change state.
"""
from __future__ import annotations

import argparse
import asyncio
from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import sys


ACTIONS = ("status", "pause-delegation", "resume-delegation")


class OwnerUnavailable(RuntimeError):
    def __init__(self, state: str, reason: str | None):
        self.state = state
        self.reason = reason
        super().__init__(reason or state)


async def request(action, home, discover, connect):
    """Small injectable seam for contract tests without contacting a real service."""
    if action not in ACTIONS:
        raise ValueError("Unsupported bridge action")
    discovery = await asyncio.to_thread(discover, home, timeout=2.0)
    # Do not attach during draining/starting: controls must target a ready owner.
    if discovery.state != "ready" or discovery.endpoint is None:
        raise OwnerUnavailable(discovery.state, discovery.reason_code)
    # Passing endpoint is essential: connect_gateway() with no endpoint can start
    # a new daemon. Explicit endpoints attach to the discovered owner only.
    async with connect(endpoint=discovery.endpoint) as client:
        if action == "status":
            result = await client.rpc("session.active_list", _timeout=6)
            sessions = result.get("sessions")
            if not isinstance(sessions, list):
                raise ValueError("Invalid session.active_list response")
            active = [s for s in sessions if s.get("status") in {"working", "waiting", "starting"}]
            return {"ok": True, "action": action, "connected": True,
                    "gateway_state": "ready", "active_known": True,
                    "active_count": len(active), "sessions": sessions,
                    "scope": "gateway_sessions", "detached_workers_verified": False}
        paused = action == "pause-delegation"
        result = await client.rpc("delegation.pause", paused=paused, _timeout=6)
        if type(result.get("paused")) is not bool or result["paused"] != paused:
            raise ValueError("Delegation gate did not confirm the requested state")
        return {"ok": True, "action": action, "connected": True,
                "gateway_state": "ready", "delegation_paused": result["paused"]}


async def run(action, home):
    from hermes_cli.gateway_runtime import discover_gateway_endpoint
    from hermes_cli.gateway_client import connect_gateway

    async with asyncio.timeout(20):
        return await request(action, home, discover_gateway_endpoint, connect_gateway)


def main(argv=None):
    if argv is None:
        argv = sys.argv[1:]
    if argv in (["--help"], ["-h"]):
        print(json.dumps({"ok": True, "actions": list(ACTIONS),
                          "usage": "hermes_rpc.py ACTION [--home PATH] [--hermes-root PATH]"}))
        return 0
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=ACTIONS)
    parser.add_argument("--home", type=Path,
                        default=Path(os.environ.get("HERMES_HOME", str(Path.home() / ".hermes"))))
    parser.add_argument("--hermes-root", type=Path,
                        default=Path.home() / ".hermes" / "hermes-agent")
    # argparse diagnostics are intentionally captured too: stdout is always JSON.
    captured = io.StringIO()
    try:
        with redirect_stdout(captured):
            args = parser.parse_args(argv)
            home = args.home.expanduser().resolve()
            root = args.hermes_root.expanduser().resolve()
            if not (root / "hermes_cli" / "gateway_runtime.py").is_file():
                raise FileNotFoundError("Installed Hermes RPC client was not found")
            sys.path.insert(0, str(root))
            os.environ["HERMES_HOME"] = str(home)
            result = asyncio.run(run(args.action, home))
        code = 0
    except OwnerUnavailable as exc:
        result = {"ok": False, "connected": False, "active_known": False,
                  "gateway_state": exc.state, "error": "owner_unavailable",
                  "reason": exc.reason or exc.state}
        code = 2
    except SystemExit as exc:
        result = {"ok": False, "connected": False, "active_known": False,
                  "error": "invalid_arguments", "message": "Expected status, pause-delegation, or resume-delegation"}
        code = 2 if exc.code else 0
    except Exception as exc:
        result = {"ok": False, "connected": False, "active_known": False,
                  "error": type(exc).__name__, "message": str(exc)[:300]}
        code = 1
    print(json.dumps(result, ensure_ascii=False))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
