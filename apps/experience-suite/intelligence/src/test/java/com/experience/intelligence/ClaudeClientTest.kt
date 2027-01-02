package com.experience.intelligence

import com.experience.intelligence.net.ClaudeClient
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner

/**
 * Unit tests for the pure helpers in [ClaudeClient]: non-streaming response text extraction and the
 * HTTP-status-to-message mapping. No network calls are made. Robolectric supplies org.json.
 */
@RunWith(RobolectricTestRunner::class)
class ClaudeClientTest {

    @Test fun extractsTextFromANonStreamingResponse() {
        val body = """
            {"id":"msg_1","type":"message","role":"assistant",
             "content":[{"type":"text","text":"Hello "},{"type":"text","text":"there"}],
             "model":"claude-sonnet-5-6"}
        """.trimIndent()
        assertEquals("Hello there", ClaudeClient.extractText(body))
    }

    @Test fun extractTextIsEmptyForMalformedOrEmptyContent() {
        assertEquals("", ClaudeClient.extractText("not json"))
        assertEquals("", ClaudeClient.extractText("""{"content":[]}"""))
    }

    @Test fun maps401ToAClearKeyError() {
        val f = ClaudeClient.failureFor(401, """{"type":"error","error":{"type":"authentication_error","message":"invalid x-api-key"}}""")
        assertTrue(f.message.contains("401"))
        assertTrue(f.message.lowercase().contains("key"))
    }

    @Test fun maps429And500() {
        assertTrue(ClaudeClient.failureFor(429, null).message.contains("429"))
        assertTrue(ClaudeClient.failureFor(503, null).message.contains("503"))
    }

    @Test fun includesApiMessageForOtherStatuses() {
        val f = ClaudeClient.failureFor(400, """{"type":"error","error":{"type":"invalid_request_error","message":"max_tokens too large"}}""")
        assertTrue(f.message.contains("400"))
        assertTrue(f.message.contains("max_tokens too large"))
    }

    @Test fun parseApiErrorReadsMessageOrNull() {
        assertEquals("boom", ClaudeClient.parseApiError("""{"error":{"message":"boom"}}"""))
        assertNull(ClaudeClient.parseApiError("""{"no":"error"}"""))
        assertNull(ClaudeClient.parseApiError("garbage"))
    }
}
