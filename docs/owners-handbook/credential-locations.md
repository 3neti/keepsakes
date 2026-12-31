# Where credentials live

**On the provisioned Mac** press Command–Shift–G in Finder. Open `~/InstanceKeepsakes/handbook/` and double-click `PRIVATE-LOCATOR.html` for exact filenames and bucket links. It stays outside the web manual.

**If you forgot the email, try the username `owner`.** DigitalOcean has a separate login.

| What you need | Where to look |
| --- | --- |
| Keepsakes password | Search Apple Passwords or your browser for `keepsakes.test` if saved. Keepsakes cannot show it. |
| Library passphrase | Check your separate setup record. Preserve the encrypted vault and recovery keys. |
| Second factor | Look for **My Keepsakes Local** in the authenticator used at enrollment. After entering your password, type the current six digits. |
| One-time recovery code | Look in the separate record made during setup. After your password choose **Use a recovery code instead**. Each works once. |
| DigitalOcean console | Search saved logins for digitalocean.com. Use the account password and its own MFA if enabled. |
| Spaces application credentials | In Finder open `~/.config/instance-keepsakes/`. Consult the private locator for the separate read and backup filenames. |
| Decryption identity | The same protected configuration directory may contain several `.agekey` files. Match the key to the archive using the private inventory. |
| Saved recovery passphrase | Consult the independent record made when protecting `recovery/saved-identity.age`. The encrypted file does not reveal the phrase. |

## If you are locked out

Wait five minutes after repeated failures. Check automatic date and time. A recovery code replaces only the authenticator code. There is no email reset. Keep working sessions open and preserve your identity directory.

**Do not rerun enrollment on an existing identity.** The files `auth.sqlite` and `seed.key` inside `~/InstanceKeepsakes/identity/builtin/` belong together. The database contains login state and the key protects the authenticator seed. Neither is a readable password list. The Saved snapshot excludes both.

The checkout’s `.env` controls local options. Changing MFA settings does not recover a forgotten password. Never paste a QR code, live token, key file, database, passphrase or configuration dump into the manual, chat or an issue.
