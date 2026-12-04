# ytm-sync

Sync your YouTube Music library to local Opus files, with embedded metadata and playlists.

**Source:** [gitlab.com/Lalaggi/ytm-sync](https://gitlab.com/Lalaggi/ytm-sync)

## Features

- **Sync** — fetches all YTM playlists, downloads missing tracks as Opus, embeds metadata and cover art
- **Auth** — cookie-based authentication via browser export (DevTools), validated on each sync
- **Playlists** — auto-generates `.m3u8` files matching your YTM structure
- **Cover art** — embeds album art, with optional 1:1 crop for non-square images
- **Metadata** — writes title, artist, album, genre (playlist name), and source URL; `fix-metadata` rewrites from the local index
- **Artist normalisation** — treats Google's auto-generated `Artist - Topic` channels as the normal artist, so one song never becomes two folders
- **Repair** — migrates old `Artist - Topic` folders and duplicate index entries in one command
- **Scan** — rebuilds the local track database from existing files by reading embedded YTM URLs
- **Get** — search YTM interactively and download individual tracks

## Dependencies

- **Python 3.12+**
- **System:** `yt-dlp` (2026.11.23 or newer), `ffmpeg`
- **JavaScript runtime:** `node` or `deno` (yt-dlp uses it to solve YouTube's JS challenges)

Keep `yt-dlp` up to date. Google changes YouTube's streaming internals frequently; ytm-sync relies on yt-dlp to absorb those changes.

## Installation

```bash
git clone https://gitlab.com/Lalaggi/ytm-sync.git
cd ytm-sync
pip install -r requirements.txt
# Optional: add to PATH
ln -s "$PWD/ytm-sync" ~/.local/bin/ytm-sync
```

## Quick Start

```bash
ytm-sync setup              # paste cookies, set download path
ytm-sync sync               # fetch library and download everything
ytm-sync get "song name"    # search and download a single track
ytm-sync repair --apply     # one-off migration for old libraries
```

## Usage

### `setup`

Interactive auth — paste JSON cookies from DevTools (`Application → Cookies → Export`) or raw headers. Saves to `~/.local/share/ytm-sync/auth.txt` and sets the download path in `~/.config/ytm-sync/config.toml`.

### `sync [playlist...]`

Diffs YTM playlists against the local index (`<music_dir>/content.toml`) and downloads missing tracks as `Artist/Album/Artist - Title.ogg`. Optionally filter to specific playlists.

YTM's playlist endpoint sometimes omits album data; `sync` falls back to the track's watch page so real albums are not written as `Unknown Album`. Tracks that genuinely have no album (mashups, video uploads) still use `Unknown Album`.

### `get <query>`

Search YTM, pick from results, and download. Accepts ranges like `1-3,5`.

### `scan`

Rebuild `content.toml` from existing `.ogg`/`.opus` files by matching embedded YouTube URLs.

### `repair`

Migrates libraries created before artist normalisation existed:

- `Artist - Topic` becomes `Artist`
- affected files move to their canonical `Artist/Album/Artist - Title.ogg` path
- duplicate index entries for the same `video_id` are merged
- orphaned copies of the exact same media are removed (only when a valid indexed copy still exists)
- if an orphan is a larger/better encode of the same media, it replaces the indexed copy instead of being deleted
- empty legacy folders are cleaned up

Dry-run by default; `--apply` moves files and rewrites the index. Run this once after upgrading, then `fix-playlists` if needed.

```bash
ytm-sync repair            # show what would change
ytm-sync repair --apply    # do it
```

### `dedupe`

Safety-net cleanup for duplicate files that may have been created by older versions. Collapses copies that share the same `video_id` (e.g. `Artist` vs `Artist - Topic`, keeping the largest/best encode), merges index duplicates (same path, split across `playlists`), and removes stale copies of a song (same normalised `artist`/`title`) **only when the other version's `video_id` is no longer in your YTM library**. If neither version is live, both are kept — they may be distinct releases. Dry-run by default; `--apply` to delete.

> **New:** `sync` now handles re-releases in-place — when YTM swaps a track for a re-released version (new `video_id`/`album`), the local file's **ID and embedded metadata are updated** and its playlist memberships merged. Sync never re-downloads the same song in its entirety and a song in multiple playlists is stored as **one file with a `playlists = [...]` list**.

### Other commands

| Command | Description |
|---------|-------------|
| `list` | List all YTM playlists with track counts |
| `validate` | Check that stored auth is still valid |
| `fix-playlists` | Regenerate `.m3u8` playlists from `content.toml` |
| `fix-covers` | Crop embedded covers to 1:1 (center crop) |
| `fix-metadata` | Rewrite embedded tags from `content.toml` |

## File Layout

```
~/.config/ytm-sync/config.toml        # download path
~/.local/share/ytm-sync/auth.txt      # auth headers (JSON)
~/.local/share/ytm-sync/cookies.txt   # Netscape cookies for yt-dlp

<music_dir>/content.toml              # track index (YTM ID → local path)
<music_dir>/Artist/Album/Artist - Title.ogg
<music_dir>/PlaylistName.m3u8
```

## Troubleshooting

### “GVS PO Token” / “SABR-only” / “Conversion failed”

Google periodically changes YouTube's streaming internals. Two separate things are involved:

- **Cookies** authenticate your account. They do **not** contain a PO token.
- **PO tokens** are short-lived, session-bound BotGuard tokens generated at download time. They are not stored in `auth.txt` or `cookies.txt`.

ytm-sync asks yt-dlp to use its authenticated default client order, which currently includes a client that still serves normal audio-only streams. If downloads start failing again:

1. Update yt-dlp first:
   ```bash
   yt-dlp -U          # or: pip install -U yt-dlp yt-dlp-ejs
   ```
2. Make sure a JS runtime is installed (`node` or `deno`).
3. If yt-dlp specifically asks for a PO token, install a PO-token provider plugin or pass a token through:
   ```bash
   ytm-sync --ytdlp-arg='--extractor-args=youtube:po_token=web.gvs+TOKEN' sync
   ```

`--ytdlp-arg` is repeatable and is passed straight to yt-dlp.

### `Unknown Album`

If YTM returns no album for a track, the fallback is `Unknown Album`. `sync` now retries album lookup through the track's watch page, so only genuinely album-less uploads (mashups, video uploads) should land there. Run `ytm-sync repair --apply` to move previously mis-filed tracks once the index has the correct album.

Note that YTM decides which release a video belongs to. A track released both as a single and on a later album may still be associated with the single (for example `EVERLASTING` rather than `PUPPYLUV!`); ytm-sync follows YTM's association rather than guessing.

### `Artist - Topic` duplicates

Google exposes label uploads as `Artist - Topic` on some endpoints and `Artist` on others. `sync` normalises both to the same song identity, and `repair` moves/merges existing duplicates.

## Reporting Issues

https://gitlab.com/Lalaggi/ytm-sync/-/issues

## License

GPL-3.0-or-later — see [LICENSE](LICENSE).
