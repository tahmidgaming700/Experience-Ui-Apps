# Experience Glide

A light home app for phones with little RAM; the first target is the Huawei Y9 2019 (JKM-LX2,
Kirin 710, 4 GB). An ordinary APK for Android 11 and later: no root, no ROM change. It is a home
screen on top of Android, not an emulator, and does not run iPhone apps.

- **Home**: the time, battery and free memory, and a dial of up to seven favourites at the thumb
  (right or left hand).
- **Swipe up**: all apps, with search. Hold an app to put it on the dial, see its info or uninstall it.
- **Swipe down**: controls (torch, volume, shortcuts to Android's own settings).
- **Smoothness meter** (in controls): counts drawn and late frames while it is on.
- **Phone check** (in controls): CPU, GPU, Vulkan, memory and whether `/dev/kvm` is visible.

How it stays light: plain Views without Compose or AndroidX; panels and the app grid only change their
translation while moving, so nothing is drawn again; covered panels are hidden; the window is opaque
(no wallpaper layer, no blur); icons are drawn once and kept in GPU memory; nothing runs while the
screen stands still.

```sh
./gradlew :glide:testDebugUnitTest :glide:lintDebug :glide:assembleRelease
```

`EXPERIENCE_PREVIEW_DIR=DIR` makes the tests write a picture of each panel. The release APK is unsigned.
