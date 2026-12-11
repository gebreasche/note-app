# Note App

A simple offline note-taking app for Android, built with Kotlin and Jetpack Compose.

## Features
- Create, edit and delete notes (autosaved as you type)
- Pin important notes to the top
- Search by title or content
- Undo after deleting
- Light/dark theme (Material You colors on Android 12+)
- Notes are stored locally on the device

## Get the APK
Every push to `main` builds a debug APK via GitHub Actions.

1. Open the **Actions** tab and pick the latest **Android APK** run (or run it manually with *Run workflow*).
2. Download the `note-app-debug-apk` artifact at the bottom of the run page and unzip it.
3. Copy `app-debug.apk` to your phone and open it. You may need to allow "Install unknown apps".

## Build locally
Requires JDK 17, the Android SDK and Gradle 8.9:

```
gradle assembleDebug
```

The APK is written to `app/build/outputs/apk/debug/app-debug.apk`.
