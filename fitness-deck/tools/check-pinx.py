"""从已签名 APK 读取真实页面资源；模拟 WebView 的本地来源和蓝牙桥，不代替真机测试。"""
from pathlib import Path
from urllib.parse import urlsplit
from zipfile import ZipFile
from playwright.sync_api import sync_playwright

root = Path(__file__).resolve().parents[1]
with ZipFile(root / 'dist/PINX-1.3-rc3.apk') as apk, sync_playwright() as engine:
    browser = engine.chromium.launch()
    page = browser.new_page(viewport={'width': 390, 'height': 800}, is_mobile=True, has_touch=True)
    errors = []
    page.on('pageerror', lambda err: errors.append(str(err)))
    def asset(route):
        path = urlsplit(route.request.url).path.lstrip('/')
        mime = {'js':'text/javascript','html':'text/html','css':'text/css','png':'image/png','svg':'image/svg+xml'}
        route.fulfill(body=apk.read('assets/'+path), content_type=mime[path.split('.')[-1]])
    page.route('https://pinx.invalid/**', asset)
    page.add_init_script('window.turns=[];window.scans=0;window.Deck={turn:(...a)=>turns.push(a),connection:()=>scans++}')
    page.goto('https://pinx.invalid/index.html')
    assert page.locator('.photo').count() == 7
    assert page.locator('.logo').evaluate('x=>x.complete && x.naturalWidth>0')
    page.get_by_role('button', name='连接设备').click()
    assert page.evaluate('scans') == 1
    page.evaluate("setLink('已连接 FitDeck','已确认','断开')")
    page.locator('#prev').click()
    page.locator('#next').click()
    assert page.evaluate('turns') == [[-1,0,6],[1,6,0]]
    page.evaluate("setLink('未连接板子','已断开连接','连接板子')")
    page.locator('.photo').first.click()
    page.get_by_role('button', name='开始模拟训练').click()
    page.locator('#skip').click()
    page.get_by_role('button', name='结束运动').click()
    assert page.locator('#app').get_attribute('data-page') == 'report'
    page.get_by_role('button', name='完成', exact=True).click()
    page.get_by_role('button', name='我的', exact=True).click()
    page.get_by_role('button', name='筛选训练项目').click()
    assert page.get_by_role('listbox').is_visible()
    assert page.evaluate('pinxBack()') and page.get_by_role('listbox').count() == 0
    page.get_by_role('button', name='训练记录时间').click()
    page.get_by_role('option', name='全部时间').click()
    assert '全部时间' in page.get_by_role('button', name='训练记录时间').inner_text()
    page.get_by_label('编辑资料').click()
    page.locator('#nickname').fill('PINX 测试')
    page.get_by_role('button', name='保存').click()
    page.reload()
    page.get_by_role('button', name='我的', exact=True).click()
    assert page.locator('#username').inner_text() == 'PINX 测试'
    assert page.evaluate('pinxBack()') and page.locator('#app').get_attribute('data-page') == 'home'
    page.screenshot(path=str(root / 'dist/PINX-首页.png'), animations='disabled')
    assert not errors, errors
    browser.close()
    print('APK 内页面测试通过：七卡循环、连接入口、离线模拟训练、报告、筛选与资料持久化')
