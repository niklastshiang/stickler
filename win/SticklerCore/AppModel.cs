using System.ComponentModel;
using System.Runtime.CompilerServices;
using System.Threading.Channels;

namespace Stickler.Core;

public enum Phase
{
    /// <summary>Before <see cref="AppModel.Launch"/>: no core yet, and nothing to show.</summary>
    Launching,
    Running,

    /// <summary>The core ended or did not start: the page "Stickler Stopped Unexpectedly".</summary>
    Stopped,
}

/// <summary>The window's model (SPEC.md, module <c>win-shell</c>): the core's latest state, the
/// recent songs, the newest notice, and whether the core runs. It forwards every action as
/// one command and decides no flow itself; the core does. Its properties change on the thread
/// <c>post</c> runs work on (the window's), in the core's order.</summary>
public sealed class AppModel : INotifyPropertyChanged
{
    private readonly IReadOnlyList<string> languages;
    private readonly Func<IReadOnlyList<string>, ICore> makeCore;
    private readonly Action<Action> post;
    private ICore? core;
    private Channel<Command>? outbox;
    private int lastSeq;
    private Phase phase = Phase.Launching;
    private CoreEnd? end;
    private AppState state = AppState.Empty;
    private IReadOnlyList<RecentRow> recent = [];
    private Notice? notice;
    private int noticeSerial;
    private string? language;
    private string? version;
    private ResultScreen? drums; // the open song's drums, also while a page of its piano is shown
    private bool hasNews;
    private GraphicsChoice? graphics;
    private NewsContent? news;
    private NewsContent? held; // News' window, kept until the song coming has its result on screen
    private bool songComing; // an open was sent and no state has answered it yet

    /// <summary><paramref name="makeCore"/> builds a core for the reader's languages;
    /// <paramref name="post"/> runs work on the window's thread, in order (the dispatcher queue);
    /// <paramref name="player"/> plays the shown result (<c>null</c>: nothing can play).</summary>
    public AppModel(
        IReadOnlyList<string> languages,
        Func<IReadOnlyList<string>, ICore> makeCore,
        Action<Action> post,
        IPlaying? player = null)
        : this(languages, makeCore, post, TimeSpan.FromSeconds(0.3), player)
    {
    }

    /// <summary><paramref name="settle"/>: how long the sheet's width must hold before its
    /// pages are asked for again (<see cref="SheetModel"/>); <paramref name="ticker"/> reads the
    /// player's position while playing (default: every 50 ms, <see cref="PlaybackModel.Every"/>).</summary>
    public AppModel(
        IReadOnlyList<string> languages,
        Func<IReadOnlyList<string>, ICore> makeCore,
        Action<Action> post,
        TimeSpan settle,
        IPlaying? player = null,
        Ticker? ticker = null)
    {
        this.languages = languages;
        this.makeCore = makeCore;
        this.post = post;
        Sheet = new SheetModel(post, settle, error => Notice = new Notice(error.Message, null));
        Playback = new PlaybackModel(player, ticker ?? PlaybackModel.Every(TimeSpan.FromMilliseconds(50), post), post, Tell);
    }

    /// <summary>The sheet music of the shown result (module <c>win-sheet</c>).</summary>
    public SheetModel Sheet { get; }

    /// <summary>Playing the shown result (module <c>win-playback</c>).</summary>
    public PlaybackModel Playback { get; }

    public event PropertyChangedEventHandler? PropertyChanged;

    /// <summary>A check for updates answered (<c>update</c>), from the menu or at start.</summary>
    public event Action<UpdateEvent>? UpdateArrived;

    /// <summary>What's New's window is to open now (SPEC.md "What's New after an update"): the
    /// core said so, no song is on its way and <see cref="DialogOpen"/> is false.</summary>
    public event Action<NewsContent>? NewsWindow;

    /// <summary>Whether a dialog is on screen: WinUI throws when a second ContentDialog opens, so
    /// then What's New comes as a notice with "Show" instead of a window. Set by the window.</summary>
    public Func<bool>? DialogOpen { get; set; }

    /// <summary>The running release has news (<c>hello</c>): the menu entry "What's New…" is enabled.</summary>
    public bool HasNews { get => hasNews; private set => Set(ref hasNews, value); }

    /// <summary>The graphics card the models can run on (<c>hello</c>), and whether they do; null
    /// without one: then nothing is offered.</summary>
    public GraphicsChoice? Graphics { get => graphics; private set => Set(ref graphics, value); }

    /// <summary>The news the core sent or the menu asked for, kept so "Show" needs no second request.</summary>
    public NewsContent? News => news;

    public Phase Phase
    {
        get => phase;
        private set
        {
            if (Set(ref phase, value))
            {
                Changed(nameof(Title));
                Changed(nameof(Subtitle));
            }
        }
    }

    /// <summary>How the core ended, while <see cref="Phase"/> is <see cref="Phase.Stopped"/>.</summary>
    public CoreEnd? End { get => end; private set => Set(ref end, value); }

    public AppState State
    {
        get => state;
        private set
        {
            if (Set(ref state, value))
            {
                Changed(nameof(Title));
                Changed(nameof(Subtitle));
            }
        }
    }

    public IReadOnlyList<RecentRow> Recent { get => recent; private set => Set(ref recent, value); }

    /// <summary>The newest notice; the window shows it until it is dismissed or a newer one comes.</summary>
    public Notice? Notice
    {
        get => notice;
        private set
        {
            notice = value;
            NoticeSerial++;
            Changed();
        }
    }

    /// <summary>Counts the notices, so a second one that says the same is shown again.</summary>
    public int NoticeSerial { get => noticeSerial; private set => Set(ref noticeSerial, value); }

    /// <summary>The core's language (<c>hello</c>).</summary>
    public string? Language { get => language; private set => Set(ref language, value); }

    /// <summary>The core's release (<c>hello</c>), for About Stickler.</summary>
    public string? Version { get => version; private set => Set(ref version, value); }

    /// <summary>The header's title: the song once it has one, else the app; the app while the
    /// core has stopped, as the page then shows no song (found 2026-11-30 on the owner's PC).</summary>
    public string Title => Phase == Phase.Stopped ? "Stickler" : State.Screen switch
    {
        { OpenSong: { } song } => song.Title,
        ResultScreen result => result.Title,
        ExportingScreen exporting => exporting.Title,
        AnalysingScreen analysing => analysing.Name,
        FailedScreen failed => failed.Name,
        _ => "Stickler",
    };

    /// <summary>The line under the title: artist, tempo and time signature of a result.</summary>
    public string Subtitle => Phase == Phase.Stopped ? "" : State.Screen switch
    {
        { OpenSong: { } song } => song.Subtitle,
        ResultScreen result => result.Subtitle,
        ExportingScreen exporting => exporting.Subtitle,
        _ => "",
    };

    /// <summary>The result in the window: the shown one, or the drums' under the dialogs that ask
    /// for the piano's models (W15) or say that their download failed. Null on any other page and
    /// while the core has stopped.</summary>
    public ResultScreen? Result => Phase != Phase.Running ? null : State.Screen switch
    {
        ResultScreen result => result,
        ConsentScreen { OpenSong: not null } or SetupFailedScreen { OpenSong: not null } => drums,
        _ => null,
    };

    // the core

    /// <summary>At launch: the app's core starts.</summary>
    public void Launch() => StartCore(makeCore(languages));

    /// <summary>At launch with a song handed over (double click, "Open With"): `start`, then `open`
    /// as a separate command, so What's New knows a song is coming (see <see cref="NewsArrived"/>).</summary>
    public void Launch(string song)
    {
        Launch();
        Open(song);
    }

    /// <summary>"Start Again" on the stopped page: a new core.</summary>
    public void StartAgain() => StartCore(makeCore(languages));

    /// <summary>Quitting: the core ends politely (at most 3 s, then it is ended).</summary>
    public Task QuitAsync() => LetGo() is { } old ? old.QuitAsync(3) : Task.CompletedTask;

    private ICore? LetGo()
    {
        outbox?.Writer.TryComplete();
        outbox = null;
        var old = core;
        core = null;
        return old;
    }

    private void StartCore(ICore next)
    {
        // a core still running is told to quit: two cores would share the same folders
        if (LetGo() is { } old)
        {
            _ = old.QuitAsync(3);
        }
        core = next;
        lastSeq = 0;
        drums = null;
        held = null;
        songComing = false;
        news = null;
        HasNews = false;
        Graphics = null;
        State = AppState.Empty;
        Notice = null;
        End = null;
        Phase = Phase.Running;
        // one sender keeps the reader's order
        var commands = Channel.CreateUnbounded<Command>(new UnboundedChannelOptions { SingleReader = true });
        outbox = commands;
        _ = Task.Run(async () =>
        {
            await foreach (var command in commands.Reader.ReadAllAsync().ConfigureAwait(false))
            {
                try
                {
                    await next.SendAsync(command).ConfigureAwait(false);
                }
                catch (CoreRefusedException refusal)
                {
                    post(() => Refused(refusal, next));
                }
                catch (CoreNotRunningException)
                {
                    // the stopped page follows through onEnd
                }
            }
        });
        next.Start(
            incoming => post(() => Handle(incoming, next)),
            how => post(() => Ended(how, next)));
        Send(Command.Start);
        Sheet.Attach(next);
        Playback.Attach(next);
    }

    private void Handle(Incoming incoming, ICore source)
    {
        if (!ReferenceEquals(source, core))
        {
            return; // a core replaced by "Start Again"
        }
        switch (incoming)
        {
            case HelloLine hello:
                Language = hello.Hello.Language;
                Version = hello.Hello.Version;
                HasNews = hello.Hello.HasNews;
                Graphics = hello.Hello.Graphics;
                break;
            case StateEvent e when Fresh(e.Seq):
                Remember(e.State.Screen);
                State = e.State;
                Sheet.Show(e.State.Screen);
                Playback.Show(Result ?? e.State.Screen); // under the piano's dialogs the drums
                ShowHeldNews();
                break;
            case RecentEvent e when Fresh(e.Seq):
                Recent = e.Rows;
                break;
            case NoticeEvent e when Fresh(e.Seq):
                Notice = e.Notice;
                break;
            case WithoutEvent e when Fresh(e.Seq):
                Playback.WithoutReady(e.Song, e.Instrument, e.Path);
                break;
            case UpdateEvent e when Fresh(e.Seq):
                if (e.AtStart && e.Result.Show && e.Result.Notice.Length > 0)
                {
                    Notice = new Notice(e.Result.Notice, null, e.Result);
                }
                UpdateArrived?.Invoke(e);
                break;
            case NewsEvent e when Fresh(e.Seq):
                NewsArrived(e);
                break;
            case UnknownEvent e:
                Fresh(e.Seq);
                break;
            default:
                break; // a late event, or a reply (they go to their SendAsync)
        }
    }

    /// <summary>What's New (decision 5): a notice's form is shown as it is. A window is not opened
    /// while a song is on its way (`start` and `open` are separate commands, so the core may have
    /// answered before it read the `open`: the song's result comes first) nor over another dialog:
    /// it is kept and becomes the notice once a result is on screen, or the notice at once.</summary>
    private void NewsArrived(NewsEvent e)
    {
        news = e.News;
        if (e.Form == NewsForm.Notice || (!songComing && DialogOpen?.Invoke() == true))
        {
            Notice = NewsNotice(e.News);
        }
        else if (songComing)
        {
            held = e.News;
        }
        else
        {
            NewsWindow?.Invoke(e.News);
        }
    }

    private static Notice NewsNotice(NewsContent shown) => new(shown.Notice, null, News: shown);

    /// <summary>A song's answer ends the wait; a result with nothing being written behind it
    /// brings the held notice (as the core's own rule for the notice form). A failed song and the
    /// empty page after it keep waiting for a later result.</summary>
    private void ShowHeldNews()
    {
        if (State.Screen is not EmptyScreen)
        {
            songComing = false;
        }
        if (held is { } shown && State.Screen is ResultScreen { Writing: null })
        {
            held = null;
            Notice = NewsNotice(shown);
        }
    }

    /// <summary>The open song's drums; forgotten with the song.</summary>
    private void Remember(Screen screen)
    {
        switch (screen)
        {
            case ResultScreen { Side: Instrument.Drums } result:
                drums = result;
                break;
            case ResultScreen or ExportingScreen or { OpenSong: not null }:
                break;
            default:
                drums = null;
                if (Notice?.Shows is not null)
                {
                    Notice = null; // its "Show" would write the next song's piano
                }
                break;
        }
    }

    private bool Fresh(int seq)
    {
        if (seq <= lastSeq)
        {
            return false;
        }
        lastSeq = seq;
        return true;
    }

    private void Ended(CoreEnd how, ICore source)
    {
        if (!ReferenceEquals(source, core))
        {
            return;
        }
        LetGo();
        Sheet.Attach(null);
        Playback.Attach(null);
        End = how;
        Phase = Phase.Stopped;
    }

    // what the reader does: one command each

    public void Open(string path)
    {
        songComing = true;
        Send(Command.Open(path));
    }

    public void Cancel()
    {
        if (State.Screen is ExportingScreen { Purpose: ExportPurpose.Play })
        {
            Playback.CancelWithout(); // nothing will be made: the switch "Without Drums" goes off
        }
        Send(Command.Cancel);
    }

    public void Retry() => Send(Command.Retry);

    public void Close() => Send(Command.Close);

    public void Agree(bool? checkUpdates = null) => Send(Command.Agree(checkUpdates));

    public void NotNow(bool? checkUpdates = null) => Send(Command.NotNow(checkUpdates));

    public void RetrySetup() => Send(Command.RetrySetup);

    public void Forget(string path) => Send(Command.ForgetRecent(path));

    public void ExportMusicXml(string dest) => Send(Command.ExportMusicXml(dest));

    /// <summary>Saves the shown side's track, or (<see cref="ExportPurpose.Without"/>) the song without its instrument.</summary>
    public void ExportTrack(string dest, ExportPurpose purpose) => Send(Command.ExportTrack(dest, purpose));

    /// <summary>The switch "Drums, Piano": the core shows the side, writes it or asks for its models.</summary>
    public void ShowInstrument(Instrument side) => Send(Command.ShowInstrument(side));

    public void RemoveModels(bool everything)
    {
        Playback.LetGo(); // the core deletes the cache, where the player's files are
        Send(Command.RemoveModels(everything));
    }

    public void BackUp(string dest) => Send(Command.BackUp(dest));

    public void Restore(string src) => Send(Command.Restore(src));

    /// <summary>One change from the corrections controls; the core shows the new values at once
    /// and a refusal is the window's notice. A stepper sends steps (<c>BeatsPerBarBy</c>), which
    /// the core counts from its newest values, so two quick clicks make two steps.</summary>
    public void Correct(Correction change) => Send(Command.Correct(change));

    /// <summary>File › Open Recent › Clear Menu: every recent song forgotten.</summary>
    public void ClearRecent()
    {
        foreach (var row in Recent)
        {
            Forget(row.Path);
        }
    }

    /// <summary>Once after launch: asks for the newest release if the reader turned "Check at
    /// every start" on; the core asks nothing otherwise. A newer release not shown before comes
    /// as a notice with its "Details".</summary>
    public void CheckUpdateAtStart() => Send(Command.CheckUpdate(atStart: true));

    /// <summary>"Check for Updates…": the core answers at once and the result follows as
    /// <see cref="UpdateArrived"/>. False when the core could not be asked (no core, or it
    /// refused: the notice says why) or did not ask.</summary>
    public async Task<bool> CheckUpdateAsync() =>
        await AskAsync(Command.CheckUpdate(), UpdateAsked.From).ConfigureAwait(true) is { Checking: true };

    /// <summary>Whether "Check at every start" is on.</summary>
    public async Task<bool> CheckUpdatesOnAsync() =>
        await AskAsync(Command.Settings, UpdateSettings.From).ConfigureAwait(true) is { CheckUpdates: true };

    public void SetCheckUpdates(bool on) => Send(Command.SetCheckUpdates(on));

    /// <summary>Help › "What's New…": the running release's news, always for the window; null when
    /// the core has none or cannot be asked.</summary>
    public async Task<NewsContent?> WhatsNewAsync()
    {
        var asked = (await AskAsync(Command.WhatsNew, NewsReply.From).ConfigureAwait(true))?.News;
        news = asked ?? news;
        return asked;
    }

    /// <summary>The window's box, remembered at once. Returns what the core stored (the old value
    /// when it could not save or be asked), also kept in <see cref="News"/>.</summary>
    public async Task<bool> SetWhatsNewAsync(bool on)
    {
        var stored = (await AskAsync(Command.SetWhatsNew(on), WhatsNewSetting.From).ConfigureAwait(true))?.On;
        var now = stored ?? news?.On ?? on;
        news = news is null ? null : news with { On = now };
        return now;
    }

    /// <summary>The box and the menu entry for the graphics card, remembered at once. Returns what
    /// the core stored (the old value when it could not save or be asked), also kept in
    /// <see cref="Graphics"/>.</summary>
    public async Task<bool> SetGraphicsAsync(bool on)
    {
        if (await AskAsync(Command.SetGraphics(on), GraphicsSetting.From).ConfigureAwait(true) is { } stored)
        {
            Graphics = stored.Choice;
        }
        return Graphics is { On: true };
    }

    /// <summary>A notice of the app's own, shown like the core's.</summary>
    public void Tell(Notice note) => Notice = note;

    public void DismissNotice() => Notice = null;

    /// <summary>What the shown side's track (<see cref="ExportPurpose.Track"/>), or the song without its
    /// instrument to save (<see cref="ExportPurpose.Without"/>) or to play (<see cref="ExportPurpose.Play"/>),
    /// costs, for the dialog before it starts: nothing when its file or the stem is there.</summary>
    public Task<TrackCost?> TrackCostAsync(ExportPurpose purpose) => AskAsync(Command.TrackCost(purpose), TrackCost.From);

    /// <summary>The names the save dialogs propose for the shown side's files.</summary>
    public Task<FileNames?> FileNamesAsync() => AskAsync(Command.FileNames, FileNames.From);

    /// <summary>The name the backup's save dialog proposes.</summary>
    public Task<string?> BackupNameAsync() => AskAsync(Command.BackupName, reply => Json.Str(reply.Fields, "name"));

    /// <summary>What a backup holds and the restore's question; null (with the core's reason
    /// as the notice) when the file is no backup.</summary>
    public Task<BackupSummary?> BackupSummaryAsync(string src) => AskAsync(Command.BackupSummary(src), BackupSummary.From);

    /// <summary>The result's A4 pages and title, for the PDF the app writes (module <c>win-sheet</c>).</summary>
    public Task<A4Pages?> A4PagesAsync() => AskAsync(Command.A4Pages, A4Pages.From);

    /// <summary>What "Remove Downloaded Models…" frees, for its dialog.</summary>
    public Task<RemovalSizes?> RemovalSizesAsync() => AskAsync(Command.RemovalSizes, RemovalSizes.From);

    /// <summary>What "Uninstall Stickler…" frees, for its dialog.</summary>
    public Task<UninstallSizes?> UninstallSizesAsync() => AskAsync(Command.UninstallSizes, UninstallSizes.From);

    /// <summary>Removes Stickler's folders through the core; true once they are gone.</summary>
    public async Task<bool> UninstallAsync(bool everything)
    {
        Playback.LetGo(); // the core deletes the cache, where the player's files are
        return await AskAsync(Command.Uninstall(everything), reply => reply).ConfigureAwait(true) is not null;
    }

    private void Send(Command command) => outbox?.Writer.TryWrite(command);

    private async Task<T?> AskAsync<T>(Command command, Func<Reply, T> read)
        where T : class
    {
        if (core is not { } asked)
        {
            return null;
        }
        try
        {
            return read(await asked.SendAsync(command).ConfigureAwait(true));
        }
        catch (CoreRefusedException refusal)
        {
            Refused(refusal, asked);
            return null;
        }
        catch (CoreNotRunningException)
        {
            return null;
        }
        catch (UnreadableLineException)
        {
            // a reply without the fields this release reads: nothing changes
            return null;
        }
    }

    /// <summary>A refused command says why (translated by the core).</summary>
    private void Refused(CoreRefusedException refusal, ICore source)
    {
        if (ReferenceEquals(source, core))
        {
            songComing = false; // a refused `open` brings no state
            Notice = new Notice(refusal.Error.Message, null);
        }
    }

    private bool Set<T>(ref T field, T value, [CallerMemberName] string? name = null)
    {
        if (EqualityComparer<T>.Default.Equals(field, value))
        {
            return false;
        }
        field = value;
        Changed(name);
        return true;
    }

    private void Changed([CallerMemberName] string? name = null) =>
        PropertyChanged?.Invoke(this, new PropertyChangedEventArgs(name));
}
