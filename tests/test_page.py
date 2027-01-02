"""Plays the real page in a real browser. Skipped if Playwright or a browser isn't there.

To run it: pip install playwright, then playwright install chromium (or have Chrome).
"""

import os
import threading
import time

import pytest
import uvicorn

from snake.app import app

playwright = pytest.importorskip("playwright.sync_api")
NEEDED = "CI" in os.environ  # on GitHub it must run, not quietly skip


@pytest.fixture(scope="module")
def address():
    server = uvicorn.Server(uvicorn.Config(app, port=0, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(200):
        if server.started:
            break
        time.sleep(0.05)
    else:
        raise AssertionError("the server didn't start")
    port = server.servers[0].sockets[0].getsockname()[1]
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(10)


@pytest.fixture(scope="module")
def browser():
    with playwright.sync_playwright() as p:
        for channel in (None, "chrome"):
            try:
                found = p.chromium.launch(channel=channel)
                break
            except playwright.Error:
                continue
        else:
            if NEEDED:
                raise AssertionError("no browser to test with")
            pytest.skip("no browser to test with")
        yield found
        found.close()


SCREENS = {"computer": (1280, 760), "phone": (390, 780), "phone on its side": (740, 360)}


@pytest.mark.parametrize("screen", SCREENS)
def test_a_whole_run(browser, address, screen):
    width, height = SCREENS[screen]
    context = browser.new_context(viewport={"width": width, "height": height})
    page = context.new_page()
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(address)
    page.fill("#name", "Ada")
    page.click("#play")
    page.wait_for_selector("body.playing")

    # Straight on ends at the edge, or in another snake.
    page.keyboard.press("ArrowUp")
    page.keyboard.press("ArrowLeft")
    page.wait_for_selector("body.crashed", timeout=20_000)
    assert "You" in page.inner_text("#crash-title")
    assert "long" in page.inner_text("#crash-text")
    page.wait_for_function("document.querySelector('#points').textContent.startsWith('Rating')")

    # The button to play again is on the screen without scrolling.
    button = page.locator("#play").bounding_box()
    assert page.inner_text("#play") == "Play again"
    assert button["y"] >= 0 and button["y"] + button["height"] <= height

    page.click("#open-scores")
    page.click("[data-list=mine]")
    page.get_by_text("Your rating is").wait_for()
    assert page.locator("#list li").count() == 1
    page.click("#close-scores")
    page.click("#play")
    page.wait_for_selector("body.playing")
    assert errors == []
    context.close()


def test_my_own_turn_is_shown_before_the_answer(browser, address):
    page = browser.new_page()
    page.goto(address)
    found = page.evaluate("""async () => {
      const { Ahead } = await import('/ahead.js');
      const ahead = new Ahead(20, 125);
      ahead.answered(75); // with the margin, 100 ms ahead
      ahead.arrived(10, 1250);
      ahead.tick(1250);
      ahead.born([1, 'Ada', 0, 3, [105, 104, 103]], 10);
      const before = ahead.view(new Set()).n;
      const at = ahead.turn(1);
      const back = ahead.turn(0); // straight back isn't possible
      ahead.tick(1280);
      const turned = ahead.view(new Set([125])).cells;
      ahead.moved(1, true, 11); // the server agrees
      const same = ahead.view(new Set()).cells;
      // The next turn reaches the server one step late, so it's shown one step later.
      const late = ahead.turn(3);
      ahead.moved(1, false, 12);
      ahead.tick(1400);
      return { before, at, back, turned, same, late, plan: ahead.plan.map((turn) => turn.at) };
    }""")
    assert found == {
        "before": 10,
        "at": 11,
        "back": None,
        "turned": [125, 105, 104, 103],
        "same": [125, 105, 104, 103],
        "late": 12,
        "plan": [13],
    }
    page.close()
