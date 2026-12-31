"""Offline tests for the opt-in external renderer and its trust boundary."""

import io
import os
import pathlib
import socket
import sys
import unittest
from contextlib import redirect_stdout
from types import SimpleNamespace
from unittest.mock import patch

import requests

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))
import javascript_render_audit as jra

TARGET = "https://example.com/"
PUBLIC_DNS = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))]
RAW = "<html><title>Raw</title></html>"
REMOTE = "<html><title>Remote</title></html>"
REAL_SUMMARIZE = jra.summarize


def successful_body():
    return {
        "success": True,
        "data": {
            "rawHtml": REMOTE,
            "metadata": {
                "sourceURL": TARGET,
                "url": TARGET,
                "statusCode": 200,
                "contentType": "text/html; charset=utf-8",
                "proxyUsed": "basic",
            },
        },
    }


def vendor_response(body=None, status=200):
    return SimpleNamespace(status_code=status, json=lambda: body)


class FirecrawlSafetyTests(unittest.TestCase):
    def setUp(self):
        def mock_summary(html, url):
            self.assertEqual(url, TARGET)
            return {"title": "raw" if html == RAW else "remote"}

        self.raw_response = SimpleNamespace(
            status_code=200, url=TARGET, text=RAW,
            headers={"Content-Type": "text/html"},
        )
        for name, target, kwargs in (
            ("env", patch.dict(os.environ, {"FIRECRAWL_API_KEY": "test-key"}, clear=True), {}),
            ("dns", patch.object(socket, "getaddrinfo"), {"return_value": PUBLIC_DNS}),
            ("local", patch.object(jra, "safe_get"), {"return_value": self.raw_response}),
            ("cloud", patch.object(jra, "safe_post"), {"return_value": vendor_response(successful_body())}),
            ("summary", patch.object(jra, "summarize"), {"side_effect": mock_summary}),
            ("network", patch.object(requests.Session, "request"), {
                "side_effect": AssertionError("unexpected real HTTP call")}),
        ):
            mock = target.start()
            self.addCleanup(target.stop)
            if kwargs:
                mock.configure_mock(**kwargs)
            setattr(self, name, mock)

    def audit(self, **kwargs):
        provided = dict(renderer="firecrawl", approved_url=TARGET)
        provided.update(kwargs)
        return jra.audit(TARGET, **provided)

    def test_default_and_explicit_local_never_contact_cloud(self):
        with patch.object(jra, "load_html", return_value=(RAW, TARGET, {"error": None,
                                                                  "status": 200})), \
             patch.object(jra, "render_with_playwright", return_value=(None, "not installed")):
            for renderer in ("auto", "playwright"):
                result = jra.audit(TARGET, renderer=renderer)
                self.assertIsNone(result["rendered"])
                self.assertNotIn("firecrawl", result["render_error"].lower())
        self.cloud.assert_not_called()

    def test_missing_or_mismatched_approval_stops_before_io(self):
        for approval in (None, "", "https://other.example/"):
            with self.subTest(approval=approval):
                result = self.audit(approved_url=approval)
                self.assertIsNotNone(result["render_error"])
        self.dns.assert_not_called()
        self.local.assert_not_called()
        self.cloud.assert_not_called()

    def test_no_key_stops_before_http(self):
        with patch.dict(os.environ, {}, clear=True):
            result = self.audit()
        self.assertIn("FIRECRAWL_API_KEY", result["render_error"])
        self.local.assert_not_called()
        self.cloud.assert_not_called()

    def test_unsafe_and_provider_urls_never_leave_device(self):
        for target in (
            "https://user:password@example.com/", "https://example.com/?token=secret",
            "https://example.com/#secret", "https://example.com:8443/", "file:///tmp/a",
            "https://example.com\\@other.example/", "https://localhost/",
            "https://foo.linkedin.com/a", "https://x.com/handle", "https://127.0.0.1/",
        ):
            with self.subTest(target=target):
                result = jra.audit(target, renderer="firecrawl", approved_url=target)
                self.assertIsNotNone(result["render_error"])
                self.assertIsNone(result["url"])
        self.local.assert_not_called()
        self.cloud.assert_not_called()

    def test_private_mixed_and_unresolved_dns(self):
        for private in ("127.0.0.1", "10.0.0.2", "100.64.0.1", "169.254.169.254",
                        "::1", "fc00::1", "224.0.0.1", "::ffff:127.0.0.1",
                        "64:ff9b::7f00:1", "2002:7f00:1::"):
            with self.subTest(ip=private):
                self.dns.return_value = PUBLIC_DNS + [
                    (socket.AF_INET, socket.SOCK_STREAM, 6, "", (private, 443))]
                self.assertIsNotNone(self.audit()["render_error"])
        self.dns.side_effect = socket.gaierror("not resolved")
        self.assertIsNotNone(self.audit()["render_error"])
        self.local.assert_not_called()
        self.cloud.assert_not_called()

    def test_dns_changes_to_private_after_raw_fetch(self):
        self.dns.side_effect = [
            PUBLIC_DNS,
            [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.2", 443))],
        ]
        result = self.audit()
        self.assertIsNotNone(result["render_error"])
        self.local.assert_called_once()
        self.cloud.assert_not_called()

    def test_raw_failure_redirect_and_non_html_block_cloud(self):
        bad_raw = [
            SimpleNamespace(status_code=206, url=TARGET, text=RAW,
                            headers={"Content-Type": "text/html"}),
            SimpleNamespace(status_code=302, url=TARGET, text=RAW,
                            headers={"Content-Type": "text/html"}),
            SimpleNamespace(status_code=404, url=TARGET, text=RAW,
                            headers={"Content-Type": "text/html"}),
            SimpleNamespace(status_code=200, url="https://other.example/", text=RAW,
                            headers={"Content-Type": "text/html"}),
            SimpleNamespace(status_code=200, url=TARGET, text=RAW,
                            headers={"Content-Type": "application/pdf"}),
        ]
        for bad in bad_raw:
            with self.subTest(status=bad.status_code, url=bad.url):
                self.local.return_value = bad
                result = self.audit()
                self.assertIsNotNone(result["fetch_error"])
        self.local.side_effect = requests.exceptions.Timeout("secret")
        self.assertNotIn("secret", self.audit()["fetch_error"])
        self.cloud.assert_not_called()

    def test_valid_payload_and_unverified_remote_result(self):
        result = self.audit()
        self.assertIsNone(result["render_error"])
        self.assertIsNone(result["rendered"])
        self.assertFalse(result["render_verified"])
        self.assertEqual(result["diffs"], [])
        self.assertEqual(result["remote_diffs"], [
            {"field": "title", "raw": "raw", "remote": "remote"}
        ])
        self.assertEqual(result["remote_summary"], {"title": "remote"})
        self.local.assert_called_once()
        self.assertFalse(self.local.call_args.kwargs["allow_redirects"])
        self.cloud.assert_called_once()
        self.assertEqual(self.cloud.call_args.args, (jra.FIRECRAWL_URL,))
        args = self.cloud.call_args.kwargs
        self.assertFalse(args["allow_redirects"])
        self.assertEqual(args["max_response_bytes"], 5 * 1024 * 1024)
        self.assertEqual(args["headers"], {"Authorization": "Bearer test-key",
                                          "Accept": "application/json"})
        self.assertEqual(args["json"], {
            "url": TARGET, "formats": ["rawHtml"], "maxAge": 0,
            "storeInCache": False, "timeout": 30000,
            "timeoutBehavior": "fail", "proxy": "basic", "includeFrames": False,
        })

    def test_zdr_explicit_and_no_retry(self):
        self.cloud.return_value = vendor_response({"error": "secret"}, 403)
        result = self.audit(zero_data_retention=True)
        self.assertTrue(result["zero_data_retention_requested"])
        self.assertTrue(self.cloud.call_args.kwargs["json"]["zeroDataRetention"])
        self.assertIn("403", result["render_error"])
        self.assertNotIn("secret", result["render_error"])
        self.cloud.assert_called_once()

    def test_errors_and_partial_results_fail_closed(self):
        invalid = [
            None, [], {"success": False}, {"success": True, "data": []},
            {"success": True, "data": {"rawHtml": REMOTE}},
        ]
        for field, value in (
            ("statusCode", 403), ("statusCode", 206), ("statusCode", "200"), ("statusCode", True),
            ("url", "https://other.example/"), ("url", None),
            ("sourceURL", "https://other.example/"), ("contentType", "application/json"),
            ("provider", {}), ("warning", "injection payload"),
            ("error", "injection payload"), ("partial", True),
            ("cacheState", "hit"), ("proxyUsed", "enhanced"),
        ):
            body = successful_body()
            body["data"]["metadata"][field] = value
            invalid.append(body)
        for value in ("", [], {"html": "bad"}, "<title>test-key</title>",
                      "a" * (jra.FIRECRAWL_RESPONSE_LIMIT + 1)):
            body = successful_body()
            body["data"]["rawHtml"] = value
            invalid.append(body)
        body = successful_body()
        body["data"]["warning"] = "secret"
        invalid.append(body)
        for body in invalid:
            with self.subTest(index=invalid.index(body)):
                self.cloud.return_value = vendor_response(body)
                result = self.audit()
                self.assertIsNotNone(result["render_error"])
                self.assertIsNone(result["remote_summary"])
                self.assertEqual(result["remote_diffs"], [])
                self.assertNotIn("injection payload", result["render_error"])

    def test_transport_failure_no_retries_and_no_leaked_error(self):
        self.cloud.side_effect = requests.exceptions.Timeout("secret")
        result = self.audit()
        self.assertNotIn("secret", result["render_error"])
        self.cloud.assert_called_once()


    def test_actual_html_parser_and_local_output_contract(self):
        self.summary.side_effect = REAL_SUMMARIZE
        self.raw_response.text = (
            '<html><head><title>Raw</title><link rel="canonical" href="/"></head>'
            '<body><h1>Original</h1></body></html>'
        )
        body = successful_body()
        body["data"]["rawHtml"] = (
            '<html><head><title>Remote</title><link rel="canonical" href="/"></head>'
            '<body><h1>Original</h1><h1>Additional</h1><p>More visible text here.</p></body></html>'
        )
        self.cloud.return_value = vendor_response(body)
        result = self.audit()
        self.assertEqual(result["raw"]["title"], "Raw")
        self.assertEqual(result["remote_summary"]["title"], "Remote")
        self.assertEqual(result["remote_summary"]["h1_count"], 2)
        self.assertGreater(result["remote_summary"]["word_count"], result["raw"]["word_count"])
        self.assertEqual(result["remote_summary"]["canonical"], TARGET)
        self.assertIsNone(result["rendered"])
        self.assertFalse(result["render_verified"])
        self.cloud.reset_mock()
        with patch.object(jra, "load_html", return_value=(self.raw_response.text, TARGET,
                                                          {"error": None, "status": 200,
                                                           "url": TARGET,
                                                           "headers": {"content-type":"text/html"}})), \
             patch.object(jra, "render_with_playwright", return_value=(body["data"]["rawHtml"], None)):
            local = jra.audit(TARGET)
        self.assertEqual(local["rendered"]["h1_count"], 2)
        self.assertTrue(any(diff["field"] == "h1_count" for diff in local["diffs"]))
        self.assertNotIn("remote_summary", local)
        self.cloud.assert_not_called()

    def test_cli_exit_nonzero_on_unapproved_cloud_request(self):
        args = ["javascript_render_audit.py", TARGET, "--renderer", "firecrawl", "--json"]
        with patch.object(sys, "argv", args), redirect_stdout(io.StringIO()) as output:
            with self.assertRaises(SystemExit) as exc:
                jra.main()
        self.assertEqual(exc.exception.code, 1)
        self.assertIn("explicit approval", output.getvalue())
        self.cloud.assert_not_called()


if __name__ == "__main__":
    unittest.main()
