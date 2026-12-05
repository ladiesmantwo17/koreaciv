"""API keys never reach logs, errors or manifests (pipeline/core/fetch.py redact())."""

import unittest

from pipeline.core.fetch import redact


class RedactTest(unittest.TestCase):
    def test_masks_the_value_and_keeps_the_name(self):
        url = "https://kosis.kr/openapi/x.do?method=getList&apiKey=ABC%2Bdef==&orgId=101"
        self.assertEqual(redact(url), "https://kosis.kr/openapi/x.do?method=getList&apiKey=REDACTED&orgId=101")
        self.assertEqual(redact("https://x/y?serviceKey=zz&a=1"), "https://x/y?serviceKey=REDACTED&a=1")

    def test_masks_an_ecos_key_in_the_path(self):
        url = "https://ecos.bok.or.kr/api/StatisticSearch/ABC123XYZ/json/kr/1/100/200Y001/A/2015/2024"
        self.assertEqual(redact(url), "https://ecos.bok.or.kr/api/StatisticSearch/REDACTED/json/kr/1/100/200Y001/A/2015/2024")

    def test_masks_an_r_one_key(self):
        url = "https://www.reb.or.kr/r-one/openapi/SttsApiTblData.do?KEY=ABC123&Type=json&STATBL_ID=A_2024_00045"
        self.assertEqual(redact(url), "https://www.reb.or.kr/r-one/openapi/SttsApiTblData.do?KEY=REDACTED&Type=json&STATBL_ID=A_2024_00045")
        self.assertEqual(redact("https://x.kr/a?monkey=1"), "https://x.kr/a?monkey=1", "only a whole 'key' parameter")

    def test_masks_dart_and_sgis_credentials(self):
        self.assertEqual(redact("https://opendart.fss.or.kr/api/list.json?crtfc_key=AB12&corp_code=1"),
                         "https://opendart.fss.or.kr/api/list.json?crtfc_key=REDACTED&corp_code=1")
        self.assertEqual(redact("https://sgisapi.kostat.go.kr/OpenAPI3/auth/authentication.json?consumer_key=K1&consumer_secret=S2"),
                         "https://sgisapi.kostat.go.kr/OpenAPI3/auth/authentication.json?consumer_key=REDACTED&consumer_secret=REDACTED")
        self.assertEqual(redact("https://sgisapi.kostat.go.kr/x.json?accessToken=T3&year=2024"),
                         "https://sgisapi.kostat.go.kr/x.json?accessToken=REDACTED&year=2024")

    def test_leaves_other_urls_alone(self):
        url = "https://example.org/file.csv?year=2024"
        self.assertEqual(redact(url), url)


if __name__ == "__main__":
    unittest.main()
