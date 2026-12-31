# Where credentials live

**On the provisioned Mac** press Command–Shift–G in Finder. Open `~/InstanceKeepsakes/handbook/` and double-click `PRIVATE-LOCATOR.html` for exact filenames and bucket links. It stays outside the web manual.

**If you forgot the email, try the username `owner`.** The local sign-in email is an identifier. Your email provider and DigitalOcean have their own logins.

| What you need | Where to look |
| --- | --- |
| Keepsakes password | Check the Mac’s Passwords app or the browser’s saved passwords for `keepsakes.test`, if you chose to save it. The app stores a verifier. It cannot show the original password. |
| Library passphrase | Use the independent record you made during library lock setup. The app cannot display it. Keep the encrypted media vault and recovery keys if you forget it. |
| Second factor | Look for **My Keepsakes Local** in the authenticator used at enrollment. After entering your password, type the current six digits. |
| One-time recovery code | Look in the separate record made during setup. After your password choose **Use a recovery code instead**. Each works once. |
| DigitalOcean console | Use your DigitalOcean account and its own MFA if enabled. Check saved logins for the provider domain. A Spaces access key cannot sign you into the dashboard. |
| Spaces application credentials | In Finder open `~/.config/instance-keepsakes/`. Consult the private locator for the separate read and backup filenames. |
| Decryption identity | The same protected configuration directory may contain several `.agekey` files. Match the key to the archive using the private inventory. |
| Saved recovery passphrase | Consult the independent record made when protecting `recovery/saved-identity.age`. The encrypted file does not reveal the phrase. |

## If you are locked out

After repeated failures wait five minutes and check automatic date and time. A recovery code replaces the authenticator code only. There is no email password reset. If the password or both second-factor options are lost, preserve the current identity directory and contact a trusted administrator for local recovery. Keep any working session open while you inventory what you have.

**Do not rerun enrollment on an existing identity.** The files `auth.sqlite` and `seed.key` inside `~/InstanceKeepsakes/identity/builtin/` belong together. The database contains login state and the key protects the authenticator seed. Neither is a readable password list. The Saved snapshot excludes both.

The checkout’s `.env` controls local options. Changing MFA settings does not recover a forgotten password. Never paste a QR code, live token, key file, database, passphrase or configuration dump into the manual, chat or an issue.
