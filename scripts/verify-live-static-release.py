#!/usr/bin/env python3
"""Read-only post-switch health check for reviewed Miono.live static bytes."""

import argparse
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import ipaddress
from pathlib import Path
import runpy
import ssl
import subprocess
import tempfile
from threading import Thread
import unittest

HOST = "miono.live"
ROUTES = runpy.run_path(str(Path(__file__).with_name("smoke-static-release.py")))["ROUTES"]


def digest(data):
    return hashlib.sha256(data).hexdigest()


def fetch(route, *, address=None, port=443, certificate=None):
    cmd = ["curl", "-q", "--silent", "--show-error", "--noproxy", "*",
           "--proto", "=https", "--connect-timeout", "5", "--max-time", "12",
           "--max-filesize", "2097152", "--header", "Accept-Encoding: identity",
           "--write-out", "%{http_code}"]
    if address is not None:
        ip = ipaddress.ip_address(address)
        endpoint = f"[{ip}]" if ip.version == 6 else str(ip)
        cmd += ["--resolve", f"{HOST}:{port}:{endpoint}"]
    if certificate:
        cmd += ["--cacert", str(certificate)]
    authority = HOST if port == 443 else f"{HOST}:{port}"
    result = subprocess.run(cmd + [f"https://{authority}{route}"],
                            capture_output=True, timeout=15)
    if result.returncode:
        raise ValueError(f"TLS or transport failed for {route} (curl {result.returncode})")
    if result.stdout[-3:] != b"200":
        raise ValueError(f"expected direct HTTP 200 for {route}; got {result.stdout[-3:].decode('ascii')}")
    return result.stdout[:-3]


def candidate_hashes(root):
    root = root.resolve(strict=True)
    hashes = {}
    # Only small, known public pages/styles. Never fetch the private feed or APK.
    for route, (rel, _) in ROUTES.items():
        f = root / rel
        if f.resolve(strict=True) != f or not f.is_file() or not 0 < f.stat().st_size <= 2097152:
            raise ValueError(f"invalid candidate file for {route}")
        hashes[route] = digest(f.read_bytes())
    return hashes


def reviewed_public_status(candidate, previous=None, *, address=None, port=443, certificate=None):
    wanted = candidate_hashes(candidate)
    served = {route: digest(fetch(route, address=address, port=port, certificate=certificate))
              for route in wanted}
    if served == wanted:
        return "candidate", served
    old = candidate_hashes(previous) if previous is not None else None
    if old is not None and served == old:
        return "previous-reviewed", served
    mismatches = [route for route in wanted if served[route] != wanted[route]]
    raise ValueError("public response matches neither complete reviewed tree: " + ", ".join(mismatches))


def verify(root, *, origin_address, public_address=None, public_port=443,
           origin_port=443, certificate=None):
    hashes = candidate_hashes(root)
    for label, address, port in (("public", public_address, public_port),
                                 ("origin", origin_address, origin_port)):
        for route, expected in hashes.items():
            try:
                actual = digest(fetch(route, address=address, port=port, certificate=certificate))
            except ValueError as issue:
                raise ValueError(f"{label}: {issue}") from issue
            if actual != expected:
                raise ValueError(f"{label}: bytes differ from reviewed candidate at {route}")
    return hashes


class HttpsFixture(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="miono-https-fixture-")
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.root = root / "site"
        self.root.mkdir()
        self.cert = root / "cert.pem"
        key = root / "key.pem"
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
                        "-days", "1", "-subj", "/CN=miono.live",
                        "-addext", "subjectAltName=DNS:miono.live",
                        "-out", str(self.cert), "-keyout", str(key)],
                        check=True, capture_output=True, timeout=15)
        self.outputs = {}
        for route, (rel, _) in ROUTES.items():
            p = self.root / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            body = ("candidate " + route).encode()
            p.write_bytes(body)
            self.outputs[route] = (200, body)
        self.origin = self.serve(self.outputs, key)
        self.public_override = dict(self.outputs)
        self.public = self.serve(self.public_override, key)

    def serve(self, responses, key):
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                code, body = responses.get(self.path, (404, b"missing"))
                self.send_response(code)
                if code == 302:
                    self.send_header("Location", "/")
                # libcurl must see a complete response before the fixture closes TLS.
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_):
                pass

        srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.load_cert_chain(self.cert, key)
        srv.socket = tls.wrap_socket(srv.socket, server_side=True)
        thread = Thread(target=srv.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        return srv.server_port

    def run_gate(self, *, trust=True):
        return verify(self.root, origin_address="127.0.0.1", public_address="127.0.0.1",
                      public_port=self.public, origin_port=self.origin,
                      certificate=self.cert if trust else None)

    def test_both_endpoints_match(self):
        self.assertEqual(set(self.run_gate()), set(ROUTES))

    def test_public_redirect_rejected(self):
        self.public_override["/other/"] = (302, b"")
        with self.assertRaisesRegex(ValueError, "public:.*302"):
            self.run_gate()

    def test_wrong_origin_bytes_rejected(self):
        self.outputs["/miono-site.css"] = (200, b"stale bytes")
        with self.assertRaisesRegex(ValueError, "origin: bytes differ"):
            self.run_gate()

    def test_untrusted_tls_rejected(self):
        with self.assertRaisesRegex(ValueError, "TLS or transport failed"):
            self.run_gate(trust=False)

    def test_main_receipt_candidate(self):
        result, _ = reviewed_public_status(self.root, address="127.0.0.1",
                                           port=self.public, certificate=self.cert)
        self.assertEqual(result, "candidate")

    def test_main_receipt_previous_not_deployed_and_mixed_refused(self):
        previous = self.root.parent / "previous"
        previous.mkdir()
        for route, (rel, _) in ROUTES.items():
            p = previous / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(("previous " + route).encode())
            self.public_override[route] = (200, p.read_bytes())
        args = dict(address="127.0.0.1", port=self.public, certificate=self.cert)
        result, _ = reviewed_public_status(self.root, previous, **args)
        self.assertEqual(result, "previous-reviewed")
        self.public_override["/miono-site.css"] = self.outputs["/miono-site.css"]
        with self.assertRaisesRegex(ValueError, "neither complete reviewed tree"):
            reviewed_public_status(self.root, previous, **args)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--candidate", type=Path)
    parser.add_argument("--origin-ip")
    parser.add_argument("--public-receipt", action="store_true")
    parser.add_argument("--previous", type=Path)
    args = parser.parse_args()
    if args.self_test:
        result = unittest.TextTestRunner(verbosity=2).run(
            unittest.defaultTestLoader.loadTestsFromTestCase(HttpsFixture))
        raise SystemExit(0 if result.wasSuccessful() else 1)
    if args.candidate is None:
        parser.error("reviewed site directory is required")
    if args.public_receipt == bool(args.origin_ip):
        parser.error("choose automatic public receipt or manual verified-origin parity")
    if args.previous is not None and not args.public_receipt:
        parser.error("previous reviewed tree applies only to public receipt")
    try:
        if args.public_receipt:
            state, routes = reviewed_public_status(args.candidate, args.previous)
            if state == "candidate":
                print("PUBLIC_RECEIPT=candidate: all reviewed route bytes observed over public HTTPS.")
            else:
                print("PUBLIC_RECEIPT=previous-reviewed: candidate bytes are not live.")
        else:
            routes = verify(args.candidate, origin_address=args.origin_ip)
            print(f"HTTPS health gate passed: {len(routes)} reviewed routes match at public and origin.")
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f"HTTPS health gate failed: {error}\n")
    for route, checksum in sorted(routes.items()):
        print(f"{checksum}  {route}")
