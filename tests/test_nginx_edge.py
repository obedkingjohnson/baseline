#!/usr/bin/env python3
"""Nginx edge checks that do not need the running stack.

Covers the self-signed HSTS default, the port 80 redirect, and compose
publishing. Run from anywhere: python3 tests/test_nginx_edge.py
"""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


class NginxEdgeConfigTest(unittest.TestCase):
    def test_port_80_is_published_and_redirects_temporarily(self):
        compose = (REPO / "docker-compose.yml").read_text()
        nginx = (REPO / "nginx/nginx.conf").read_text()
        dockerfile = (REPO / "nginx/Dockerfile").read_text()
        self.assertIn('"80:80"', compose)
        self.assertIn('"443:443"', compose)
        self.assertIn('HSTS_HEADER: "${HSTS_HEADER:-max-age=0}"', compose)
        self.assertIn("listen 80 default_server;", nginx)
        self.assertIn("listen [::]:80 default_server;", nginx)
        self.assertIn("return 302 https://$host$request_uri;", nginx)
        self.assertNotIn("return 301", nginx)
        self.assertIn("EXPOSE 80 443", dockerfile)
        self.assertIn("COPY nginx/snippets/ /etc/nginx/snippets/", dockerfile)

    def test_static_hsts_default_is_zero(self):
        headers = (REPO / "nginx/snippets/security-headers.conf").read_text()
        hsts = (REPO / "nginx/snippets/hsts.conf").read_text()
        self.assertIn("include /etc/nginx/snippets/hsts.conf;", headers)
        header_lines = [ln.strip() for ln in headers.splitlines() if ln.startswith("add_header")]
        self.assertTrue(header_lines)
        self.assertFalse(any("63072000" in ln or "Strict-Transport-Security" in ln for ln in header_lines))
        directives = [ln.strip() for ln in hsts.splitlines() if ln.startswith("add_header")]
        self.assertEqual(
            directives,
            ['add_header Strict-Transport-Security "max-age=0" always;'],
        )
        self.assertIn("max-age=63072000; includeSubDomains", hsts)

    def test_generated_env_defaults_hsts_to_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "env"
            subprocess.run(
                [sys.executable, str(REPO / "scripts/gen-test-env.py"), str(out)],
                check=True,
                cwd=REPO,
            )
            self.assertIn("HSTS_HEADER=max-age=0\n", out.read_text())


class NginxEntrypointHstsTest(unittest.TestCase):
    def render(self, extra=None, letsencrypt=False):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        le_dir = root / "le"
        ssl_dir = root / "ssl"
        snip = root / "snippets"
        le_dir.mkdir()
        ssl_dir.mkdir()
        snip.mkdir()
        if letsencrypt:
            (le_dir / "fullchain.pem").write_text("dummy\n")
            (le_dir / "privkey.pem").write_text("dummy\n")
        env = os.environ.copy()
        env.pop("HSTS_HEADER", None)
        env.update({
            "DOMAIN_NAME": "baseline.example.com",
            "NGINX_RENDER_ONLY": "1",
            "LE_DIR": str(le_dir),
            "SELF_SIGNED_DIR": str(ssl_dir),
            "SSL_SNIPPET_PATH": str(snip / "ssl-certificate.conf"),
            "HSTS_SNIPPET_PATH": str(snip / "hsts.conf"),
        })
        if extra:
            env.update(extra)
        proc = subprocess.run(
            ["sh", str(REPO / "nginx/docker-entrypoint.sh")],
            env=env,
            capture_output=True,
            text=True,
            cwd=REPO,
            timeout=30,
        )
        hsts_path = snip / "hsts.conf"
        body = hsts_path.read_text() if hsts_path.exists() else ""
        return proc, body, (snip / "ssl-certificate.conf").read_text() if (snip / "ssl-certificate.conf").exists() else ""

    def assert_hsts(self, body, value):
        directives = [ln.strip() for ln in body.splitlines() if ln.startswith("add_header")]
        self.assertEqual(
            directives,
            [f'add_header Strict-Transport-Security "{value}" always;'],
        )

    def test_self_signed_sends_max_age_zero(self):
        proc, body, ssl = self.render()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assert_hsts(body, "max-age=0")
        self.assertIn("fullchain.pem", ssl)
        self.assertNotIn("ssl_stapling on", ssl)

    def test_self_signed_clamps_a_long_policy(self):
        proc, body, _ssl = self.render(
            extra={"HSTS_HEADER": "max-age=63072000; includeSubDomains"}
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assert_hsts(body, "max-age=0")
        self.assertIn("ignored while the certificate is self-signed", proc.stderr)

    def test_letsencrypt_keeps_max_age_zero_until_opt_in(self):
        proc, body, ssl = self.render(letsencrypt=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assert_hsts(body, "max-age=0")
        self.assertIn("ssl_stapling on", ssl)

    def test_letsencrypt_honors_explicit_long_policy(self):
        value = "max-age=63072000; includeSubDomains"
        proc, body, _ssl = self.render(extra={"HSTS_HEADER": value}, letsencrypt=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assert_hsts(body, value)

    def test_invalid_header_is_rejected(self):
        proc, body, _ssl = self.render(
            extra={"HSTS_HEADER": 'max-age=0"; add_header X-Evil yes'},
            letsencrypt=True,
        )
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("invalid HSTS_HEADER", proc.stderr)
        self.assertNotIn("X-Evil", body)


if __name__ == "__main__":
    unittest.main()
