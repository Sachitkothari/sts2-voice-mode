using System;
using System.IO;
using System.Reflection;
using HarmonyLib;
using MegaCrit.Sts2.Core.Saves;
using MegaCrit.Sts2.Core.Saves.Managers;

namespace Sts2Agent;

/// <summary>
/// One-time copy of the player's normal (unmodded) progress into the modded save slot.
///
/// Why: when mods are enabled the game uses a separate "modded" save folder. It copies the unmodded saves there
/// the first time, but its Steam Cloud sync then deletes those copies because they aren't in the cloud yet
/// ("Deleting ... because it does not exist on remote"). Writing through the game's CloudSaveStore puts the files
/// in both local storage and Steam Cloud with matching timestamps, so the sync keeps them.
///
/// Runs only if the file "restore_progress.flag" exists next to this DLL. It is renamed afterwards, so it can never
/// run twice by accident. Current in-progress runs are not touched.
/// </summary>
[HarmonyPatch(typeof(SaveManager), nameof(SaveManager.SyncCloudToLocal))]
public static class SaveRestore
{
    private static string ModDir =>
        Path.GetDirectoryName(Assembly.GetExecutingAssembly().Location) ?? ".";

    [HarmonyPrefix]
    public static void Prefix(SaveManager __instance)
    {
        var flag = Path.Combine(ModDir, "restore_progress.flag");
        if (!File.Exists(flag)) return;

        var stamp = DateTime.Now.ToString("yyyyMMdd_HHmmss");
        try
        {
            if (!UserDataPathProvider.IsRunningModded)
            {
                Plugin.LogError("SaveRestore: game is not running modded; nothing to do.");
                return;
            }
            var store = (ISaveStore?)AccessTools.Field(typeof(SaveManager), "_saveStore").GetValue(__instance);
            if (store == null) throw new InvalidOperationException("SaveManager has no save store");

            int copied = 0;
            copied += Copy(store, ProfileSaveManager.GetProfileSavePath(false), ProfileSaveManager.GetProfileSavePath(true));
            for (int i = 1; i <= 3; i++)
            {
                copied += Copy(store, ProgressSaveManager.GetProgressPathForProfile(i, false),
                    ProgressSaveManager.GetProgressPathForProfile(i, true));
                copied += Copy(store, PrefsSaveManager.GetPrefsPath(i, false), PrefsSaveManager.GetPrefsPath(i, true));

                var src = RunHistorySaveManager.GetHistoryPath(i, false);
                var dst = RunHistorySaveManager.GetHistoryPath(i, true);
                if (!store.DirectoryExists(src)) continue;
                store.CreateDirectory(dst);
                foreach (var name in store.GetFilesInDirectory(src))
                {
                    var file = Path.GetFileName(name);
                    if (file.EndsWith(".backup") || file.EndsWith(".pre-repair")) continue;
                    copied += Copy(store, src.TrimEnd('/') + "/" + file, dst.TrimEnd('/') + "/" + file);
                }
            }

            File.Move(flag, Path.Combine(ModDir, $"restore_progress.done_{stamp}"));
            Plugin.LogError($"SaveRestore: copied {copied} unmodded save files into the modded slot (local + cloud).");
        }
        catch (Exception e)
        {
            Plugin.LogError($"SaveRestore failed: {e}");
            try { File.Move(flag, Path.Combine(ModDir, $"restore_progress.failed_{stamp}")); } catch { }
        }
    }

    private static int Copy(ISaveStore store, string from, string to)
    {
        if (!store.FileExists(from)) return 0;
        var content = store.ReadFile(from);
        if (string.IsNullOrWhiteSpace(content) || content[0] == '\0')
        {
            Plugin.LogError($"SaveRestore: skipped empty/corrupt {from}");
            return 0;
        }
        store.WriteFile(to, content);              // CloudSaveStore: local + Steam Cloud, timestamps synced
        store.WriteFile(to + ".backup", content);  // local-only backup, like the game keeps
        Plugin.Log($"SaveRestore: {from} -> {to} ({content.Length} chars)");
        return 1;
    }
}
