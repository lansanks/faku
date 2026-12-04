#!/usr/bin/env bash
# 使用本机 Android SDK 和 JDK 生成独立的测试安装包。
set -euo pipefail
project_dir=$(cd "$(dirname "$0")/.." && pwd)
android_dir="$project_dir/android"

sdk_dir="${ANDROID_SDK_ROOT:-${ANDROID_HOME:-}}"
if [[ -z "${ANDROID_JAR:-}" && -n "$sdk_dir" ]]; then
  ANDROID_JAR=$(find "$sdk_dir/platforms" -maxdepth 2 -name android.jar -print | sort -V | tail -n1)
fi
if [[ -z "${BUILD_TOOLS:-}" && -n "$sdk_dir" ]]; then
  BUILD_TOOLS=$(find "$sdk_dir/build-tools" -mindepth 1 -maxdepth 1 -type d -print | sort -V | tail -n1)
fi
: "${ANDROID_JAR:?请设置 ANDROID_HOME 或指定 ANDROID_JAR}"
: "${BUILD_TOOLS:?请设置 ANDROID_HOME 或指定 BUILD_TOOLS}"

[[ -r "$ANDROID_JAR" ]] || { printf '找不到 android.jar：%s\n' "$ANDROID_JAR" >&2; exit 1; }
for tool in aapt d8 zipalign apksigner; do
  [[ -x "$BUILD_TOOLS/$tool" ]] || { printf '找不到构建工具：%s\n' "$BUILD_TOOLS/$tool" >&2; exit 1; }
done

temp_dir=$(mktemp -d)
cleanup_build() { rm -r -- "$temp_dir"; }
trap cleanup_build EXIT
mkdir -p "$temp_dir/classes" "$temp_dir/dex" "$temp_dir/web" "$project_dir/dist"
cp "$project_dir"/{index.html,styles.css,training.js,app.js} "$temp_dir/web/"
cp -R "$project_dir/assets" "$temp_dir/web/"

javac --release 8 -encoding UTF-8 -cp "$ANDROID_JAR" -d "$temp_dir/classes" "$android_dir/src/MainActivity.java"
jar cf "$temp_dir/classes.jar" -C "$temp_dir/classes" .
"$BUILD_TOOLS/d8" --min-api 26 --lib "$ANDROID_JAR" --output "$temp_dir/dex" "$temp_dir/classes.jar"
"$BUILD_TOOLS/aapt" package -f --version-code 1 --version-name 1.0 \
  -M "$android_dir/AndroidManifest.xml" -S "$android_dir/res" -A "$temp_dir/web" -I "$ANDROID_JAR" -F "$temp_dir/base.apk"
(cd "$temp_dir/dex" && zip -q "$temp_dir/base.apk" classes.dex)
"$BUILD_TOOLS/zipalign" -f 4 "$temp_dir/base.apk" "$temp_dir/aligned.apk"

key_dir="$project_dir/.local-signing"
mkdir -p -m 700 "$key_dir"
if [[ ! -f "$key_dir/debug.jks" ]]; then
  (umask 077; keytool -genkeypair -keystore "$key_dir/debug.jks" -storepass android -keypass android \
    -alias cadence -keyalg RSA -keysize 2048 -validity 3650 -dname CN=CadenceDebug)
fi
"$BUILD_TOOLS/apksigner" sign --ks "$key_dir/debug.jks" --ks-pass pass:android --out "$temp_dir/Cadence-debug.apk" "$temp_dir/aligned.apk"
"$BUILD_TOOLS/apksigner" verify --verbose "$temp_dir/Cadence-debug.apk"
cp "$temp_dir/Cadence-debug.apk" "$project_dir/dist/Cadence-debug.apk"
printf '已生成 %s\n' "$project_dir/dist/Cadence-debug.apk"
