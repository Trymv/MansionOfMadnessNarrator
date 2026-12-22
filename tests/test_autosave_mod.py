"""Finding the game, and installing and removing the autosave mod in its folder."""
import hashlib
import io
import zipfile

import pytest

from mom_narrator import autosave_mod
from mom_narrator.autosave_mod import AutosaveMod, AutosaveModError
from mom_narrator.settings import Settings, reset_to_defaults
from mom_narrator.steam_game import find_game_folder

GAME_PROGRAM = "Mansions of Madness.exe"


def make_game(folder):
    folder.mkdir(parents=True)
    (folder / GAME_PROGRAM).write_bytes(b"game")
    return folder


@pytest.fixture
def archive(monkeypatch):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as opened_archive:
        opened_archive.writestr("x86/winhttp.dll", b"loader")
    monkeypatch.setattr(autosave_mod, "DOORSTOP_SHA256", hashlib.sha256(buffer.getvalue()).hexdigest())
    return buffer.getvalue()


def test_the_game_is_found_in_another_steam_library(tmp_path):
    game_folder = make_game(tmp_path / "Library" / "steamapps" / "common" / "Mansions of Madness")
    steam_folder = tmp_path / "Steam"
    (steam_folder / "steamapps").mkdir(parents=True)
    escaped_path = str(tmp_path / "Library").replace("\\", "\\\\")
    (steam_folder / "steamapps" / "libraryfolders.vdf").write_text(f'"0" {{ "path"\t\t"{escaped_path}" }}')
    assert find_game_folder("", [steam_folder]) == game_folder
    assert find_game_folder("", [tmp_path / "missing"]) is None


def test_the_folder_the_user_chose_is_used_while_the_game_is_there(tmp_path):
    chosen = make_game(tmp_path / "Moved game")
    assert find_game_folder(str(chosen), []) == chosen
    (chosen / GAME_PROGRAM).unlink()
    assert find_game_folder(str(chosen), []) is None


def test_install_then_remove_leaves_the_game_folder_as_it_was(tmp_path, archive):
    game_folder = make_game(tmp_path / "game")
    mod = AutosaveMod(game_folder, check_game_running=lambda: False, download=lambda: archive)
    assert not mod.is_installed
    mod.install(Settings(autosave_minutes=7))
    assert mod.is_installed and not mod.is_outdated
    assert (game_folder / "winhttp.dll").read_bytes() == b"loader"
    mod_settings = (game_folder / "MomNarratorAutosave" / "settings.ini").read_text()
    assert mod_settings.split() == ["IsEnabled=true", "MinutesBetweenSaves=7", "SavesToKeep=30"]
    mod.remove()
    assert [path.name for path in game_folder.iterdir()] == [GAME_PROGRAM]


def test_an_older_mod_is_seen_as_outdated_and_installing_updates_it(tmp_path, archive):
    mod = AutosaveMod(make_game(tmp_path / "game"), check_game_running=lambda: False, download=lambda: archive)
    mod.install(Settings())
    (tmp_path / "game" / "MomNarratorAutosave" / "MomNarratorAutosave.dll").write_bytes(b"old")
    assert mod.is_outdated
    mod.install(Settings())
    assert not mod.is_outdated


def test_nothing_is_installed_or_removed_while_the_game_runs(tmp_path, archive):
    game_folder = make_game(tmp_path / "game")
    AutosaveMod(game_folder, lambda: False, lambda: archive).install(Settings())
    running = AutosaveMod(game_folder, check_game_running=lambda: True, download=lambda: archive)
    for action in (lambda: running.install(Settings()), running.remove):
        with pytest.raises(AutosaveModError):
            action()
    assert running.is_installed


def test_another_mod_loader_is_left_alone(tmp_path, archive):
    game_folder = make_game(tmp_path / "game")
    (game_folder / "winhttp.dll").write_bytes(b"other loader")
    (game_folder / "doorstop_config.ini").write_text("target_assembly=BepInEx\\core\\BepInEx.Preloader.dll")
    mod = AutosaveMod(game_folder, check_game_running=lambda: False, download=lambda: archive)
    for action in (lambda: mod.install(Settings()), mod.remove):
        with pytest.raises(AutosaveModError):
            action()
    assert (game_folder / "winhttp.dll").read_bytes() == b"other loader"


def test_an_unexpected_download_is_not_used(tmp_path, archive):
    game_folder = make_game(tmp_path / "game")
    mod = AutosaveMod(game_folder, check_game_running=lambda: False, download=lambda: archive + b"x")
    with pytest.raises(AutosaveModError):
        mod.install(Settings())
    assert [path.name for path in game_folder.iterdir()] == [GAME_PROGRAM]


def test_resetting_the_settings_keeps_where_the_game_is():
    settings = Settings(game_folder="D:/Games/Moved", autosave_minutes=20)
    reset_to_defaults(settings)
    assert (settings.game_folder, settings.autosave_minutes, settings.autosaves_to_keep) == ("D:/Games/Moved", 5, 30)
