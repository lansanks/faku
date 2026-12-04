"""用 Chromium 检查三屏、布局和关键流程，不依赖外部资源。"""

import argparse
from pathlib import Path

from playwright.sync_api import sync_playwright


def assert_media(page):
    assets = page.evaluate("""async () => {
        await document.fonts.ready;
        const font = [...document.fonts].find(face => face.family === 'Outfit');
        return {
            font: font?.status,
            broken: [...document.images].filter(image => image.complete && !image.naturalWidth).map(image => image.src),
            overflow: document.documentElement.scrollWidth > innerWidth,
        };
    }""")
    assert assets == {"font": "loaded", "broken": [], "overflow": False}, assets


def capture(page, directory, filename):
    if directory:
        page.screenshot(path=str(directory / filename), animations="disabled")


def run(base, directory):
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        failures = []

        def monitor(page):
            page.on("pageerror", lambda error: failures.append(str(error)))
            page.on("requestfailed", lambda request: failures.append(request.url))

        desktop = browser.new_page(viewport={"width": 1440, "height": 900})
        monitor(desktop)
        desktop.goto(base)
        desktop.locator(".course-card").first.wait_for()
        assert desktop.locator(".device:visible").count() == 3
        assert desktop.locator("#timer-output").inner_text() == "04:38"
        assert desktop.locator("#phase-label").inner_text() == "Preview · Climb · 4/24"
        desktop.locator(".studio-download").wait_for()
        assert_media(desktop)
        capture(desktop, directory, "desktop.png")
        desktop.keyboard.press("Tab")
        current_tab = desktop.get_by_role("button", name="Challenges", exact=True)
        current_tab.focus()
        assert current_tab.evaluate("node => node.matches(':focus-visible') && getComputedStyle(node).outlineColor === 'rgb(48, 59, 11)'")
        play = desktop.get_by_role("button", name="Start timer")
        play.focus()
        assert play.evaluate("node => node.matches(':focus-visible') && getComputedStyle(node).outlineColor === 'rgb(48, 59, 11)'")
        desktop.get_by_role("button", name="Single view").click()
        assert desktop.locator(".device:visible").count() == 1
        desktop.get_by_role("button", name="Three screens").click()
        assert desktop.locator(".device:visible").count() == 3

        mobile = browser.new_page(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
        monitor(mobile)
        mobile.clock.install()
        mobile.goto(base)
        assert mobile.locator(".device:visible").count() == 1
        assert mobile.locator("#catalog-title").is_visible()
        assert mobile.locator(".course-card").count() == 3
        assert_media(mobile)
        capture(mobile, directory, "mobile-challenges.png")
        mobile.get_by_role("button", name="Beginner", exact=True).click()
        assert mobile.locator(".course-card").count() == 1
        assert mobile.locator("[data-course='steady']").is_visible()
        mobile.get_by_role("button", name="30–45 min", exact=True).click()
        assert mobile.locator(".course-card").count() == 2
        mobile.get_by_role("button", name="All", exact=True).click()
        mobile.get_by_role("button", name="Grid view").click()
        assert mobile.locator("#course-list").get_attribute("data-layout") == "grid"
        mobile.get_by_role("button", name="List view").click()

        mobile.get_by_role("button", name="Bike setup").click()
        assert mobile.locator("#guide-title").is_visible()
        capture(mobile, directory, "mobile-guide.png")
        mobile.get_by_role("button", name="How to adjust the handlebars").click()
        assert mobile.get_by_role("heading", name="Adjust the handlebars").is_visible()
        mobile.get_by_role("button", name="Close setup tip").click()
        mobile.get_by_role("button", name="Previous setup step").click()
        assert mobile.locator("#guide-art").get_attribute("data-step") == "0"
        mobile.get_by_role("button", name="Next setup step").click()
        mobile.get_by_role("button", name="Next setup step").click()
        mobile.get_by_role("button", name="Done, browse challenges").click()
        assert mobile.locator("#catalog-title").is_visible()

        mobile.get_by_role("button", name="Training timer").click()
        assert mobile.locator("#timer-output").inner_text() == "04:38"
        assert_media(mobile)
        capture(mobile, directory, "mobile-ride.png")
        mobile.get_by_role("button", name="Back to challenges").click()
        mobile.get_by_role("button", name="Start Climbs, 35 minutes, Advanced, 24 intervals").click()
        assert mobile.locator("#timer-output").inner_text() == "03:00"
        assert mobile.locator("#phase-label").inner_text() == "Warm up · 1/24 · Ready"
        mobile.get_by_role("button", name="Start timer").click()
        mobile.clock.fast_forward(4250)
        countdown = mobile.locator("#timer-output").inner_text()
        assert countdown == "02:56", countdown
        mobile.get_by_role("button", name="Pause timer").click()
        assert mobile.locator("#phase-label").inner_text() == "Warm up · 1/24 · Paused"
        mobile.clock.fast_forward(16000)
        assert mobile.locator("#timer-output").inner_text() == countdown
        mobile.get_by_role("button", name="Resume timer").click()
        mobile.clock.fast_forward(2000)
        assert mobile.locator("#timer-output").inner_text() == "02:54"
        mobile.get_by_role("button", name="Next interval").click()
        assert mobile.locator("#phase-label").inner_text() == "Easy spin · 2/24"
        mobile.get_by_role("button", name="Restart current interval").click()
        assert mobile.locator("#timer-output").inner_text() == "01:00"
        mobile.get_by_role("button", name="Previous interval").click()
        assert mobile.locator("#phase-label").inner_text() == "Warm up · 1/24"
        mobile.get_by_role("button", name="Back to challenges").click()
        mobile.get_by_role("button", name="Training timer").click()
        assert mobile.get_by_role("button", name="Resume timer").is_visible()
        mobile.get_by_role("button", name="Resume timer").click()
        mobile.clock.fast_forward(2200000)
        assert mobile.get_by_role("heading", name="Ride complete").is_visible()
        mobile.get_by_role("button", name="View activity").click()
        assert mobile.get_by_role("heading", name="Activity").is_visible()
        assert mobile.locator(".activity-list li").count() == 1
        capture(mobile, directory, "mobile-activity.png")
        mobile.reload()
        assert mobile.get_by_text("1 ride", exact=True).is_visible()
        assert mobile.locator(".activity-list li").count() == 1

        small = browser.new_page(viewport={"width": 320, "height": 568}, is_mobile=True, has_touch=True)
        monitor(small)
        small.goto(f"{base}?native=1#ride")
        assert_media(small)
        assert small.locator(".device:visible").count() == 1
        assert small.locator("#ride .device-island").is_hidden()
        assert small.locator(".demo-note").evaluate("node => parseFloat(getComputedStyle(node).fontSize) >= 12")
        assert small.locator(".ride-upnext").bounding_box()["y"] + small.locator(".ride-upnext").bounding_box()["height"] <= 568
        capture(small, directory, "compact-native-ride.png")
        assert failures == [], failures
        browser.close()
    print("浏览器验证通过：三屏布局、筛选、网格、引导、倒计时、后台追时和本地记录。")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("base", help="App 地址，须不带查询参数和哈希")
    parser.add_argument("--screenshots", type=Path)
    args = parser.parse_args()
    if args.screenshots:
        args.screenshots.mkdir(parents=True, exist_ok=True)
    run(args.base, args.screenshots)
