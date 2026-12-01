# Security

TubeForge is a self-hosted, single-operator application. Report a vulnerability privately to the
repository owner (GitHub private vulnerability report); do not open a public issue.

## Secrets
- Configuration secrets belong in the untracked `.env` (template: `.env.example`) or a suitable secret store; connected account tokens are held in the encrypted account store
  (`TUBEFORGE_ACCOUNT_ENCRYPTION_KEY`). OAuth client files, tokens, keys and databases are gitignored.
- The dashboard binds to loopback (`127.0.0.1:62065`); remote access goes through an SSH tunnel.
- If a secret is ever committed: rotate it first, then purge it from history (`git filter-repo`).

Set `chmod 600 .env` on the host and restrict access to the account encryption key; back it up separately, since losing it prevents decryption of stored account credentials. Do not paste secrets into agent chats, logs or Git. Repository agent rules prohibit reading real environment files; Claude also has a file-read deny rule. These rules are not a security boundary against shell commands or an agent running under the same OS account. For actual isolation use a separate OS user and restricted secret files or Docker secrets; this hardening is not yet deployed here. Rotate any exposed secret.

Administrator passwords are stored as Argon2id hashes; session tokens are stored as SHA-256 hashes. OAuth credential envelopes are encrypted with Fernet using the configured account encryption key. Loopback binding and an SSH tunnel limit network exposure, but do not replace host access controls.

## Automated checks
| Check | Where | Command |
|---|---|---|
| Secret scan (gitleaks, `.gitleaks.toml`) | pre-commit + CI (full history) | `gitleaks git --log-opts="--all" --redact` |
| Large/generated/env files, private keys, merge markers, YAML/TOML/JSON syntax | pre-commit + CI | `pre-commit run --all-files` |
| Tracked files that `.gitignore` excludes | CI | `git ls-files -ci --exclude-standard` |
| Dependency vulnerabilities (pip-audit) | CI | `pip-audit --skip-editable` |
| Dependency updates | Dependabot (pip, GitHub Actions, Docker) | `.github/dependabot.yml` |

## Local setup (once per clone)
```bash
# gitleaks: https://github.com/gitleaks/gitleaks/releases (verify the checksum), install to ~/.local/bin
.venv-benchmark/bin/python -m pip install pre-commit pip-audit
.venv-benchmark/bin/pre-commit install
```
Never bypass the hooks with `--no-verify`. Commit messages carry no AI-attribution trailers.
