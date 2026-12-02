"""Regression tests for the Google-facing breakages.

Run with: pytest -q
"""

from __future__ import annotations

import importlib.machinery
import importlib.util
from pathlib import Path

import toml

ROOT = Path(__file__).resolve().parents[1]


def load_module():
    loader = importlib.machinery.SourceFileLoader("ytm_sync", str(ROOT / "ytm-sync"))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


m = load_module()


def test_normalize_artist_strips_topic_suffix():
    assert m.normalize_artist("astrid - Topic") == "astrid"
    assert m.normalize_artist("Billie Eilish – Topic") == "Billie Eilish"
    assert m.normalize_artist(None) == "Unknown Artist"


def test_primary_artist_is_stable_across_artist_lists():
    keys = {
        m.song_key("astrid", "CRASH!"),
        m.song_key("astrid - Topic", "CRASH!"),
        m.song_key("astrid, FEM&M, Charloux", "CRASH!"),
    }
    assert len(keys) == 1
    # Band names containing a comma + ampersand must not be truncated.
    assert m.primary_artist("Earth, Wind & Fire") == "Earth, Wind & Fire"


def test_artist_names_handles_none_and_topic():
    assert m.artist_names(None) == "Unknown Artist"
    assert m.artist_names([{"name": "Ava Max - Topic"}]) == "Ava Max"
    assert m.artist_names([None, {"name": "astrid"}]) == "astrid"


class FakeYT:
    def __init__(self):
        self.watch_calls = []

    def get_library_playlists(self, limit=0):
        return [
            {"playlistId": "LM", "title": "Liked Music"},
            {"playlistId": "P1", "title": "Mix"},
        ]

    def get_playlist(self, playlist_id, limit=0):
        if playlist_id == "LM":
            return {
                "tracks": [
                    # artists/album can be None in the real API.
                    {"videoId": "v1", "title": "Song", "artists": None, "album": None},
                    {"videoId": "v2", "title": "SCP", "artists": None, "album": None},
                ]
            }
        return {
            "tracks": [
                {
                    "videoId": "v3",
                    "title": "Other",
                    "artists": [{"name": "X - Topic"}],
                    "album": {"name": "Alb", "id": "aid"},
                }
            ]
        }

    def get_watch_playlist(self, videoId, limit=0):
        self.watch_calls.append(videoId)
        return {
            "tracks": [
                {
                    "videoId": videoId,
                    "artists": [{"name": "Real Artist"}],
                    "album": {"name": "Real Album", "id": "real-album"},
                }
            ]
        }


def test_fetch_survives_none_fields_and_enriches_missing_album():
    yt = FakeYT()
    tracks = m.fetch_ytm_library(yt)

    assert m.fetch_ytm_library.failures == []
    assert len(tracks) == 3

    by_id = {t["video_id"]: t for t in tracks}
    assert by_id["v1"]["artist"] == "Real Artist"
    assert by_id["v1"]["album"] == "Real Album"
    assert by_id["v1"]["album_id"] == "real-album"
    # Already-present album is not replaced.
    assert by_id["v3"]["album"] == "Alb"
    assert by_id["v3"]["artist"] == "X"


def test_canonical_path_normalises_topic_and_empty_album(tmp_path):
    path = m.canonical_track_path(
        {"artist": "astrid - Topic", "title": "CRASH!", "album": ""},
        tmp_path,
    )
    assert path == tmp_path / "astrid" / "Unknown Album" / "astrid - CRASH!.ogg"

    # Featured artists do not create a second artist folder.
    path = m.canonical_track_path(
        {"artist": "Milky, PNAU", "title": "Just The Way You Are", "album": ""},
        tmp_path,
    )
    assert path == tmp_path / "Milky" / "Unknown Album" / "Milky - Just The Way You Are.ogg"


def test_entry_rank_prefers_live_entry_over_stale_duplicate(tmp_path):
    (tmp_path / "Tame Impala" / "Dracula").mkdir(parents=True)
    (tmp_path / "Tame Impala, JENNIE" / "Dracula (Remix)").mkdir(parents=True)
    live = tmp_path / "Tame Impala" / "Dracula" / "Tame Impala - Dracula (feat. JENNIE).ogg"
    stale = tmp_path / "Tame Impala, JENNIE" / "Dracula (Remix)" / "Tame Impala, JENNIE - Dracula (JENNIE Remix).ogg"
    live.write_bytes(b"x" * 2000)
    stale.write_bytes(b"x" * 2000)

    live_entry = {
        "youtube_id": "vid", "path": str(live.relative_to(tmp_path)),
        "name": "Dracula (feat. JENNIE)", "artist": "Tame Impala",
        "album": "Dracula", "playlists": ["Liked Music"],
    }
    stale_entry = {
        "youtube_id": "vid", "path": str(stale.relative_to(tmp_path)),
        "name": "Dracula (JENNIE Remix)", "artist": "Tame Impala, JENNIE",
        "album": "Dracula (Remix)", "playlists": [],
    }
    assert m._entry_rank(live_entry, tmp_path) < m._entry_rank(stale_entry, tmp_path)


def test_collapse_duplicate_entries_prefers_normal_path(tmp_path):
    (tmp_path / "astrid" / "SUCKER").mkdir(parents=True)
    (tmp_path / "astrid - Topic" / "Unknown Album").mkdir(parents=True)
    good = tmp_path / "astrid" / "SUCKER" / "astrid - running with scissors.ogg"
    bad = tmp_path / "astrid - Topic" / "Unknown Album" / "astrid - Topic - running with scissors.ogg"
    good.write_bytes(b"x" * 2000)
    bad.write_bytes(b"x" * 2000)

    local = {
        "vid": [
            {"youtube_id": "vid", "path": str(bad.relative_to(tmp_path)),
             "name": "running with scissors", "artist": "astrid - Topic",
             "album": "", "playlists": ["Liked Music"]},
            {"youtube_id": "vid", "path": str(good.relative_to(tmp_path)),
             "name": "running with scissors", "artist": "astrid",
             "album": "SUCKER", "playlists": ["BEST"]},
        ]
    }
    removed = m.collapse_duplicate_entries(local, tmp_path)
    assert removed == 1
    assert len(local["vid"]) == 1
    assert local["vid"][0]["artist"] == "astrid"
    assert set(local["vid"][0]["playlists"]) == {"Liked Music", "BEST"}


def test_repair_moves_topic_folder_and_removes_same_media_duplicate(tmp_path):
    (tmp_path / "astrid - Topic" / "Unknown Album").mkdir(parents=True)
    (tmp_path / "astrid" / "SUCKER").mkdir(parents=True)
    topic_new = tmp_path / "astrid - Topic" / "Unknown Album" / "astrid - Topic - CRASH!.ogg"
    topic_dup = tmp_path / "astrid - Topic" / "Unknown Album" / "astrid - Topic - running with scissors.ogg"
    good = tmp_path / "astrid" / "SUCKER" / "astrid - running with scissors.ogg"
    for path in (topic_new, topic_dup, good):
        path.write_bytes(b"x" * 2000)

    (tmp_path / "content.toml").write_text(toml.dumps({"tracks": [
        {"youtube_id": "v1", "path": str(topic_new.relative_to(tmp_path)),
         "name": "CRASH!", "artist": "astrid - Topic", "album": "",
         "playlists": ["Liked Music"]},
        {"youtube_id": "v2", "path": str(topic_dup.relative_to(tmp_path)),
         "name": "running with scissors", "artist": "astrid - Topic",
         "album": "", "playlists": ["Liked Music"]},
        {"youtube_id": "v2", "path": str(good.relative_to(tmp_path)),
         "name": "running with scissors", "artist": "astrid",
         "album": "SUCKER", "playlists": ["Liked Music", "BEST"]},
    ]}))

    m.repair_library(apply=True, config={"download_path": str(tmp_path)})

    assert (tmp_path / "astrid" / "Unknown Album" / "astrid - CRASH!.ogg").exists()
    assert (tmp_path / "astrid" / "SUCKER" / "astrid - running with scissors.ogg").exists()
    assert not topic_new.exists()
    assert not topic_dup.exists()

    tracks = toml.load(tmp_path / "content.toml")["tracks"]
    assert len(tracks) == 2
    assert all(t["artist"] == "astrid" for t in tracks)


def test_download_command_does_not_force_broken_clients(tmp_path):
    cmd = m._ytdlp_command(
        "vid", tmp_path / "_tmp_vid", "Title", "Artist", "Album", "Playlist", "default"
    )
    assert "youtube:player_client=default" in cmd
    assert not any("web_embedded" in part for part in cmd)
    assert cmd[cmd.index("-f") + 1] == "bestaudio/best"
    # yt-dlp has no --metadata FIELD:VALUE option; tags are written by mutagen.
    assert "--metadata" not in cmd
