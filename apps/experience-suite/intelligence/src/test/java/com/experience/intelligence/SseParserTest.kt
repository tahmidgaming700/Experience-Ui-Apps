package com.experience.intelligence

import com.experience.intelligence.net.SseParser
import com.experience.intelligence.net.SseParser.StreamEvent
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner

/**
 * Unit tests for the pure Claude SSE stream parser. Robolectric supplies org.json. No network.
 */
@RunWith(RobolectricTestRunner::class)
class SseParserTest {

    @Test fun parsesTextDelta() {
        val ev = SseParser.parseLine("""data: {"type":"content_block_delta","index":0,"delta":{"type":"text_delta","text":"Hello"}}""")
        assertTrue(ev is StreamEvent.Delta)
        assertEquals("Hello", (ev as StreamEvent.Delta).text)
    }

    @Test fun ignoresNonDataLines() {
        assertNull(SseParser.parseLine("event: content_block_delta"))
        assertNull(SseParser.parseLine(""))
        assertNull(SseParser.parseLine(": a comment / heartbeat"))
    }

    @Test fun messageStopEndsTheStream() {
        assertEquals(StreamEvent.Stop, SseParser.parseLine("""data: {"type":"message_stop"}"""))
    }

    @Test fun errorEventCarriesTheMessage() {
        val ev = SseParser.parseLine("""data: {"type":"error","error":{"type":"overloaded_error","message":"Overloaded"}}""")
        assertTrue(ev is StreamEvent.Failure)
        assertEquals("Overloaded", (ev as StreamEvent.Failure).message)
    }

    @Test fun ignoresOtherEventTypesAndToolDeltas() {
        assertEquals(StreamEvent.Ignore, SseParser.parseLine("""data: {"type":"message_start"}"""))
        assertEquals(StreamEvent.Ignore, SseParser.parseLine("""data: {"type":"ping"}"""))
        assertEquals(StreamEvent.Ignore, SseParser.parseLine("""data: {"type":"content_block_start","content_block":{"type":"text"}}"""))
        assertEquals(
            StreamEvent.Ignore,
            SseParser.parseLine("""data: {"type":"content_block_delta","delta":{"type":"input_json_delta","partial_json":"{"}}"""),
        )
    }

    @Test fun malformedJsonIsIgnoredNotThrown() {
        assertEquals(StreamEvent.Ignore, SseParser.parseLine("data: {not json"))
        assertEquals(StreamEvent.Ignore, SseParser.parseLine("data:"))
    }

    @Test fun toleratesCarriageReturnsAndSpacing() {
        val ev = SseParser.parseLine("data:  {\"type\":\"content_block_delta\",\"delta\":{\"type\":\"text_delta\",\"text\":\" world\"}}\r")
        assertEquals(" world", (ev as StreamEvent.Delta).text)
    }

    @Test fun reassemblesFullReplyFromAStream() {
        val lines = listOf(
            """data: {"type":"message_start"}""",
            "event: content_block_delta",
            """data: {"type":"content_block_delta","delta":{"type":"text_delta","text":"EarthOS "}}""",
            """data: {"type":"content_block_delta","delta":{"type":"text_delta","text":"Intelligence"}}""",
            """data: {"type":"message_delta"}""",
            """data: {"type":"message_stop"}""",
        )
        val sb = StringBuilder()
        var stopped = false
        for (l in lines) {
            when (val ev = SseParser.parseLine(l)) {
                is StreamEvent.Delta -> sb.append(ev.text)
                StreamEvent.Stop -> stopped = true
                else -> {}
            }
        }
        assertEquals("EarthOS Intelligence", sb.toString())
        assertTrue(stopped)
    }
}
