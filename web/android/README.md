# PalmVerify 安卓 App

所有组员可以使用同一份 APK。App 从现有电脑工作台二维码读取 HTTPS 后端地址和配对凭据，再打开那个后端提供的手机采集页。安卓相机用于扫码，刷掌取景和识别页面复用 `web/scan.html`。安装、配对和换电脑的操作见[双端使用与配对](../../docs/phone-console.md#安卓-app-扫码连接)。

## 构建内部测试 APK

准备 JDK 17 或 21 和 Android SDK。Android Studio 的 SDK Manager 中安装 **Android SDK Platform 36** 及 **Build-Tools 36.0.0**。还要让 Gradle 找到 SDK，可以通过 Android Studio 打开本目录，或设置系统的 `ANDROID_HOME`。

从仓库根目录运行：

```powershell
Set-Location web/android
.\gradlew.bat :app:assembleDebug
```

APK 位于 `web/android/app/build/outputs/apk/debug/app-debug.apk`。在安卓 7.0 及以上的测试设备上安装，并使用较新的 Android System WebView。调试包适合组内安装和课程演示。后端需能通过二维码上的 HTTPS 地址访问，运行方式见[项目导读](../../README.md#快速启动)。
