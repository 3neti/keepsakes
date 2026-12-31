# Returning on a new Mac

## Before starting

Use the [emergency guide](../emergency/index.md) and private inventory. Work on copies. Leave the original disk, backups and cloud bucket intact. Keep scheduled uploads off during recovery so an empty trial library cannot be mistaken for the recovered one.

1. Restore or clone the trusted [Keepsakes repository](https://github.com/3neti/keepsakes). Check out the version recorded with the backup. Open `README.md` for that version’s environment requirements.
2. Restore the login pair, library vault, encrypted viewer cache and required marker. Keep recovery keys separately protected. If rebuilding the cache, follow the README with the verified viewer support and stamp packages. Restore Saved separately.
3. Recreate the Python environment from the checkout. The local built-in login needs the lab dependencies. Rebuild the virtual environment on the new machine instead of copying a virtual environment from another Mac.

```sh
cd ~/PhpstormProjects/keepsakes
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-lab.txt
```

4. Install the local runtime tools required by the catalog and media viewers. Recreate the Herd HTTPS proxy to the configured loopback gateway. Check the local `.env` privately. Restore the built-in identity pair and marker for an existing enrollment. Use `Setup-Login.command` only for an intentionally new owner enrollment.
5. Review the supervisor configuration and the built-in branch of `desktop.py`. The app and the Saved backup are **separate** LaunchAgents. Install only after verifying the paths. See the README sections on persistent macOS startup and built-in owner login.
6. Open the local HTTPS site. Confirm sign-in, open a known record in each archive and compare a saved note, album cover, story and original image with your inventory. Check remote-only media while connected.
7. Rebuild the handbook from Markdown. Restore the private supplement separately. Review backup destinations and credentials before enabling the backup schedule.

## What counts as recovered?

You should be able to sign in again after a restart, read the evidence and linked annotations, and identify where the next encrypted backup will go. Keep the older copy until those checks and a separate recovery exercise have succeeded. This checklist does not certify that a disaster recovery rehearsal has occurred.
