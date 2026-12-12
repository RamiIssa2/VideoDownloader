# Publishing a release (GitHub Releases)

The app's self-update reads the newest release of the repository named in
`app/version.py` (`RELEASES_REPO`). A release must hold exactly two files:

- `VideoDownloader-Setup-<version>.exe`
- `VideoDownloader-Setup-<version>.exe.sha256`

Both are made by `scripts\make_installer.ps1` in `dist\installer\`.
The release tag is the version with a "v": version `0.9` -> tag `v0.9`.

## Steps

1. Change `APP_VERSION` in `app/version.py`, run the tests, commit and push.
2. Build: `scripts\build.ps1` (no `-WithTools`), then `scripts\make_installer.ps1`.
   Always build AFTER changing the version (make_installer.ps1 refuses a build with another version).
3. Install the new installer on your PC once and check it starts.
4. On GitHub open the repository -> **Releases** (right side) -> **Draft a new release**.
5. **Choose a tag** -> type `v0.9` -> **Create new tag: v0.9 on publish**. Target: `main`.
6. **Release title**: `Video Downloader 0.9`. Describe what changed in a few lines.
7. Drag both files from `dist\installer` into the box "Attach binaries". Wait until both finish uploading.
8. Leave "Set as a pre-release" **unticked** (the app only sees normal releases) and "Set as the latest release" ticked.
9. **Publish release**.

A mistake in a published release: edit it on the same page (replace the files)
or delete it and publish again. Never reuse a version number for different files.
