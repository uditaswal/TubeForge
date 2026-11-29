# T12 step 1: the real auth check (29 Nov 2026): **BLOCKED, one operator action**

Operator approval: they put `GOOGLE_TTS_API_KEY` in `.env` in answer to "do you want me to run the real test once the key is in?". Exactly one real request was made: the fixed 38-character Hindi sample sentence plus the 38-character style line, with the default voice (`hi-IN`, `gemini-3.1-flash-tts-preview`, `Schedar`), key in the `x-goog-api-key` header only.

**Result: HTTP 403, not billed, nothing cached, nothing counted** (no ledger file was written; the key appears in no output file).

Google's message: the **Agent Platform API** (`aiplatform.googleapis.com`) "has not been used in project 8955… before or it is disabled". So the API key is accepted as a credential (the error is "service disabled", not "key invalid" and not a refusal of key-only auth), but the Gemini TTS model is served through that API, and the key's Google Cloud project has not enabled it.

**What unblocks it (operator, in their own Google Cloud console):**
1. Enable the *Agent Platform API* (`aiplatform.googleapis.com`, Vertex AI) for the project that owns this key, and make sure billing is on for it (it is a paid API).
2. Check the key's API restrictions: if it is restricted to "Cloud Text-to-Speech API" only, add the Agent Platform API too (or remove the restriction).
3. Wait a few minutes for it to take effect, then say "retry" and I will make one more request.

I did not retry, enable anything, or fall back to OAuth or a service account (the plan forbids it). If, after enabling, Google still refuses key-only auth for this model, the plan says: stop and report BLOCKED; the free local Kokoro voice remains the default and nothing else depends on this.
