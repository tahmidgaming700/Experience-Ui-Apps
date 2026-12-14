package com.experience.updater

import com.experience.updater.logic.DataPolicy
import com.experience.updater.logic.OsBuild
import com.experience.updater.logic.Source

object Fixtures {
    const val SHA_A = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
    const val SHA_B = "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
    const val SHA_C = "cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc"
    const val DL = "https://github.com/tahmidgaming700/Experience-Ui-Apps/releases/download"

    /** ro.system.build.date.utc of the Pixel Experience 12.1 base (ponces v416). */
    const val PE121_DATE = 1668678761L
    const val PE13_DATE = 1700000000L

    val PE_MANIFEST = """
        {
          "schema_version": 2,
          "product": "Pixel Experience",
          "device": "jkm-lx2",
          "channels": {
            "stable": [
              {"version": "Pixel Experience 12.1", "android_version": "12", "sdk": 32,
               "build_number": "EXP2.1.0.202612111755.pe", "date": "2026-12-11",
               "url": "$DL/jkm-lx2-personal-pe12.1/ExperienceUpdate-jkm-lx2-pe12.1-personal.zip",
               "size": 1227039817, "sha256": "$SHA_A", "changelog": "PE 12.1", "boot_tested": false,
               "data": "erase", "requires": {"from_sdk": [28, 29, 30, 32]},
               "system_build_date_utc": $PE121_DATE}
            ],
            "beta": [
              {"version": "Pixel Experience 12.1", "android_version": "12", "sdk": 32,
               "build_number": "EXP2.1.0.202612111755.pe", "date": "2026-12-11",
               "url": "$DL/jkm-lx2-personal-pe12.1/ExperienceUpdate-jkm-lx2-pe12.1-personal.zip",
               "size": 1227039817, "sha256": "$SHA_A", "changelog": "PE 12.1", "boot_tested": false,
               "data": "erase", "requires": {"from_sdk": [28, 29, 30, 32]},
               "system_build_date_utc": $PE121_DATE},
              {"version": "Pixel Experience 13", "android_version": "13", "sdk": 33,
               "build_number": "PE13.202612141200", "date": "2026-12-14",
               "url": "$DL/jkm-lx2-pe13/ExperienceUpdate-jkm-lx2-pe13.zip",
               "size": 1300000000, "sha256": "$SHA_B", "changelog": "Android 13", "boot_tested": false,
               "data": "keep", "requires": {"from_sdk": [32, 33]},
               "system_build_date_utc": $PE13_DATE,
               "extra_flash": ["If the phone shows 'Installation failed', choose Apply update from SD card again."]}
            ]
          }
        }
    """.trimIndent()

    /** The live experience-ui-12-jkm-lx2.json shape (schema 1). */
    val EUI12_MANIFEST = """
        {
          "schema_version": 1, "product": "Experience UI", "android_version": "12", "sdk": 32, "target": "jkm-lx2",
          "channels": {
            "stable": {"version": "2.0.0", "build_number": "EXP2.0.0.202612081634.userdebug", "display": "Experience UI 2.0",
              "date": "2026-12-08", "variant": "jkm-lx2",
              "url": "$DL/experience-ui-2.0-jkm-lx2/ExperienceUI-2.0-jkm-lx2.zip",
              "size": 1202841510, "sha256": "$SHA_C", "changelog": "2.0", "boot_tested": false},
            "beta": {"version": "2.1", "build_number": "EXP2.1.0.202612111755.pe",
              "display": "Pixel Experience 12.1 + new recovery (personal, erases the phone)", "date": "2026-12-11", "variant": "jkm-lx2",
              "url": "$DL/jkm-lx2-personal-pe12.1/ExperienceUpdate-jkm-lx2-pe12.1-personal.zip",
              "size": 1227039817, "sha256": "$SHA_A", "changelog": "ERASES THE WHOLE PHONE", "boot_tested": false}
          }
        }
    """.trimIndent()

    fun build(
        sdk: Int, number: String, channel: String = "stable", fromSdk: List<Int>? = listOf(sdk - 1, sdk),
        data: DataPolicy = DataPolicy.Keep, date: Long? = null, eui: Boolean = false, source: Source = Source.PixelExperience,
    ) = OsBuild(
        source = source, channel = channel, label = "Build $number", androidVersion = "$sdk", sdk = sdk, buildNumber = number,
        date = "", url = "$DL/x/$number.zip", size = 10, sha256 = SHA_A, changelog = "", bootTested = false, data = data,
        fromSdk = fromSdk, experienceUi = eui, systemBuildDateUtc = date,
    )
}
