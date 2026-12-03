# 训练卡 · FitDeck

[下载 PINX 1.3 RC3](dist/PINX-1.3-rc3.apk)（包名 `local.fitdeck`，版本号 6）。覆盖安装需要与旧版使用相同的签名。安卓应用直接打包 `../docs/design/APP`，离线可浏览七张训练卡，使用模拟训练、报告和个人资料。

蓝牙连接成功后，首页阻力刻度尺解锁。左右拖动或点加减可在 0–5 kg 之间以 0.1 kg 为步长调节。拖动松手时发送预设，断开后置灰。切卡有轻声反馈，跨刻度有轻微齿音和触感。请同步更新板端脚本，板端只在内存中记录预设并打印日志，不驱动电机。

## 板端启动

目标板是本项目的 RDK X5，目录记录为 RDK OS 3.5.0（Ubuntu 22.04.5）。有线 SSH 为 `sunrise@192.168.127.10`，电脑 `enp2s0` 的直连地址为 `192.168.127.20/24`。板端需要 BlueZ 及可用的 BLE 外设广播，启动程序会检查；不要把网线连通当成蓝牙已就绪。

若要看新版翻页日志，先在板端旧程序的终端按 Ctrl+C，再从电脑复制新版脚本；新版脚本兼容旧 App。

```bash
cd /home/linkchen/桌面/faku/fitness-deck
scp board/fitness_board.py sunrise@192.168.127.10:~/
ssh sunrise@192.168.127.10
```

在 SSH 终端（Debian / Ubuntu / Armbian；若蓝牙已开启、依赖已装，可直接执行最后一行）：

```bash
sudo apt install bluez python3-dbus python3-gi
sudo systemctl start bluetooth
bluetoothctl list
sudo bluetoothctl power on
/usr/bin/python3 -u ~/fitness_board.py
```

保持终端打开，等到 `FitDeck 就绪`。若返回 `AccessDenied`，可用 `sudo /usr/bin/python3 -u ~/fitness_board.py` 检查是否为系统总线权限问题。多个适配器可指定 `--adapter hci1`。停止用 Ctrl+C。程序不修改蓝牙名称，也不启用系统的经典蓝牙可发现模式。

## 手机使用

1. 将 APK 复制到安卓手机，用文件管理器安装；如果系统提示，需要允许此次安装来源。支持 Android 6.0+，要求 BLE。
2. 手机打开蓝牙。启动「PINX」→「连接设备」→ 授予附近设备权限 → 选择列表中的 FitDeck。Android 6–11 的扫描使用位置权限；若搜不到，请同时开启系统定位。无需在系统设置里预先配对。界面使用现代 Android System WebView，旧手机请先更新 WebView。
3. 等到「RDK X5 · 已连接」，在训练卡上左滑或右滑。左滑下一张，右滑上一张，首尾循环。下方箭头等效。SSH 当前终端每次切换打印一行，例如：

```text
[2026-12-03T11:35:07.012+08:00] dev_XX_XX_XX_XX_XX_XX  #001 左滑  01 高位下拉 → 02 坐姿划船
```

仅连接后发生的切换会发送，首屏展示和未达到阈值的拖动不发送。手机显示「板端已收到」表示 GATT 写入已被板端确认；超时或断开后手动重连，不重放旧动作。序号每次连接重新计数，满 256 回绕。本程序供近距离演示：不要求配对，不鉴别身份；不要把这个演示服务直接连接到电机或训练器控制。

## 常见问题

- `bluetoothctl list` 为空：系统还没识别到蓝牙控制器；检查板卡型号、驱动、固件、`rfkill list`，或使用支持 Linux 和 BLE 外设模式的 USB 蓝牙适配器。仅有网线不会提供蓝牙。
- 广播注册报错：检查是否已经在另一个终端运行了本程序，以及 `bluetoothctl show` 是否有可用的广播实例。
- 能看训练卡但没有日志：先确认手机显示「已连接 FitDeck」，再切换一次；核对选择的是当前板子，且原 SSH 终端还在运行程序。手机端离线浏览属于正常行为。

## 构建与验证

Android Studio 打开 `android/`（AGP 8.5.2、Gradle 8.7、JDK 17、SDK 34），或使用如下独立构建方式（JDK 11、Android SDK 和 zip）：

```bash
ANDROID_JAR="$ANDROID_HOME/platforms/android-35/android.jar" \
BUILD_TOOLS="$ANDROID_HOME/build-tools/34.0.0" bash tools/build-apk.sh
python3 -m unittest discover -s board -v
python3 tools/check-pinx.py  # 验证新版 APK 内页面，需 Playwright + Chromium
```

独立构建会生成本地测试签名 `.local-signing/debug.jks`，请勿公开或用于生产发布。独立构建和 Android Studio 的默认调试签名不同，更换构建方式时可能需要卸载旧版。

## 旧版 1.1 照片来源

三张 Pexels 摄影作品（[许可说明](https://www.pexels.com/license/)），按原图内容命名：

- [杠铃硬拉 · 841130](https://www.pexels.com/photo/841130/)
- [战绳训练 · 1552242](https://www.pexels.com/photo/1552242/)
- [杠铃上举 · 2261485](https://www.pexels.com/photo/2261485/)
