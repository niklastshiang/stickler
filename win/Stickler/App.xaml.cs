using Microsoft.UI.Xaml;
using Stickler.Core;

namespace Stickler;

/// <summary>The app: one window over the core.</summary>
public partial class App : Application
{
    /// <summary>Held while the app runs, so the installer and the uninstaller ask to close it
    /// first (<c>AppMutex</c> in <c>win/installer/Stickler.iss</c>). The app's own, not a static
    /// one: .NET makes a static one only when something reads it, and nothing does (found
    /// 2026-12-07: up to release 15 no Stickler held it).</summary>
    internal Mutex Running { get; } = new(false, Uninstalling.RunningMutex);

    private MainWindow? window;

    public App() => InitializeComponent();

    protected override void OnLaunched(LaunchActivatedEventArgs args)
    {
        // a song handed over (double click, "Open With") is the first argument
        var song = System.Environment.GetCommandLineArgs().Skip(1).FirstOrDefault(File.Exists);
        window = new MainWindow(song);
        // the title bar's and the taskbar's icon (SPEC.md, module `win-package`, scope 7)
        window.AppWindow.SetIcon(Path.Combine(AppContext.BaseDirectory, "Stickler.ico"));
        window.Activate();
    }
}
