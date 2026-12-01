# Moving TubeForge to another machine

Everything TubeForge itself needs is in git plus three things git deliberately does not hold. Do these in order on the new machine.

1. **Code:** `git clone` the repository (or `git fetch` and check out the branch).
2. **Secrets and data (private, not in git):** copy `.env` (then `chmod 600 .env`), the account encryption key (`TUBEFORGE_ACCOUNT_ENCRYPTION_KEY`, losing it
   makes stored platform tokens unreadable), `data/` (database and artifacts) and `models/` (Kokoro, Piper, Whisper). See `docs/operations/` for the stack.
3. **Third-party skills (private, not in git):** these belong to other authors and are not redistributed in the repository (`agent-kit/local-skills.md`).
   * *On the old machine, once:* `python agent-kit/tools/local_skills.py pack ~/tubeforge-local-skills.tar.gz`, then carry that file privately
     (USB, your own encrypted storage). Do not commit or publish it.
   * *On the new machine:* `python agent-kit/tools/local_skills.py unpack ~/tubeforge-local-skills.tar.gz`, then `python agent-kit/tools/local_skills.py install`.
     Every file is hash-checked on unpack and before linking. Without the pack, install each skill from the source named in `local-skills.md`.
4. **Shared, redistributable skills:** `python agent-kit/tools/install.py --check`, then `python agent-kit/tools/install.py --agent codex --agent claude --project-claude`.
5. **Provider-managed skills** (Anthropic's computer-use and browser skills, plugin skills) come with Claude itself; sign in and enable them there.
6. **Check:** run `python agent-kit/tools/licences.py --check`, `python -m unittest discover -s agent-kit/tests`, then the stack's health checks and a short
   `pytest` selection. Stack, runner and sudo steps are in `docs/HANDOFF.md` and `scripts/restart_stack.sh`.

Quality is unchanged because the skills are hash-verified copies of the same files. What can differ is only what you did not carry: skills (restore the pack),
models, and `.env`. Re-pack after you add or update a local skill.
