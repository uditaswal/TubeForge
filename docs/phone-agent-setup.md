# Make videos from your phone

You set this up once on the machine that renders. After that you open the Claude app on your phone and ask for a
video; the agent works on the machine, using this repository's rules.

**Status: IMPLEMENTED.** The setup script is syntax-checked; the service has not yet been installed or connected
to a phone.

## What you need

- A Claude **Pro, Max, Team or Enterprise** sign-in (API keys do not work). On Team or Enterprise an owner must
  turn Remote Control on first.
- Claude Code on the machine, signed in (`claude`, then `/login`).
- The machine stays on. Nothing listens for incoming connections: Claude Code only connects outwards.

Official reference: <https://code.claude.com/docs/en/remote-control>.

## One-time setup

```bash
scripts/setup_phone_agent.sh
```

It runs Claude's Remote Control once so you can answer its two questions and connect your phone, then installs a
user service (`tubeforge-phone-agent.service`) that starts it again after a reboot. No `sudo` unless user
"linger" is off, in which case it prints the one command.

To remove it:

```bash
scripts/setup_phone_agent.sh remove
```

## Every day, on the phone

1. Open the Claude app, then **Code**, then the session named **TubeForge**.
2. Ask in plain words, for example: "Make a 60-second Short about database indexes."
3. The agent shows the intake questions ([video-intake.md](video-intake.md)) and the paid steps. Reply `go`.
4. Permission prompts appear on the phone. Approve the ones you understand.

## Reviewing from the phone

The dashboard only listens on the machine itself (`127.0.0.1`), so it does not open on the phone. To watch a
video on the phone, have it uploaded as **unlisted** and open the YouTube link the agent reports. How it then
becomes public is your choice in **Settings** ([publishing rule](vidiq-publishing.md#how-a-video-becomes-public)).

## Good to know

- While connected, the conversation is stored on Anthropic's servers; your files stay on the machine.
- One heavy job at a time: a long video takes a long time to render and tests must not run beside it.
- Never paste keys or passwords into the chat.
