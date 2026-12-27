"""Font cache and UI resources. No network unless CHAMELEON_TEST_FONTS=1."""
import hashlib
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import quote

from chameleon import chromium, webfonts


class InterfaceResourceTests(unittest.TestCase):
    def test_only_direct_css_and_js_siblings_are_inlined(self):
        with tempfile.TemporaryDirectory() as folder:
            ui = Path(folder)
            (ui / "index.html").write_text(
                "<style><!-- include: theme.css --></style>"
                "<script><!-- include: scripts.min.js --></script>"
                "<!-- include: ../outside.js --><!-- include: data.json -->", encoding="utf-8")
            (ui / "theme.css").write_text("/* Ещё */", encoding="utf-8")
            (ui / "scripts.min.js").write_text("/* <!-- include: theme.css --> */", encoding="utf-8")
            self.assertEqual(chromium._read_interface(ui),
                             "<style>/* Ещё */</style><script>/* <!-- include: theme.css --> */</script>"
                             "<!-- include: ../outside.js --><!-- include: data.json -->")

    def test_offline_start_uses_local_fonts_before_downloading(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(webfonts.threading, "Thread") as thread:
            self.assertEqual(chromium.interface_html(font_cache=Path(folder)), chromium.interface_html())
            thread.return_value.start.assert_called_once_with()
            self.assertTrue(thread.call_args.kwargs["daemon"])
            self.assertIs(thread.call_args.kwargs["target"], webfonts._download)


class FontCacheTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.directory = Path(self.folder.name)
        self.data = b"wOF2" + bytes(32)
        self.face = webfonts._Face("Manrope", "latin", "test.woff2", len(self.data),
                                   hashlib.sha256(self.data).hexdigest())

    def test_persist_verified_face_and_skip_network_on_next_launch(self):
        with patch("requests.Session") as session, patch.object(webfonts, "_FACES", (self.face,)):
            get = session.return_value.__enter__.return_value.get
            response = get.return_value.__enter__.return_value
            response.status_code = 200
            response.iter_content.return_value = [self.data[:4], self.data[4:]]
            webfonts._download(self.directory, [self.face])
            self.assertFalse(get.call_args.kwargs["allow_redirects"])
            self.assertEqual((self.directory / self.face.filename).read_bytes(), self.data)
            with patch.object(webfonts.threading, "Thread") as thread:
                self.assertIn("unicode-range", webfonts.session_styles(self.directory))
                thread.assert_not_called()
            get.assert_called_once()

    def test_redirect_truncation_oversize_and_wrong_hash_preserve_cache(self):
        dest = self.directory / self.face.filename
        dest.write_bytes(self.data)
        cases = ((302, self.data), (200, self.data[:-1]), (200, self.data + b"!"),
                 (200, self.data[:-1] + b"!"))
        with patch("requests.Session") as session, patch.object(webfonts.log, "warning"):
            response = session.return_value.__enter__.return_value.get.return_value.__enter__.return_value
            for status, data in cases:
                with self.subTest(status=status, length=len(data)):
                    response.status_code = status
                    response.iter_content.return_value = [data]
                    webfonts._download(self.directory, [self.face])
                    self.assertEqual(dest.read_bytes(), self.data)
                    self.assertEqual(list(self.directory.iterdir()), [dest])

    def test_corrupted_cache_never_enters_css(self):
        (self.directory / self.face.filename).write_bytes(self.data[:-1] + b"!")
        with patch.object(webfonts, "_FACES", (self.face,)), patch.object(webfonts.threading, "Thread") as thread:
            self.assertEqual(webfonts.session_styles(self.directory), "")
            thread.return_value.start.assert_called_once_with()

    def test_offline_download_failure_leaves_no_temporary_files(self):
        with patch("requests.Session") as session:
            session.return_value.__enter__.return_value.get.side_effect = TimeoutError()
            webfonts._download(self.directory, [self.face])
        self.assertEqual(list(self.directory.iterdir()), [])

    @unittest.skipUnless(os.environ.get("CHAMELEON_TEST_FONTS") == "1", "live Google Fonts test disabled")
    def test_google_fonts_and_cached_page_fit_webengine(self):
        webfonts._download(self.directory, list(webfonts._FACES))
        with patch.object(webfonts.threading, "Thread") as thread:
            html = chromium.interface_html(font_cache=self.directory)
            thread.assert_not_called()
        self.assertEqual(html.count("data:font/woff2;base64,d09GMg"), 6)
        self.assertLess(len(quote(html, safe="")), 2 * 1024 * 1024 - 64)
