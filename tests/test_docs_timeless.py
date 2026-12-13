"""Docs stay free of calendar dates and of article links."""

import re
from pathlib import Path

_DOCS = [Path("README.md"), *Path("docs").glob("*.md")]
_YEAR = re.compile(r"\b(?:19|20)\d{2}\b")
_ARTICLE = re.compile(r"medium\.com|substack\.com", re.IGNORECASE)


def test_docs_have_no_dates_or_article_links() -> None:
    for path in _DOCS:
        text = path.read_text(encoding="utf-8")
        assert _YEAR.search(text) is None, path
        assert _ARTICLE.search(text) is None, path


def test_funding_file_matches_the_required_channels() -> None:
    text = Path(".github/FUNDING.yml").read_text(encoding="utf-8")
    assert "github: [santoshshinde2012]" in text
    assert "buy_me_a_coffee: santoshshin" in text


def test_readme_links_buy_me_a_coffee() -> None:
    text = Path("README.md").read_text(encoding="utf-8")
    assert "https://buymeacoffee.com/santoshshin" in text
