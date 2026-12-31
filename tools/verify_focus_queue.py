"""Exercise Focus against tools/review_preview.py with invented mail only."""
import copy
import json
import tempfile
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

ARTIFACTS = Path(tempfile.gettempdir()) / 'tradeai-review-verification'
ARTIFACTS.mkdir(exist_ok=True)
BASE = 'http://127.0.0.1:8765'
seed = json.load(urllib.request.urlopen(BASE + '/api/drafts'))[:4]
drafts = []
for index in range(19):
    draft = copy.deepcopy(seed[index % 4])
    draft.update(id=101+index, thread_id='synthetic-'+str(index),
                 contact=f'sales@customer-{index+1:02}.test', subject='Price request '+str(index+1),
                 customer_wants='Please confirm the price for this synthetic request.')
    drafts.append(draft)
drafts[0]['draft'] += '\n\n' + 'Long reply paragraph.\n\n' * 26


def swipe(session, page, y, distance):
    for i in range(10):
        event = 'touchStart' if i == 0 else 'touchEnd' if i == 9 else 'touchMove'
        session.send('Input.dispatchTouchEvent', {
            'type': event, 'touchPoints': [] if i == 9 else [{'x': 150, 'y': y+distance*i/8}]
        })
        page.wait_for_timeout(24)


def colour(element):
    return element.evaluate('(node) => getComputedStyle(node).backgroundColor')


def wait_until(page, predicate, arg=None):
    # Evaluate a function directly under the app's strict content security policy.
    deadline = time.monotonic() + 6
    while not page.evaluate(predicate, arg):
        if time.monotonic() >= deadline:
            raise AssertionError((predicate, arg, page.url))
        page.wait_for_timeout(30)


def expect_card(page, number, expected):
    wait_until(page, 'id => current.id === id && !turningCard', arg=number)
    assert page.url.endswith(f'#deal-{number}')
    assert colour(page.locator('#talk-scroll')) == expected
    assert page.locator('#title').inner_text().startswith('Price request '+str(number-100))


with sync_playwright() as pw:
    browser = pw.chromium.launch(channel='chrome')
    errors = []

    def fixture(width, height, rows=drafts, **options):
        page = browser.new_page(viewport={'width': width, 'height': height}, **options)
        page.set_default_timeout(6000)
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.route('**/api/drafts', lambda route: route.fulfill(json=rows))
        page.goto(BASE + '/?view=focus#deal-101')
        page.locator('#review-later').wait_for()
        return page

    page = fixture(1366, 901)
    previews = page.locator('.stack-previews button')
    assert previews.count() == 18
    first = colour(page.locator('#talk-scroll'))
    second = colour(previews.first)
    third = colour(previews.nth(1))
    assert len({first, second, third}) == 3
    page.locator('#reply .blank').first.fill('1.45')
    page.locator('#reply').hover()
    page.mouse.wheel(0, 410)
    wait_until(page, "() => document.getElementById('reply').scrollTop > 0")
    assert page.url.endswith('#deal-101')
    page.wait_for_timeout(220)
    previews.first.hover()
    for delta in [90, 90, 65, 40, 20]:
        page.mouse.wheel(0, delta)
    expect_card(page, 102, second)
    assert colour(previews.first) == third
    page.mouse.wheel(0, 90)
    expect_card(page, 103, third)
    page.mouse.wheel(0, -90)
    expect_card(page, 102, second)
    page.mouse.wheel(0, -90)
    expect_card(page, 101, first)
    assert page.locator('#reply .blank').first.input_value() == '1.45'
    page.locator('#main').click()
    previews.first.hover()
    page.mouse.wheel(0, 120)
    page.wait_for_timeout(300)
    assert page.url.endswith('#deal-101') and page.locator('#raw').is_visible()
    page.locator('#main').click()

    page.locator('.stack-footer button').click()
    page.locator('.stack-dialog .stack-previews').hover()
    page.mouse.wheel(0, 500)
    wait_until(page, "() => document.getElementById('focus-previews').scrollTop > 0")
    assert page.url.endswith('#deal-101')
    last = previews.last
    expected = colour(last)
    last.click()
    expect_card(page, 119, expected)
    assert not page.locator('.stack-dialog').is_visible()
    page.locator('.stack-previews').focus()
    page.keyboard.press('End')
    assert previews.last.evaluate('(node) => node === document.activeElement')
    page.keyboard.press('Enter')
    assert page.url.endswith('#deal-118')
    page.reload()
    previews.first.wait_for()
    assert previews.count() == 18
    assert previews.first.get_attribute('data-draft-id') == '119'

    phone = fixture(390, 844, has_touch=True, is_mobile=True)
    session = phone.context.new_cdp_session(phone)
    swipe(session, phone, 400, -125)
    assert phone.evaluate('scrollY > 0') and phone.url.endswith('#deal-101')
    phone.evaluate('scrollTo(0, document.documentElement.scrollHeight)')
    phone.wait_for_timeout(250)
    strip = phone.locator('.stack-previews button').first
    expected = colour(strip)
    swipe(session, phone, strip.bounding_box()['y'] + 24, -120)
    expect_card(phone, 102, expected)
    assert phone.evaluate('scrollY === 0')
    swipe(session, phone, 180, 140)
    expect_card(phone, 101, first)
    phone.locator('.stack-footer button').tap()
    chosen = phone.locator('.stack-dialog button[data-draft-id="110"]')
    expected = colour(chosen)
    chosen.tap()
    expect_card(phone, 110, expected)
    assert phone.evaluate('document.documentElement.scrollWidth <= innerWidth')
    phone.locator('.stack-footer').scroll_into_view_if_needed()
    phone.screenshot(path=str(ARTIFACTS / 'focus-stack-mobile.png'))

    quiet = fixture(1280, 720, drafts[:2], reduced_motion='reduce')
    quiet.locator('.stack-previews').hover()
    quiet.mouse.wheel(0, 110)
    expect_card(quiet, 102, second)
    assert quiet.evaluate('!document.documentElement.classList.contains("card-forward")')
    single = fixture(1280, 720, drafts[:1])
    assert not single.locator('.focus-stack').is_visible()
    assert not errors, errors
    print('PASS: 19 emails, wheel momentum, preview colours, draft protection, touch swipes, '
          'full list, keyboard, reload, reduced motion and a single email.')
    browser.close()
