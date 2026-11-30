# Guru coach replies (real AI): how to switch on and check them

Guru always works without AI: it gives **guided replies** from its own stage prompts and safety rules, and the app shows "Full coach replies are coming soon". With AI switched on, members who opt in ("Coach replies (AI)" in Guru › What Guru remembers about you) get **coach replies**, labelled as such on each bubble. Guru's safety rules (`guru_provider.INSTRUCTIONS`) are unchanged:
- short replies;
- no diagnosis, legal or financial advice;
- no tools;
- never claims an action;
- safety first;
- private notes never shared.

Stage and status questions, and anything that sounds unsafe, always get guided replies.

## Railway settings (API service)

| Variable | Value | Notes |
|---|---|---|
| `DHASHU_GURU_ENABLED` | `1` | Guru itself (already needed for the Guru tab). |
| `DHASHU_GURU_ENCRYPTION_KEY` | Fernet key | Already set if Guru works; private Guru data is encrypted with it. |
| `DHASHU_GURU_AI_ENABLED` | `1` | Turns on coach replies. |
| `OPENAI_API_KEY` | your key | Never shown or logged anywhere in DhaShu, including the admin test. |
| `DHASHU_GURU_MODEL` | a small, **non-reasoning** model name | See the note on reasoning models below. |
| `DHASHU_ASYNC_GURU` | `1` (optional) | Replies run on the worker; the app shows "Guru is thinking…" while it waits. The **worker service also needs `OPENAI_API_KEY` and `DHASHU_GURU_MODEL`**, otherwise every async reply falls back to guided. |

The app reads `ai_available` from `GET /api/v1/guru/state`, so nothing changes in the app build.

## Check that real replies come back: "Test Guru AI"

1. Sign in to the admin dashboard as the **owner**.
2. Open **Guru**, then press **Test Guru AI**.

This sends one fixed, harmless prompt ("In one short sentence, welcome someone who has just joined DhaShu.") through exactly the same request real replies use, with the server's own key and model. No member data is sent. It shows only:

| Field | Meaning |
|---|---|
| Configured | yes / no (and which variable is missing when no) |
| Model | the `DHASHU_GURU_MODEL` value |
| Result | `ok`, `incomplete`, `refused`, `failed` or `not_configured` |
| Detail | for example `HTTP 401`, `Timed out`, `Reply incomplete: max_output_tokens` |
| Latency | milliseconds for the call |
| Reply | the model's answer to the fixed test prompt (only when `ok`) |

Each test is audited (`guru_ai_test_<result>`) and limited to 5 every 10 minutes per admin.

| Result | What to do |
|---|---|
| `ok` | Coach replies work. Members who opt in now get them. |
| `not_configured` | Set the variables listed in Detail and redeploy. |
| `failed` + `HTTP 401` / `403` | The key is wrong, revoked or lacks access to the model. |
| `failed` + `HTTP 404` | The model name is wrong or not available to this key. |
| `failed` + `HTTP 429` | Rate or spend limit at the provider; check the provider's billing and limits. |
| `failed` + `Timed out` / `Network error` | The provider did not answer within 12 s. Retry; if it persists, check the provider's status. Members get guided replies meanwhile. |
| `failed` + `Provider paused…` | The circuit breaker opened after repeated failures; it retries automatically after 30 s. |
| `incomplete` | The model stopped before finishing (usually `max_output_tokens`). See below. |
| `refused` | The model declined the test prompt; try another model. |

### Reasoning models and `max_output_tokens`

Guru asks for at most **500 output tokens**. A *reasoning* model can spend that whole budget thinking and return `status: incomplete` with no text. Guru then falls back to a guided reply (members never see an error), and "Test Guru AI" shows `incomplete`. Either:
- **recommended:** use a small non-reasoning model (fast, cheap, well within 500 tokens for an 80-word reply); or
- raise `max_output_tokens` in `guru_provider.py` (`reply()` and `diagnose()`), and re-run the test.

## Feedback

Members can rate any Guru reply (👍/👎 with an optional short reason). The owner sees **counts per topic and reply type** under Admin › Guru, never the message text or who sent it.

## Voice input (privacy note)

The microphone button in Guru's message box uses the phone's own speech service through `@capacitor-community/speech-recognition` 7.0.1. **The phone's speech service (on Android usually Google) processes the audio.** DhaShu never receives, stores or logs audio.
- The recognised words appear in the message box for the member to read and edit. Nothing is sent automatically.
- The microphone permission is explained before Android asks for it. If it was denied for good, the app offers Open Settings.
- The button is hidden when the phone has no speech recogniser, and on the web.
