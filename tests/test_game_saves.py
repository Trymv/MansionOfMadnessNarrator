"""Several saved games, and the chosen one in the game's save folder."""
import os
from datetime import datetime

import pytest

from mom_narrator.game_saves import (
    ORIGINAL_BACKUP_FOLDER_NAME, GameIsRunningError, GameSaveLibrary, SaveLibraryError, format_save_date,
    read_scenario_name,
)


def summary_bytes(scenario):
    """A GameData.dat like the game's: field names, then text records (0x06, 4-byte id, length, text)."""
    def text_record(record_id, text):
        return b"\x06" + record_id.to_bytes(4, "little") + bytes([len(text)]) + text.encode()

    header = b"\x00\x01GameDataModel\x05Round\x0bTotalThreat\x0aScenarioId\x0bVariantName\x0dClientVersion\x08\x08"
    return header + text_record(3, scenario) + text_record(4, "30,25") + text_record(5, "v2.2.3(1335)") + b"\x0b"


def write_game_save(directory, scenario, progress, modified):
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "MoM_SaveGame").write_text(progress)
    (directory / "Log").write_text(f"log of {progress}")
    (directory / "GameData.dat").write_bytes(summary_bytes(scenario))
    timestamp = modified.timestamp()
    for file_name in ("MoM_SaveGame", "Log", "GameData.dat"):
        os.utime(directory / file_name, (timestamp, timestamp))


def game_progress(directory):
    path = directory / "MoM_SaveGame"
    return path.read_text() if path.exists() else None


class FakeGame:
    def __init__(self):
        self.is_running = False


@pytest.fixture
def setup(tmp_path):
    game_directory = tmp_path / "SavedGame"
    write_game_save(game_directory, "Cycle of Eternity 02B", "eternity round 3", datetime(2026, 12, 21, 18, 34))
    game = FakeGame()
    trashed = []
    library = GameSaveLibrary(tmp_path / "saves", game_directory, check_game_running=lambda: game.is_running,
                              trash=lambda path: trashed.append(path) or True,
                              clock=lambda: datetime(2026, 12, 22, 9, 0))
    return library, game_directory, game, trashed, tmp_path


def test_dates_are_shown_as_year_month_day_in_english():
    assert format_save_date(datetime(2026, 12, 21, 18, 34)) == "2026-Dec-21"
    assert format_save_date(datetime(2027, 3, 5)) == "2027-Mar-05"
    assert format_save_date(None) == "not played yet"


def test_the_scenario_is_read_from_the_save_summary(tmp_path):
    summary = tmp_path / "GameData.dat"
    summary.write_bytes(summary_bytes("Escape from Innsmouth"))
    assert read_scenario_name(summary) == "Escape from Innsmouth"
    assert read_scenario_name(tmp_path / "missing.dat") is None


def test_the_games_current_save_becomes_the_first_entry_and_a_spare_copy_is_kept(setup):
    library, _, _, _, tmp_path = setup
    [entry] = library.list_saves()
    assert (entry.name, entry.scenario, entry.is_in_game) == ("Cycle of Eternity 02B", "Cycle of Eternity 02B", True)
    assert format_save_date(entry.last_saved) == "2026-Dec-21"
    assert game_progress(tmp_path / "saves" / ORIGINAL_BACKUP_FOLDER_NAME) == "eternity round 3"


def test_a_new_save_empties_the_game_and_switching_back_keeps_both_games_progress(setup):
    library, game_directory, _, _, _ = setup
    [first] = library.list_saves()
    second_id = library.create_new_save("  Second   campaign ")
    assert game_progress(game_directory) is None
    write_game_save(game_directory, "Escape from Innsmouth", "innsmouth round 1", datetime(2026, 12, 22, 20, 0))
    library.switch_to(first.save_id)
    assert game_progress(game_directory) == "eternity round 3"
    library.switch_to(second_id)
    assert game_progress(game_directory) == "innsmouth round 1"
    assert (game_directory / "Log").read_text() == "log of innsmouth round 1"


def test_saves_are_sorted_newest_first_with_the_one_in_the_game_marked(setup):
    library, game_directory, _, _, _ = setup
    library.create_new_save("Second campaign")
    write_game_save(game_directory, "Escape from Innsmouth", "innsmouth round 1", datetime(2026, 12, 22, 20, 0))
    entries = library.list_saves()
    assert [(entry.name, format_save_date(entry.last_saved), entry.is_in_game) for entry in entries] == [
        ("Second campaign", "2026-Dec-22", True), ("Cycle of Eternity 02B", "2026-Dec-21", False)]
    assert entries[0].scenario == "Escape from Innsmouth"


def test_nothing_is_switched_while_the_game_is_running(setup):
    library, game_directory, game, _, _ = setup
    [first] = library.list_saves()
    game.is_running = True
    with pytest.raises(GameIsRunningError):
        library.create_new_save("Second campaign")
    game.is_running = False
    second_id = library.create_new_save("Second campaign")
    game.is_running = True
    with pytest.raises(GameIsRunningError):
        library.switch_to(first.save_id)
    assert next(entry for entry in library.list_saves() if entry.is_in_game).save_id == second_id


def test_choosing_the_save_already_in_the_game_changes_nothing_even_while_it_runs(setup):
    library, game_directory, game, _, _ = setup
    [first] = library.list_saves()
    game.is_running = True
    library.switch_to(first.save_id)
    assert game_progress(game_directory) == "eternity round 3"


def test_rename_and_delete(setup):
    library, _, _, trashed, tmp_path = setup
    [first] = library.list_saves()
    second_id = library.create_new_save("Second campaign")
    library.rename(first.save_id, "Eternity with Joe")
    assert {entry.name for entry in library.list_saves()} == {"Eternity with Joe", "Second campaign"}
    with pytest.raises(SaveLibraryError):
        library.delete(second_id)
    library.delete(first.save_id)
    assert [entry.name for entry in library.list_saves()] == ["Second campaign"]
    assert trashed == [tmp_path / "saves" / first.save_id]


def test_without_a_trash_a_deleted_save_is_kept_in_the_deleted_folder(tmp_path):
    game_directory = tmp_path / "SavedGame"
    write_game_save(game_directory, "Cycle of Eternity 02B", "eternity round 3", datetime(2026, 12, 21))
    library = GameSaveLibrary(tmp_path / "saves", game_directory, check_game_running=lambda: False,
                              trash=lambda path: False, clock=lambda: datetime(2026, 12, 22, 9, 0, 0))
    [first] = library.list_saves()
    library.create_new_save("Second campaign")
    library.delete(first.save_id)
    kept = tmp_path / "saves" / "deleted" / f"{first.save_id}-20261222090000"
    assert game_progress(kept) == "eternity round 3"


def test_without_any_game_save_the_library_starts_empty(tmp_path):
    library = GameSaveLibrary(tmp_path / "saves", tmp_path / "SavedGame", check_game_running=lambda: False)
    assert library.list_saves() == []
    library.create_new_save("First campaign")
    [entry] = library.list_saves()
    assert (entry.name, entry.last_saved, entry.is_in_game) == ("First campaign", None, True)


def write_autosave(history_directory, moment, progress, round_number):
    version_directory = history_directory / moment.strftime("%Y-%m-%d_%H-%M-%S")
    write_game_save(version_directory, "Cycle of Eternity 02B", progress, moment)
    (version_directory / "round.txt").write_text(str(round_number))
    return version_directory.name


def test_autosaves_are_listed_newest_first_below_the_save_in_the_game(setup):
    library, _, _, _, tmp_path = setup
    history = tmp_path / "Autosaves"
    write_autosave(history, datetime(2026, 12, 21, 18, 20), "eternity round 2", 2)
    write_autosave(history, datetime(2026, 12, 21, 18, 34), "eternity round 3", 3)
    (history / "unfinished-2026-12-21_18-40-00").mkdir()
    [entry] = library.list_saves()
    assert [(version.round_number, version.is_current) for version in entry.versions] == [(3, True), (2, False)]


def test_restoring_a_version_keeps_what_was_there_so_it_can_be_undone(setup):
    library, game_directory, _, _, tmp_path = setup
    version_id = write_autosave(tmp_path / "Autosaves", datetime(2026, 12, 21, 18, 20), "eternity round 2", 2)
    [entry] = library.list_saves()
    library.restore_version(entry.save_id, version_id)
    assert game_progress(game_directory) == "eternity round 2"
    [entry] = library.list_saves()
    assert [(version.round_number, version.is_current) for version in entry.versions] == [(None, False), (2, True)]
    assert entry.versions[0].kept_before_restore_of == datetime(2026, 12, 21, 18, 20)
    assert entry.versions[1].kept_before_restore_of is None
    library.restore_version(entry.save_id, entry.versions[0].version_id)
    assert game_progress(game_directory) == "eternity round 3"
    assert len(library.list_saves()[0].versions) == 2


def test_a_different_save_from_the_same_second_as_an_autosave_does_not_replace_it(setup):
    library, game_directory, _, _, tmp_path = setup
    history = tmp_path / "Autosaves"
    write_autosave(history, datetime(2026, 12, 21, 18, 34), "an autosave of that second", 3)
    older_id = write_autosave(history, datetime(2026, 12, 21, 18, 20), "eternity round 2", 2)
    [entry] = library.list_saves()
    library.restore_version(entry.save_id, older_id)
    assert {game_progress(folder) for folder in history.iterdir()} == {
        "an autosave of that second", "eternity round 2", "eternity round 3"}


def test_autosaves_move_along_with_the_save_they_belong_to(setup):
    library, game_directory, _, _, tmp_path = setup
    history = tmp_path / "Autosaves"
    version_id = write_autosave(history, datetime(2026, 12, 21, 18, 20), "eternity round 2", 2)
    [first] = library.list_saves()
    second_id = library.create_new_save("Second campaign")
    assert list(history.iterdir()) == []
    versions = {entry.save_id: len(entry.versions) for entry in library.list_saves()}
    assert versions == {first.save_id: 1, second_id: 0}
    write_game_save(game_directory, "Escape from Innsmouth", "innsmouth round 1", datetime(2026, 12, 22, 20, 0))
    library.restore_version(first.save_id, version_id)
    assert game_progress(game_directory) == "eternity round 2"
    assert game_progress(tmp_path / "saves" / second_id) == "innsmouth round 1"


def test_no_version_is_restored_while_the_game_is_running(setup):
    library, game_directory, game, _, tmp_path = setup
    version_id = write_autosave(tmp_path / "Autosaves", datetime(2026, 12, 21, 18, 20), "eternity round 2", 2)
    [entry] = library.list_saves()
    game.is_running = True
    with pytest.raises(GameIsRunningError):
        library.restore_version(entry.save_id, version_id)
    assert game_progress(game_directory) == "eternity round 3"


def test_a_game_played_after_an_empty_start_gets_its_own_entry(tmp_path):
    game_directory = tmp_path / "SavedGame"
    library = GameSaveLibrary(tmp_path / "saves", game_directory, check_game_running=lambda: False)
    assert library.list_saves() == []
    write_game_save(game_directory, "Cycle of Eternity 02B", "eternity round 1", datetime(2026, 12, 21))
    library.create_new_save("Second campaign")
    first = next(entry for entry in library.list_saves() if not entry.is_in_game)
    library.switch_to(first.save_id)
    assert game_progress(game_directory) == "eternity round 1"


def test_deleting_a_version_keeps_the_save_and_its_other_versions(setup):
    library, game_directory, _, trashed, tmp_path = setup
    history = tmp_path / "Autosaves"
    write_autosave(history, datetime(2026, 12, 21, 18, 20), "eternity round 2", 2)
    current_id = write_autosave(history, datetime(2026, 12, 21, 18, 34), "eternity round 3", 3)
    [entry] = library.list_saves()
    library.delete_version(entry.save_id, current_id)
    assert trashed == [history / current_id]
    assert game_progress(game_directory) == "eternity round 3"
    with pytest.raises(SaveLibraryError):
        library.delete_version(entry.save_id, "2020-01-01_00-00-00")


def test_a_version_of_a_save_that_is_not_in_the_game_can_be_deleted(setup):
    library, _, _, trashed, tmp_path = setup
    version_id = write_autosave(tmp_path / "Autosaves", datetime(2026, 12, 21, 18, 20), "eternity round 2", 2)
    [first] = library.list_saves()
    library.create_new_save("Second campaign")
    library.delete_version(first.save_id, version_id)
    assert trashed == [tmp_path / "saves" / first.save_id / "Autosaves" / version_id]
