#!/usr/bin/env bash
# 无 Gradle 构建：使用已安装的 Android SDK 和 JDK，在本机签名。
set -euo pipefail
project_dir=$(cd "$(dirname "$0")/.." && pwd)
: "${ANDROID_JAR:?请指定 SDK 平台 android.jar 路径}"
: "${BUILD_TOOLS:?请指定 Android build-tools 目录}"
src_dir="$project_dir/android/app/src/main"
temp_dir=$(mktemp -d)
mkdir -p "$temp_dir/classes" "$temp_dir/dex" "$project_dir/dist"
javac --release 8 -encoding UTF-8 -cp "$ANDROID_JAR" -d "$temp_dir/classes" "$src_dir/java/local/fitdeck/MainActivity.java"
jar cf "$temp_dir/classes.jar" -C "$temp_dir/classes" .
"$BUILD_TOOLS/d8" --min-api 23 --lib "$ANDROID_JAR" --output "$temp_dir/dex" "$temp_dir/classes.jar"
"$BUILD_TOOLS/aapt" package -f --version-code 6 --version-name 1.3-rc3 -M "$src_dir/AndroidManifest.xml" -S "$src_dir/res" -A "$project_dir/../docs/design/APP" -I "$ANDROID_JAR" -F "$temp_dir/base.apk"
(cd "$temp_dir/dex" && zip -q "$temp_dir/base.apk" classes.dex)
"$BUILD_TOOLS/zipalign" -f 4 "$temp_dir/base.apk" "$temp_dir/aligned.apk"
key_dir="$project_dir/.local-signing"
mkdir -p -m 700 "$key_dir"
if [[ ! -f "$key_dir/debug.jks" ]]; then
  (umask 077; keytool -genkeypair -keystore "$key_dir/debug.jks" -storepass android -keypass android -alias fitdeck -keyalg RSA -keysize 2048 -validity 3650 -dname CN=FitDeckDebug)
fi
"$BUILD_TOOLS/apksigner" sign --ks "$key_dir/debug.jks" --ks-pass pass:android --out "$project_dir/dist/PINX-1.3-rc3.apk" "$temp_dir/aligned.apk"
"$BUILD_TOOLS/apksigner" verify --verbose "$project_dir/dist/PINX-1.3-rc3.apk"
