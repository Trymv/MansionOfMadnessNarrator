using System;
using System.IO;
using System.Reflection;
using System.Runtime.CompilerServices;
using MomNarrator.Autosave;
using UnityEngine;
using UnityEngine.SceneManagement;

namespace Doorstop
{
    /// <summary>
    /// Unity Doorstop (winhttp.dll) calls Start before the game's own code is loaded; it looks for this exact name.
    /// BepInEx is not used: with it, this game crashes in Mono every time it closes.
    /// </summary>
    internal static class Entrypoint
    {
        private const string GameAssemblyName = "Assembly-CSharp";

        private static AutosaveLog s_log;

        public static void Start()
        {
            string modFolder = Path.GetDirectoryName(Assembly.GetExecutingAssembly().Location);
            s_log = new AutosaveLog(Path.Combine(modFolder, "autosave.log"));
            AppDomain.CurrentDomain.AssemblyLoad += OnAssemblyLoaded;
        }

        private static void OnAssemblyLoaded(object sender, AssemblyLoadEventArgs loaded)
        {
            if (loaded.LoadedAssembly.GetName().Name != GameAssemblyName)
            {
                return;
            }
            AppDomain.CurrentDomain.AssemblyLoad -= OnAssemblyLoaded;
            WaitForFirstScene();
        }

        // Kept out of the caller, so Unity's classes are not needed before Unity has loaded them itself.
        [MethodImpl(MethodImplOptions.NoInlining)]
        private static void WaitForFirstScene()
        {
            SceneManager.sceneLoaded += OnFirstSceneLoaded;
        }

        private static void OnFirstSceneLoaded(Scene scene, LoadSceneMode mode)
        {
            SceneManager.sceneLoaded -= OnFirstSceneLoaded;
            try
            {
                string modFolder = Path.GetDirectoryName(Assembly.GetExecutingAssembly().Location);
                var settings = new AutosaveSettings(Path.Combine(modFolder, "settings.ini"));
                // Hidden from the game, which removes objects it does not know when it changes scene.
                var runnerObject = new GameObject("MomNarratorAutosave") { hideFlags = HideFlags.HideAndDontSave };
                UnityEngine.Object.DontDestroyOnLoad(runnerObject);
                runnerObject.AddComponent<AutosaveRunner>().Begin(settings, s_log);
            }
            catch (Exception exception)
            {
                s_log.Write($"Could not start: {exception}");
            }
        }
    }
}
