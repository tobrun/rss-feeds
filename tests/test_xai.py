"""xAI news card layouts and identity across the x.ai to grok.com move."""

import unittest
from pathlib import Path

import xainews_blog

FIXTURE = Path(__file__).parent / "fixtures" / "xai_grok_browser.html"


class XaiNewsTests(unittest.TestCase):
    def setUp(self):
        self.posts = xainews_blog.parse_news_html(FIXTURE.read_text(), "https://grok.com/news")

    def test_card_layouts(self):
        self.assertEqual(
            [(p["title"], p["date"].date().isoformat(), p["description"]) for p in self.posts],
            [
                ("Lead story", "2026-12-02", "Lead summary."),
                ("Heading card", "2026-11-30", "Heading card"),
                ("Teaser", "2026-11-02", "Teaser summary."),
                ("List row", "2026-08-21", "List row"),
            ],
        )

    def test_moved_article_keeps_its_published_identity(self):
        history = [{"link": "https://x.ai/news/heading-card", "guid": "old-guid", "description": "Old summary."}]
        moved = xainews_blog.keep_published_identity(self.posts, history)[1]
        self.assertEqual(
            (moved["link"], moved["guid"], moved["description"]),
            ("https://grok.com/news/heading-card", "old-guid", "Old summary."),
        )


if __name__ == "__main__":
    unittest.main()
