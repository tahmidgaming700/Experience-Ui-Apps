package com.experience.intelligence

import com.experience.intelligence.model.ChatMessage
import com.experience.intelligence.model.Role
import com.experience.intelligence.net.MessageRequest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner

/**
 * Unit tests for the pure Claude Messages API request-body builder. No network, no real keys.
 * Robolectric supplies the org.json implementation used by the builder.
 */
@RunWith(RobolectricTestRunner::class)
class MessageRequestTest {

    private fun user(t: String) = ChatMessage(role = Role.USER, text = t)
    private fun assistant(t: String, streaming: Boolean = false, error: Boolean = false) =
        ChatMessage(role = Role.ASSISTANT, text = t, streaming = streaming, error = error)

    @Test fun buildsTheExpectedTopLevelShape() {
        val body = MessageRequest.build(
            model = "claude-sonnet-5-6",
            maxTokens = 1024,
            systemPrompt = "You are EarthOS Intelligence.",
            history = listOf(user("Hi")),
            stream = true,
        )
        assertEquals("claude-sonnet-5-6", body.getString("model"))
        assertEquals(1024, body.getInt("max_tokens"))
        assertEquals("You are EarthOS Intelligence.", body.getString("system"))
        assertTrue(body.getBoolean("stream"))
        val messages = body.getJSONArray("messages")
        assertEquals(1, messages.length())
        assertEquals("user", messages.getJSONObject(0).getString("role"))
        assertEquals("Hi", messages.getJSONObject(0).getString("content"))
    }

    @Test fun omitsStreamWhenFalseAndSystemWhenBlank() {
        val body = MessageRequest.build("m", 10, "   ", listOf(user("x")), stream = false)
        assertFalse(body.has("stream"))
        assertFalse(body.has("system"))
    }

    @Test fun dropsStreamingErroredAndBlankTurns() {
        val pairs = MessageRequest.normalize(
            listOf(
                user("real question"),
                assistant("partial", streaming = true),
                assistant("network failed", error = true),
                user("   "),
            ),
        )
        assertEquals(1, pairs.size)
        assertEquals("user" to "real question", pairs[0])
    }

    @Test fun trimsLeadingAssistantTurn() {
        val pairs = MessageRequest.normalize(listOf(assistant("leftover"), user("now me")))
        assertEquals(1, pairs.size)
        assertEquals("user", pairs[0].first)
        assertEquals("now me", pairs[0].second)
    }

    @Test fun mergesConsecutiveSameRoleTurns() {
        val pairs = MessageRequest.normalize(listOf(user("one"), user("two"), assistant("reply")))
        assertEquals(2, pairs.size)
        assertEquals("user" to "one\n\ntwo", pairs[0])
        assertEquals("assistant" to "reply", pairs[1])
    }

    @Test fun alternatesUserAssistantUser() {
        val pairs = MessageRequest.normalize(listOf(user("q1"), assistant("a1"), user("q2")))
        assertEquals(listOf("user", "assistant", "user"), pairs.map { it.first })
    }
}
