# EarthOS apps read hidden platform classes reflectively (SystemProperties,
# IOverlayManager). Those live in the boot classpath and are not affected by R8;
# nothing in the app needs to be kept for them. Keep source/line info for crash logs.
-keepattributes SourceFile,LineNumberTable
-renamesourcefileattribute SourceFile

# androidx.security:security-crypto (EncryptedSharedPreferences in Intelligence and
# Face Unlock) bundles Google Tink, which references compile-time-only annotations that
# are not on the Android runtime classpath. R8 full-mode aborts on these as "missing
# class" unless told to ignore them. They are never used at runtime, so don't warn; keep
# Tink's own classes intact (it resolves primitives reflectively by class name).
-dontwarn javax.annotation.**
-dontwarn com.google.errorprone.annotations.**
-dontwarn com.google.api.client.**
-dontwarn org.joda.time.**
-keep class com.google.crypto.tink.** { *; }
