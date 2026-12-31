# PalmVerify for Android

The optional Android wrapper reads the HTTPS host and pairing credential from the desktop QR code. It uses the system camera for pairing and loads the server's `web/scan.html` in WebView for enrollment and identification. Each teammate can use the same APK with a separate backend.

## Build a debug APK

Use JDK 17 or 21 and install Android SDK Platform 36 and Build-Tools 36.0.0 through Android Studio. Open this directory in Android Studio or set `ANDROID_HOME` to the SDK path. From the repository root run the following commands.

```powershell
Set-Location web/android
.\gradlew.bat :app:assembleDebug
```

The output is `web/android/app/build/outputs/apk/debug/app-debug.apk`. Use Android 7.0 or later with an up-to-date System WebView. Start the [desktop service](../../README.md#quick-start), scan the code and grant camera access. See [phone pairing](../../docs/phone-console.md#phone-pairing) for setup and troubleshooting.
