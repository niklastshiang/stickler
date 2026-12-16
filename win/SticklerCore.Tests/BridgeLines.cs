using System.Text.Json;
using System.Text.Json.Nodes;
using System.Text.RegularExpressions;

namespace Stickler.Core.Tests;

/// <summary>The complete lines of <c>docs/bridge.md</c>, the one place where a test gets one: its
/// examples, which the Python doc test keeps equal to what the core sends. A test writes only the
/// fields it is about and <see cref="Complete"/> or <see cref="Reply"/> puts them over the example
/// of the same kind, event or command, since the client reads a line without a field as unreadable.</summary>
internal static partial class BridgeLines
{
    private static readonly string Document =
        File.ReadAllText(Path.Combine(Repo.Root, "docs", "bridge.md")).Replace("\r\n", "\n", StringComparison.Ordinal);

    private static readonly Lazy<IReadOnlyList<(string Section, string Heading, string[] Lines)>> Examples = new(Read);

    /// <summary>The example blocks under each <c>##</c> section: (section, heading, the block's lines).</summary>
    public static IReadOnlyList<(string Section, string Heading, string[] Lines)> Blocks() => Examples.Value;

    /// <summary>The example lines of a section's block <paramref name="heading"/>.</summary>
    public static string[] Lines(string section, string heading) =>
        Blocks().Single(b => b.Section == section && b.Heading == heading).Lines;

    /// <summary>Every event example.</summary>
    public static IEnumerable<string> EventLines() => Blocks().Where(b => b.Section == "Events").SelectMany(b => b.Lines);

    /// <summary>The line the test wrote (a state, or an event) with its fields over the document's
    /// example of its kind or name; a kind or an event the document does not know (a newer core's) is left as it is.</summary>
    public static string Complete(string line)
    {
        try
        {
            return (JsonNode.Parse(line) is JsonObject own ? Complete(own) : null)?.ToJsonString() ?? line;
        }
        catch (JsonException)
        {
            return line; // not JSON: for a test of a line that cannot be read
        }
    }

    private static JsonObject? Complete(JsonObject own)
    {
        if (own["kind"] is JsonValue kind)
        {
            return Over(Blocks().FirstOrDefault(b => b.Section == "States" && b.Heading == kind.GetValue<string>()).Lines?[0], own);
        }
        if (own["event"] is JsonValue name)
        {
            var full = Over(Blocks().Where(b => b.Section == "Events").SelectMany(b => b.Lines)
                .FirstOrDefault(l => JsonNode.Parse(l)!["event"]!.GetValue<string>() == name.GetValue<string>()), own);
            if (full is not null && own["state"] is JsonObject state)
            {
                full["state"] = Complete(state) ?? state.DeepClone();
            }
            return full;
        }
        return null;
    }

    /// <summary>The fields after <c>"id": 1, </c> of a reply to <paramref name="command"/> (as a test
    /// answers it) over the document's reply to it; a refusal, a bare <c>ok</c> and a command the
    /// document does not show stay as they are.</summary>
    public static string Reply(string command, string fields)
    {
        var block = Blocks().FirstOrDefault(b => b.Section == "Commands" && b.Heading == command.Replace(" as_is", "", StringComparison.Ordinal));
        if (block.Lines is null || fields.Contains("\"ok\": false", StringComparison.Ordinal) || fields == "\"ok\": true")
        {
            return $"{{\"id\": 1, {fields}}}";
        }
        return Over(block.Lines[1], JsonNode.Parse($"{{{fields}}}")!.AsObject())!.ToJsonString();
    }

    /// <summary>The line without one field; <paramref name="path"/> is dotted, `state.empty` for the
    /// field of a state inside its event.</summary>
    public static string Without(string line, string path)
    {
        var root = JsonNode.Parse(line)!.AsObject();
        var parts = path.Split('.');
        var holder = root;
        foreach (var step in parts[..^1])
        {
            holder = holder[step]!.AsObject();
        }
        if (!holder.Remove(parts[^1]))
        {
            throw new InvalidOperationException($"{path} is not in {line}");
        }
        return root.ToJsonString();
    }

    private static JsonObject? Over(string? example, JsonObject own)
    {
        if (example is null)
        {
            return null;
        }
        var full = JsonNode.Parse(example)!.AsObject();
        Merge(full, own);
        return full;
    }

    /// <summary>The test's fields over the example's, an object inside an object field by field.</summary>
    private static void Merge(JsonObject full, JsonObject own)
    {
        foreach (var (key, value) in own)
        {
            if (value is JsonObject inner && full[key] is JsonObject shown)
            {
                Merge(shown, inner);
            }
            else
            {
                full[key] = value?.DeepClone();
            }
        }
    }

    private static List<(string Section, string Heading, string[] Lines)> Read()
    {
        var blocks = new List<(string, string, string[])>();
        var section = "";
        var heading = "";
        foreach (Match match in Parts().Matches(Document))
        {
            if (match.Groups["section"].Success)
            {
                section = match.Groups["section"].Value.Trim();
            }
            else if (match.Groups["heading"].Success)
            {
                heading = match.Groups["heading"].Value.Trim().Trim('`');
            }
            else
            {
                blocks.Add((section, heading, match.Groups["json"].Value.Split('\n', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries)));
            }
        }
        return blocks;
    }

    [GeneratedRegex(@"^## (?<section>[^\n]+)$|^### (?<heading>[^\n]+)$|```json\n(?<json>.*?)```", RegexOptions.Multiline | RegexOptions.Singleline)]
    private static partial Regex Parts();
}
