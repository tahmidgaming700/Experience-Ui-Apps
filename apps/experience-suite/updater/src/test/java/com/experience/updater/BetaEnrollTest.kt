package com.experience.updater

import com.experience.updater.logic.BetaEnroll
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class BetaEnrollTest {

    @Test fun idIsDeterministicAndIgnoresCaseAndSpace() {
        val a = BetaEnroll.idFor("Tester@Example.com")
        val b = BetaEnroll.idFor("  tester@example.com ")
        assertEquals(a, b)
    }

    @Test fun idHasTheExpectedShape() {
        val id = BetaEnroll.idFor("tester@example.com")
        assertTrue("got $id", Regex("^EB-[0-9A-HJKMNP-TV-Z]{4}-[0-9A-HJKMNP-TV-Z]{4}$").matches(id))
        // Crockford base32 never uses I, L, O or U.
        assertFalse(id.substring(3).any { it in "ILOU" })
    }

    @Test fun differentEmailsUsuallyDifferIds() {
        assertNotEquals(BetaEnroll.idFor("a@example.com"), BetaEnroll.idFor("b@example.com"))
    }

    @Test fun matchesAcceptsReentryWithOrWithoutHyphens() {
        val email = "owner@earthos.invalid"
        val id = BetaEnroll.idFor(email)
        assertTrue(BetaEnroll.matches(id, email))
        assertTrue(BetaEnroll.matches(id.replace("-", ""), email))
        assertTrue(BetaEnroll.matches(id.lowercase(), email))
        assertTrue(BetaEnroll.matches(" ${id.replace("-", " ")} ", email))
    }

    @Test fun matchesRejectsWrongIdOrEmptyInput() {
        val email = "owner@earthos.invalid"
        assertFalse(BetaEnroll.matches("EB-0000-0000", email))
        assertFalse(BetaEnroll.matches("", email))
        assertFalse(BetaEnroll.matches("not-an-id", email))
    }

    @Test fun requestCodeIsDeterministicDistinctFromIdAndWellFormed() {
        val email = "tester@example.com"
        val rc = BetaEnroll.requestCode(email)
        assertEquals(rc, BetaEnroll.requestCode("  TESTER@example.com "))
        assertTrue("got $rc", Regex("^RQ-[0-9A-HJKMNP-TV-Z]{4}$").matches(rc))
        // Must not reveal the enrolment ID.
        assertNotEquals(BetaEnroll.canonical(rc), BetaEnroll.canonical(BetaEnroll.idFor(email)))
        assertFalse(BetaEnroll.matches(rc, email))
    }

    @Test fun contactIsTheOwnersBetaAddress() {
        assertEquals("tahmidgaming700@gmail.com", BetaEnroll.CONTACT)
    }

    @Test fun emailValidation() {
        assertTrue(BetaEnroll.isValidEmail("a@b.co"))
        assertTrue(BetaEnroll.isValidEmail("  name.surname@host.example.com "))
        assertFalse(BetaEnroll.isValidEmail("no-at-sign"))
        assertFalse(BetaEnroll.isValidEmail("a@b"))
        assertFalse(BetaEnroll.isValidEmail("a b@c.de"))
        assertFalse(BetaEnroll.isValidEmail(""))
    }

    @Test fun adminIdIsDeterministicAndIgnoresCaseAndSpace() {
        assertEquals(BetaEnroll.adminIdFor("Owner@Example.com"), BetaEnroll.adminIdFor("  owner@example.com "))
    }

    @Test fun adminIdHasTheExpectedShape() {
        val id = BetaEnroll.adminIdFor("owner@example.com")
        assertTrue("got $id", Regex("^AD-[0-9A-HJKMNP-TV-Z]{4}-[0-9A-HJKMNP-TV-Z]{4}-[0-9A-HJKMNP-TV-Z]{4}$").matches(id))
        assertFalse(id.substring(3).any { it in "ILOU" })
        // Twelve Crockford characters (longer than the eight-character beta ID).
        assertEquals(12, BetaEnroll.canonical(id).length - 2) // minus the "AD" prefix
    }

    @Test fun adminIdIsNeverTheBetaId() {
        for (email in listOf("owner@example.com", "a@b.co", "tahmidgaming700@gmail.com")) {
            assertNotEquals(BetaEnroll.canonical(BetaEnroll.adminIdFor(email)), BetaEnroll.canonical(BetaEnroll.idFor(email)))
        }
    }

    @Test fun adminMatchesAcceptsReentryAndRejectsWrong() {
        val email = "owner@earthos.invalid"
        val id = BetaEnroll.adminIdFor(email)
        assertTrue(BetaEnroll.adminMatches(id, email))
        assertTrue(BetaEnroll.adminMatches(id.replace("-", "").lowercase(), email))
        assertTrue(BetaEnroll.adminMatches(" ${id.replace("-", " ")} ", email))
        assertFalse(BetaEnroll.adminMatches("AD-0000-0000-0000", email))
        assertFalse(BetaEnroll.adminMatches("", email))
        // The beta ID must not unlock admin.
        assertFalse(BetaEnroll.adminMatches(BetaEnroll.idFor(email), email))
    }
}
