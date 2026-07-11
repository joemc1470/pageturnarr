# Security Policy

## Supported versions

Pageturnarr is pre-1.0 and moves fast. Only the latest `0.x` release is
supported with security fixes — there is no long-term-support branch yet.

| Version | Supported |
| ------- | --------- |
| 0.x (latest) | ✅ |
| anything older | ❌ |

## Reporting a vulnerability

Please **do not open a public GitHub issue** for security problems.

Instead, use [GitHub Security Advisories](../../security/advisories/new) to
report privately. Include:

- what you found and why it's a security issue
- steps to reproduce, or a proof of concept if you have one
- affected version/commit

We'll acknowledge reports as soon as we can and work with you on a fix and
disclosure timeline. There is no bug bounty program — this is a small
self-hosted project run by volunteers.

## Scope notes

Pageturnarr is designed to run on a private/LAN network behind your own
reverse proxy and network controls. It does not yet ship built-in
authentication (see [ROADMAP.md](ROADMAP.md)) — do not expose it directly to
the public internet without adding your own auth layer in front of it.
Reports about the lack of built-in auth are already tracked on the roadmap
and don't need a separate advisory, but reports about anything else
(injection, path traversal, SSRF, secrets handling, etc.) are very welcome.
