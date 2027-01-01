package com.experience.updater

import com.experience.updater.Fixtures.EUI12_MANIFEST
import com.experience.updater.Fixtures.PE_MANIFEST
import com.experience.updater.logic.DataPolicy
import com.experience.updater.logic.ManifestException
import com.experience.updater.logic.Manifests
import com.experience.updater.logic.Source
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner

@RunWith(RobolectricTestRunner::class)
class ManifestParsingTest {
    private fun rejects(json: String, source: Source = Source.PixelExperience, contains: String) {
        try {
            Manifests.parse(json, source); fail("accepted: $json")
        } catch (e: ManifestException) {
            assertTrue("'${e.message}' should mention '$contains'", e.message!!.contains(contains))
        }
    }

    @Test fun parsesSchema2() {
        val m = Manifests.parse(PE_MANIFEST, Source.PixelExperience)
        assertEquals(2, m.schema)
        assertEquals(1, m.channel("stable").size)
        val beta = m.channel("beta")
        assertEquals(2, beta.size)
        val pe13 = beta.single { it.sdk == 33 }
        assertEquals("Pixel Experience 13", pe13.label)
        assertEquals("13", pe13.androidVersion)
        assertEquals("PE13.202612141200", pe13.buildNumber)
        assertEquals(DataPolicy.Keep, pe13.data)
        assertEquals(listOf(32, 33), pe13.fromSdk)
        assertEquals(Fixtures.PE13_DATE, pe13.systemBuildDateUtc)
        assertEquals(1, pe13.extraFlash.size)
        assertEquals("ExperienceUpdate-jkm-lx2-pe13.zip", pe13.fileName)
        assertFalse(pe13.experienceUi)
        assertFalse(pe13.bootTested)
        assertTrue(pe13.allowFromExperienceUi)
        assertFalse(pe13.selfErasing)
        assertEquals(DataPolicy.Erase, beta.single { it.sdk == 32 }.data)
    }

    @Test fun schema2OptionalRequirements() {
        val json = PE_MANIFEST
            .replace("\"requires\": {\"from_sdk\": [32, 33]}", "\"requires\": {\"from_sdk\": [32, 33], \"experience_ui\": false}")
            .replace("\"system_build_date_utc\": ${Fixtures.PE121_DATE}}", "\"system_build_date_utc\": ${Fixtures.PE121_DATE}, \"self_erasing\": true}")
        val m = Manifests.parse(json, Source.PixelExperience)
        assertFalse(m.channel("beta").single { it.sdk == 33 }.allowFromExperienceUi)
        assertTrue(m.builds.filter { it.sdk == 32 }.all { it.selfErasing })
        rejects(PE_MANIFEST.replace("\"requires\": {\"from_sdk\": [32, 33]}", "\"requires\": {\"from_sdk\": [32, 33], \"experience_ui\": \"no\"}"),
            contains = "experience_ui")
    }

    @Test fun schema2Validation() {
        val ok = Manifests.parse(PE_MANIFEST, Source.PixelExperience)
        assertTrue(ok.builds.isNotEmpty())
        rejects(PE_MANIFEST.replace("\"data\": \"keep\"", "\"data\": \"maybe\""), contains = "keep")
        rejects(PE_MANIFEST.replace("https://github.com", "http://github.com"), contains = "HTTPS")
        rejects(PE_MANIFEST.replace(Fixtures.SHA_B, "abc"), contains = "SHA-256")
        rejects(PE_MANIFEST.replace("\"requires\": {\"from_sdk\": [32, 33]}", "\"requires\": {\"from_sdk\": []}"), contains = "from_sdk")
        rejects(PE_MANIFEST.replace(", \"requires\": {\"from_sdk\": [32, 33]}", ""), contains = "requires")
        // from_sdk must list the build's own API level (else it is never recognised as installed).
        rejects(PE_MANIFEST.replace("\"requires\": {\"from_sdk\": [32, 33]}", "\"requires\": {\"from_sdk\": [32]}"), contains = "own sdk 33")
        rejects(PE_MANIFEST.replace("ExperienceUpdate-jkm-lx2-pe13.zip", "system.img.xz"), contains = ".zip")
        rejects(PE_MANIFEST.replace("\"device\": \"jkm-lx2\"", "\"device\": \"chagalllte\""), contains = "chagalllte")
        rejects(PE_MANIFEST.replace("\"schema_version\": 2", "\"schema_version\": 3"), contains = "schema")
        rejects("not json", contains = "JSON")
        // The same build number twice in one channel.
        rejects(PE_MANIFEST.replace("PE13.202612141200", "EXP2.1.0.202612111755.pe"), contains = "twice")
    }

    @Test fun schema2ParsesIncrementalDelta() {
        val deltaUrl = "${Fixtures.DL}/jkm-lx2-pe13/ExperienceUpdate-jkm-lx2-pe13-delta.zip"
        val json = PE_MANIFEST.replace(
            "\"system_build_date_utc\": ${Fixtures.PE13_DATE},",
            "\"system_build_date_utc\": ${Fixtures.PE13_DATE}, \"incremental\": {\"from_system_build_date_utc\": ${Fixtures.PE121_DATE}, \"url\": \"$deltaUrl\", \"size\": 5000, \"sha256\": \"${Fixtures.SHA_C}\"},",
        )
        val pe13 = Manifests.parse(json, Source.PixelExperience).channel("beta").single { it.sdk == 33 }
        val inc = pe13.incremental!!
        assertEquals(Fixtures.PE121_DATE, inc.fromSystemBuildDateUtc)
        assertEquals(deltaUrl, inc.url)
        assertEquals(5000L, inc.size)
        assertEquals(Fixtures.SHA_C, inc.sha256)
        // asDelta() swaps in the delta's url/size/sha and clears incremental; the build number stays.
        val delta = pe13.asDelta()!!
        assertEquals(deltaUrl, delta.url)
        assertEquals(5000L, delta.size)
        assertEquals(Fixtures.SHA_C, delta.sha256)
        assertEquals("PE13.202612141200", delta.buildNumber)
        assertNull(delta.incremental)
        // A build with no incremental -> null, and asDelta() is null.
        val pe121 = Manifests.parse(PE_MANIFEST, Source.PixelExperience).channel("stable").single()
        assertNull(pe121.incremental)
        assertNull(pe121.asDelta())
        // A non-delta URL in incremental is rejected.
        rejects(
            PE_MANIFEST.replace(
                "\"system_build_date_utc\": ${Fixtures.PE13_DATE},",
                "\"system_build_date_utc\": ${Fixtures.PE13_DATE}, \"incremental\": {\"from_system_build_date_utc\": ${Fixtures.PE121_DATE}, \"url\": \"https://x/foo.zip\", \"size\": 5, \"sha256\": \"${Fixtures.SHA_C}\"},",
            ),
            contains = "-delta.zip",
        )
    }

    @Test fun parsesTheLiveSchema1Shape() {
        val m = Manifests.parse(EUI12_MANIFEST, Source.ExperienceUi)
        assertEquals(1, m.schema)
        val stable = m.channel("stable").single()
        assertEquals("EarthOS 2.0", stable.label)
        assertEquals(32, stable.sdk)
        assertEquals("12", stable.androidVersion)
        assertTrue(stable.experienceUi)
        assertEquals(DataPolicy.Keep, stable.data)
        assertNull(stable.fromSdk)
        // The personal pure PE build in the beta channel erases the phone and isn't EarthOS.
        val beta = m.channel("beta").single()
        assertFalse(beta.experienceUi)
        assertEquals(DataPolicy.Erase, beta.data)
        assertTrue(beta.selfErasing)
        assertFalse(stable.selfErasing)
    }

    @Test fun schema1UsesTheRecoveryZipAndSkipsUnpublished() {
        val json = """
            {"schema_version": 1, "android_version": "11", "sdk": 30, "channels": {
              "stable": {"version": "2.0.0", "build_number": "EXP2.0.0.1.userdebug", "url": "https://x/a.img.xz", "sha256": "${Fixtures.SHA_A}",
                 "android_version": "12", "sdk": 32,
                 "recovery_zip": {"url": "https://x/a.zip", "sha256": "${Fixtures.SHA_B}", "size": 5}},
              "beta": {"version": "1.0", "build_number": "EXP1.0.0.1.userdebug", "url": null, "sha256": null}}}
        """.trimIndent()
        val m = Manifests.parse(json, Source.ExperienceUi)
        val b = m.builds.single()
        assertEquals("https://x/a.zip", b.url)
        assertEquals(Fixtures.SHA_B, b.sha256)
        assertEquals(32, b.sdk)
        assertEquals("12", b.androidVersion)
        assertTrue(m.channel("beta").isEmpty())
    }

    /** The seed of the live manifest (ota/pixel-experience-jkm-lx2.json) parses in the app too. */
    @Test fun repositorySeedParses() {
        val seed = java.io.File("../../../ota/pixel-experience-jkm-lx2.json")
        if (!seed.isFile) return
        val m = Manifests.parse(seed.readText(), Source.PixelExperience)
        val pe121 = m.channel("stable").single()
        assertEquals(32, pe121.sdk)
        assertEquals(DataPolicy.Erase, pe121.data)
        assertEquals(1668678761L, pe121.systemBuildDateUtc)
        assertFalse(pe121.bootTested)
        assertTrue(pe121.selfErasing)
        assertTrue(32 in pe121.fromSdk!!)
    }

    @Test fun manifestUrls() {
        assertEquals(Manifests.OTA_BASE_URL + "pixel-experience-jkm-lx2.json", Manifests.url(Source.PixelExperience, 32))
        assertEquals(Manifests.OTA_BASE_URL + "experience-ui-12-jkm-lx2.json", Manifests.url(Source.ExperienceUi, 32))
        assertEquals(Manifests.OTA_BASE_URL + "experience-ui-12-jkm-lx2.json", Manifests.url(Source.ExperienceUi, 34))
        assertEquals(Manifests.OTA_BASE_URL + "experience-ui-11-jkm-lx2.json", Manifests.url(Source.ExperienceUi, 30))
    }
}
