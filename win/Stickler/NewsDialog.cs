using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Automation;
using Microsoft.UI.Xaml.Controls;
using Stickler.Core;

namespace Stickler;

/// <summary>The ContentDialog of What's New (SPEC.md "What's New after an update", decision 9): the
/// title, the headline, the items with bullets and the box that keeps these windows coming,
/// saved at once; "Continue" is the primary and default button, Escape closes. The texts are the
/// core's, shown as they are. The bullets are decoration: Narrator reads the title, the headline,
/// each item and the box. A pure view: checked by screenshots and by hand, not counted for coverage.</summary>
internal sealed class NewsDialog(AppModel model, XamlRoot root)
{
    /// <summary>Shows <paramref name="shown"/> until it is closed.</summary>
    public async Task ShowAsync(NewsContent shown)
    {
        var content = new StackPanel { Spacing = 14, MinWidth = 340 };
        content.Children.Add(new TextBlock { Text = shown.Headline, TextWrapping = TextWrapping.Wrap });
        var items = new StackPanel { Spacing = 6 };
        foreach (var item in shown.Items)
        {
            var row = new Grid { ColumnSpacing = 8 };
            row.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            row.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            var bullet = new TextBlock { Text = "•", VerticalAlignment = VerticalAlignment.Top };
            AutomationProperties.SetAccessibilityView(bullet, Microsoft.UI.Xaml.Automation.Peers.AccessibilityView.Raw);
            var text = new TextBlock { Text = item, TextWrapping = TextWrapping.Wrap };
            Grid.SetColumn(text, 1);
            row.Children.Add(bullet);
            row.Children.Add(text);
            items.Children.Add(row);
        }
        content.Children.Add(items);
        var box = new CheckBox { Content = shown.Checkbox, IsChecked = shown.On };
        content.Children.Add(box);
        var drawing = false; // the box is being set to what the core stored: not the reader's doing

        async void Toggled(object sender, RoutedEventArgs e)
        {
            if (drawing)
            {
                return;
            }
            var stored = await model.SetWhatsNewAsync(box.IsChecked == true);
            if (box.IsChecked != stored)
            {
                drawing = true; // it could not be saved: the box shows what is stored
                box.IsChecked = stored;
                drawing = false;
            }
        }

        box.Checked += Toggled;
        box.Unchecked += Toggled;
        var dialog = new ContentDialog
        {
            XamlRoot = root,
            Title = shown.Title,
            Content = content,
            PrimaryButtonText = shown.Button,
            DefaultButton = ContentDialogButton.Primary,
        };
        await dialog.ShowAsync(); // Escape closes it too
    }
}
