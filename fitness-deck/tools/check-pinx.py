"""从已签名 APK 读取真实页面资源；模拟 WebView 的本地来源和蓝牙桥，不代替真机测试。"""
from pathlib import Path
from urllib.parse import urlsplit
from zipfile import ZipFile
from playwright.sync_api import expect, sync_playwright

root = Path(__file__).resolve().parents[1]
dist = root / 'dist'
with ZipFile(dist / 'PINX-1.9.apk') as apk, sync_playwright() as engine:
    browser = engine.chromium.launch()
    page = browser.new_page(viewport={'width': 390, 'height': 800}, is_mobile=True, has_touch=True)
    errors = []
    page.on('pageerror', lambda err: errors.append(str(err)))
    def asset(route):
        path = urlsplit(route.request.url).path.lstrip('/')
        mime = {'js':'text/javascript','html':'text/html','css':'text/css','png':'image/png','svg':'image/svg+xml'}
        route.fulfill(body=apk.read('assets/'+path), content_type=mime[path.split('.')[-1]])
    page.route('https://pinx.invalid/**', asset)
    page.add_init_script("""
      window.turns=[];window.motors=[];window.presets=[];window.scans=0;window.benchCalls=[];window.motionCalls=[];
      window.Deck={turn:(...a)=>turns.push(a),motor:(...a)=>motors.push(a),preset:v=>presets.push(v),
        connection:()=>scans++,benchWatch:(...a)=>benchCalls.push(['watch',...a]),
        benchAuthorize:()=>benchCalls.push(['authorize']),benchAdjust:(...a)=>benchCalls.push(['set',...a]),
        benchZero:()=>benchCalls.push(['zero']),motionWatch:on=>motionCalls.push(on)};
    """)
    page.goto('https://pinx.invalid/index.html')
    assert page.locator('.photo').count() == 7
    assert page.locator('.logo').evaluate('x=>x.complete && x.naturalWidth>0')
    assert page.locator('#ruler').get_attribute('aria-disabled') == 'true'
    page.get_by_role('button', name='连接设备').click()
    assert page.evaluate('scans') == 1
    page.evaluate("setLink('已连接 FitDeck','已确认','断开')")
    page.locator('#prev').click()
    page.locator('#next').click()
    assert page.evaluate('turns') == [[-1,0,6],[1,6,0]]
    page.locator('#ruler').press('ArrowRight')
    assert page.evaluate('presets') == [26] and page.evaluate('motors') == []
    page.evaluate('presetAck(26)')
    assert page.evaluate('turns.length') == 2
    page.evaluate("document.querySelector('main').scrollTop=0")
    page.wait_for_function("document.querySelector('main').scrollTop===0")
    page.screenshot(path=str(dist / 'PINX-1.9-首页.png'), animations='disabled')
    page.get_by_role('button',name='调试模式',exact=False).click()
    assert page.evaluate('motors.length') == 0
    page.get_by_role('slider').press('ArrowRight')
    page.get_by_role('button',name='开始调试').click()
    page.get_by_role('button',name='确认开始').click()
    assert page.evaluate('motors') == [[1,1]]
    page.evaluate("motorReply('active','已确认')")
    page.get_by_role('slider').press('End')
    page.wait_for_function('motors.some(([op,v])=>op===2 && v===65)')
    page.get_by_role('button',name='返回').click()
    assert page.evaluate('motors.at(-1)') == [3,0]
    page.evaluate("motorReply('idle','已置零')")
    page.evaluate("setLink('未连接板子','已断开连接','连接板子')")
    page.locator('.photo').first.click()
    page.get_by_role('button', name='开始模拟训练').click()
    page.locator('#skip').click()
    page.get_by_role('button', name='结束运动').click()
    assert page.locator('#app').get_attribute('data-page') == 'report'
    page.get_by_role('button', name='完成', exact=True).click()
    page.get_by_role('button', name='我的', exact=True).click()
    page.get_by_role('button', name='筛选训练项目').click()
    assert page.get_by_role('listbox').is_visible() and page.evaluate('pinxBack()')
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
    page.get_by_role('button',name='调试模式',exact=False).click()
    assert page.locator('#debug-start').is_disabled()
    slider = page.get_by_role('slider', name='目标力矩')
    slider.focus()
    slider.press('End')
    assert slider.input_value() == '0.65'
    slider.press('ArrowLeft')
    assert slider.input_value() == '0.64'
    slider.press('Home')
    assert slider.input_value() == '0'
    box = slider.bounding_box()
    touch = page.context.new_cdp_session(page)
    for event, frac in [('touchStart', .08), ('touchMove', .32), ('touchMove', .60), ('touchEnd', None)]:
        touch.send('Input.dispatchTouchEvent', {'type':event,'touchPoints':[] if frac is None else
                   [{'x':box['x']+box['width']*frac,'y':box['y']+box['height']/2}]})
    value = float(slider.input_value())
    assert .38 <= value <= .40 and page.evaluate('turns.length') == 0
    page.reload()
    page.get_by_role('button',name='调试模式',exact=False).click()
    assert float(slider.input_value()) == value
    assert page.locator('.torque-reading b').inner_text() == f'{value:.2f}'
    page.screenshot(path=str(dist / 'PINX-1.9-调试.png'), animations='disabled')

    # 在调试页连上新版板端时切到共享档位；不能把刚才保存的本机值带过去。
    page.evaluate("setLink('已连接 FitDeck','共享台架','断开',true)")
    assert page.evaluate('benchCalls') == [['watch', True]]
    assert page.evaluate('motionCalls') == []
    assert '更新双端同步程序' in page.locator('#motion-status').inner_text()
    assert slider.is_disabled() and page.locator('.torque-reading b').inner_text() == '—'
    page.evaluate('benchSnapshot(2,0,0,0,42)')
    assert page.get_by_role('button', name='启用手机调节').is_disabled()
    page.evaluate('benchSnapshot(3,0,0,0,42)')
    assert slider.input_value() == '0'
    assert page.locator('.torque-reading b').inner_text() == '0.000'
    page.evaluate('benchSnapshot(3,1,12,72,44)')  # 旋钮设置 0.096，助力后给定 0.072
    assert page.locator('#debug-given').inner_text() == '0.072 N·m'
    assert page.locator('#debug-mode').inner_text() == '速度曲线助力'
    assert slider.input_value() == '0.096'
    assert page.evaluate('benchCalls') == [['watch', True]]
    page.get_by_role('button', name='启用手机调节').click()
    page.get_by_role('button', name='确认启用').click()
    assert page.evaluate('benchCalls.at(-1)') == ['authorize']
    page.evaluate("benchReply(true,'idle','')")
    slider.press('ArrowRight')
    assert page.evaluate('benchCalls.at(-1)') == ['set', 13, 44]
    assert slider.is_disabled() and slider.input_value() == '0.096'
    page.evaluate("benchSnapshot(7,1,13,104,45);benchReply(true,'idle','')")
    assert slider.input_value() == '0.104'
    assert page.locator('#debug-given').inner_text() == '0.104 N·m'
    # 模拟拖动一半收到旋钮的新版本。不允许把旧预览写回去。
    slider.dispatch_event('pointerdown')
    slider.evaluate("el=>{el.value='.160';el.dispatchEvent(new Event('input'))}")
    page.evaluate('benchSnapshot(3,1,14,112,46)')
    slider.evaluate("el=>{el.value='.168';el.dispatchEvent(new Event('change'))}")
    assert page.evaluate("benchCalls.filter(x=>x[0]==='set').length") == 1
    assert slider.input_value() == '0.112'
    assert '旋钮已改档' in page.locator('#debug-state').inner_text()
    page.get_by_role('button', name='调回零').click()
    assert page.evaluate('benchCalls.at(-1)') == ['zero']
    page.evaluate("benchSnapshot(3,1,0,0,47);benchReply(true,'idle','')")
    assert slider.input_value() == '0'
    page.emulate_media(reduced_motion='reduce')
    page.evaluate('new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))')
    page.screenshot(path=str(dist / 'PINX-1.9-旧板同步.png'), animations='disabled')
    # 320px 与较宽视口检查现有布局不裁切调档、归零和读数。
    for width, height in [(320, 560), (960, 860)]:
        page.set_viewport_size({'width': width, 'height': height})
        expect(page.get_by_role('button', name='调回零')).to_be_in_viewport()
        assert page.locator('#debug-given').is_visible()
        assert page.locator('#app').evaluate('el=>el.scrollWidth===el.clientWidth')
    page.get_by_role('button', name='返回').click()
    assert page.evaluate("benchCalls.filter(x=>x[0]==='watch')") == [['watch', True]]
    assert page.locator('#draft').inner_text() == '0.0'
    assert page.locator('#preset-unit').inner_text() == '刻度'
    assert page.locator('#preset-up').is_enabled()
    assert page.evaluate('motors.length') == 0

    # 从首页直接连接同一板端。离线旧预设不得作为台架读数，也不能发送给板端。
    page.set_viewport_size({'width': 390, 'height': 860})
    page.evaluate("""
      setLink('未连接板子','已断开连接','连接板子');
      benchCalls.length=0;
      setLink('已连接 FitDeck','共享台架','断开',true);
    """)
    assert page.evaluate('benchCalls') == [['watch', True]]
    assert page.locator('#draft').inner_text() == '—'
    assert page.locator('#preset-up').is_disabled()
    assert not page.locator('#preset-enable').is_visible()
    page.evaluate('benchSnapshot(0,0,0,0,100)')
    assert page.locator('#draft').inner_text() == '—'
    # 验证 51 档都用设定档显示，助力后的给定不改变首页刻度。
    readings = page.evaluate("""Array.from({length:51},(_,step)=>{
      benchSnapshot(1,1,step,step*4,101+step);
      return [document.querySelector('#draft').textContent,document.querySelector('#preset-target').textContent,
        document.querySelector('#ruler svg').style.transform];
    })""")
    assert readings == [[f'{step/10:.1f}', f'目标 {step*8/1000:.3f} N·m', f'translateX({-step*15}px)']
                        for step in range(51)]
    assert page.evaluate('benchCalls') == [['watch', True]]
    assert page.locator('#preset-down').is_disabled() and page.locator('#preset-up').is_disabled()
    assert page.locator('#ruler').get_attribute('aria-disabled') == 'true'
    page.evaluate('benchSnapshot(1,0,25,200,152)')
    page.locator('#preset-enable').click()
    assert page.evaluate('benchCalls') == [['watch', True], ['authorize']]
    page.evaluate("benchReply(true,'idle','')")
    assert page.locator('#preset-up').is_enabled()
    page.locator('#preset-up').click()
    assert page.evaluate('benchCalls.at(-1)') == ['set', 26, 152]
    assert page.locator('#draft').inner_text() == '2.5'  # 写入未确认不改变读数
    assert page.locator('#preset-down').is_disabled()
    page.evaluate("benchSnapshot(5,0,26,208,153);benchReply(true,'idle','')")
    assert page.locator('#draft').inner_text() == '2.6'
    assert page.locator('#preset-target').inner_text() == '目标 0.208 N·m'

    ruler = page.locator('#ruler')
    ruler.scroll_into_view_if_needed()
    box = ruler.bounding_box()
    x,y = box['x']+box['width']/2, box['y']+box['height']/2
    page.mouse.move(x,y)
    page.mouse.down()
    page.mouse.move(x-30,y,steps=4)
    assert page.locator('#draft').inner_text() == '2.8'
    assert page.evaluate("benchCalls.filter(x=>x[0]==='set').length") == 1
    page.mouse.up()
    assert page.evaluate('benchCalls.at(-1)') == ['set',28,153]
    page.evaluate("benchSnapshot(5,0,28,224,154);benchReply(true,'idle','')")
    page.mouse.move(x,y)
    page.mouse.down()
    page.mouse.move(x-30,y,steps=4)
    page.evaluate('benchSnapshot(1,0,29,232,155)')
    page.mouse.up()
    assert page.evaluate("benchCalls.filter(x=>x[0]==='set').length") == 2
    assert page.locator('#draft').inner_text() == '2.9'
    assert '旋钮已改档' in page.locator('#preset-state').inner_text()

    ruler.press('End')
    assert page.evaluate('benchCalls.at(-1)') == ['set',50,155]
    page.evaluate("benchSnapshot(5,0,50,400,156);benchReply(true,'idle','')")
    assert page.locator('#preset-up').is_disabled()
    ruler.press('Home')
    assert page.evaluate('benchCalls.at(-1)') == ['set',0,156]
    page.evaluate("benchSnapshot(1,0,0,0,157);benchReply(true,'idle','')")
    assert page.locator('#preset-down').is_disabled()
    assert page.evaluate('presets.length') == 0
    assert page.evaluate('localStorage.pinxStep') == '26'

    # 首页与调试页切换不断开；离开调节界面才撤回手机会话。
    page.get_by_role('button',name='调试模式',exact=False).click()
    assert slider.is_enabled() and slider.input_value() == '0'
    page.get_by_role('button', name='返回').click()
    page.get_by_role('button', name='我的', exact=True).click()
    assert page.evaluate('benchCalls.at(-1)') == ['watch', False]
    page.get_by_role('button', name='运动', exact=True).click()
    assert page.evaluate('benchCalls.at(-1)') == ['watch', True]
    page.evaluate('benchSnapshot(1,0,25,200,158)')
    assert page.locator('#preset-up').is_disabled()
    expect(page.locator('#preset-enable')).to_be_visible()
    for width,height in [(390,860), (320,560), (960,860)]:
        page.set_viewport_size({'width':width,'height':height})
        page.locator('#preset').scroll_into_view_if_needed()
        assert page.locator('#preset').evaluate('el=>el.scrollWidth===el.clientWidth')
        expect(page.locator('#preset-target')).to_be_in_viewport()
    page.set_viewport_size({'width':390,'height':860})
    page.evaluate('document.querySelector("main").scrollTop=0')
    page.screenshot(path=str(dist / 'PINX-1.9-首页同步.png'), animations='disabled')
    page.evaluate("setLink('未连接板子','已断开连接','连接板子')")
    assert page.locator('#draft').inner_text() == '—' and page.locator('#preset-up').is_disabled()
    page.get_by_role('button',name='调试模式',exact=False).click()
    assert slider.is_disabled() and page.locator('.torque-reading b').inner_text() == '—'

    # 遥测只在调试页读取；无数据状态绝不画成一条零线。
    pos = page.locator('#motion-position')
    rpm = page.locator('#motion-rpm')
    chart_status = page.locator('#motion-status')
    path = pos.locator('.motion-trace')
    linked = "setLink('已连接 FitDeck','双端同步','断开',true,true)"
    unplugged = "setLink('未连接板子','已断开连接','连接板子')"
    page.evaluate(linked)
    assert page.evaluate('motionCalls') == [True]
    expect(chart_status).to_have_text('等待电机反馈…')
    page.evaluate('benchSnapshot(1,0,0,0,200);motionSample(1,0,0,0,0)')
    expect(chart_status).to_contain_text('无实测曲线')
    assert path.get_attribute('d') == '' and pos.locator('b').inner_text() == '—'
    page.screenshot(path=str(dist / 'PINX-1.9-曲线预演.png'), animations='disabled')
    page.evaluate(unplugged)
    page.evaluate(linked)
    assert page.evaluate('motionCalls') == [True, False, True]

    # 零档也有实测反馈；板端毫秒时间戳的回绕与重复读取不能制造断层或多采样。
    page.evaluate('benchSnapshot(3,0,0,0,201);motionSample(2,1,4294967200,16384,20)')
    expect(pos.locator('b')).to_have_text('0.0')
    page.evaluate('motionSample(2,1,24,24576,-24)')
    expect(pos.locator('b')).to_have_text('90.0')
    expect(rpm.locator('b')).to_have_text('−24')
    assert slider.input_value() == '0'
    before = path.get_attribute('d')
    assert before.count('M') == 1 and before.count('L') == 1
    page.evaluate('motionSample(2,1,24,30000,320)')
    assert path.get_attribute('d') == before
    expect(chart_status).to_contain_text('反馈中断', timeout=2500)
    expect(rpm.locator('b')).to_have_text('—')
    page.evaluate('motionSample(2,2,1150,8,9);motionSample(2,2,1280,16,8)')
    assert path.get_attribute('d').count('M') == 2
    expect(pos.locator('b')).to_have_text('0.1')
    page.evaluate('motionSample(4,0,0,0,0)')
    expect(chart_status).to_contain_text('正在重试')

    # 开着实时曲线时仍可调档、归零；超过窗口的采样不会残留。
    page.evaluate("""for(let i=0;i<=90;i++){
      const t=i*.15, pos=Math.round(27000*Math.sin(t*1.5)), rpm=Math.round(74*Math.cos(t*1.5));
      motionSample(2,3,2200+i*120,pos,rpm);
    }""")
    assert page.evaluate('motionPoints.length') == 67
    expect(chart_status).to_contain_text('实测反馈')
    page.get_by_role('button',name='启用手机调节').click()
    page.get_by_role('button',name='确认启用').click()
    page.evaluate("benchReply(true,'idle','')")
    slider.press('ArrowRight')
    assert page.evaluate('benchCalls.at(-1)') == ['set',1,201]
    page.evaluate("benchSnapshot(7,0,1,8,202);benchReply(true,'idle','')")
    assert slider.input_value() == '0.008'
    page.get_by_role('button', name='调回零').click()
    assert page.evaluate('benchCalls.at(-1)') == ['zero']
    page.evaluate("benchSnapshot(3,0,0,0,203);benchReply(true,'idle','')")
    page.evaluate("""for(let i=91;i<=160;i++){
      const t=i*.15;
      motionSample(2,3,2200+i*120,Math.round(27000*Math.sin(t*1.5)),Math.round(74*Math.cos(t*1.5)));
    }""")
    page.screenshot(path=str(dist / 'PINX-1.9-实时曲线.png'), animations='disabled')
    for width,height in [(320,560),(960,860)]:
        page.set_viewport_size({'width':width,'height':height})
        expect(page.get_by_role('button',name='调回零')).to_be_in_viewport()
        assert page.locator('main').evaluate('el=>el.scrollWidth===el.clientWidth')
        rpm.scroll_into_view_if_needed()
        expect(pos.get_by_role('img')).to_be_in_viewport(ratio=.95)
        expect(rpm.get_by_role('img')).to_be_in_viewport(ratio=.95)
        if width == 320:
            page.screenshot(path=str(dist / 'PINX-1.9-曲线窄屏.png'), animations='disabled')

    # 快速离开和返回时不保留旧曲线；后台和断连也取消读取。
    page.get_by_role('button',name='返回').click()
    assert page.evaluate('motionCalls.at(-1)') is False
    page.evaluate('motionSample(2,3,28000,10000,15)')
    page.get_by_role('button',name='调试模式',exact=False).click()
    assert page.evaluate('motionCalls.at(-1)') is True and path.get_attribute('d') == ''
    page.evaluate("""Object.defineProperty(document,'hidden',{configurable:true,value:true});
      document.dispatchEvent(new Event('visibilitychange'));""")
    assert page.evaluate('motionCalls.at(-1)') is False
    page.evaluate("delete document.hidden;document.dispatchEvent(new Event('visibilitychange'))")
    assert page.evaluate('motionCalls.at(-1)') is True
    page.evaluate('motionSample(2,1,27000,0,0)')
    assert pos.locator('b').inner_text() == '0.0'
    page.evaluate(unplugged)
    assert page.evaluate('motionCalls.at(-1)') is False and path.get_attribute('d') == ''
    assert not errors, errors
    browser.close()
    print('APK 页面测试通过：实时曲线、预演、断段、后台与断连；原有调档、训练、51 档映射和冲突保护通过')
