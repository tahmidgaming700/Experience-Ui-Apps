package com.experience.updater

import com.experience.updater.Fixtures.EUI12_MANIFEST
import com.experience.updater.Fixtures.PE121_DATE
import com.experience.updater.Fixtures.PE13_DATE
import com.experience.updater.Fixtures.PE_MANIFEST
import com.experience.updater.Fixtures.build
import com.experience.updater.logic.CheckResult
import com.experience.updater.logic.DataPolicy
import com.experience.updater.logic.InstallRecords
import com.experience.updater.logic.Installed
import com.experience.updater.logic.Manifest
import com.experience.updater.logic.Manifests
import com.experience.updater.logic.OfferKind
import com.experience.updater.logic.Selection
import com.experience.updater.logic.Source
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner

@RunWith(RobolectricTestRunner::class)
class SelectionTest {
    private val pe = Manifests.parse(PE_MANIFEST, Source.PixelExperience)
    private val eui = Manifests.parse(EUI12_MANIFEST, Source.ExperienceUi)

    /** Pure Pixel Experience 12.1 as flashed: no build-number property, the base's system date. */
    private val pe121 = Installed(sdk = 32, isExperienceUi = false, buildNumber = null, systemDateUtc = PE121_DATE)
    private val pe13 = Installed(sdk = 33, isExperienceUi = false, buildNumber = null, systemDateUtc = PE13_DATE)
    private val eui20 = Installed(sdk = 32, isExperienceUi = true, buildNumber = "EXP2.0.0.202612081634.userdebug", systemDateUtc = PE121_DATE)

    private fun available(r: CheckResult) = (r as? CheckResult.Available)?.offer ?: throw AssertionError("expected an offer, got $r")

    @Test fun pe13IsOfferedOnPe121InBeta() {
        val o = available(Selection.evaluate(pe, "beta", pe121))
        assertEquals("PE13.202612141200", o.build.buildNumber)
        assertEquals(OfferKind.Upgrade, o.kind)
        assertFalse(o.eraseData)
        assertFalse(o.installedUnknown)
    }

    @Test fun stableChannelHasNoPe13() {
        // Stable only lists 12.1, which is installed (recognised by its system date).
        val r = Selection.evaluate(pe, "stable", pe121)
        assertTrue(r is CheckResult.UpToDate)
        assertEquals("EXP2.1.0.202612111755.pe", (r as CheckResult.UpToDate).current?.buildNumber)
    }

    @Test fun pe13IsNotReofferedOnceInstalled() {
        // Recognised by its system date from the manifest ...
        assertTrue(Selection.evaluate(pe, "beta", pe13) is CheckResult.UpToDate)
        // ... and by the updater's record when the manifest has no date.
        val noDate = Manifest(2, Source.PixelExperience, "PE", pe.builds.map { it.copy(systemBuildDateUtc = null) })
        val unknown = Installed(33, false, null, 1_800_000_000L)
        val recorded = InstallRecords.reconcile(
            InstallRecords.State(InstallRecords.Pending("PE13.202612141200", 33, PE121_DATE), null), 33, 1_800_000_000L,
        )
        val device = unknown.copy(buildNumber = InstallRecords.installedBuild("", recorded))
        assertTrue(Selection.evaluate(noDate, "beta", device) is CheckResult.UpToDate)
    }

    @Test fun newerSameSdkBuildIsAnUpdate() {
        val m = Manifest(2, Source.PixelExperience, "PE", listOf(
            build(33, "PE13.202612141200", fromSdk = listOf(32, 33), date = PE13_DATE),
            build(33, "PE13.202701010000", fromSdk = listOf(32, 33), date = PE13_DATE + 100),
        ))
        val o = available(Selection.evaluate(m, "stable", pe13))
        assertEquals("PE13.202701010000", o.build.buildNumber)
        assertEquals(OfferKind.Update, o.kind)
        // Once that one is installed, nothing is offered.
        assertTrue(Selection.evaluate(m, "stable", pe13.copy(systemDateUtc = PE13_DATE + 100)) is CheckResult.UpToDate)
    }

    @Test fun stagedUpgradeOffersTheFirstBuildOfTheNextVersion() {
        // From Android 12L the upgrade is the EARLIEST build of the next version (13), not the
        // newest, and not the highest version (14) — a staged 32 -> 33 step.
        val m = Manifest(2, Source.PixelExperience, "PE", listOf(
            build(33, "PE13.2", fromSdk = listOf(32)),
            build(33, "PE13.1", fromSdk = listOf(32)), // earliest 13 build
            build(34, "PE14.1", fromSdk = listOf(32, 33)),
            build(34, "PE14.3", fromSdk = listOf(33)), // not installable from 32
        ))
        val o = available(Selection.evaluate(m, "stable", pe121))
        assertEquals("PE13.1", o.build.buildNumber)
        assertEquals(OfferKind.Upgrade, o.kind)
    }

    @Test fun requiresFromSdkIsHonoured() {
        val m = Manifest(2, Source.PixelExperience, "PE", listOf(build(34, "PE14.1", fromSdk = listOf(33))))
        val r = Selection.evaluate(m, "stable", pe121)
        assertTrue(r is CheckResult.UpToDate)
        assertNull((r as CheckResult.UpToDate).current)
    }

    @Test fun eraseBuildsWarn() {
        val m = Manifest(2, Source.PixelExperience, "PE", listOf(build(33, "PE13.1", fromSdk = listOf(32), data = DataPolicy.Erase)))
        val o = available(Selection.evaluate(m, "stable", pe121))
        assertTrue(o.eraseData)
        assertTrue(o.eraseReason!!.contains("erases"))
    }

    @Test fun experienceUiFromAndroid13IsADowngradeThatErases() {
        val o = available(Selection.evaluate(eui, "stable", pe13))
        assertEquals(OfferKind.Downgrade, o.kind)
        assertEquals("EXP2.0.0.202612081634.userdebug", o.build.buildNumber)
        assertTrue(o.eraseData)
        assertTrue(o.eraseReason!!.contains("factory data reset"))
        // Android 14 too.
        assertEquals(OfferKind.Downgrade, available(Selection.evaluate(eui, "stable", pe13.copy(sdk = 34))).kind)
    }

    @Test fun experienceUiFromPurePe121IsASwitchThatKeepsData() {
        val o = available(Selection.evaluate(eui, "stable", pe121))
        assertEquals(OfferKind.Switch, o.kind)
        assertFalse(o.eraseData)
    }

    @Test fun experienceUiInstalledIsUpToDate() {
        assertTrue(Selection.evaluate(eui, "stable", eui20) is CheckResult.UpToDate)
    }

    @Test fun pixelExperienceFromExperienceUiIsASwitchThatErases() {
        // Same Android version (12L), other line; the personal build erases the phone.
        val o = available(Selection.evaluate(pe, "stable", eui20))
        assertEquals(OfferKind.Switch, o.kind)
        assertTrue(o.eraseData)
    }

    @Test fun buildsMarkedNotFromExperienceUiAreNotOfferedToIt() {
        // Without the requirement, Pixel Experience 13 would be a keep-data "Upgrade" of EarthOS 2.0.
        assertEquals("PE13.202612141200", available(Selection.evaluate(pe, "beta", eui20)).build.buildNumber)
        val marked = Manifest(2, Source.PixelExperience, "PE", pe.builds.map { if (it.sdk == 33) it.copy(allowFromExperienceUi = false) else it })
        // EarthOS 2.0: only the erasing switch to pure 12.1 is left.
        val o = available(Selection.evaluate(marked, "beta", eui20))
        assertEquals("EXP2.1.0.202612111755.pe", o.build.buildNumber)
        assertEquals(OfferKind.Switch, o.kind)
        assertTrue(o.eraseData)
        // Pure Pixel Experience 12.1 still gets it.
        assertEquals("PE13.202612141200", available(Selection.evaluate(marked, "beta", pe121)).build.buildNumber)
    }

    @Test fun ownSdkInFromSdkMakesLaterBuildsOfTheSameVersionUpdates() {
        // PixelOS 14 published with from_sdk [33, 34]: recognised once installed, and a later build is an update.
        val px = Installed(34, false, null, 1_724_500_000L)
        val m = Manifest(2, Source.PixelExperience, "PE", listOf(
            build(34, "PX14.202612161300", fromSdk = listOf(33, 34), date = 1_724_500_000L),
            build(34, "PX14.202701010000", fromSdk = listOf(33, 34), date = 1_724_500_100L),
        ))
        val o = available(Selection.evaluate(m, "stable", px))
        assertEquals("PX14.202701010000", o.build.buildNumber)
        assertEquals(OfferKind.Update, o.kind)
        assertTrue(Selection.evaluate(m, "stable", px.copy(systemDateUtc = 1_724_500_100L)) is CheckResult.UpToDate)
    }

    @Test fun sourceDefault() {
        assertEquals(Source.ExperienceUi, Source.of(null, Source.ExperienceUi))
        assertEquals(Source.PixelExperience, Source.of(null))
        assertEquals(Source.PixelExperience, Source.of("pe", Source.ExperienceUi))   // a stored choice wins
        assertEquals(Source.ExperienceUi, Source.of("eui"))
    }

    @Test fun personalPeInExperienceUiBetaIsRecognisedThroughThePeManifest() {
        // Without help, the schema-1 beta (the pure PE build) can't be told apart from what is installed ...
        val unknown = available(Selection.evaluate(eui, "beta", pe121))
        assertTrue(unknown.installedUnknown)
        // ... with the Pixel Experience manifest's system dates it is recognised as installed.
        assertTrue(Selection.evaluate(eui, "beta", pe121, known = pe.builds) is CheckResult.UpToDate)
    }

    @Test fun noDowngradeWhenANewerBuildExists() {
        val m = Manifest(2, Source.PixelExperience, "PE", listOf(
            build(32, "PE12.9", fromSdk = listOf(33)),
            build(34, "PE14.1", fromSdk = listOf(33)),
        ))
        assertEquals(OfferKind.Upgrade, available(Selection.evaluate(m, "stable", pe13)).kind)
        val onlyOld = Manifest(2, Source.PixelExperience, "PE", listOf(build(32, "PE12.9", fromSdk = listOf(33))))
        assertEquals(OfferKind.Downgrade, available(Selection.evaluate(onlyOld, "stable", pe13)).kind)
    }

    @Test fun olderSameSdkBuildIsNotOffered() {
        val m = Manifest(2, Source.PixelExperience, "PE", listOf(build(33, "PE13.1", fromSdk = listOf(33), date = PE13_DATE - 10)))
        assertTrue(Selection.evaluate(m, "stable", pe13) is CheckResult.UpToDate)
    }

    @Test fun emptyChannelIsNotPublished() {
        val m = Manifest(2, Source.PixelExperience, "PE", listOf(build(33, "PE13.1")))
        assertTrue(Selection.evaluate(m, "beta", pe121) is CheckResult.NotPublished)
    }

    @Test fun incrementalDeltaAppliesOnlyWhenInstalledDateIsTheDeltaSource() {
        val deltaUrl = "${Fixtures.DL}/jkm-lx2-pe13/ExperienceUpdate-jkm-lx2-pe13-delta.zip"
        // PE13 carries a delta FROM the 12.1 system image: offered as delta to a phone on 12.1.
        val fromPe121 = pe.builds.map {
            if (it.sdk == 33) it.copy(incremental = com.experience.updater.logic.IncrementalDelta(PE121_DATE, deltaUrl, 5000, Fixtures.SHA_C)) else it
        }
        val o = available(Selection.evaluate(Manifest(2, Source.PixelExperience, "PE", fromPe121), "beta", pe121))
        assertEquals("PE13.202612141200", o.build.buildNumber)
        assertEquals(OfferKind.Upgrade, o.kind)
        assertTrue(o.deltaApplicable)
        assertEquals(deltaUrl, o.build.asDelta()!!.url)
        // A delta whose source is a different system date is not applicable: the full zip is offered.
        val fromOther = pe.builds.map {
            if (it.sdk == 33) it.copy(incremental = com.experience.updater.logic.IncrementalDelta(999L, deltaUrl, 5000, Fixtures.SHA_C)) else it
        }
        val o2 = available(Selection.evaluate(Manifest(2, Source.PixelExperience, "PE", fromOther), "beta", pe121))
        assertEquals("PE13.202612141200", o2.build.buildNumber)
        assertFalse(o2.deltaApplicable)
        // No incremental at all -> never delta-applicable (backward compatible).
        assertFalse(available(Selection.evaluate(pe, "beta", pe121)).deltaApplicable)
    }
}
