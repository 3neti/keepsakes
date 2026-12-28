# Owner’s handbook

Start with [credentials](credential-locations.md) if you cannot sign in. Start with the [emergency guide](../emergency/index.md) if the machine or application is unavailable.

## How the library fits together

```text
Browser on the Mac
  └─ Herd at keepsakes.test
      └─ Local HTTPS gateway and owner login
          ├─ Keepsakes library and Help
          ├─ Catalog → archive viewers → pages and media
          └─ Personal database → your organization

Separate Saved sync job
  └─ Database snapshot → age encryption → private Spaces
```

The desktop supervisor starts the library and viewers. The built-in login uses Herd without the legacy Docker identity stack. Older instructions about OIDC, PostgreSQL and Docker describe a different setup. A raw loopback viewer can bypass the login on the same computer. Keep it local and protect the Mac account.

## Find files in Finder

Press **Command–Shift–G** and paste a directory path. The tilde means your home folder. The private root is normally `~/InstanceKeepsakes/`.

| Inside the private root | Purpose |
| --- | --- |
| `library.toml` | Catalog linking collections, indexes and viewers |
| `timelines/` | Generated timeline and unified indexes |
| `personal.sqlite3` | Saved pages, links, people, places, stories, albums and covers |
| `identity/builtin/` | Sensitive owner database and encryption key |
| `recovery/` | Encrypted snapshots, protected identity and transfer receipt |
| `handbook/` | Offline manuals and the private inventory |
| `desktop.log`, `desktop-errors.log` | Startup diagnostics. Review privately before sharing. |

**The software checkout** is usually `~/PhpstormProjects/keepsakes/`. Its Git history contains code and sanitized documentation. Restoring the checkout alone will give you neither the archives nor your personal database. The browser’s temporary selection tray is separate from both.

**Private supplement.** In the handbook folder, look for `private-inventory.yml`, `credential-locations.md` and `backup-inventory.md`. These stay outside the served `site/` subfolder. Keep a protected copy of the locator somewhere you can access without this Mac.
