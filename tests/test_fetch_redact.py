"""API keys never reach logs, errors or manifests (pipeline/core/fetch.py redact())."""

import unittest

from pipeline.core.fetch import redact


class RedactTest(unittest.TestCase):
    def test_masks_the_value_and_keeps_the_name(self):
        url = "https://kosis.kr/openapi/x.do?method=getList&apiKey=ABC%2Bdef==&orgId=101"
        self.assertEqual(redact(url), "https://kosis.kr/openapi/x.do?method=getList&apiKey=REDACTED&orgId=101")
        self.assertEqual(redact("https://x/y?serviceKey=zz&a=1"), "https://x/y?serviceKey=REDACTED&a=1")

    def test_leaves_other_urls_alone(self):
        url = "https://example.org/file.csv?year=2024"
        self.assertEqual(redact(url), url)


if __name__ == "__main__":
    unittest.main()
