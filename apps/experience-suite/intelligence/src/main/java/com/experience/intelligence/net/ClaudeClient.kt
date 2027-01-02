package com.experience.intelligence.net

import com.experience.intelligence.model.ChatMessage
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL

/**
 * Calls the Claude (Anthropic) Messages API. All work is on [Dispatchers.IO]; the request body is
 * built by [MessageRequest] and the streaming response is parsed by [SseParser] — both pure and
 * unit-tested, so this file is just the HTTP plumbing and error mapping.
 *
 * The API key is passed in per call (read from the encrypted store by the caller) and only ever
 * goes out in the x-api-key header to api.anthropic.com — never logged, never sent elsewhere.
 */
object ClaudeClient {

    sealed interface Result {
        /** The complete assistant text. */
        data class Success(val text: String) : Result
        /** A user-facing error message. */
        data class Failure(val message: String) : Result
    }

    /**
     * Streaming request: [onDelta] is called on the IO dispatcher with each text chunk as it
     * arrives; the full text is also returned in [Result.Success]. Cancellation (the user starting
     * a new turn, or leaving) propagates as [CancellationException].
     */
    suspend fun stream(
        apiKey: String,
        model: String,
        maxTokens: Int,
        systemPrompt: String,
        history: List<ChatMessage>,
        onDelta: (String) -> Unit,
    ): Result = withContext(Dispatchers.IO) {
        val body = MessageRequest.buildString(model, maxTokens, systemPrompt, history, stream = true)
        val conn = open(apiKey)
        try {
            writeBody(conn, body)
            val code = conn.responseCode
            if (code !in 200..299) return@withContext failureFor(code, readError(conn))
            val sb = StringBuilder()
            conn.inputStream.bufferedReader().use { reader ->
                reader.lineSequence().forEach { line ->
                    currentCoroutineContext().ensureActive()
                    when (val ev = SseParser.parseLine(line)) {
                        is SseParser.StreamEvent.Delta -> {
                            sb.append(ev.text)
                            onDelta(ev.text)
                        }
                        is SseParser.StreamEvent.Failure -> return@withContext Result.Failure(ev.message)
                        SseParser.StreamEvent.Stop -> return@forEach
                        else -> {}
                    }
                }
            }
            Result.Success(sb.toString())
        } catch (e: CancellationException) {
            throw e
        } catch (e: IOException) {
            Result.Failure(networkMessage(e))
        } finally {
            conn.disconnect()
        }
    }

    /**
     * Non-streaming request: returns the full assistant text (the concatenation of the response's
     * text content blocks) or a failure. Used as a fallback / first pass.
     */
    suspend fun send(
        apiKey: String,
        model: String,
        maxTokens: Int,
        systemPrompt: String,
        history: List<ChatMessage>,
    ): Result = withContext(Dispatchers.IO) {
        val body = MessageRequest.buildString(model, maxTokens, systemPrompt, history, stream = false)
        val conn = open(apiKey)
        try {
            writeBody(conn, body)
            val code = conn.responseCode
            if (code !in 200..299) return@withContext failureFor(code, readError(conn))
            val text = conn.inputStream.bufferedReader().use { it.readText() }
            Result.Success(extractText(text))
        } catch (e: CancellationException) {
            throw e
        } catch (e: IOException) {
            Result.Failure(networkMessage(e))
        } finally {
            conn.disconnect()
        }
    }

    /** Pure: pulls the concatenated "text" from a non-streaming Messages API response body. */
    fun extractText(responseBody: String): String {
        val json = runCatching { JSONObject(responseBody) }.getOrNull() ?: return ""
        val content = json.optJSONArray("content") ?: return ""
        val sb = StringBuilder()
        for (i in 0 until content.length()) {
            val block = content.optJSONObject(i) ?: continue
            if (block.optString("type") == "text") sb.append(block.optString("text"))
        }
        return sb.toString()
    }

    /** Pure: maps an HTTP status + error body to a clear, user-facing message. */
    fun failureFor(code: Int, errorBody: String?): Result.Failure {
        val apiMessage = errorBody?.let { parseApiError(it) }
        val base = when (code) {
            401 -> "Your API key was rejected (401). Check it in Settings, or paste a new one."
            403 -> "Access denied (403). This key can't use the Messages API."
            429 -> "Rate limited (429). Wait a moment and try again."
            in 500..599 -> "The Claude API had a server error ($code). Try again shortly."
            else -> "The request failed (HTTP $code)."
        }
        // Append the API's own detail for statuses without a dedicated explanation.
        val withDetail = if (apiMessage != null && code != 401 && code != 429) "$base $apiMessage" else base
        return Result.Failure(withDetail)
    }

    /** Pure: extracts error.message from an Anthropic error body, or null. */
    fun parseApiError(body: String): String? {
        val json = runCatching { JSONObject(body) }.getOrNull() ?: return null
        val err = json.optJSONObject("error") ?: return null
        return err.optString("message").takeIf { it.isNotBlank() }
    }

    private fun networkMessage(e: IOException): String =
        "Network error: ${e.message ?: "couldn't reach api.anthropic.com"}. Check your connection."

    private fun open(apiKey: String): HttpURLConnection =
        (URL(ClaudeApi.ENDPOINT).openConnection() as HttpURLConnection).apply {
            requestMethod = "POST"
            connectTimeout = 20_000
            readTimeout = 120_000
            doOutput = true
            instanceFollowRedirects = true
            setRequestProperty("content-type", "application/json")
            setRequestProperty(ClaudeApi.HEADER_VERSION, ClaudeApi.VERSION_HEADER)
            setRequestProperty(ClaudeApi.HEADER_KEY, apiKey)
        }

    private fun writeBody(conn: HttpURLConnection, body: String) {
        conn.outputStream.use { it.write(body.toByteArray(Charsets.UTF_8)) }
    }

    private fun readError(conn: HttpURLConnection): String? =
        runCatching { (conn.errorStream ?: conn.inputStream)?.bufferedReader(Charsets.UTF_8)?.use { it.readText() } }
            .getOrNull()
}
