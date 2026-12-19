import re
from html import unescape
from bs4 import BeautifulSoup


def normalize_text(text: str) -> str:
    text = text.replace("\xa0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n[ \t]*\n+", "\n\n", text)
    return text.strip()


def parse_html(html_content: str):
    soup = BeautifulSoup(html_content, "html.parser")

    for element in soup(["script", "style", "meta", "img", "head"]):
        element.decompose()

    return soup


def html_to_text(soup) -> str:
    for element in soup.find_all("br"):
        element.replace_with("\n")

    for element in soup.find_all(
        ["p", "div", "li", "tr"]
    ):
        element.append("\n")

    return normalize_text(soup.get_text())


def clean_email_body(html_content: str) -> str:
    if not html_content:
        return ""

    soup = parse_html(html_content)
    return html_to_text(soup)


def extract_latest_message(html_content: str) -> str:
    if not html_content:
        return ""

    soup = parse_html(html_content)

    quote_selectors = [
        "blockquote[type='cite']",
        ".gmail_quote",
        ".yahoo_quoted"
    ]

    for selector in quote_selectors:
        for element in soup.select(selector):
            element.decompose()

    text = html_to_text(soup)

    quote_patterns = [
        r"(?im)^\s*On\s+[\s\S]{1,500}?wrote\s*:",
        r"(?im)^\s*Le\s+[\s\S]{1,500}?a\s+écrit\s*:",
        r"(?im)^\s*From:[\s\S]{1,500}?\n\s*To:",
        r"(?im)^\s*-{2,}\s*On\s+",
        r"(?im)^\s*-{2,}\s*Original Message"
    ]

    positions = []

    for pattern in quote_patterns:
        match = re.search(pattern, text)

        if match:
            positions.append(match.start())

    if positions:
        text = text[:min(positions)]

    return normalize_text(text)


def clean_email_header(value: str) -> str:
    return unescape(value or "").strip()