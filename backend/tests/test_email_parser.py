"""Parser tests. All names, companies and prices are invented.

Run from backend/:  python -m pytest tests/test_email_parser.py
"""
import time

import pytest

from app.services.email_parser import (
    clean_email_body,
    extract_latest_message,
    parse_email
)


# --- Answers typed inside the quoted message ---

def test_answers_inside_quote_are_kept_when_sender_announces_them():
    result = parse_email(
        "<div>See my answers below</div>"
        "<div class='gmail_quote'>On Mon, Bob wrote:<blockquote>Price?"
        "<div style='color:red'>USD 4.20 per case</div>Qty?"
        "<div style='color:red'>2 containers</div></blockquote></div>"
    )

    assert result.has_inline_replies
    assert "USD 4.20 per case" in result.text
    assert "2 containers" in result.text


def test_answers_between_quotes_are_kept_and_old_lines_are_marked():
    result = parse_email(
        "<div class='gmail_quote'><div>On Mon, 14 Dec 2026 at 10:00, Bob "
        "wrote:</div><blockquote class='gmail_quote'>Price?</blockquote>"
        "<div>USD 4.20</div><blockquote class='gmail_quote'>Quantity?"
        "</blockquote><div>2 containers</div></div>"
    )

    assert result.has_inline_replies
    assert result.text.split("\n") == [
        "> Price?", "USD 4.20", "> Quantity?", "2 containers"
    ]


@pytest.mark.parametrize("cue", [
    "Please find our replies in red.",
    "Voir nos réponses ci-dessous",
    "Unsere Antworten siehe unten",
    "See below.",
])
def test_inline_answer_phrases(cue):
    result = parse_email(
        f"<p>{cue}</p><blockquote type='cite'>Price? 4.20</blockquote>"
    )

    assert result.has_inline_replies
    assert "4.20" in result.text


def test_the_word_below_alone_does_not_bring_history_back():
    result = parse_email(
        "<p>Please find our preferred products and quantities below:</p>"
        "<p>Soap: 10 boxes</p>"
        "<blockquote type='cite'>Old price 4.50</blockquote>"
    )

    assert not result.has_inline_replies
    assert "4.50" not in result.text


# --- Forwarded messages ---

FORWARD = (
    "<div class='gmail_quote'>---------- Forwarded message ---------<br>"
    "From: Buyer<br>Need 500 cases, budget 10k</div>"
)


@pytest.mark.parametrize("note", ["", "<div>Please quote this</div>"])
def test_forwarded_request_is_kept(note):
    result = parse_email(note + FORWARD)

    assert result.is_forwarded
    assert "Need 500 cases, budget 10k" in result.text


def test_outlook_forward_is_recognised_by_its_subject():
    html = (
        "<p>Please quote this</p><div>From: Buyer<br>Sent: Monday<br>"
        "To: Al<br>Subject: Request</div><p>Need 500 cases</p>"
    )

    assert "Need 500 cases" in parse_email(html, subject="FW: Request").text
    assert parse_email(html, subject="FW: Request").is_forwarded
    assert "Need 500 cases" not in parse_email(html, subject="RE: Request").text


# --- Normal sentences that look like a quote header ---

def test_sentence_starting_with_on_is_not_a_quote_header():
    text = extract_latest_message(
        "<p>Hello</p><p>On delivery, we need CIF Singapore.</p>"
        "<p>Quantity 500 cases.</p>"
        "<p>As your colleague wrote: payment 30 days.</p><p>Budget 10k</p>"
    )

    assert "CIF Singapore" in text
    assert "Budget 10k" in text


def test_date_after_the_sentence_does_not_make_it_a_header():
    text = extract_latest_message(
        "<p>On Monday we need 500 cases.</p><p>Your colleague wrote: pay "
        "later.</p><p>Delivery by 15 January 2027</p>"
    )

    assert "500 cases" in text
    assert "15 January 2027" in text


def test_shipping_details_are_not_a_quote_header():
    text = extract_latest_message(
        "<p>Shipment:</p><p>From: Prague<br>To: Singapore<br>"
        "Date: 5 January</p><p>4 pallets</p>"
    )

    assert "To: Singapore" in text
    assert "4 pallets" in text


# --- Replies from different mail programs ---

@pytest.mark.parametrize("header", [
    "From: Bob<br>Sent: Monday<br>To: Al<br>Subject: Offer",
    "De : Bob<br>Envoyé : lundi<br>À : Al<br>Objet : Offre",
    "Von: Bob<br>Gesendet: Montag<br>An: Al<br>Betreff: Angebot",
    "-----Original Message-----<br>From: Bob",
    "On Mon, Dec 14, 2026 at 10:00 AM Bob &lt;bob@example.com&gt; wrote:",
    "Le lun. 14 déc. 2026 à 10:00, Bob &lt;bob@example.com&gt; a écrit&nbsp;:",
    "Am 14.12.2026 um 10:00 schrieb Bob:",
    "---- On Mon, 14 Dec 2026 10:00:00 +0100 <b>Bob</b> wrote ---",
])
def test_old_price_is_removed(header):
    result = parse_email(
        f"<p>We accept 4.10</p><div>{header}</div><p>Old price 4.50</p>"
    )

    assert result.text == "We accept 4.10"
    assert result.history_removed


def test_indented_text_without_reply_signs_is_kept():
    text = extract_latest_message(
        "<p>Our offer:</p><blockquote>500 cases at 4.10</blockquote>"
    )

    assert "500 cases at 4.10" in text


def test_email_with_only_quoted_text_is_flagged_not_emptied():
    result = parse_email("<blockquote type='cite'>Old price 4.50</blockquote>")

    assert result.needs_review
    assert "Old price 4.50" in result.text


# --- Tables and invisible characters (also used by ingestion) ---

@pytest.mark.parametrize("html", [
    "<table><tr><td>Evian 50cl</td><td>500</td><td>4.20</td></tr></table>",
    "<table><tr><td><p>Evian 50cl</p></td>\n<td><p>500</p></td>\n"
    "<td><p>4<b>.20</b></p></td></tr></table>",
])
def test_table_columns_stay_apart(html):
    assert clean_email_body(html) == "Evian 50cl | 500 | 4.20"


def test_empty_cell_keeps_its_column():
    html = "<table><tr><td>Evian</td><td></td><td>4.20</td></tr></table>"

    assert clean_email_body(html) == "Evian | | 4.20"


def test_layout_table_keeps_its_lines():
    body = "<p>Line one</p><p>Line two</p>"
    html = f"<table><tr><td><table><tr><td>{body}</td></tr></table></td>" \
           "<td></td></tr></table>"

    assert clean_email_body(html).split("\n\n")[0].startswith("Line one")
    assert "|" not in clean_email_body(html)


def test_text_before_a_block_gets_its_own_line():
    assert clean_email_body("Price?<div>4.20</div>") == "Price?\n4.20"


def test_invisible_characters_are_removed():
    assert clean_email_body("<p>Mobile: \u202a+420 000\u202c</p>") == "Mobile: +420 000"


@pytest.mark.parametrize("html", ["From: a<br>" * 20000, "a<div>b</div>" * 20000])
def test_huge_email_does_not_block_the_app(html):
    start = time.perf_counter()
    parse_email(html)

    assert time.perf_counter() - start < 10


def test_empty_body():
    assert extract_latest_message("") == ""
    assert clean_email_body(None) == ""


# --- A whole negotiation, with the history growing in every reply ---

MESSAGES = [
    ("seller", "Please send the quantity, the destination and your target price."),
    ("buyer", "We want to start with a small mixed trial order."),
    ("seller", "Payment is 40% deposit, the balance against documents."),
    ("buyer", "Soap: 10 boxes. Budget 700 to 800 EUR including delivery."),
    ("seller", "Our minimum order is 4 pallets."),
    ("buyer", "We would like to proceed with 4 pallets."),
]


def build_thread():
    """The seller replies from Zoho, the buyer from Gmail."""
    emails = []
    previous = ""

    for day, (sender, message) in enumerate(MESSAGES, start=10):
        body = f"<div>{message}</div>"

        if previous and sender == "buyer":
            body += (
                "<div class='gmail_quote'><div class='gmail_attr'>Le jeu. "
                f"{day} déc. 2026 à 10:00, Seller &lt;sales@example.com&gt; "
                "a écrit :<br></div><blockquote class='gmail_quote'>"
                f"{previous}</blockquote></div>"
            )
        elif previous:
            body += (
                "<div class='zmail_extra'><div>---- On Thu, "
                f"{day} Dec 2026 10:00:00 +0100 <b>Buyer</b> wrote ---</div>"
                f"<blockquote id='blockquote_zmail'>{previous}</blockquote></div>"
            )

        emails.append(body)
        previous = body

    return emails


def test_each_email_in_a_thread_gives_only_its_own_message():
    assert [
        extract_latest_message(email, "Re: Offer") for email in build_thread()
    ] == [message for _, message in MESSAGES]
