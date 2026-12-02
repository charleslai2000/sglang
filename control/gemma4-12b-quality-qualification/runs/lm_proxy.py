#!/home/ubuntu/venvs/sglang-3090/bin/python3
"""T021 — transport adapter between lm_eval and SGLang's completions API.

lm_eval's `local-completions` backend always encodes its request as a *batch* of
one, i.e. `"prompt": [[id, id, ...]]`, while SGLang's /v1/completions accepts a
string, a token list, or a list of strings — not a list of token lists. The two
other options were rejected deliberately:

  * `local-chat-completions` moves prompt rendering into the engine, which makes
    the prompts engine-dependent (and it cannot do loglikelihood at all);
  * `tokenized_requests=False` sends the chat history as JSON text to the
    completions endpoint.

So the harness keeps lm_eval's client-side tokenisation and unwraps the
one-element batch here. Nothing else is touched: the body is forwarded verbatim
otherwise, and the response is returned byte for byte.

    lm_proxy.py --listen 31911 --target 31901
"""

import argparse
import json
import sys
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class Handler(BaseHTTPRequestHandler):
    target = "http://127.0.0.1:31901"

    def _forward(self, method, body=None):
        req = urllib.request.Request(
            self.target + self.path,
            data=body,
            method=method,
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=3600) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    def do_GET(self):
        status, payload = self._forward("GET")
        self._send(status, payload)

    def _read_body(self):
        if self.headers.get("Transfer-Encoding", "").lower() == "chunked":
            chunks = []
            while True:
                line = self.rfile.readline().strip()
                size = int(line.split(b";")[0], 16)
                if size == 0:
                    self.rfile.readline()
                    break
                chunks.append(self.rfile.read(size))
                self.rfile.read(2)  # CRLF
            return b"".join(chunks)
        n = int(self.headers.get("content-length", 0))
        return self.rfile.read(n)

    def do_POST(self):
        raw = self._read_body()
        try:
            body = json.loads(raw)
        except Exception:
            body = None
        if body is not None and isinstance(body.get("prompt"), list):
            p = body["prompt"]
            # unwrap a one-element batch whose element is itself a prompt
            if (
                len(p) == 1
                and isinstance(p[0], list)
                and p[0]
                and isinstance(p[0][0], int)
            ):
                body["prompt"] = p[0]
                raw = json.dumps(body).encode()
        status, payload = self._forward("POST", raw)
        if status != 200:
            print(f"UPSTREAM {status}: {payload[:400]!r}", flush=True)
        self._send(status, payload)

    def _send(self, status, payload):
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *args):
        pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--listen", type=int, required=True)
    ap.add_argument("--target", type=int, required=True)
    a = ap.parse_args()
    Handler.target = f"http://127.0.0.1:{a.target}"
    srv = ThreadingHTTPServer(("127.0.0.1", a.listen), Handler)
    print(f"proxy 127.0.0.1:{a.listen} -> {Handler.target}", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
