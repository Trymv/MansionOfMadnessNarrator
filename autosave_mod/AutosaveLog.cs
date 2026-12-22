using System;
using System.Globalization;
using System.IO;

namespace MomNarrator.Autosave
{
    /// <summary>A small text file that starts over each time the game starts.</summary>
    internal sealed class AutosaveLog
    {
        private readonly string _logPath;

        public AutosaveLog(string logPath)
        {
            _logPath = logPath;
            TryWrite(() => File.WriteAllText(_logPath, string.Empty));
        }

        public void Write(string message)
        {
            string time = DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss", CultureInfo.InvariantCulture);
            TryWrite(() => File.AppendAllText(_logPath, $"{time} {message}{Environment.NewLine}"));
        }

        private static void TryWrite(Action write)
        {
            try
            {
                write();
            }
            catch (Exception exception) when (exception is IOException || exception is UnauthorizedAccessException)
            {
                // The log only helps when looking for a problem; the game must go on without it.
                Console.Error.WriteLine(exception.Message);
            }
        }
    }
}
