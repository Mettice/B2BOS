"""Turn raw email HTML into clean text.

Guiding rule: when it is unclear whether text is old history, keep it.
A longer prompt costs a little. A deleted price or order costs a deal.
"""
import re
from dataclasses import dataclass
from html import unescape

from bs4 import BeautifulSoup, NavigableString, Tag


@dataclass
class ParsedEmail:
    # The text to work with: the new message, plus any quoted text that is
    # needed to understand it.
    text: str
    # The sender typed answers inside the quoted message.
    has_inline_replies: bool = False
    # The email forwards someone else's message.
    is_forwarded: bool = False
    # Old conversation history was cut.
    history_removed: bool = False
    # The parser could not find a new message, so it kept everything.
    needs_review: bool = False


BLOCK_TAGS = [
    "p", "div", "li", "ul", "ol", "table", "blockquote",
    "h1", "h2", "h3", "h4", "h5", "h6", "hr"
]

# Private markers placed around quoted HTML so its position survives the
# conversion to text.
QUOTE_OPEN = "\ue000"
QUOTE_CLOSE = "\ue001"
HISTORY_START = "\ue002"
MARKERS = re.compile("[\ue000-\ue002]")
QUOTE_START = re.compile(f"[{HISTORY_START}{QUOTE_OPEN}]")

# Zero-width and text-direction characters. They are invisible but break
# matching on phone numbers and prices.
INVISIBLE = re.compile("[\u200b\u200e\u200f\u202a-\u202e\u2060\u2066-\u2069\ufeff]")

MAX_INLINE_CELL = 200

# An attribution line ("On Mon, 14 Dec 2026 at 10:00, Bob wrote:") must start
# like a date AND contain a year, a time or an address. Without that check, a
# sentence such as "On delivery ... your colleague wrote:" looks like one.
DATE_EVIDENCE = re.compile(r"\b20\d{2}\b|\b\d{1,2}[:h]\d{2}\b|@")
SPAN = r"(?:[^\n]*\n){0,3}?[^\n]*?"

ATTRIBUTION = re.compile(
    r"(?im)^[ \t]*(?:-{2,}[ \t]*)?(?:"
    # English
    r"On\s+(?:\d|mon|tue|wed|thu|fri|sat|sun|jan|feb|mar|apr|may|jun|jul|aug|"
    r"sep|oct|nov|dec)" + SPAN + r"\bwrote\s*(?::|-{2,})"
    r"|"
    # French
    r"Le\s+(?:\d|lun|mar|mer|jeu|ven|sam|dim)" + SPAN +
    r"\ba\s+écrit\s*(?::|-{2,})"
    r"|"
    # German
    r"Am\s+(?:\d|mo|di|mi|do|fr|sa|so)" + SPAN +
    r"\bschrieb\b[^\n]*(?::|-{2,})"
    r")"
)

# Outlook-style header block. Sender, date and subject are all required, so
# shipping details such as "From: Prague / To: Singapore" are left alone.
HEADER_BLOCK = re.compile(
    r"(?im)^[ \t]*(?:From|De|Von)[ \t]*:[^\n]*\n"
    r"(?=(?:[^\n]*\n){0,5}?[ \t]*(?:Sent|Date|Envoyé|Gesendet|Datum)[ \t]*:)"
    r"(?=(?:[^\n]*\n){0,7}?[ \t]*(?:Subject|Objet|Betreff)[ \t]*:)"
)

ORIGINAL_MESSAGE = re.compile(
    r"(?im)^[ \t]*-{2,}[ \t]*"
    r"(?:Original Message|Message d['’]origine|Ursprüngliche Nachricht)"
)

FORWARD_MARKER = re.compile(
    r"(?im)^[ \t]*(?:-{2,}[ \t]*)?"
    r"(?:Forwarded message|Begin forwarded message|Message transféré|"
    r"Début du message réexpédié|Weitergeleitete Nachricht|"
    r"Anfang der weitergeleiteten Nachricht)\b"
)

FORWARD_SUBJECT = re.compile(r"(?i)^\s*(?:fwd?|tr|wg)\s*:")

# "See my answers below", "nos réponses en rouge", "Antworten siehe unten"...
INLINE_CUE = re.compile(
    r"(?im)"
    r"\b(?:answers?|repl(?:y|ies)|comments?|responses?)\b[^.\n]{0,30}"
    r"\b(?:below|inline|in (?:red|blue|green|bold|capitals|caps))\b"
    r"|\b(?:réponses?|commentaires?)\b[^.\n]{0,30}"
    r"(?:ci-dessous|en (?:rouge|bleu|vert|gras))"
    r"|\b(?:antwort(?:en)?|kommentare?)\b[^.\n]{0,30}"
    r"\b(?:unten|in (?:rot|blau|grün|fett))\b"
    r"|^[ \t]*(?:please )?see (?:below|inline)[ \t]*[.:!]?[ \t]*$"
)


def _find_attribution(text: str):
    for match in ATTRIBUTION.finditer(text):
        if DATE_EVIDENCE.search(match.group()):
            return match

    return None


def normalize_text(text: str) -> str:
    text = text.replace("\xa0", " ")
    text = INVISIBLE.sub("", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n[ \t]*\n+", "\n\n", text)
    return text.strip()


def parse_html(html_content: str):
    soup = BeautifulSoup(html_content, "html.parser")

    for element in soup(["script", "style", "meta", "img", "head"]):
        element.decompose()

    return soup


def _needs_break_before(element) -> bool:
    """True when text sits directly before a block, as in Price?<div>4.20."""
    previous = element.previous_sibling

    while previous is not None:
        if isinstance(previous, NavigableString):
            if previous.strip():
                return not previous.rstrip(" \t").endswith("\n")
            if "\n" in previous:
                return False
        elif isinstance(previous, Tag):
            return previous.name != "br" and previous.name not in BLOCK_TAGS

        previous = previous.previous_sibling

    return False


def _join_table_cells(row) -> None:
    """Keep the columns of a data row apart: Evian 50cl | 500 | 4.20."""
    cells = row.find_all(["td", "th"], recursive=False)

    if len(cells) < 2:
        return

    texts = [cell.get_text() for cell in cells]

    is_data_row = all(
        cell.find("table") is None
        and len(text) <= MAX_INLINE_CELL
        and not MARKERS.search(text)
        for cell, text in zip(cells, texts)
    )

    # Emails also use tables for page layout. Those keep their line breaks.
    if not is_data_row:
        for cell in cells:
            cell.append("\n")
        return

    values = [" ".join(text.split()) for text in texts]
    filled = [value for value in values if value]

    row.clear()

    if filled:
        row.append(" | ".join(values) if len(filled) > 1 else filled[0])


def html_to_text(soup) -> str:
    # Text goes inside the tags. Replacing or inserting siblings gets very slow
    # on emails with thousands of line breaks.
    for element in soup.find_all("br"):
        element.append("\n")

    for element in soup.find_all(BLOCK_TAGS):
        if _needs_break_before(element):
            element.insert(0, "\n")

        element.append("\n")

    for row in reversed(soup.find_all("tr")):
        _join_table_cells(row)
        row.append("\n")

    return normalize_text(soup.get_text())


def clean_email_body(html_content: str) -> str:
    if not html_content:
        return ""

    return html_to_text(parse_html(html_content))


def _is_quote(blockquote) -> bool:
    """A blockquote can be plain indentation, so look for signs of a reply."""
    if blockquote.get("type") == "cite":
        return True

    if "quote" in " ".join(blockquote.get("class") or []):
        return True

    if "blockquote_zmail" in (blockquote.get("id") or ""):
        return True

    if "border-left" in (blockquote.get("style") or ""):
        return True

    return blockquote.find_parent(
        class_=["gmail_quote", "yahoo_quoted", "zmail_extra"]
    ) is not None


def _mark_quotes(soup) -> None:
    for quote in soup.find_all("blockquote"):
        if _is_quote(quote):
            quote.insert(0, QUOTE_OPEN)
            quote.append(QUOTE_CLOSE)

    for container in soup.select(
        "div.gmail_quote, div.yahoo_quoted, div.zmail_extra"
    ):
        container.insert(0, HISTORY_START)


def _strip_markers(text: str) -> str:
    return normalize_text(MARKERS.sub("", text))


def _split_by_depth(text: str) -> list:
    """Split text into (quote depth, text) parts."""
    parts = []
    depth = 0

    for piece in re.split(f"([{QUOTE_OPEN}{QUOTE_CLOSE}])", text):
        if piece == QUOTE_OPEN:
            depth += 1
        elif piece == QUOTE_CLOSE:
            depth = max(0, depth - 1)
        else:
            parts.append((depth, piece.replace(HISTORY_START, "")))

    return parts


def _interleaved_text(history: str) -> str | None:
    """Rebuild a quote that has new text between or after its parts.

    Quoted lines get a "> " prefix, so a reader can tell who wrote what.
    Returns None when there is no new text in there.
    """
    lines = []
    quote_seen = False
    reply_found = False

    for depth, part in _split_by_depth(history):
        if depth == 1:
            quote_seen = True
            lines += [f"> {line}" for line in part.split("\n") if line.strip()]
        elif depth == 0 and quote_seen:
            # A second header means older history follows, not an answer.
            for find in (
                HEADER_BLOCK.search, ORIGINAL_MESSAGE.search, _find_attribution
            ):
                match = find(part)
                if match:
                    part = part[:match.start()]

            part = normalize_text(part)

            if re.search(r"\w", part):
                reply_found = True
                lines.append(part)

    return "\n".join(lines) if reply_found else None


def parse_email(html_content: str, subject: str = "") -> ParsedEmail:
    if not html_content:
        return ParsedEmail(text="")

    soup = parse_html(html_content)
    _mark_quotes(soup)
    text = html_to_text(soup)

    # Where does the old conversation start? Take the earliest sign of it.
    starts = [
        match.start()
        for find in (
            FORWARD_MARKER.search, HEADER_BLOCK.search,
            ORIGINAL_MESSAGE.search, _find_attribution, QUOTE_START.search
        )
        if (match := find(text))
    ]

    if not starts:
        return ParsedEmail(text=_strip_markers(text))

    latest = _strip_markers(text[:min(starts)])
    history = text[min(starts):]
    history_text = _strip_markers(history)

    # A forward is the message: the request sits in the forwarded part.
    # Outlook forwards look exactly like replies, so the subject decides.
    if FORWARD_MARKER.match(history_text) or FORWARD_SUBJECT.match(subject or ""):
        return ParsedEmail(text=_strip_markers(text), is_forwarded=True)

    old_style_header = (
        HEADER_BLOCK.match(history_text)
        or ORIGINAL_MESSAGE.match(history_text)
    )

    if not old_style_header:
        interleaved = _interleaved_text(history)

        if interleaved:
            return ParsedEmail(
                text=normalize_text(f"{latest}\n\n{interleaved}"),
                has_inline_replies=True
            )

    # The sender says the answers are in the quote, but nothing in the HTML
    # shows which lines are new. Keep it all.
    if INLINE_CUE.search(latest):
        return ParsedEmail(text=_strip_markers(text), has_inline_replies=True)

    if not latest:
        return ParsedEmail(text=_strip_markers(text), needs_review=True)

    return ParsedEmail(text=latest, history_removed=True)


def extract_latest_message(html_content: str, subject: str = "") -> str:
    return parse_email(html_content, subject).text


def clean_email_header(value) -> str:
    if isinstance(value, list):
        value = ", ".join(
            item.get("address", str(item)) if isinstance(item, dict) else str(item)
            for item in value
        )
    elif value is not None and not isinstance(value, str):
        value = str(value)

    return unescape(value or "").strip()
