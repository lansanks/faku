"""用手机尺寸验证本地网页层；不代替安卓 / 蓝牙真机测试。"""
from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess
from playwright.sync_api import sync_playwright

root = Path(__file__).resolve().parents[1]
with sync_playwright() as engine:
    browser = engine.chromium.launch()
    page = browser.new_page(viewport={"width": 390, "height": 800}, has_touch=True, is_mobile=True)
    page.add_init_script("window.events=[];window.Deck={turn:(...v)=>events.push(v)}")
    page.goto((root / "android/app/src/main/assets/index.html").as_uri())
    assert page.locator("img").evaluate_all("(imgs)=>imgs.every(i=>i.complete && i.naturalWidth>0)")
    page.screenshot(path=str(root / "dist/手机界面.png"))
    session = page.context.new_cdp_session(page)

    def swipe(start, end):
        for event, x in (("touchStart", start), ("touchMove", end), ("touchEnd", None)):
            session.send("Input.dispatchTouchEvent", {"type": event, "touchPoints":
                         [] if x is None else [{"x": x, "y": 160}]})

    swipe(290, 90)
    swipe(90, 290)
    swipe(180, 184)
    page.locator("#prev").click()
    page.locator("#next").click()
    assert page.evaluate("events") == [[1, 0, 1], [-1, 1, 0], [-1, 0, 2], [1, 2, 0]]
    assert page.locator("#count").inner_text() == "01 / 03"
    session.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": 272, "y": 160}]})
    session.send("Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": [{"x": 155, "y": 160}]})
    page.wait_for_timeout(40)
    assert page.evaluate("events.length") == 4
    session.send("Input.dispatchTouchEvent", {"type": "touchCancel", "touchPoints": []})
    page.wait_for_timeout(650)
    assert page.evaluate("events.length") == 4
    swipe(160, 194)  # 不过距离阈值的快速短甩
    assert page.evaluate("events.at(-1)") == [-1, 0, 2]
    page.emulate_media(reduced_motion="reduce")
    page.keyboard.press("ArrowRight")
    assert page.evaluate("events.at(-1)") == [1, 2, 0]
    assert page.locator("article").first.evaluate("c=>getComputedStyle(c).transform") == "none"
    print("左右滑、快速短甩、取消、循环、键盘及减少动态效果模式通过")
    browser.close()


def preview():
    """录制实际 WebView 页面素材的触控预览，不模拟蓝牙已连接。"""
    with TemporaryDirectory() as temp, sync_playwright() as engine:
        browser = engine.chromium.launch()
        ctx = browser.new_context(viewport={"width":390,"height":800}, is_mobile=True, has_touch=True,
                                  record_video_dir=temp, record_video_size={"width":390,"height":800})
        p = ctx.new_page()
        p.goto((root / "android/app/src/main/assets/index.html").as_uri())
        s = ctx.new_cdp_session(p)
        for start, end in [(283, 72), (280, 80), (75, 280)]:
            p.wait_for_timeout(400)
            for j in range(15):
                x = start + (end-start)*j/14
                s.send("Input.dispatchTouchEvent", {"type": "touchStart" if j == 0 else "touchMove",
                                                     "touchPoints":[{"x":x,"y":160}]})
                p.wait_for_timeout(16)
            s.send("Input.dispatchTouchEvent", {"type":"touchEnd","touchPoints":[]})
            p.wait_for_timeout(400)
        ctx.close()
        subprocess.run(["ffmpeg","-loglevel","error","-y","-i",str(p.video.path()),"-an","-c:v","libx264",
                        "-pix_fmt","yuv420p","-movflags","+faststart",str(root/"dist/滑动预览.mp4")],check=True)
        browser.close()


if __name__ == "__main__":
    import sys
    if "--preview" in sys.argv:
        preview()
