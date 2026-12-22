using System;
using System.IO;
using System.Linq;

namespace MomNarrator.Autosave
{
    /// <summary>Copies of the game's save, one folder per autosave, in "Autosaves" next to the SavedGame folder.</summary>
    internal sealed class AutosaveHistory
    {
        private const string HistoryFolderName = "Autosaves";
        private const string RoundFileName = "round.txt";
        private const string UnfinishedFolderPrefix = "unfinished-";
        // Sorts by time when sorted by name; MoM Narrator reads the time from it.
        private const string FolderNameFormat = "yyyy-MM-dd_HH-mm-ss";

        private readonly string _saveFilePath;
        private readonly string _historyFolder;

        public AutosaveHistory(string saveFilePath)
        {
            _saveFilePath = Path.GetFullPath(saveFilePath);
            string dataFolder = Path.GetDirectoryName(Path.GetDirectoryName(_saveFilePath));
            _historyFolder = Path.Combine(dataFolder, HistoryFolderName);
        }

        public DateTime SaveFileTime => File.GetLastWriteTimeUtc(_saveFilePath);

        /// <summary>The game keeps the file locked while writing it, so being able to open it means it is complete.</summary>
        public bool IsSaveFinished(DateTime saveFileTimeBefore)
        {
            if (!File.Exists(_saveFilePath) || SaveFileTime == saveFileTimeBefore)
            {
                return false;
            }
            try
            {
                using (new FileStream(_saveFilePath, FileMode.Open, FileAccess.Read, FileShare.Read))
                {
                    return true;
                }
            }
            catch (IOException)
            {
                return false;
            }
        }

        public string AddCurrentSave(int round)
        {
            string folderName = DateTime.Now.ToString(FolderNameFormat, System.Globalization.CultureInfo.InvariantCulture);
            string unfinishedFolder = Path.Combine(_historyFolder, UnfinishedFolderPrefix + folderName);
            Directory.CreateDirectory(unfinishedFolder);
            foreach (string sourceFile in Directory.GetFiles(Path.GetDirectoryName(_saveFilePath)))
            {
                CopyOpenFile(sourceFile, Path.Combine(unfinishedFolder, Path.GetFileName(sourceFile)));
            }
            File.WriteAllText(Path.Combine(unfinishedFolder, RoundFileName), round.ToString());
            // Renaming last means a folder with a normal name is always a complete save.
            Directory.Move(unfinishedFolder, Path.Combine(_historyFolder, folderName));
            return folderName;
        }

        public void RemoveOldest(int savesToKeep)
        {
            string[] oldFolders = Directory.GetDirectories(_historyFolder)
                .Where(folder => IsAutosaveFolderName(Path.GetFileName(folder)))
                .OrderByDescending(folder => Path.GetFileName(folder), StringComparer.Ordinal)
                .Skip(savesToKeep)
                .ToArray();
            foreach (string oldFolder in oldFolders)
            {
                Directory.Delete(oldFolder, true);
            }
        }

        private static bool IsAutosaveFolderName(string folderName)
        {
            return DateTime.TryParseExact(folderName, FolderNameFormat, System.Globalization.CultureInfo.InvariantCulture,
                System.Globalization.DateTimeStyles.None, out _);
        }

        /// <summary>The game keeps its message log open for writing, which File.Copy refuses.</summary>
        private static void CopyOpenFile(string sourceFile, string targetFile)
        {
            using (var source = new FileStream(sourceFile, FileMode.Open, FileAccess.Read, FileShare.ReadWrite))
            using (var target = new FileStream(targetFile, FileMode.CreateNew, FileAccess.Write))
            {
                source.CopyTo(target);
            }
            File.SetLastWriteTimeUtc(targetFile, File.GetLastWriteTimeUtc(sourceFile));
        }
    }
}
