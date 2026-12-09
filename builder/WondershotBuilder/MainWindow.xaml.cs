using System.Collections.ObjectModel;
using System.ComponentModel;
using System.Diagnostics;
using System.IO;
using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;
using System.Windows;
using System.Windows.Input;
using System.Windows.Media;
using Microsoft.Win32;

namespace WondershotBuilder;

/// A step of the rail on the left: 0 to do, 1 now, 2 done
sealed class Step : INotifyPropertyChanged
{
    int state;
    string sub;
    readonly int number;
    public Step(int number, string title, string sub) { this.number = number; Title = title; this.sub = sub; }
    public string Title { get; }
    public string Sub { get => sub; set { sub = value; Raise(nameof(Sub)); } }
    public int State { get => state; set { state = value; Raise(nameof(State)); Raise(nameof(Mark)); } }
    public string Mark => state == 2 ? "✓" : number.ToString();
    public event PropertyChangedEventHandler? PropertyChanged;
    void Raise(string name) => PropertyChanged?.Invoke(this, new PropertyChangedEventArgs(name));
}

public partial class MainWindow : Window
{
    sealed record Settings(string? Game, string? Out, bool Copy = false, bool PortableWorkspace = true, string? Files = null);
    string? pickedFiles;   // the game-files card the player clicked; null: the install's own choice, else the .nup in place

    const string WorkspaceDirectory = "build-workspace";
    static readonly string SettingsPath = Path.Combine(AppContext.BaseDirectory, "settings.json");
    static readonly string LegacySettingsPath = Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "WondershotBuilder", "settings.json");
    static readonly string LogsDir = Path.Combine(AppContext.BaseDirectory, "logs");

    readonly Tools? tools = Tools.Find();
    readonly ObservableCollection<Step> steps = new()
    {
        new Step(1, "Your game", "Choose your copy"),
        new Step(2, "Build tools", "Compiler and libraries"),
        new Step(3, "Build", "Recompile the game"),
        new Step(4, "Play", "All set"),
    };
    readonly StringBuilder log = new();
    StreamWriter? logFile;   // (every build's lines, as they come: a logs folder beside the Builder, one build-<time>.log each)
    string? logPath;
    Runner? runner, checker;
    string? game;
    string outDir;
    bool gameOk, building;
    bool relinkReady;     // (the chosen .nup is the one this install was built from, and the install has lost track of its own)
    bool relinkOffered;   // (the big button says Relink: nothing is built)
    string? relinkTried;  // (the install folder whose own .nup was looked for inside it already: once each)
    bool upToDate;   // (the install folder already holds what a build would make: the big button is Play)
    string? builtFolder;
    string? buildWarning;   // (a step that did not finish but left a working game: "@@warn <text>", shown on the Done page)
    string? updateTag, updateUrl;   // (a newer release of the port than this install: its tag and its sources on GitHub)
    string? builderUpdateTag;
    bool updatingBuilder;

    public MainWindow()
    {
        InitializeComponent();
        StepList.ItemsSource = steps;
        VersionText.Text = "Wondershot Builder " + AppVersion();
        outDir = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile), "Games", "Wondershot");
        try
        {
            var path = File.Exists(SettingsPath) ? SettingsPath : LegacySettingsPath;
            if (File.Exists(path) && JsonSerializer.Deserialize<Settings>(File.ReadAllText(path)) is { } s)
            {
                if (!string.IsNullOrWhiteSpace(s.Out)) outDir = s.Out;
                pickedFiles = s.Files ?? (s.Copy ? "copy" : null);
                if (pickedFiles == "copy") FilesCopy.IsChecked = true;
                PortableWorkspace.IsChecked = s.PortableWorkspace;
                if (!string.IsNullOrWhiteSpace(s.Game) && (Directory.Exists(s.Game) || File.Exists(s.Game))) game = s.Game;
            }
        }
        catch (Exception e) when (e is IOException or JsonException or UnauthorizedAccessException) { }
        OutText.Text = outDir;
        RefreshWorkspacePath();
        DragOver += (_, e) => { var ok = e.Data.GetDataPresent(DataFormats.FileDrop); e.Effects = ok ? DragDropEffects.Copy : DragDropEffects.None; DropGlow.Visibility = ok ? Visibility.Visible : Visibility.Collapsed; e.Handled = true; };
        DragLeave += (_, _) => DropGlow.Visibility = Visibility.Collapsed;
        Drop += OnDrop;
        if (tools == null) SetStatus(2, "The build tools were not found next to this program.");
        else if (game != null) UseGame(game);
        ShowStepsFor("setup");
        RefreshInstalled();
        CheckForUpdate();
    }

    static string AppVersion()
    {
        try
        {
            var version = File.ReadAllText(Path.Combine(AppContext.BaseDirectory, "builder_version.txt")).Trim();
            if (version.Length > 0) return version;
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException) { }
        return typeof(MainWindow).Assembly.GetName().Version?.ToString(3) ?? "";
    }

    // ---- the window ----
    void Banner_Drag(object sender, MouseButtonEventArgs e) { if (e.ButtonState == MouseButtonState.Pressed) DragMove(); }
    void Minimize_Click(object sender, RoutedEventArgs e) => WindowState = WindowState.Minimized;
    void Close_Click(object sender, RoutedEventArgs e)
    {
        if (updatingBuilder) return;
        if (building && MessageBox.Show(this, "The build is still running. Stop it and close?", "Wondershot Builder", MessageBoxButton.YesNo, MessageBoxImage.Question) != MessageBoxResult.Yes) return;
        runner?.Cancel();
        Close();
    }

    // ---- the game ----
    void OnDrop(object sender, DragEventArgs e)
    {
        DropGlow.Visibility = Visibility.Collapsed;
        if (building || updatingBuilder || e.Data.GetData(DataFormats.FileDrop) is not string[] files || files.Length == 0) return;
        UseGame(files[0]);
    }

    void ChooseFolder_Click(object sender, RoutedEventArgs e)
    {
        var dialog = new OpenFolderDialog { Title = "Choose the folder with your game's exefs and romfs" };
        if (dialog.ShowDialog(this) == true) UseGame(dialog.FolderName);
    }

    void ChooseNup_Click(object sender, RoutedEventArgs e)
    {
        var dialog = new OpenFileDialog { Title = "Choose your game's .nup file", Filter = "Nintendo Switch 2 update package (*.nup)|*.nup|All files|*.*" };
        if (dialog.ShowDialog(this) == true) UseGame(dialog.FileName);
    }

    void UseGame(string path)
    {
        ChooseFiles(path);
        game = path;
        gameOk = false;
        relinkReady = false;
        RefreshBuildButton();
        DropTitle.Text = Path.GetFileName(path.TrimEnd('\\', '/')) is { Length: > 0 } n ? n : path;
        DropSub.Text = Directory.Exists(path) ? "folder" : "file";
        SetStatus(0, "Checking your game…");
        steps[0].State = 1;
        steps[0].Sub = "Checking…";
        if (tools == null) return;
        checker?.Cancel();
        var mine = checker = new Runner(tools, ["--check", "--game", path]);
        string? verdict = null;
        mine.Line += line =>
        {
            if (line.StartsWith("@@check ")) verdict = line[8..];
        };
        mine.Finished += why => Dispatcher.Invoke(() =>
        {
            if (mine != checker || why == "cancelled") return;
            if (verdict != null && verdict.StartsWith("ok "))
            {
                gameOk = true;
                SetStatus(1, verdict[3..]);
                steps[0].State = 2;
                steps[0].Sub = "Found";
                CheckRelink(path);
            }
            else
            {
                SetStatus(2, verdict != null && verdict.StartsWith("bad ") ? verdict[4..] : why ?? "This isn't the game.");
                steps[0].State = 0;
                steps[0].Sub = "Choose your copy";
            }
            RefreshBuildButton();
        });
        mine.Start();
    }

    /// A direct-read install that has lost its .nup (the folder or the .nup moved, and the index names a path from before) and the
    /// .nup the player chose: whether it is the very one the install was built from. Then the big button is Relink, not Rebuild
    void CheckRelink(string path)
    {
        relinkReady = false;
        if (tools == null || !IsNup(path) || ReadStamp(outDir) is not { } stamp || stamp.GetValueOrDefault("files") != "direct") return;
        if (StampGame(outDir, stamp) is not { } own || File.Exists(own)) return;   // (its own is there: another .nup means Rebuild)
        var folder = outDir;
        var asker = new Runner(tools, ["--check-relink", "--out", folder, "--game", path]);
        asker.Finished += why => Dispatcher.BeginInvoke(() =>
        {
            if (why == "cancelled" || game != path || outDir != folder) return;
            relinkReady = why == null;
            RefreshBuildButton();
        });
        asker.Start();
    }

    /// An install whose .nup is gone from where it says: the one .nup inside the install that is the very one it was built from
    /// is linked again, without a build. More than one, none or too many files: nothing is chosen for the player
    void FindOwnNup()
    {
        if (tools == null || building || relinkTried == outDir) return;
        relinkTried = outDir;
        var folder = outDir;
        var finder = new Runner(tools, ["--relink", "--out", folder]);
        finder.Finished += why => Dispatcher.BeginInvoke(() =>
        {
            if (why == "cancelled" || outDir != folder) return;
            if (why == null) { RefreshInstalled(); return; }
            if (game == null) SetStatus(2, why.Split('\n')[0]);
        });
        finder.Start();
    }

    void StartRelink()
    {
        if (tools == null || game == null || !relinkOffered || building) return;
        var chosen = game;
        BuildButton.IsEnabled = false;
        BuildHint.Text = "Linking your .nup…";
        var linker = new Runner(tools, ["--relink", "--out", outDir, "--game", chosen]);
        linker.Finished += why => Dispatcher.BeginInvoke(() =>
        {
            if (why == null)
            {
                relinkReady = false;
                RefreshInstalled();
                SetStatus(1, "Linked. Wondershot reads its files from your .nup again; nothing was built.");
            }
            else MessageBox.Show(this, why, "Wondershot Builder", MessageBoxButton.OK, MessageBoxImage.Warning);
            RefreshBuildButton();
        });
        linker.Start();
    }

    /// 0 waiting, 1 good, 2 problem
    void SetStatus(int kind, string text)
    {
        StatusText.Text = text;
        StatusDot.Fill = new SolidColorBrush(kind == 1 ? Color.FromRgb(0x4C, 0xB8, 0x80) : kind == 2 ? Color.FromRgb(0xE0, 0x5A, 0x64) : Color.FromRgb(0x7C, 0x8A, 0xA0));
        StatusIcon.Data = Geometry.Parse(kind == 1 ? "M0,6 L4,10 L11,1" : kind == 2 ? "M1,1 L10,10 M10,1 L1,10" : "M1,5.5 L10,5.5");
        StatusPill.BorderBrush = new SolidColorBrush(kind == 1 ? Color.FromArgb(0xB0, 0x9A, 0xF0, 0xC0) : kind == 2 ? Color.FromArgb(0xB0, 0xFF, 0x9A, 0xA2) : Color.FromArgb(0x38, 0xFF, 0xFF, 0xFF));
    }

    void ChangeOut_Click(object sender, RoutedEventArgs e)
    {
        var dialog = new OpenFolderDialog { Title = "Choose where Wondershot goes" };
        if (dialog.ShowDialog(this) != true) return;
        var before = outDir;
        outDir = InstallFolder(dialog.FolderName);
        OutText.Text = outDir;
        RefreshWorkspacePath();
        // A direct-read install keeps its choice, and one holding its own .nup (moved, or copied) builds from that .nup
        if (ReadStamp(outDir) is { } stamp && stamp.GetValueOrDefault("files") == "direct")
        {
            var own = StampGame(outDir, stamp);
            pickedFiles = null;
            if (own != null && File.Exists(own) && (game == null || !File.Exists(game) || Inside(game, before)))
                UseGame(own);
        }
        if (game != null) ChooseFiles(game);
        RefreshInstalled();
    }

    static bool IsNup(string path) => path.EndsWith(".nup", StringComparison.OrdinalIgnoreCase) && !Directory.Exists(path);

    /// A .nup is read in place unless the player or the install in this folder chose otherwise. Reading it needs a .nup:
    /// with an extracted folder the choice is linking, as before
    void ChooseFiles(string path)
    {
        FilesDirect.IsEnabled = IsNup(path);
        var choice = pickedFiles ?? ReadStamp(outDir)?.GetValueOrDefault("files") ?? "direct";
        if (choice == "direct" && !FilesDirect.IsEnabled) choice = "link";
        (choice == "direct" ? FilesDirect : choice == "copy" ? FilesCopy : FilesLink).IsChecked = true;
    }

    void FilesChoice_Click(object sender, RoutedEventArgs e)
    {
        pickedFiles = FilesChoice();
        SaveSettings();
    }

    string FilesChoice() => FilesDirect.IsChecked == true ? "direct" : FilesCopy.IsChecked == true ? "copy" : "link";

    /// The game an install was built from: a direct-read one names a .nup inside it relative to its own folder
    static string? StampGame(string folder, Dictionary<string, string> stamp)
    {
        if (stamp.GetValueOrDefault("game") is not { Length: > 0 } from) return null;
        try { return Path.GetFullPath(from, Path.GetFullPath(folder)); }
        catch (Exception e) when (e is ArgumentException or NotSupportedException or PathTooLongException) { return null; }
    }

    static bool Inside(string path, string folder)
    {
        var relative = Path.GetRelativePath(folder, path);
        return !Path.IsPathRooted(relative) && relative != ".." && !relative.StartsWith(".." + Path.DirectorySeparatorChar);
    }

    string InstallFolder(string selected)
    {
        if (!Directory.Exists(selected) || File.Exists(Path.Combine(selected, "wonder.exe"))) return selected;
        // A first build may have stopped after creating its workspace. Reuse that install folder on retry.
        var workspace = Path.Combine(selected, WorkspaceDirectory);
        if (Directory.EnumerateFileSystemEntries(selected).Any(entry =>
            (!string.Equals(entry, workspace, StringComparison.OrdinalIgnoreCase) || !Directory.Exists(entry))
            // (the game's own .nup, put into the folder first so that both can be moved together: chosen already, or not yet.
            // A .nup alone is no clutter: putting it in a folder is how a player says the install goes there)
            && !(File.Exists(entry) && IsNup(entry))
            && !(game != null && IsNup(game) && (SamePath(entry, game) || (Directory.Exists(entry) && Inside(game, entry))))))
            return Path.Combine(selected, "Wondershot");
        return selected;
    }

    string BuildWorkspace() => Path.Combine(
        PortableWorkspace.IsChecked == true ? outDir : AppContext.BaseDirectory, WorkspaceDirectory);

    void RefreshWorkspacePath()
    {
        var path = BuildWorkspace();
        WorkspaceText.Text = path;
        WorkspaceText.ToolTip = path;
    }

    void PortableWorkspace_Click(object sender, RoutedEventArgs e)
    {
        RefreshWorkspacePath();
        SaveSettings();
    }

    async void DeleteCache_Click(object sender, RoutedEventArgs e)
    {
        if (building || updatingBuilder) return;
        var workspace = BuildWorkspace();
        var cache = Path.Combine(workspace, "sa");
        if (!Directory.Exists(cache))
        {
            MessageBox.Show(this, "There is no build cache in the selected workspace.", "Wondershot Builder");
            return;
        }
        if (MessageBox.Show(this, $"Delete the compiled build cache here?\n\n{cache}\n\nThe next build will take longer. Extracted game files and saves are kept.",
                            "Delete build cache", MessageBoxButton.YesNo, MessageBoxImage.Warning, MessageBoxResult.No) != MessageBoxResult.Yes)
            return;

        DeleteCacheButton.IsEnabled = false;
        try
        {
            await Task.Run(() =>
            {
                if ((File.GetAttributes(workspace) & FileAttributes.ReparsePoint) != 0 ||
                    (File.GetAttributes(cache) & FileAttributes.ReparsePoint) != 0)
                    throw new IOException("The workspace or cache is a link. Choose a workspace stored in a regular folder.");
                Directory.Delete(cache, recursive: true);
            });
            MessageBox.Show(this, "Build cache deleted.", "Wondershot Builder");
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
        {
            MessageBox.Show(this, "Could not delete the build cache. " + ex.Message, "Wondershot Builder");
        }
        finally { DeleteCacheButton.IsEnabled = true; }
    }

    void SaveSettings()
    {
        try
        {
            File.WriteAllText(SettingsPath, JsonSerializer.Serialize(new Settings(
                game, outDir, FilesCopy.IsChecked == true, PortableWorkspace.IsChecked == true, pickedFiles)));
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException) { }
    }

    // ---- the build ----
    void Page(string which)
    {
        SetupPage.Visibility = which == "setup" ? Visibility.Visible : Visibility.Collapsed;
        BuildPage.Visibility = which == "build" ? Visibility.Visible : Visibility.Collapsed;
        DonePage.Visibility = which == "done" ? Visibility.Visible : Visibility.Collapsed;
        ErrorPage.Visibility = which == "error" ? Visibility.Visible : Visibility.Collapsed;
    }

    void ShowStepsFor(string which)
    {
        if (which == "setup") { steps[1].State = steps[2].State = steps[3].State = 0; steps[1].Sub = "Compiler and libraries"; steps[2].Sub = "Recompile the game"; steps[3].Sub = "All set"; }
        Page(which);
    }

    void Build_Click(object sender, RoutedEventArgs e)
    {
        if (relinkOffered) StartRelink();
        else if (upToDate) PlaySetup_Click(sender, e);
        else Rebuild();
    }

    /// A build, from the newer release's sources when there is one the tools folder does not have yet
    void Rebuild()
    {
        if (ReadStamp(outDir) != null && updateTag != null && updateUrl != null && Newer(updateTag, ToolsVersion()))
            StartBuild("--update-to", updateTag, "--update-url", updateUrl);
        else StartBuild();
    }

    void FilesChoice_Checked(object sender, RoutedEventArgs e) { if (IsInitialized && StepList.ItemsSource != null) RefreshBuildButton(); }

    void StartBuild(params string[] extra)
    {
        if (tools == null || game == null || !gameOk || updatingBuilder || !DeleteCacheButton.IsEnabled) return;
        var work = BuildWorkspace();
        var args = new List<string> { "--game", game, "--out", outDir, "--work", work, "--game-files", FilesChoice() };
        args.AddRange(extra);
        SaveSettings();
        log.Clear();
        OpenLogFile(work);
        buildWarning = null;
        LogBox.Clear();
        Bar.Value = 0;
        BarPercent.Text = "0%";
        BarEta.Text = "";
        BuildTitle.Text = "Starting…";
        BuildSub.Text = "Getting things ready";
        steps[1].State = 1; steps[1].Sub = "Starting…"; steps[2].State = 0; steps[3].State = 0;
        building = true;
        Page("build");
        var mine = runner = new Runner(tools, args);
        mine.Line += line => Dispatcher.BeginInvoke(() => OnLine(line));
        mine.Finished += why => Dispatcher.BeginInvoke(() => OnFinished(why));
        mine.Start();
    }

    /// A file for this build's log, the last ten kept: what a player sends when a build stops
    void OpenLogFile(string work)
    {
        CloseLogFile();
        logPath = null;
        try
        {
            Directory.CreateDirectory(LogsDir);
            foreach (var old in new DirectoryInfo(LogsDir).GetFiles("build-*.log").OrderByDescending(f => f.Name).Skip(9))
                try { old.Delete(); } catch (IOException) { } catch (UnauthorizedAccessException) { }
            logPath = Path.Combine(LogsDir, $"build-{DateTime.Now:yyyyMMdd-HHmmss}.log");
            logFile = new StreamWriter(new FileStream(logPath, FileMode.Create, FileAccess.Write, FileShare.ReadWrite), new UTF8Encoding(false)) { AutoFlush = true };
            logFile.WriteLine($"Wondershot Builder {typeof(MainWindow).Assembly.GetName().Version?.ToString(3)}, {DateTime.Now:s}");
            logFile.WriteLine($"game: {game}");
            logFile.WriteLine($"out: {outDir}");
            logFile.WriteLine($"work: {work}");
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException) { logFile = null; logPath = null; }
    }

    void CloseLogFile()
    {
        try { logFile?.Dispose(); } catch (IOException) { }
        logFile = null;
    }

    void OnLine(string line)
    {
        if (line.StartsWith("@@files "))
        {
            var counts = line.Split(' ');
            if (counts.Length == 3 && int.TryParse(counts[1], out var done) && int.TryParse(counts[2], out var total)
                && done >= 0 && done <= total && total > 0)
                BuildSub.Text = $"{done} of {total} files";
            return;
        }
        log.AppendLine(line);
        try { if (!line.StartsWith("@@progress ") && !line.StartsWith("@@eta ")) logFile?.WriteLine(line); } catch (IOException) { }
        if (line.StartsWith("@@stage "))
        {
            var rest = line[8..];
            var sp = rest.IndexOf(' ');
            var id = sp < 0 ? rest : rest[..sp];
            var text = sp < 0 ? "" : rest[(sp + 1)..];
            BuildTitle.Text = text.Length > 0 ? text : id;
            BarEta.Text = "";
            BuildSub.Text = id switch
            {
                "update" => "Fetching the new release's sources from GitHub.",
                "tools" => "Checking the compiler and libraries.",
                "dump" => "Reading your game's files. They stay on your PC.",
                "lift" => "Translating the game's code. This is the long part.",
                "compile" => "Compiling it for your PC.",
                "files" => "Copying your game's romfs and dlc into the folder. A few minutes, and several GB.",
                "layer" => "Your dump keeps the Switch 2 Edition's files in its add-on: they go over the romfs in the game folder. Your dump is not changed.",
                "assemble" => "Putting the game folder together.",
                "hdr" => "Making the HDR shaders from your game: it opens by itself for a moment, then closes.",
                _ => "",
            };
            var step = id == "tools" || id == "update" ? 1 : id == "finish" ? 3 : 2;
            for (var i = 1; i < 4; i++) steps[i].State = i < step ? 2 : i == step ? 1 : 0;
            if (step == 1) steps[1].Sub = text; else { steps[1].Sub = "Ready"; if (step == 2) steps[2].Sub = text; }
        }
        else if (line.StartsWith("@@progress ") && double.TryParse(line[11..], System.Globalization.NumberStyles.Float, System.Globalization.CultureInfo.InvariantCulture, out var p))
        {
            Bar.Value = Math.Clamp(p, 0, 1);
            BarPercent.Text = $"{Math.Round(Bar.Value * 100)}%";
        }
        else if (line.StartsWith("@@eta ") && double.TryParse(line[6..], System.Globalization.NumberStyles.Float, System.Globalization.CultureInfo.InvariantCulture, out var s))
        {
            BarEta.Text = s < 90 ? "about a minute left" : $"about {Math.Round(s / 60)} minutes left";
        }
        else if (line.StartsWith("@@done "))
        {
            builtFolder = line[7..].Trim();
        }
        else if (line.StartsWith("@@warn "))
        {
            buildWarning = line[7..].Trim();
        }
        if (!line.StartsWith("@@progress ") && !line.StartsWith("@@eta "))
        {
            LogBox.AppendText(line + Environment.NewLine);
            LogBox.ScrollToEnd();
        }
    }

    void OnFinished(string? why)
    {
        building = false;
        try { if (why != null && why != "cancelled") logFile?.WriteLine("-- stopped: " + why); } catch (IOException) { }
        CloseLogFile();
        if (why == "cancelled") { ShowStepsFor("setup"); steps[0].State = gameOk ? 2 : 0; return; }
        if (why != null)
        {
            ErrorBox.Text = logPath == null ? why : why + "\n\nThe full log is saved at:\n" + logPath;
            for (var i = 1; i < 4; i++) if (steps[i].State == 1) steps[i].State = 0;
            Page("error");
            return;
        }
        builtFolder ??= outDir;
        RefreshInstalled();
        for (var i = 0; i < 4; i++) steps[i].State = 2;
        steps[2].Sub = "Built";
        steps[3].Sub = "Ready";
        DoneWarn.Visibility = string.IsNullOrEmpty(buildWarning) ? Visibility.Collapsed : Visibility.Visible;
        DoneWarnText.Text = buildWarning ?? "";
        DoneText.Text = "Wondershot is in " + builtFolder + ". Plug in a controller if you like: every pad, and the keyboard, can be a player.";
        Page("done");
    }

    void Cancel_Click(object sender, RoutedEventArgs e) => runner?.Cancel();
    void Back_Click(object sender, RoutedEventArgs e) { ShowStepsFor("setup"); steps[0].State = gameOk ? 2 : 0; }
    void Again_Click(object sender, RoutedEventArgs e) { ShowStepsFor("setup"); steps[0].State = gameOk ? 2 : 0; }
    void OpenLogs_Click(object sender, RoutedEventArgs e)
    {
        try
        {
            Directory.CreateDirectory(LogsDir);
            if (logPath != null && File.Exists(logPath)) Process.Start(new ProcessStartInfo("explorer.exe", $"/select,\"{logPath}\"") { UseShellExecute = true });
            else Process.Start(new ProcessStartInfo(LogsDir) { UseShellExecute = true });
        }
        catch (Exception ex) when (ex is IOException or System.ComponentModel.Win32Exception) { }
    }
    void CopyLog_Click(object sender, RoutedEventArgs e)
    {
        try { Clipboard.SetText(ErrorBox.Text + Environment.NewLine + Environment.NewLine + log); } catch (System.Runtime.InteropServices.ExternalException) { }
    }

    // ---- an install that is already there, and a newer release of the port ----
    /// What a Wondershot folder says about itself (wondershot_version.txt, written when it was built): version, built, game
    Dictionary<string, string>? ReadStamp(string folder)
    {
        try
        {
            var path = Path.Combine(folder, "wondershot_version.txt");
            if (!File.Exists(path) || !File.Exists(Path.Combine(folder, "wonder.exe"))) return null;
            var map = new Dictionary<string, string>();
            foreach (var line in File.ReadAllLines(path))
                if (line.IndexOf('=') is var at and > 0) map[line[..at]] = line[(at + 1)..].Trim();
            return map;
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException) { return null; }
    }

    /// The install folder holds a Wondershot: say so, and make the big button Play, or Update when a build would change it
    void RefreshInstalled()
    {
        var stamp = ReadStamp(outDir);
        InstalledStrip.Visibility = stamp != null ? Visibility.Visible : Visibility.Collapsed;
        if (stamp != null)
        {
            stamp.TryGetValue("version", out var version);
            stamp.TryGetValue("built", out var built);
            InstalledTitle.Text = "Wondershot is installed here";
            InstalledSub.Text = $"Release {(string.IsNullOrEmpty(version) || version == "dev" ? "from source" : version)}" + (string.IsNullOrEmpty(built) ? "" : $" · built {built}");
        }
        RefreshBuildButton();
        // (no game chosen yet: the one this folder was built from, when it is still where it was)
        if (stamp != null && game == null && StampGame(outDir, stamp) is { } g && (Directory.Exists(g) || File.Exists(g)))
        {
            UseGame(g);
        }
        else if (stamp != null && stamp.GetValueOrDefault("files") == "direct" && StampGame(outDir, stamp) is { } lost && !File.Exists(lost))
            FindOwnNup();
    }

    /// Update: the installed release is older than the tools' or than GitHub's newest (the same build, from the game it was made
    /// from, with the compiler's work kept). Rebuild: another game or game-files choice. Otherwise there is nothing to build: Play.
    void RefreshBuildButton()
    {
        var stamp = ReadStamp(outDir);
        var version = stamp?.GetValueOrDefault("version") ?? "";
        var have = ToolsVersion();
        // (a build from source has no release to compare: it can always be built again)
        var outdated = stamp != null && (VersionKey(version) == null || VersionKey(have) == null
                                         || Newer(have, version) || (updateTag != null && Newer(updateTag, version)));
        var changed = stamp != null && !outdated
                      && ((stamp.GetValueOrDefault("files") is { Length: > 0 } files && files != FilesChoice())
                          || (gameOk && game != null && StampGame(outDir, stamp) is { } from && !SamePath(from, game)));
        // (the install lost track of its .nup, and the chosen one is the very one it was built from: link it, build nothing)
        relinkOffered = relinkReady && stamp != null && !outdated && gameOk && game != null;
        // (a direct-read install whose .nup is not where it says, and no game chosen: say what to do instead of offering a rebuild)
        var lostNup = stamp != null && !outdated && game == null && stamp.GetValueOrDefault("files") == "direct"
                      && StampGame(outDir, stamp) is { } lostAt && !File.Exists(lostAt);
        upToDate = stamp != null && !outdated && !changed;

        BuildButton.Content = stamp == null ? "BUILD WONDERSHOT" : outdated ? "UPDATE WONDERSHOT" : relinkOffered ? "RELINK .NUP" : lostNup ? "CHOOSE YOUR .NUP" : changed ? "REBUILD WONDERSHOT" : "PLAY";
        BuildButton.IsEnabled = upToDate || relinkOffered || (gameOk && tools != null);
        BuildHint.Text = stamp == null ? "The first build takes a while (your PC recompiles the whole game). After that, just press Play."
                         : outdated ? "Updating builds again from the same game, and only recompiles what changed: it is quick."
                         : relinkOffered ? "This is the .nup Wondershot was built from, but it is not where the install looks. Relink it: nothing is built."
                         : lostNup ? "Wondershot cannot find the .nup it was built from. Choose it above: when it is the same game, it is linked again and nothing is built."
                         : changed ? "Your choices differ from this install: rebuild to apply them."
                         : "Wondershot is up to date.";
        // (up to date, the strip's button is the way to build again; otherwise it plays what is installed now)
        StripButton.Content = upToDate ? "Rebuild" : "Play";
        StripButton.IsEnabled = !upToDate || (gameOk && tools != null);

        var pill = updateTag != null && Newer(updateTag, stamp != null ? version : have);
        UpdatePill.Visibility = pill ? Visibility.Visible : Visibility.Collapsed;
        if (pill) UpdateSub.Text = stamp != null ? "Click to update your install" : "Click to build this release";
    }

    void StripButton_Click(object sender, RoutedEventArgs e)
    {
        if (upToDate) Rebuild();
        else PlaySetup_Click(sender, e);
    }

    static bool SamePath(string a, string b)
    {
        try { return string.Equals(Path.TrimEndingDirectorySeparator(Path.GetFullPath(a)), Path.TrimEndingDirectorySeparator(Path.GetFullPath(b)), StringComparison.OrdinalIgnoreCase); }
        catch (Exception e) when (e is ArgumentException or NotSupportedException or PathTooLongException) { return false; }
    }

    /// The release a build would make now: tools\version.txt, which an update rewrites ("dev" when run from source)
    string ToolsVersion()
    {
        try { return tools == null ? "dev" : File.ReadAllText(Path.Combine(tools.Root, "version.txt")).Trim(); }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException) { return "dev"; }
    }

    /// make_wonder.py's version_key: v1.2.3-alpha.2 < -beta.1 < -rc.1 < v1.2.3. Null for what is not a release tag
    static (Version Numbers, int Final, int Stage, long Number)? VersionKey(string tag)
    {
        var m = Regex.Match(tag.Trim(), @"^v?(\d+(?:\.\d+){1,3})(.*)$");
        if (!m.Success || !Version.TryParse(m.Groups[1].Value, out var numbers)) return null;
        var pre = m.Groups[2].Value.TrimStart('-', '+', '.').Trim().ToLowerInvariant();
        if (pre.Length == 0) return (numbers, 1, 0, 0);
        var p = Regex.Match(pre, @"^([a-z]*)\.?(\d*)");
        long.TryParse(p.Groups[2].Value, out var number);
        return (numbers, 0, Math.Max(0, Array.IndexOf(new[] { "alpha", "beta", "rc" }, p.Groups[1].Value)), number);
    }

    static bool Newer(string tag, string have) =>
        VersionKey(tag) is { } a && (VersionKey(have) is not { } b || Comparer<(Version, int, int, long)>.Default.Compare(a, b) > 0);

    void PlaySetup_Click(object sender, RoutedEventArgs e) { builtFolder = outDir; Play_Click(sender, e); }
    void GameSettingsSetup_Click(object sender, RoutedEventArgs e) { builtFolder = outDir; GameSettings_Click(sender, e); }

    /// Asks GitHub (through the build script, which knows the release the sources are) whether the port has a newer release
    void CheckForUpdate()
    {
        if (tools == null || Environment.GetEnvironmentVariable("RECOMPLAUNCHER") == "1") return;
        var asker = new Runner(tools, ["--check-update"]);
        string? answer = null, builderTag = null;
        asker.Line += line =>
        {
            if (line.StartsWith("@@update ")) answer = line[9..];
            else if (line.StartsWith("@@builder-update ")) builderTag = line[17..];
        };
        asker.Finished += _ => Dispatcher.BeginInvoke(() =>
        {
            if (builderTag != null)
            {
                builderUpdateTag = builderTag;
                BuilderUpdateButton.ToolTip = $"Update Wondershot Builder to {builderTag} and reopen it.";
                BuilderUpdateButton.Visibility = Visibility.Visible;
            }
            if (answer == null || !answer.StartsWith("available ")) return;
            var parts = answer.Split(' ', 3);
            if (parts.Length < 3) return;
            updateTag = parts[1];
            updateUrl = parts[2];
            UpdateTitle.Text = $"Wondershot {updateTag} is out";
            RefreshBuildButton();
        });
        asker.Start();
    }

    void UpdatePill_Click(object sender, MouseButtonEventArgs e)
    {
        if (building || updatingBuilder || updateTag == null || updateUrl == null) return;
        if (!gameOk || game == null)
        {
            MessageBox.Show(this, $"Wondershot {updateTag} is ready to download. Choose your game first, then click this again: the update downloads the new release and rebuilds only what changed.",
                            "Wondershot Builder", MessageBoxButton.OK, MessageBoxImage.Information);
            return;
        }
        if (Newer(updateTag, ToolsVersion())) StartBuild("--update-to", updateTag, "--update-url", updateUrl);
        else StartBuild();
    }

    void BuilderUpdate_Click(object sender, RoutedEventArgs e)
    {
        if (tools == null || builderUpdateTag == null || building || updatingBuilder) return;
        updatingBuilder = true;
        SetupPage.IsEnabled = false;
        BuilderUpdateButton.IsEnabled = false;
        BuilderUpdateButton.Content = "Updating Builder…";
        SaveSettings();
        var updater = new Runner(tools, ["--update-builder", builderUpdateTag]);
        string? exe = null;
        updater.Line += line =>
        {
            if (line.StartsWith("@@builder-ready ")) exe = line[16..];
            else if (line.StartsWith("@@builder-progress "))
                Dispatcher.BeginInvoke(() => BuilderUpdateButton.Content = line["@@builder-progress ".Length..]);
        };
        updater.Finished += why => Dispatcher.BeginInvoke(() =>
        {
            if (why == null && exe != null)
            {
                try
                {
                    BuilderUpdate.Start(exe, AppContext.BaseDirectory);
                    Close();
                    return;
                }
                catch (Exception ex) when (ex is IOException or Win32Exception) { why = ex.Message; }
            }
            updatingBuilder = false;
            SetupPage.IsEnabled = true;
            BuilderUpdateButton.IsEnabled = true;
            BuilderUpdateButton.Content = "Update Builder app";
            MessageBox.Show(this, why ?? "The update did not return a Builder to open.", "Wondershot Builder",
                            MessageBoxButton.OK, MessageBoxImage.Error);
        });
        updater.Start();
    }

    void Play_Click(object sender, RoutedEventArgs e) => Launch(false);

    /// The game's settings are its Insert menu, which a key opens in the game: this starts the game with it open already
    /// (WONDER_MENU_AT_START, read by the renderer's menu), so they can be set without going through the title first
    void GameSettings_Click(object sender, RoutedEventArgs e) => Launch(true);

    void Launch(bool openMenu)
    {
        var folder = builtFolder ?? outDir;
        var exe = Path.Combine(folder, "wonder.exe");
        if (!File.Exists(exe)) { MessageBox.Show(this, "wonder.exe is not in " + folder, "Wondershot Builder"); return; }
        var psi = new ProcessStartInfo(exe) { WorkingDirectory = folder, UseShellExecute = false };
        if (openMenu) psi.Environment["WONDER_MENU_AT_START"] = "1";
        Process.Start(psi);
    }

    void OpenFolder_Click(object sender, RoutedEventArgs e)
    {
        var folder = builtFolder ?? outDir;
        if (Directory.Exists(folder)) Process.Start(new ProcessStartInfo("explorer.exe", $"\"{folder}\"") { UseShellExecute = true });
    }
}
