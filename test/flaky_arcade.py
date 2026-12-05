"""A stand-in arcade for deploy.sh's retry tests.

Answers each PUT from a script of status codes given on the command line,
e.g. `502 201`, and repeats the last code once the script runs out.
Usage: python test/flaky_arcade.py <port> <code>...
"""
import http.server
import json
import sys

port, codes = int(sys.argv[1]), [int(c) for c in sys.argv[2:]]
calls = 0


class Handler(http.server.BaseHTTPRequestHandler):
    def do_PUT(self):
        global calls
        self.rfile.read(int(self.headers.get("Content-Length", 0)))
        code = codes[min(calls, len(codes) - 1)]
        calls += 1
        body = json.dumps({"status": code, "attempt": calls}).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        sys.stderr.write("flaky_arcade: " + fmt % args + "\n")
        sys.stderr.flush()


http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
