using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Automation;
using Microsoft.UI.Xaml.Controls;
using Stickler.Core;

namespace Stickler;

/// <summary>The corrections pane of design screens W11 and W13 (SPEC.md, module
/// <c>win-corrections</c>, scope 2, and "Notation after Gould"). It shows the core's
/// <see cref="CorrectionControls"/> and sends one change per control action; every value, range
/// and text of a value is the core's. The row "Notation" is no correction but a setting for
/// every song, kept by the sheet's model. A pure view: checked by screenshots and by hand, not
/// counted for coverage.</summary>
public sealed partial class CorrectionsView : UserControl
{
    // the row "Notation", in the order of its items
    private static readonly string[] Styles = ["compact", "gould"];

    private AppModel? model;
    private CorrectionControls? shown;
    private bool showing; // the core's values are being put into the controls: not the reader's doing

    public CorrectionsView()
    {
        InitializeComponent();
    }

    public void Attach(AppModel app, Strings strings)
    {
        model = app;
        string T(string english) => strings.Text(english);
        Heading.Text = T("Corrections");
        AutomationProperties.SetName(this, T("Corrections"));
        BeatHeading.Text = T("Beat");
        TempoText.Text = T("Tempo");
        AutomationProperties.SetName(TempoGroup, T("Tempo"));
        // Windows writes the switches' words in its display language, which need not be the
        // app's (found 2026-11-27: "Ein" in the English app on a German Windows)
        foreach (var toggle in new[] { SimplifySwitch, RepeatsSwitch, UncertainSwitch })
        {
            toggle.OnContent = T("On");
            toggle.OffContent = T("Off");
        }
        HalfButton.Content = T("Half");
        NormalButton.Content = T("As Detected");
        DoubleButton.Content = T("Double");
        BeatsText.Text = T("Beats per bar");
        Call(MoreButton, T("One beat more"));
        Call(FewerButton, T("One beat fewer"));
        FirstText.Text = T("First “one”");
        FirstNote.Text = T("Beats before it are a pickup");
        Call(LaterButton, T("One beat later"));
        Call(EarlierButton, T("One beat earlier"));
        DivisionText.Text = T("Beat divided in");
        AutomationProperties.SetName(DivisionGroup, T("Beat divided in"));
        DetectedDivisionButton.Content = T("As Detected");
        TwoButton.Content = T("Two");
        ThreeButton.Content = T("Three");
        ReadHeading.Text = T("Easier to Read");
        SimplifyText.Text = T("Simplify");
        SimplifyNote.Text = T("Nearly equal bars get one pattern");
        AutomationProperties.SetName(SimplifySwitch, T("Simplify"));
        RepeatsText.Text = T("Repeat signs");
        RepeatsNote.Text = T("Equal bars are written once");
        AutomationProperties.SetName(RepeatsSwitch, T("Repeat signs"));
        UncertainText.Text = T("Uncertain Notes");
        UncertainNote.Text = T("Paler where the model was less sure");
        AutomationProperties.SetName(UncertainSwitch, T("Uncertain Notes"));
        NotationText.Text = T("Notation");
        NotationNote.Text = T("For every song");
        AutomationProperties.SetName(NotationBox, T("Notation"));
        NotationBox.Items.Clear();
        NotationBox.Items.Add(T("Compact"));
        NotationBox.Items.Add(T("Behind Bars (Gould)"));
        ShowStyle();
        ShowUncertainState();
        app.Sheet.PropertyChanged += (_, e) =>
        {
            if (e.PropertyName == nameof(SheetModel.NotationStyle))
            {
                ShowStyle();
            }
            else if (e.PropertyName == nameof(SheetModel.UncertainNotes))
            {
                ShowUncertainState();
            }
        };
        DetectedButton.Content = T("Back to Detected");
    }

    /// <summary>The core's values in the controls.</summary>
    public void Show(CorrectionControls controls)
    {
        shown = controls;
        showing = true;
        try
        {
            HalfButton.IsChecked = controls.Tempo == Tempo.Halved;
            NormalButton.IsChecked = controls.Tempo == Tempo.Normal;
            DoubleButton.IsChecked = controls.Tempo == Tempo.Doubled;
            BeatsValue.Text = controls.BeatsPerBar.ToString(System.Globalization.CultureInfo.CurrentCulture);
            MoreButton.IsEnabled = controls.More;
            FewerButton.IsEnabled = controls.Fewer;
            FirstValue.Text = controls.FirstOneLabel;
            LaterButton.IsEnabled = controls.Later;
            EarlierButton.IsEnabled = controls.Earlier;
            DetectedDivisionButton.IsChecked = controls.DividedIn == 0;
            TwoButton.IsChecked = controls.DividedIn == 2;
            ThreeButton.IsChecked = controls.DividedIn == 3;
            SimplifySwitch.IsOn = controls.Simplify;
            RepeatsSwitch.IsOn = controls.Repeats;
            DetectedButton.IsEnabled = controls.Corrected;
        }
        finally
        {
            showing = false;
        }
    }

    /// <summary>The row "Notation": the piano is written in one way only.</summary>
    public void ShowNotation(bool shown) =>
        NotationRule.Visibility = NotationRow.Visibility = shown ? Visibility.Visible : Visibility.Collapsed;

    /// <summary>The row "Uncertain Notes": the piano's sheet has none; the switch works when the song has
    /// some (the core's <c>has_uncertain</c>).</summary>
    public void ShowUncertain(bool shown, bool enabled)
    {
        UncertainRule.Visibility = UncertainRow.Visibility = shown ? Visibility.Visible : Visibility.Collapsed;
        UncertainSwitch.IsEnabled = enabled;
    }

    private void ShowUncertainState()
    {
        if (model is null)
        {
            return;
        }
        showing = true;
        try
        {
            UncertainSwitch.IsOn = model.Sheet.UncertainNotes;
        }
        finally
        {
            showing = false;
        }
    }

    private void OnUncertain(object sender, RoutedEventArgs e)
    {
        if (!showing)
        {
            model?.Sheet.SetUncertainNotes(UncertainSwitch.IsOn);
        }
    }

    private void ShowStyle()
    {
        if (model is null)
        {
            return;
        }
        showing = true;
        try
        {
            NotationBox.SelectedIndex = Math.Max(0, Array.IndexOf(Styles, model.Sheet.NotationStyle));
        }
        finally
        {
            showing = false;
        }
    }

    private void OnNotation(object sender, SelectionChangedEventArgs e)
    {
        if (!showing && NotationBox.SelectedIndex >= 0)
        {
            model?.Sheet.SetNotationStyle(Styles[NotationBox.SelectedIndex]);
        }
    }

    private static void Call(Button button, string name)
    {
        AutomationProperties.SetName(button, name);
        ToolTipService.SetToolTip(button, name);
    }

    // Checked, not Click: Narrator toggles a button without clicking it. The core's values are
    // shown again at once; its new state follows with the chosen tempo (or division: the same
    // kind of group).
    private void SetTempo(Correction change)
    {
        if (showing)
        {
            return;
        }
        model?.Correct(change);
        Again();
    }

    // the chosen tempo or division was switched off: one of the three is always on
    private void OnDivisionKept(object sender, RoutedEventArgs e) => OnTempoKept(sender, e);

    private void OnDivisionDetected(object sender, RoutedEventArgs e) => SetTempo(Correction.DividedIn(0));

    private void OnTwo(object sender, RoutedEventArgs e) => SetTempo(Correction.DividedIn(2));

    private void OnThree(object sender, RoutedEventArgs e) => SetTempo(Correction.DividedIn(3));

    private void OnTempoKept(object sender, RoutedEventArgs e)
    {
        if (!showing)
        {
            Again();
        }
    }

    private void Again()
    {
        if (shown is { } controls)
        {
            Show(controls);
        }
    }

    private void OnHalf(object sender, RoutedEventArgs e) => SetTempo(Correction.HalfTempo);

    private void OnNormal(object sender, RoutedEventArgs e) => SetTempo(Correction.NormalTempo);

    private void OnDouble(object sender, RoutedEventArgs e) => SetTempo(Correction.DoubleTempo);

    // steps, counted by the core from its newest values: two quick clicks are two steps
    private void OnMore(object sender, RoutedEventArgs e) => model?.Correct(Correction.BeatsPerBarBy(1));

    private void OnFewer(object sender, RoutedEventArgs e) => model?.Correct(Correction.BeatsPerBarBy(-1));

    private void OnLater(object sender, RoutedEventArgs e) => model?.Correct(Correction.FirstOneBy(1));

    private void OnEarlier(object sender, RoutedEventArgs e) => model?.Correct(Correction.FirstOneBy(-1));

    private void OnSimplify(object sender, RoutedEventArgs e)
    {
        if (!showing)
        {
            model?.Correct(Correction.Simplify(SimplifySwitch.IsOn));
        }
    }

    private void OnRepeats(object sender, RoutedEventArgs e)
    {
        if (!showing)
        {
            model?.Correct(Correction.Repeats(RepeatsSwitch.IsOn));
        }
    }

    private void OnDetected(object sender, RoutedEventArgs e) => model?.Correct(Correction.Detected);
}
