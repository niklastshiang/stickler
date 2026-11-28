using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;
using Stickler.Core;

namespace Stickler;

/// <summary>The ContentDialog of Help › "Check for Updates…" (SPEC.md "Check for updates",
/// scope 3). <see cref="UpdateDialogModel"/> decides what it says and which buttons it has; this
/// draws it: a ring and "Cancel" while checking, then the core's heading and body, "Open
/// Download Page" for a newer release, "Try Again" after a failure, and the box "Check at every
/// start" in every variant. A pure view: tested by hand, not counted for coverage.</summary>
internal sealed class UpdateDialog(AppModel model, Strings strings, XamlRoot root)
{
    /// <summary>Shows the dialog until it is closed: asking at once, or showing <paramref name="found"/>
    /// (the notice's "Details") without asking again.</summary>
    public async Task ShowAsync(UpdateResult? found)
    {
        using var state = new UpdateDialogModel(model, strings, found);
        var ring = new ProgressRing { IsActive = true, Width = 32, Height = 32, HorizontalAlignment = HorizontalAlignment.Left };
        var body = new TextBlock { TextWrapping = TextWrapping.Wrap, IsTextSelectionEnabled = true };
        var box = new CheckBox { Content = strings.Text("Check at every start") };
        var content = new StackPanel { Spacing = 12, MinWidth = 360 };
        content.Children.Add(body);
        content.Children.Add(ring);
        content.Children.Add(box);
        var dialog = new ContentDialog { XamlRoot = root, Content = content };
        var drawing = false; // the box is being set from the model: not the reader's doing

        void Draw()
        {
            drawing = true;
            dialog.Title = state.Title;
            body.Text = state.Body;
            body.Visibility = state.Body.Length > 0 ? Visibility.Visible : Visibility.Collapsed;
            ring.Visibility = state.Stage == UpdateStage.Checking ? Visibility.Visible : Visibility.Collapsed;
            ring.IsActive = state.Stage == UpdateStage.Checking;
            dialog.PrimaryButtonText = state.PrimaryText ?? "";
            dialog.CloseButtonText = state.CloseText;
            dialog.DefaultButton = state.PrimaryText is null ? ContentDialogButton.Close : ContentDialogButton.Primary;
            box.IsChecked = state.AtEveryStart;
            drawing = false;
        }

        state.Changed += Draw;
        Draw();
        box.Checked += (_, _) => Toggled();
        box.Unchecked += (_, _) => Toggled();
        dialog.PrimaryButtonClick += (clicked, args) =>
        {
            if (state.Stage == UpdateStage.Failed)
            {
                args.Cancel = true; // stays open and asks again
                _ = Again();
            }
            else if (state.Stage == UpdateStage.Newer && Uri.TryCreate(state.Url, UriKind.Absolute, out var page) && page.Scheme == Uri.UriSchemeHttps)
            {
                _ = Windows.System.Launcher.LaunchUriAsync(page);
            }
        };

        void Toggled()
        {
            if (!drawing)
            {
                state.SetAtEveryStart(box.IsChecked == true);
            }
        }

        async Task Again()
        {
            try
            {
                await state.TryAgainAsync();
            }
            catch (UnreadableLineException error)
            {
                model.Tell(new Notice(error.Message, null));
            }
        }

        _ = Start(); // a result still on its way when the dialog closes is dropped by its model
        await dialog.ShowAsync();

        async Task Start()
        {
            try
            {
                await state.StartAsync();
            }
            catch (UnreadableLineException error)
            {
                model.Tell(new Notice(error.Message, null));
            }
        }
    }
}
