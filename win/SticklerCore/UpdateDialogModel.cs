namespace Stickler.Core;

public enum UpdateStage
{
    /// <summary>Asking GitHub through the core: a ring and "Cancel".</summary>
    Checking,
    Newer,
    Current,
    Failed,
}

/// <summary>What the dialog of Help › "Check for Updates…" shows and does (SPEC.md "Check for
/// updates", scope 3): checking, then the core's heading and body; "Open Download Page" for a
/// newer release, "Try Again" after a failure; the box "Check at every start" in every variant.
/// Opened from the notice's "Details" it shows the result it was given without asking again.
/// The window draws <see cref="Title"/>, <see cref="Body"/> and the buttons on every
/// <see cref="Changed"/>; the dialog's own pieces (the ring, the buttons) are WinUI's.</summary>
public sealed class UpdateDialogModel : IDisposable
{
    private readonly AppModel model;
    private readonly Strings strings;
    private readonly UpdateResult? given;
    private bool disposed;
    private bool boxTouched;

    public UpdateDialogModel(AppModel model, Strings strings, UpdateResult? found = null)
    {
        ArgumentNullException.ThrowIfNull(model);
        ArgumentNullException.ThrowIfNull(strings);
        this.model = model;
        this.strings = strings;
        given = found;
        model.UpdateArrived += Arrived;
        if (found is null)
        {
            Enter(UpdateStage.Checking, strings.Text("Checking for Updates…"), "", "");
        }
        else
        {
            Show(found);
        }
    }

    /// <summary>Something on screen changed.</summary>
    public event Action? Changed;

    public UpdateStage Stage { get; private set; }

    public string Title { get; private set; } = "";

    public string Body { get; private set; } = "";

    /// <summary>The release page "Open Download Page" opens; empty while there is none.</summary>
    public string Url { get; private set; } = "";

    /// <summary>The main button ("Open Download Page", "Try Again"); null when there is none.</summary>
    public string? PrimaryText { get; private set; }

    /// <summary>"Cancel" while checking, else "Close".</summary>
    public string CloseText { get; private set; } = "";

    /// <summary>"Check at every start", from the settings.</summary>
    public bool AtEveryStart { get; private set; }

    /// <summary>Reads the box from the core's settings and, unless a result was given, asks.</summary>
    public async Task StartAsync()
    {
        var on = await model.CheckUpdatesOnAsync().ConfigureAwait(true);
        if (!boxTouched && !disposed)
        {
            AtEveryStart = on;
            Changed?.Invoke();
        }
        if (given is null)
        {
            await CheckAsync().ConfigureAwait(true);
        }
    }

    /// <summary>"Try Again": a new request.</summary>
    public Task TryAgainAsync() => CheckAsync();

    /// <summary>The box was ticked or cleared: remembered by the core.</summary>
    public void SetAtEveryStart(bool on)
    {
        boxTouched = true;
        AtEveryStart = on;
        model.SetCheckUpdates(on);
    }

    /// <summary>The dialog is closed (also by "Cancel"): a result still on its way is dropped.</summary>
    public void Dispose()
    {
        disposed = true;
        model.UpdateArrived -= Arrived;
    }

    private async Task CheckAsync()
    {
        Enter(UpdateStage.Checking, strings.Text("Checking for Updates…"), "", "");
        Changed?.Invoke();
        var asked = await model.CheckUpdateAsync().ConfigureAwait(true);
        // the result may have come before the reply was read: then it is shown already
        if (!asked && !disposed && Stage == UpdateStage.Checking)
        {
            Show(new UpdateResult(
                UpdateStatus.Failed,
                0,
                null,
                "",
                strings.Text("Could Not Check for Updates"),
                strings.Text("Something went wrong inside Stickler."),
                "",
                Show: true));
        }
    }

    private void Arrived(UpdateEvent update)
    {
        if (!disposed && !update.AtStart && Stage == UpdateStage.Checking)
        {
            Show(update.Result);
        }
    }

    private void Show(UpdateResult result)
    {
        Enter(
            result.Status switch
            {
                UpdateStatus.Newer => UpdateStage.Newer,
                UpdateStatus.Current => UpdateStage.Current,
                _ => UpdateStage.Failed,
            },
            result.Heading,
            result.Body,
            result.Url);
        Changed?.Invoke();
    }

    private void Enter(UpdateStage stage, string title, string body, string url)
    {
        Stage = stage;
        Title = title;
        Body = body;
        Url = url;
        PrimaryText = stage switch
        {
            UpdateStage.Newer => strings.Text("Open Download Page"),
            UpdateStage.Failed => strings.Text("Try Again"),
            _ => null,
        };
        CloseText = strings.Text(stage == UpdateStage.Checking ? "Cancel" : "Close");
    }
}
