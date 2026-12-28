import pytest

from jarvis import gamefiles as g


def make_game(library, name="Slay the Spire 2"):
    game = library / "steamapps" / "common" / name
    (game / "data_sts2_windows_x86_64").mkdir(parents=True)
    (game / "data_sts2_windows_x86_64" / "sts2.dll").write_bytes(b"game")
    return game


@pytest.fixture
def mod(tmp_path):
    src = tmp_path / "modsrc"
    src.mkdir()
    for f in g.MOD_FILES:
        (src / f).write_text("v1")
    return src


def test_finds_game_in_second_steam_library(tmp_path):
    steam, lib = tmp_path / "Steam", tmp_path / "Games" / "SteamLibrary"
    (steam / "steamapps").mkdir(parents=True)
    escaped = str(lib).replace("\\", "\\\\")
    (steam / "steamapps" / "libraryfolders.vdf").write_text(f'"libraryfolders"\n{{\n "1"\n {{\n  "path"\t\t"{escaped}"\n }}\n}}')
    assert g.find_game(steam_dirs=[steam]) is None
    game = make_game(lib)
    assert g.find_game(steam_dirs=[steam]) == game


def test_uses_folder_name_from_steam_manifest(tmp_path):
    game = make_game(tmp_path, "StS2 Renamed")
    (tmp_path / "steamapps" / f"appmanifest_{g.APP_ID}.acf").write_text('"AppState" { "installdir"\t\t"StS2 Renamed" }')
    assert g.find_game(steam_dirs=[tmp_path]) == game


def test_saved_folder_wins_but_only_if_still_valid(tmp_path):
    a, b = make_game(tmp_path / "a"), make_game(tmp_path / "b")
    assert g.find_game(str(b), steam_dirs=[tmp_path / "a"]) == b
    assert g.find_game(str(tmp_path / "gone"), steam_dirs=[tmp_path / "a"]) == a


def test_install_update_and_remove(tmp_path, mod):
    game = make_game(tmp_path)
    assert not g.mod_is_current(mod, game)
    g.install_mod(mod, game)
    assert g.mod_is_current(mod, game)
    (mod / g.MOD_FILES[0]).write_text("v2")
    assert not g.mod_is_current(mod, game)
    g.remove_mod(game)
    assert not g.mod_dir(game).exists()


def test_remove_keeps_files_it_did_not_install(tmp_path, mod):
    game = make_game(tmp_path)
    g.install_mod(mod, game)
    (g.mod_dir(game) / "restore_progress.done_1").touch()
    g.remove_mod(game)
    assert [f.name for f in g.mod_dir(game).iterdir()] == ["restore_progress.done_1"]


def test_progress_copy_backs_up_first(tmp_path, mod):
    game, saves = make_game(tmp_path), tmp_path / "saves"
    (saves / "123").mkdir(parents=True)
    (saves / "123" / "progress.save").write_text("mine")
    g.install_mod(mod, game)
    backup = g.request_progress_copy(saves, game, tmp_path / "backups")
    assert (backup / "123" / "progress.save").read_text() == "mine"
    assert (g.mod_dir(game) / "restore_progress.flag").exists()
