#!/usr/bin/env python3
"""Minimal MCP stdio server over the FreeCAD AI bridge (hand-written JSON-RPC, no dependencies)."""
import json
import os
import socket
import sys

PORT = int(os.environ.get("AIBRIDGE_PORT", "47800"))


def rpc(tool, args=None):
    try:
        s = socket.create_connection(("127.0.0.1", PORT), timeout=5)
    except OSError:
        return {"ok": False, "error": "FreeCAD AI bridge not reachable on port %d" % PORT, "hint": "start FreeCAD with AIBridge"}
    s.settimeout(300)
    s.sendall(json.dumps({"id": 1, "tool": tool, "args": args or {}}).encode() + b"\n")
    buf = b""
    while not buf.endswith(b"\n"):
        c = s.recv(65536)
        if not c:
            break
        buf += c
    s.close()
    return json.loads(buf)["result"]


def tool_list():
    r = rpc("tools")
    out = []
    for n, t in r.get("tools", {}).items():
        props = {a: {"description": "optional" if a not in t.get("required", []) else "required"} for a in t["args"]}
        out.append({"name": n, "description": t["summary"],
                    "inputSchema": {"type": "object", "properties": props, "required": t.get("required", [])}})
    return out


def handle(m):
    meth, mid = m.get("method"), m.get("id")
    if meth == "initialize":
        return {"protocolVersion": m.get("params", {}).get("protocolVersion", "2024-11-05"),
                "capabilities": {"tools": {}}, "serverInfo": {"name": "freecad-aibridge", "version": "0.1.0"}}
    if meth == "tools/list":
        return {"tools": tool_list()}
    if meth == "tools/call":
        p = m.get("params", {})
        res = rpc(p.get("name"), p.get("arguments") or {})
        return {"content": [{"type": "text", "text": json.dumps(res, separators=(",", ":"), ensure_ascii=False)}],
                "isError": res.get("ok") is False}
    if meth == "ping":
        return {}
    if mid is None:
        return None
    raise KeyError(meth)


def main():
    for line in sys.stdin:
        if not line.strip():
            continue
        try:
            m = json.loads(line)
        except ValueError:
            continue
        try:
            r = handle(m)
            if r is not None and m.get("id") is not None:
                sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": m["id"], "result": r}) + "\n")
        except KeyError as e:
            sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": m.get("id"),
                                         "error": {"code": -32601, "message": "method not found: %s" % e}}) + "\n")
        sys.stdout.flush()


main()
