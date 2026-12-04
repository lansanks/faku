# Cadence · 室内骑行

独立的手机训练 App，按参考图复刻器材准备、挑战课程和训练计时三屏。没有运行时网络依赖，也不调用仓库里已有的硬件控制代码。

## 体验

- **安卓：** 安装 [Cadence-debug.apk](dist/Cadence-debug.apk)，支持 Android 8.0 及以上，使用系统 WebView。若界面异常，可更新 Android System WebView。安装包使用本地测试签名，不用于正式发布。
- **网页：** 直接用浏览器打开 `index.html`，或在本目录运行 `node preview.mjs` 并打开 `http://127.0.0.1:8765/`。桌面三屏可以分别操作；点 **Single view** 可切到手机式单屏。
- **界面预览：** [三屏截图](preview.png)。

挑战页可以按难度和时长筛选，切换列表 / 宫格。底栏的首页图标进入器材引导，计时图标打开 `04:38` 的演示；从挑战卡进入则从第一段开始。播放后可暂停、继续、切段及重计当前段落。非预览训练结束后，实际计时时长可在 Activity 里查看，记录存放在当前 App 或浏览器中。

**心率与热量是演示值，不是实测；此 App 不连接或控制设备。** 骑手与器材图像来自用户提供的参考图，仅用于本次还原；如果要对外发布，请先确认素材使用权，或替换为自己的照片。Outfit 字体的许可证见 `assets/OFL-Outfit.txt`。

## 验证与构建

```bash
node --test tests/training.test.js
# 保持另一个终端的 node preview.mjs 运行；浏览器测试需要 Python Playwright 和 Chromium
python3 tests/browser_check.py http://127.0.0.1:8765/
# 已配置 Android SDK、JDK 11+ 和 zip 时
bash android/build-apk.sh
```

也可为构建脚本显式指定 `ANDROID_JAR` 和 `BUILD_TOOLS`。APK 输出到 `dist/Cadence-debug.apk`，本地签名文件放在忽略目录 `.local-signing/`。

### 交付复核

视觉复核结论：`ship`。

| 检查项 | 结果 |
| --- | --- |
| 器材特写 | 修补接缝已去除，车把轮廓和斜向标注保留 |
| 计时状态 | 预览、待开始、暂停均有可见文字 |
| 窄屏可读性 | 320px 窄屏通过，演示说明至少 12px |
| 键盘操作 | 黄绿导航与白色播放键有深色焦点描边 |
| 下一阶段 | `Next` 作为标签，与右侧复位键做了区分 |

计时单元测试、桌面及手机尺寸的 Chromium 交互测试、APK 签名和 APK 内离线资源均已验证。尚未在安卓真机试装。
