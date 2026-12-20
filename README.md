# SpecPack x402 compile endpoint

Paid OpenAPI -> MCP compilation over [x402](https://x402.org) (v2), USDC on Base.
$0.01 per compile. Runs on the standard library plus `specpack-mcp` (MIT).

    POST /compile        402 challenge until a PAYMENT-SIGNATURE header arrives,
                         then verify + settle via the facilitator and compile.
    GET  /compile        same 402 challenge (readable)
    GET  /.well-known/x402   discovery manifest
    GET  /openapi.json   OpenAPI 3.1 document of the paid route
    GET  /health         liveness

## Run

    pip install -r requirements.txt
    X402_HOST=0.0.0.0 X402_PORT=8091 python server.py

Environment:

- `X402_PORT` (or `PORT`) - listen port, default 8091
- `X402_HOST` - bind address, default 127.0.0.1
- `X402_SPECPACK_BIN` - specpack executable, default `specpack` on PATH
- `X402_FACILITATOR` - x402 facilitator, default https://facilitator.payai.network

Payments go to `0xA26D01057A4aA2CD04e45Bf7B09D76adC3f6E4c1` (USDC on Base).
No secrets are needed; the facilitator is keyless.
