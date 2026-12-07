# SPDX-License-Identifier: LGPL-2.1-or-later

import unittest
import urllib.error
from unittest.mock import patch

import Help


class TestHelp(unittest.TestCase):
    def test_underscore_page_without_path(self):
        self.assertEqual(Help.underscore_page("Part Box"), "Part_Box")

    def test_underscore_page_with_path(self):
        self.assertEqual(Help.underscore_page("wiki/Part Box"), "wiki/Part_Box")

    def test_offline_falls_back_to_english_page(self):
        for error in (urllib.error.URLError("offline"), TimeoutError(), OSError("ssl")):
            with patch("Help.urllib.request.urlopen", side_effect=error):
                self.assertEqual(
                    Help.location_url("https://localized.example/p", "https://english.example/p"),
                    ("https://english.example/p", ""),
                )

    def test_requests_have_a_timeout(self):
        with patch("Help.urllib.request.urlopen", side_effect=OSError) as urlopen:
            Help.location_url("https://localized.example/p", "https://english.example/p")
        self.assertIsNotNone(urlopen.call_args.kwargs.get("timeout"))
