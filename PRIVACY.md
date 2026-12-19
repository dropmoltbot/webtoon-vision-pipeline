# Privacy is a build feature, not a footer

This project is intended to make private chapter processing and public technical sharing **two disjoint sets**.

## Leaves the machine

By design, the operator alone drives these outbound requests:

| Destination | Data | Header boundary |
|---|---|---|
| Your selected page/source URL host | The authorized page downloads `.jpg` | HTTP User-Agent/referrer as required by the CPU reference stage; no API key. |
| Your explicitly configured OpenAI-compatible provider | The padded balloon crop and OCR/translation prompt | `Authorization: Bearer <the named environment variable>` only for inference stages. |
| Your developer-chosen PyPI/Git provider running installation, CI or push | Package/source contents, normal transport metadata | Controlled by your local tool/auth configuration. |

There are **no analytics, no telemetry, no bundled tracking pixel, no remote avatar, no external font import, no Node post-install hook and no hidden model catalog lookup** in this repository. The SVG is an entirely local original document.

## Never leaves with your publish command

- Provider API keys, tokens, passwords, source-account credentials and cookies.
- Raw scan pages, speech-bubble crops and cover artwork you are not authorized to publish.
- Private workdir contents, translations under active editing, request/response dumps and renderer logs.
- `.env`, secret-file content, `.local/`, `config/local*.toml`, local model weights and third-party fonts.

`.gitignore` is only one layer; local OCR paths are additionally checked to live outside the public repository. Review tracked content before any push with `git diff --cached --stat`, `git diff --cached --check` and a high-signal secret scan.

## What the tools log intentionally

Local workdir command logs may include filenames, translated layout sizes, timing, bounded OCR snippets and provider error summaries. They do not intentionally contain request headers, the bearer value or serialized system environment. They are explicitly non-public files.

The repository secret scanner reports **file, line, rule family** only. It does not inadvertently replay a credential while telling you that it found a credential. The packaged modern workflow emits aggregate counts, not a public evidence dump including prompts or manuscript excerpts.

## Supply-chain posture

- Python package does not fetch models or fonts at install time; every heavy local asset is an explicit path in TOML.
- CI reads `GITHUB_TOKEN` only through built-in local action credentials. No third-party service secrets are required.
- GitHub actions are commit-SHA pinned, minimizing mutable-tag surprises.
- OCR/render dependencies are optional, installed only for the stages chosen by the operator.
- A config's `key_env` never evaluates shell syntax. It is only looked up in the process environment at inference time.

## How to provide a provider secret

Use an interactive shell read, a secret manager, or your existing permissions-restricted secret file outside the repo:

```bash
read -rsp 'Provider API key: ' WVP_API_KEY; echo; export WVP_API_KEY
```

Never paste or commit like `WVP_API_KEY=<put-the-real-key-here>` into a tracked file. If for convenience you create a local secret file, create its directory (`chmod 700`), then the file (`chmod 600`), and revoke it when no longer needed. Never reprint its contents in chat.

The interactive read does not persist anything itself. Your shell process still carries the variable and any explicitly debugged child could inherit it, so do not run arbitrary instrumented scripts under the same environment.

## Before a public push

1. Read the diff and every newly added file, not only filenames.
2. Run `webtoon scan --repo .`.
3. `git ls-files` for accidental binaries, credentials, artwork and personal paths.
4. `python3 -m pytest` (and syntax/secret/static checks, see `AGENTS.md`).
5. Create the repo with exactly the intended visibility (`--public` or `--private`), never an instruction-embedded default merely because a tool proposed it.
6. Verify the public raw HTML/source endpoints with anonymous retrieval after push; GitHub UI success is not sufficient.
7. If a secret is ever pushed, rotate/revoke it immediately. History removal is insufficient if it has been visible; assume copied already.

## What not to claim

This is private-by-default tooling, not formal encryption, anonymization, privacy certification or blanket compliance. It cannot prevent your model provider from retaining inference traffic under its own policies. Check the provider's terms before using confidential or copyrighted material. Use zero-retention/local models whenever that is required, but still test their vision and tool-call behavior.
