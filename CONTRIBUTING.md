# Contributing to OneMinus + Buds (Linux)

## Clean-Room & Safety Standards

1. All contributions must be original MIT-licensed source code. Do not submit decompiled vendor APKs, proprietary firmware blobs, or OEM brand logos/trademarks.
2. Preserve the `0x03xx` OTA firmware command guardrail in `oneminus_buds/services/session.py` and `/api/raw`.
3. Keep the HTTP/WebSocket server strictly bound to `127.0.0.1` loopback.
4. Run the full test suite before opening a PR:

```bash
./start.sh --test
```
