using System;
using System.Collections;
using System.IO;
using FFG.Common;
using UnityEngine;

namespace MomNarrator.Autosave
{
    /// <summary>Saves the running scenario every few minutes with the game's own save function.</summary>
    internal sealed class AutosaveRunner : MonoBehaviour
    {
        private const float SecondsBetweenChecks = 1f;
        private const float MaximumSecondsToWriteSave = 15f;

        private AutosaveSettings _settings;
        private AutosaveLog _log;
        private float _nextCheckTime;
        private float _lastSaveTime;
        private bool _hasPlayerActedSinceSave;
        private bool _isSaving;
        private bool _wasScenarioRunning;

        public void Begin(AutosaveSettings settings, AutosaveLog log)
        {
            _settings = settings;
            _log = log;
            RestartWaitingTime();
            WriteSettingsToLog();
        }

        private void WriteSettingsToLog()
        {
            _log.Write($"Autosave on: {_settings.IsEnabled}, every {_settings.MinutesBetweenSaves} min, keeps {_settings.SavesToKeep}");
        }

        private void OnDestroy()
        {
            _log.Write("Autosave stopped");
        }

        private void Update()
        {
            // Without a click or key press nothing has changed, and saving would push useful saves out of the history.
            _hasPlayerActedSinceSave |= Input.anyKeyDown;
            if (_isSaving || Time.realtimeSinceStartup < _nextCheckTime)
            {
                return;
            }
            _nextCheckTime = Time.realtimeSinceStartup + SecondsBetweenChecks;
            if (_settings.ReloadIfChanged())
            {
                WriteSettingsToLog();
            }
            SaveIfDue();
        }

        private void SaveIfDue()
        {
            bool isScenarioRunning = IsScenarioRunning();
            if (isScenarioRunning != _wasScenarioRunning)
            {
                _wasScenarioRunning = isScenarioRunning;
                _log.Write(isScenarioRunning ? "A scenario is being played" : "No scenario is being played");
            }
            if (!_settings.IsEnabled || !isScenarioRunning)
            {
                RestartWaitingTime();
                return;
            }
            bool isDue = Time.realtimeSinceStartup - _lastSaveTime >= _settings.SecondsBetweenSaves;
            // CanSave is the game's own rule for its "Save and quit" button: investigator phase, no message open.
            if (isDue && _hasPlayerActedSinceSave && GameController.CanSave)
            {
                StartCoroutine(SaveAndKeepCopy());
            }
        }

        private static bool IsScenarioRunning()
        {
            return GameController.CurrentPhase != GamePhase.Invalid && !GameController.IsGameOver;
        }

        private void RestartWaitingTime()
        {
            _lastSaveTime = Time.realtimeSinceStartup;
            _hasPlayerActedSinceSave = false;
        }

        private IEnumerator SaveAndKeepCopy()
        {
            RestartWaitingTime();
            var history = new AutosaveHistory(GameSerializer.GetSaveFilePath());
            DateTime saveFileTimeBefore = history.SaveFileTime;
            int round = GameData.Round;
            GameController.Save();
            _isSaving = true;
            float giveUpTime = Time.realtimeSinceStartup + MaximumSecondsToWriteSave;
            while (!history.IsSaveFinished(saveFileTimeBefore) && Time.realtimeSinceStartup < giveUpTime)
            {
                yield return null;
            }
            KeepCopy(history, saveFileTimeBefore, round);
            _isSaving = false;
        }

        private void KeepCopy(AutosaveHistory history, DateTime saveFileTimeBefore, int round)
        {
            if (!history.IsSaveFinished(saveFileTimeBefore))
            {
                _log.Write("The game did not finish saving in time; no autosave was kept");
                return;
            }
            try
            {
                string folderName = history.AddCurrentSave(round);
                history.RemoveOldest(_settings.SavesToKeep);
                _log.Write($"Autosaved {folderName}, round {round}");
            }
            catch (Exception exception) when (exception is IOException || exception is UnauthorizedAccessException)
            {
                _log.Write($"Could not keep the autosave: {exception}");
            }
        }
    }
}
