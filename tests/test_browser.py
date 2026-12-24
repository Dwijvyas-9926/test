import os

import pytest

from benchmate.browser import Browser, BrowserError

PAGE = """<title>Order</title><h1>Parts</h1><a href='/two'>Next page</a>
<form action='/two'><input name=part placeholder='Part name'><input type=password name=p>
<button>Order</button></form><button style='display:none'>Hidden</button>"""


@pytest.fixture
def browser(server, tmp_path):
    kind = os.environ.get("BENCHMATE_TEST_BROWSER")
    if not kind:
        pytest.skip("set BENCHMATE_TEST_BROWSER to edge, chrome or chromium")
    server.html("/", PAGE)
    server.html("/two", "<title>Second</title><p>Thank you</p>")
    browser = Browser(kind, tmp_path / "profile", headless=True)
    yield browser
    browser.close()


def number(text, label):
    return int(next(x for x in text.splitlines() if label in x).split(".")[0])


def test_read_type_and_click(browser, server):
    text = browser.open(f"{server.url}/")
    assert "Order" in text and "Hidden" not in text
    field = number(text, "Part name")
    assert browser.label(field)["kind"] == "field"
    browser.type(field, "MPU6050", False)
    assert "Thank you" in browser.click(number(browser.read(), "Next page"))
    with pytest.raises(BrowserError):
        browser.label(99)


def test_password_fields_are_marked(browser, server):
    browser.open(f"{server.url}/")
    kinds = []
    for n in range(1, 10):
        try:
            kinds.append(browser.label(n)["kind"])
        except BrowserError:
            break
    assert "password" in kinds
