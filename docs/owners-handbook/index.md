# Owner’s handbook

Start with [credentials](credential-locations.md) if you cannot sign in. Start with the [emergency guide](../emergency/index.md) if the machine or application is unavailable.

## How the library fits together

```text
Browser on the Mac
  └─ Herd at keepsakes.test
      └─ Local HTTPS gateway and owner login
          ├─ Keepsakes library and Help
          ├─ Unlock → encrypted viewer cache and media
          └─ Personal database → your organization

Separate Saved sync job
  └─ Database snapshot → age encryption → private Spaces
```

The protected Herd gateway serves all four collections. It decrypts pages and images on demand. Uncached media needs Spaces access. The viewer cache is a snapshot, so later cloud changes require a rebuild. Avoid starting standalone viewers, which bypass the login.

## Find files in Finder

Press **Command–Shift–G** and paste a directory path. The tilde means your home folder. The private root is normally `~/InstanceKeepsakes/`.

| Inside the private root | Purpose |
| --- | --- |
| `identity/library-lock/` | Encrypted media vault, viewer cache and its required marker |
| `library.toml` | Source catalog used for older builds |
| `timelines/` | Generated timeline and unified indexes |
| `personal.sqlite3` | Saved pages, links, people, places, stories, albums and covers |
| `identity/builtin/` | Sensitive owner database and encryption key |
| `recovery/` | Encrypted snapshots, protected identity and transfer receipt |
| `handbook/` | Offline manuals and the private inventory |
| `desktop.log`, `desktop-errors.log` | Startup diagnostics. Review privately before sharing. |

**The software checkout** is usually `~/PhpstormProjects/keepsakes/`. Its Git history contains code and sanitized documentation. Restoring the checkout alone will give you neither the archives nor your personal database. The browser’s temporary selection tray is separate from both.

**Private supplement.** In the handbook folder, look for `private-inventory.yml`, `credential-locations.md` and `backup-inventory.md`. These stay outside the served `site/` subfolder. Keep a protected copy of the locator somewhere you can access without this Mac.
