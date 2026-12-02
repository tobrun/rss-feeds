import argparse
import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup
from feedgen.feed import FeedGenerator

from dates import parse_date
from dynamic_pages import fetch_rendered
from feed_history import load_feed_history, merge_feed_history, require_posts
from utils import (
    deserialize_entries,
    load_cache,
    merge_entries,
    save_cache,
    save_rss_feed,
    setup_feed_links,
    setup_logging,
    sort_posts_for_feed,
)

logger = setup_logging()

FEED_NAME = "xainews"
BLOG_URL = "https://x.ai/news"
# x.ai/news redirects to the company site; product posts moved to grok.com.
LISTING_URLS = (BLOG_URL, "https://grok.com/news")
ARTICLE_SELECTOR = "a[href*='/news/']"
HEADING_SELECTOR = "h1, h2, h3, h4"
# Title position in cards without a heading, relative to the article link:
# x.ai list row, grok.com list teaser, grok.com lead story.
SPAN_TITLE_SELECTORS = (
    ":scope > span:has(> span > time) + span",
    ":scope > time + span > span:nth-of-type(2)",
    ":scope > span > span:first-child > span:nth-of-type(2)",
)
DATE_TEXT = re.compile(r"\b(?:\d{1,2} [A-Za-z]{3,9} \d{4}|[A-Za-z]{3,9}\.? \d{1,2},? \d{4})\b")


def fetch_news_content(url=BLOG_URL):
    """Load news links through the shared dynamic-page fetcher."""
    return fetch_rendered(url, ARTICLE_SELECTOR)


def article_slug(link):
    """Identify an article across the domains it has been published under."""
    return link.rstrip("/").rsplit("/", 1)[-1]


def parse_news_html(html_content, base_url=BLOG_URL):
    """Read dated article cards from either news listing.

    How:
    1. Take the list item around each article link when it holds only that article.
    2. Read the title from a heading, or from the known span layouts.
    3. Skip links without a title or date, such as the model release timeline.
    """
    posts = {}
    for anchor in BeautifulSoup(html_content, "html.parser").select(ARTICLE_SELECTOR):
        card = anchor.find_parent(["li", "article"])
        if card is None or len({a["href"] for a in card.select(ARTICLE_SELECTOR)}) > 1:
            card = anchor
        title_node = card.select_one(HEADING_SELECTOR)
        summary_node = None
        if title_node is None:
            title_node = next(filter(None, (anchor.select_one(s) for s in SPAN_TITLE_SELECTORS)), None)
            if title_node is None:
                continue
            summary_node = title_node.find_next_sibling("span")
        time = card.select_one("time[datetime]")
        match = DATE_TEXT.search(card.get_text(" ", strip=True))
        if not (time or match):
            continue
        title = title_node.get_text(" ", strip=True)
        summary = summary_node.get_text(" ", strip=True) if summary_node else ""
        link = urljoin(base_url, anchor["href"])
        posts[link] = {
            "title": title,
            "link": link,
            "date": parse_date(time["datetime"] if time else match.group()),
            "description": summary or title,
            "category": "News",
        }
    return list(posts.values())


def keep_published_identity(posts, history):
    """Carry GUIDs and richer descriptions over from already published items."""
    published = {article_slug(entry["link"]): entry for entry in history}
    for post in posts:
        previous = published.get(article_slug(post["link"]))
        if previous:
            post["guid"] = previous.get("guid") or previous["link"]
            if post["description"] == post["title"]:
                post["description"] = previous["description"]
    return posts


def fetch_new_articles():
    """Collect both listings; either one yielding nothing fails the run."""
    posts = {}
    for url in LISTING_URLS:
        for post in require_posts(parse_news_html(fetch_news_content(url), url)):
            posts.setdefault(article_slug(post["link"]), post)
    return list(posts.values())


def generate_rss_feed(articles):
    """Generate RSS feed from news articles."""
    fg = FeedGenerator()
    fg.title("xAI News")
    fg.description("Latest news and updates from xAI")
    fg.language("en")

    fg.author({"name": "xAI"})
    fg.subtitle("Latest updates from xAI")
    setup_feed_links(fg, blog_url=BLOG_URL, feed_name=FEED_NAME)

    # Sort articles for correct feed order (newest first in output)
    articles_sorted = sort_posts_for_feed(articles, date_field="date")

    for article in articles_sorted:
        fe = fg.add_entry()
        fe.title(article["title"])
        fe.description(article["description"])
        fe.link(href=article["link"])
        fe.published(article["date"])
        fe.category(term=article["category"])
        fe.id(article.get("guid") or article["link"])

    logger.info("Successfully generated RSS feed")
    return fg


def main(full_reset=False):
    """Main function to generate RSS feed from xAI's news page.

    Args:
        full_reset: If True, ignore cache and fetch fresh.
                   If False, merge with cached articles.
    """
    try:
        cache = load_cache(FEED_NAME)
        cached_articles = merge_entries(deserialize_entries(cache.get("entries", [])), load_feed_history(FEED_NAME))

        if full_reset or not cached_articles:
            mode = "full reset" if full_reset else "no cache exists"
            logger.info(f"Running full fetch ({mode})")
        else:
            logger.info("Running incremental update")

        # Both listings are JS-rendered
        new_articles = keep_published_identity(fetch_new_articles(), load_feed_history(FEED_NAME))

        # Merge with cache or use fresh articles
        if cached_articles and not full_reset:
            articles = merge_entries(new_articles, cached_articles)
        else:
            articles = new_articles

        articles = merge_feed_history(new_articles, FEED_NAME)

        # Generate and save RSS feed
        feed = generate_rss_feed(articles)
        save_rss_feed(feed, FEED_NAME)
        save_cache(FEED_NAME, articles)

        logger.info(f"Successfully generated RSS feed with {len(articles)} articles")
        return True

    except Exception as e:
        logger.error(f"Failed to generate RSS feed: {e!s}")
        return False


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generate xAI News RSS feed")
    parser.add_argument("--full", action="store_true", help="Force full reset (fetch all articles)")
    args = parser.parse_args()
    raise SystemExit(0 if main(full_reset=args.full) else 1)
