# EarthOS Intelligence

`apps/experience-suite/intelligence` · `com.experience.intelligence` · display name **EarthOS Intelligence**

> **boot_tested=false.** Nothing here has run on real hardware or against the live Claude API. This
> is compile / structure-validation only; the pure request, streaming, and key-store logic is
> unit-tested with mocks, never with a real key or a network call.

## What it is

EarthOS Intelligence is the EarthOS AI assistant — the "Intelligence" signature feature — a clean
Compose chat app powered by the **Claude (Anthropic) Messages API**. It is a **standalone add-on
app** the owner installs by hand (like EarthOS Updater / EarthOS Face Unlock), **not** part of any
phone ROM image: it is in `experienceStandaloneApps` in `settings.gradle.kts`, deliberately kept out
of the cross-checked `experienceApps` list, and not wired into Android.bp /
`collect-app-prebuilts.sh` / the image verifier.

## Module layout

- `net/ClaudeApi.kt` — endpoint, headers, default model, presets, default system prompt.
- `net/MessageRequest.kt` — **pure** request-body builder (`{model, max_tokens, system, stream,
  messages:[{role,content}]}`) with role normalization (drops streaming/errored/blank turns, trims a
  leading assistant turn, merges consecutive same-role turns). Unit-tested.
- `net/SseParser.kt` — **pure** Server-Sent-Events parser for the streaming response
  (`content_block_delta` text deltas, `message_stop`, `error`). Unit-tested.
- `net/ClaudeClient.kt` — HTTP plumbing on `Dispatchers.IO`: `stream()` (SSE) and `send()`
  (non-streaming), plus pure `extractText` / `failureFor` / `parseApiError` helpers. Maps 401 / 403
  / 429 / 5xx / network errors to clear messages.
- `data/KeyValueStore.kt` + `data/ApiKeyStore.kt` — the key interface and its **pure** wrapper
  (validation, trim, presence, masking, clear). Unit-tested against an in-memory fake.
- `data/SecureStore.kt` — the Android Keystore-backed `EncryptedSharedPreferences` implementation of
  `KeyValueStore` (the only place the key is persisted).
- `data/Prefs.kt` — non-secret settings (model id, system prompt).
- `data/ConversationStore.kt` — optional local history persistence (plain JSON, capped, no key).
- `model/ChatModels.kt`, `IntelligenceViewModel.kt`, `ui/*` — state, orchestration, Compose UI
  (message list, input box, streaming bubbles, new-conversation, history, settings, onboarding).

## API call

`POST https://api.anthropic.com/v1/messages` with headers `x-api-key: <the owner's key>`,
`anthropic-version: 2023-06-01`, `content-type: application/json`. The body is built by
`MessageRequest`. Streaming (`"stream": true`) is the default; the response is read line by line and
each `text_delta` is appended to the assistant bubble as it arrives. `send()` is a non-streaming
fallback. All network work is on a background dispatcher; cancellation (new turn / leaving) is
honored.

## Model selection

Default **`claude-sonnet-5-6`**. The owner can pick a preset or type any model id in Settings (model
ids move over time, so the list is a convenience, not a gate — an unknown id simply comes back as an
API error shown in the chat).

## API key handling (the repo is PUBLIC)

- The owner supplies **their OWN** Anthropic key in onboarding / Settings. **No key is ever
  hardcoded, defaulted, or committed.** With no key set, the UI shows onboarding and links to
  `https://console.anthropic.com/settings/keys`.
- The key is stored with **Android Keystore-backed `EncryptedSharedPreferences`**
  (`androidx.security.crypto`, AES-256-GCM master key) — encrypted at rest, on device only.
- It is only ever sent in the `x-api-key` header to `api.anthropic.com`, never logged, never shared.
  No telemetry; no device email or personal data is sent anywhere. Settings shows only a **masked**
  form of the key (`sk-ant-a…abcd`) and offers replace / remove.

## System prompt (honest)

Default: *"You are EarthOS Intelligence, the on-device assistant for the EarthOS operating system…
You cannot control the device, change settings, or access the user's files or apps…"* — no faked
capabilities. Explicit, safe device intents could be added later. The owner can edit the prompt.

## Tests

`apps/experience-suite/intelligence/src/test` (Robolectric for the org.json-based ones; plain JUnit
for the key-store):

- `MessageRequestTest` — request-body shape and role normalization.
- `SseParserTest` — streaming delta / stop / error parsing and full-reply reassembly.
- `ApiKeyStoreTest` — validation, trim, masking, clear (in-memory fake store; no real keystore).
- `ClaudeClientTest` — non-streaming text extraction and HTTP-status-to-message mapping.

No test makes a real API call or uses a real key.
