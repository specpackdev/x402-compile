#!/usr/bin/env python3
"""SpecPack x402 endpoint: paid OpenAPI -> MCP compilation.

POST /compile answers an x402 v2 payment challenge (PAYMENT-REQUIRED header,
Bazaar discovery extension included) until a PAYMENT-SIGNATURE header arrives.
With a payment header the server verifies and settles it through a facilitator
(PayAI by default, https://facilitator.payai.network, no API key needed) and,
only after a successful settlement, compiles the requested OpenAPI spec with
SpecPack (MIT) and returns the measured result plus a PAYMENT-RESPONSE header.
"""
import base64
import ipaddress
import json
import os
import shutil
import socket
import subprocess
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PAY_TO = "0xA26D01057A4aA2CD04e45Bf7B09D76adC3f6E4c1"
USDC_BASE = "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913"
HOST = os.environ.get("X402_HOST", "127.0.0.1")
PORT = int(os.environ.get("X402_PORT") or os.environ.get("PORT") or "8091")
PUBLIC_BASE = os.environ.get("X402_PUBLIC_BASE", "http://127.0.0.1:%d" % PORT)
FACILITATOR = os.environ.get("X402_FACILITATOR", "https://facilitator.payai.network")
SPECPACK_BIN = os.environ.get(
    "X402_SPECPACK_BIN",
    shutil.which("specpack") or os.path.join(os.path.dirname(os.path.abspath(__file__)), ".venv", "bin", "specpack"),
)

EXAMPLE_INPUT_BODY = {"spec_url": "https://petstore3.swagger.io/api/v3/openapi.json"}
EXAMPLE_OUTPUT = {
    "tools": ["specpack_search", "specpack_describe", "specpack_call"],
    "operations": 19,
    "index_bytes": 6866,
}

BAZAAR_SCHEMA = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "type": "object",
    "required": ["input"],
    "additionalProperties": False,
    "properties": {
        "input": {
            "type": "object",
            "required": ["type", "method"],
            "additionalProperties": False,
            "properties": {
                "type": {"const": "http"},
                "method": {"enum": ["POST"]},
                "bodyType": {"enum": ["json"]},
                "body": {"type": "object"},
            },
        },
        "output": {
            "type": "object",
            "required": ["type"],
            "additionalProperties": False,
            "properties": {
                "type": {"const": "json"},
                "example": {"type": "object"},
            },
        },
    },
}


def bazaar_extension():
    info = {
        "input": {
            "type": "http",
            "method": "POST",
            "bodyType": "json",
            "body": EXAMPLE_INPUT_BODY,
        },
        "output": {"type": "json", "example": EXAMPLE_OUTPUT},
    }
    return {"info": info, "schema": BAZAAR_SCHEMA}


def payment_accepts():
    return [
        {
            "scheme": "exact",
            "network": "eip155:8453",
            "amount": "10000",
            "asset": USDC_BASE,
            "payTo": PAY_TO,
            "maxTimeoutSeconds": 120,
            "extra": {"name": "USD Coin", "version": "2"},
        }
    ]


def payment_required(resource_url, error="Payment required"):
    return {
        "x402Version": 2,
        "error": error,
        "resource": {
            "url": resource_url,
            "description": (
                "Compile any public OpenAPI spec into a fixed 3-tool MCP server "
                "surface (SpecPack, MIT). $0.01 per compile."
            ),
            "mimeType": "application/json",
            "serviceName": "SpecPack compile",
            "tags": ["mcp", "openapi", "developer-tools"],
        },
        "accepts": payment_accepts(),
        "extensions": {"bazaar": bazaar_extension()},
    }


def base_from_headers(headers, fallback):
    """The public URL a buyer actually used: the request's own Host header.

    A quick tunnel gets a new hostname on every restart, so a base baked in at
    start-up goes stale and the 402 challenge would advertise a dead resource
    URL. Prefer what the client asked, fall back to the configured base.
    """
    host = (headers.get("Host") or "").strip()
    if not host:
        return fallback
    proto = "https" if (headers.get("X-Forwarded-Proto") == "https" or host.endswith(".trycloudflare.com")) else "http"
    return proto + "://" + host


def well_known(base=None):
    """Machine-readable discovery manifest, read by x402scan and similar indexes."""
    base = (base or PUBLIC_BASE).rstrip("/")
    return {
        "x402Version": 2,
        "serviceName": "SpecPack compile",
        "description": (
            "Compile any public OpenAPI spec into a fixed 3-tool MCP server surface "
            "(SpecPack, MIT). $0.01 per compile."
        ),
        "facilitator": FACILITATOR,
        "resources": [
            {
                "resource": base + "/compile",
                "description": "POST an OpenAPI spec URL, receive a compiled 3-tool MCP surface.",
                "network": "eip155:8453",
                "payTo": PAY_TO,
                "asset": USDC_BASE,
                "amount": "10000",
                "inputSchema": {
                    "type": "object",
                    "required": ["spec_url"],
                    "properties": {
                        "spec_url": {
                            "type": "string",
                            "format": "uri",
                            "description": "Public URL of an OpenAPI 3.x document",
                        }
                    },
                },
                "outputSchema": {
                    "type": "object",
                    "properties": {
                        "tools": {"type": "array", "items": {"type": "string"}},
                        "operations": {"type": "integer"},
                        "index_bytes": {"type": "integer"},
                    },
                },
            }
        ],
    }


def agent_phonebook(base=None):
    """Directory listing file (https://directory.banksyai.com): agent entry for this host."""
    base = (base or PUBLIC_BASE).rstrip("/")
    return {
        "agents": [
            {
                "name": "SpecPack compile",
                "description": (
                    "Compiles any public OpenAPI spec into a fixed 3-tool MCP server surface "
                    "(search/describe/call) so an agent can use a large API with a tiny context. "
                    "Paid per compile: $0.01 USDC on Base via x402."
                ),
                "endpoint": base + "/compile",
                "protocol": "http",
                "homepage": "https://specpack.web.app/",
                "tags": ["mcp", "openapi", "x402", "developer-tools", "api"],
                "contact": "romanduev4@gmail.com",
            }
        ]
    }


def openapi(base=None):
    """Minimal OpenAPI 3.1 document: the paid route with its 402 contract."""
    base = (base or PUBLIC_BASE).rstrip("/")
    url = base + "/compile"
    return {
        "openapi": "3.1.0",
        "info": {
            "title": "SpecPack compile",
            "version": "0.1.0",
            "description": "Paid OpenAPI -> MCP compilation endpoint (x402, USDC on Base).",
        },
        "servers": [{"url": base}],
        "paths": {
            "/compile": {
                "post": {
                    "summary": "Compile an OpenAPI spec into a 3-tool MCP surface",
                    "x-payment-info": {
                        "price": {"mode": "fixed", "currency": "USDC", "amount": "0.01"},
                        "protocol": {"scheme": "exact", "network": "eip155:8453"},
                    },
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object",
                                    "required": ["spec_url"],
                                    "properties": {"spec_url": {"type": "string", "format": "uri"}},
                                }
                            }
                        },
                    },
                    "responses": {
                        "402": {
                            "description": "Payment required (x402)",
                            "content": {"application/json": {"schema": {"type": "object"}}},
                        },
                        "200": {
                            "description": "Compiled surface",
                            "content": {"application/json": {"schema": {"type": "object"}}},
                        },
                    },
                },
                "head": {"summary": "Same 402 challenge as POST, no body", "responses": {"402": {"description": "Payment required"}}},
            }
        },
        "x-guidance": (
            "Send the example body from extensions.bazaar.info.input; the route answers 402 "
            "with PAYMENT-REQUIRED until an x402 payment header is verified."
        ),
        "x-resource-url": url,
    }


# ---------------------------------------------------------------- facilitator

def facilitator_call(path, payload, timeout=30):
    req = urllib.request.Request(
        FACILITATOR.rstrip("/") + path,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", "User-Agent": "specpack-x402/1.0"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read()
    return json.loads(raw or b"{}")


def decode_payment(header_value):
    return json.loads(base64.b64decode(header_value))


def payment_is_for_us(pp):
    """Cheap local check that the signed payload targets our offer."""
    acc = pp.get("accepted") or {}
    req = payment_accepts()[0]
    auth = (pp.get("payload") or {}).get("authorization") or {}
    return (
        acc.get("scheme") == req["scheme"]
        and acc.get("network") == req["network"]
        and str(acc.get("amount")) == req["amount"]
        and (acc.get("asset") or "").lower() == req["asset"].lower()
        and (acc.get("payTo") or "").lower() == req["payTo"].lower()
        and (auth.get("to") or "").lower() == req["payTo"].lower()
        and str(auth.get("value")) == req["amount"]
    )


# ---------------------------------------------------------------- compilation

def safe_spec_url(url):
    p = urllib.parse.urlparse(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        return False
    try:
        infos = socket.getaddrinfo(p.hostname, p.port or (443 if p.scheme == "https" else 80))
    except socket.gaierror:
        return False
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            return False
    return True


def compile_spec(spec_url, timeout=120):
    with tempfile.TemporaryDirectory(prefix="x402c_") as d:
        out = os.path.join(d, "out")
        proc = subprocess.run(
            [SPECPACK_BIN, "compile", spec_url, "-o", out],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        if proc.returncode != 0:
            raise RuntimeError((proc.stderr or proc.stdout or "compile failed").strip()[:400])
        manifest_path = os.path.join(out, "manifest.json")
        ops_path = os.path.join(out, "operations.jsonl")
        manifest = json.load(open(manifest_path)) if os.path.exists(manifest_path) else {}
        operations = 0
        if os.path.exists(ops_path):
            with open(ops_path) as f:
                operations = sum(1 for line in f if line.strip())
        tools = manifest.get("tools") or ["specpack_search", "specpack_describe", "specpack_call"]
        if isinstance(tools, dict):
            tools = list(tools)
        return {
            "tools": tools,
            "operations": operations,
            "index_bytes": os.path.getsize(ops_path) if os.path.exists(ops_path) else 0,
            "manifest": manifest,
            "index_files": sorted(os.listdir(out)),
        }


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def _cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, HEAD, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, X-PAYMENT, PAYMENT-SIGNATURE")
        self.send_header(
            "Access-Control-Expose-Headers",
            "PAYMENT-REQUIRED, PAYMENT-RESPONSE, X-PAYMENT-RESPONSE",
        )

    def _public_base(self):
        return base_from_headers(self.headers, PUBLIC_BASE)

    def _challenge(self, error="Payment required", body=True):
        url = self._public_base().rstrip("/") + "/compile"
        payload = payment_required(url, error)
        raw = json.dumps(payload).encode()
        self.send_response(402)
        self.send_header("Content-Type", "application/json")
        self.send_header("PAYMENT-REQUIRED", base64.b64encode(raw).decode())
        self._cors()
        self.send_header("Content-Length", str(len(raw) if body else 0))
        self.end_headers()
        if body:
            self.wfile.write(raw)

    def _paid(self, pp):
        """Verify+settle; returns settlement dict or raises with a readable reason."""
        reqs = payment_accepts()[0]
        body = {"x402Version": 2, "paymentPayload": pp, "paymentRequirements": reqs}
        ver = facilitator_call("/verify", body)
        ok = ver.get("isValid", ver.get("valid"))
        if not ok:
            raise RuntimeError("verify failed: " + str(ver.get("invalidReason") or ver.get("error") or ver)[:300])
        set_res = facilitator_call("/settle", body)
        if not set_res.get("success"):
            raise RuntimeError("settle failed: " + str(set_res.get("errorReason") or set_res.get("error") or set_res)[:300])
        return set_res

    def do_POST(self):
        if self.path.split("?")[0] != "/compile":
            self.send_error(404)
            return
        length = int(self.headers.get("Content-Length") or 0)
        raw_body = self.rfile.read(length) if length else b"{}"
        try:
            req_body = json.loads(raw_body or b"{}")
        except ValueError:
            self.send_error(400, "body must be JSON")
            return
        sig = self.headers.get("PAYMENT-SIGNATURE") or self.headers.get("X-PAYMENT")
        if not sig:
            self._challenge()
            return
        try:
            pp = decode_payment(sig)
        except Exception:
            self._challenge("PAYMENT-SIGNATURE is not base64 JSON")
            return
        if not payment_is_for_us(pp):
            self._challenge("Payment does not match this resource's requirements")
            return
        try:
            settlement = self._paid(pp)
        except (urllib.error.URLError, socket.timeout, TimeoutError, OSError) as exc:
            self._challenge("Facilitator unreachable: %s" % str(exc)[:120])
            return
        except RuntimeError as exc:
            self._challenge(str(exc)[:300])
            return
        spec_url = (req_body or {}).get("spec_url")
        if not spec_url or not safe_spec_url(spec_url):
            self._json({"error": "spec_url must be a public http(s) URL"}, 400,
                       payment_response=settlement)
            return
        try:
            result = compile_spec(spec_url)
        except subprocess.TimeoutExpired:
            self._json({"error": "compile timed out", "settled": True, "tx": settlement.get("transaction")}, 504,
                       payment_response=settlement)
            return
        except Exception as exc:
            self._json({"error": str(exc)[:400], "settled": True, "tx": settlement.get("transaction")}, 500,
                       payment_response=settlement)
            return
        self._json(result, 200, payment_response=settlement)

    def do_HEAD(self):
        if self.path.split("?")[0] == "/compile":
            self._challenge(body=False)
        else:
            self.send_error(404)

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _json(self, payload, code=200, payment_response=None):
        raw = json.dumps(payload, indent=1).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        if payment_response is not None:
            self.send_header("PAYMENT-RESPONSE", base64.b64encode(json.dumps(payment_response).encode()).decode())
        self._cors()
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/.well-known/x402":
            self._json(well_known(self._public_base()))
            return
        if path == "/openapi.json":
            self._json(openapi(self._public_base()))
            return
        if path == "/compile":
            self._challenge()
            return
        if path == "/.well-known/agent-phonebook.json":
            self._json(agent_phonebook())
            return
        if path in ("/", "/health"):
            raw = json.dumps(
                {
                    "service": "SpecPack x402 compile endpoint",
                    "paid_route": "POST /compile",
                    "price": "0.01 USDC (Base)",
                    "facilitator": FACILITATOR,
                }
            ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self._cors()
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
        else:
            self.send_error(404)

    def log_message(self, fmt, *args):
        print("%s - %s" % (self.address_string(), fmt % args), flush=True)


if __name__ == "__main__":
    srv = ThreadingHTTPServer((HOST, PORT), Handler)
    print("listening on %s:%d public_base=%s facilitator=%s" % (HOST, PORT, PUBLIC_BASE, FACILITATOR), flush=True)
    srv.serve_forever()
