using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;

namespace MomNarrator.Autosave
{
    /// <summary>"Name=value" lines, written by MoM Narrator and read again whenever the file changes.</summary>
    internal sealed class AutosaveSettings
    {
        private const int DefaultMinutesBetweenSaves = 5;
        private const int MaximumMinutesBetweenSaves = 120;
        private const int DefaultSavesToKeep = 30;
        private const int MaximumSavesToKeep = 500;
        private const float SecondsPerMinute = 60f;

        private readonly string _settingsPath;
        private DateTime _lastReadFileTime;

        public AutosaveSettings(string settingsPath)
        {
            _settingsPath = settingsPath;
            ReloadIfChanged();
        }

        public bool IsEnabled { get; private set; } = true;

        public int MinutesBetweenSaves { get; private set; } = DefaultMinutesBetweenSaves;

        public int SavesToKeep { get; private set; } = DefaultSavesToKeep;

        public float SecondsBetweenSaves => MinutesBetweenSaves * SecondsPerMinute;

        /// <summary>True when new settings were read. A file that is being written is tried again at the next check.</summary>
        public bool ReloadIfChanged()
        {
            DateTime fileTime = File.GetLastWriteTimeUtc(_settingsPath);
            if (fileTime == _lastReadFileTime || !File.Exists(_settingsPath))
            {
                return false;
            }
            try
            {
                Apply(ReadValues());
                _lastReadFileTime = fileTime;
                return true;
            }
            catch (IOException)
            {
                return false;
            }
        }

        private Dictionary<string, string> ReadValues()
        {
            return File.ReadAllLines(_settingsPath)
                .Select(line => line.Split(new[] { '=' }, 2))
                .Where(parts => parts.Length == 2)
                .GroupBy(parts => parts[0].Trim(), StringComparer.OrdinalIgnoreCase)
                .ToDictionary(group => group.Key, group => group.Last()[1].Trim(), StringComparer.OrdinalIgnoreCase);
        }

        private void Apply(Dictionary<string, string> values)
        {
            IsEnabled = !values.TryGetValue("IsEnabled", out string isEnabled)
                || !isEnabled.Equals("false", StringComparison.OrdinalIgnoreCase);
            MinutesBetweenSaves = ReadNumber(values, "MinutesBetweenSaves", DefaultMinutesBetweenSaves, MaximumMinutesBetweenSaves);
            SavesToKeep = ReadNumber(values, "SavesToKeep", DefaultSavesToKeep, MaximumSavesToKeep);
        }

        private static int ReadNumber(Dictionary<string, string> values, string name, int defaultValue, int maximum)
        {
            bool isNumber = values.TryGetValue(name, out string text) & int.TryParse(text, out int number);
            return isNumber ? Math.Min(Math.Max(number, 1), maximum) : defaultValue;
        }
    }
}
