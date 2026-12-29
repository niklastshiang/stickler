using System.Globalization;
using System.Text.Json;

namespace Stickler.Core;

/// <summary>A line or a field the client cannot read: the core and the app disagree.</summary>
public sealed class UnreadableLineException : Exception
{
    public UnreadableLineException() { }

    public UnreadableLineException(string message) : base(message) { }

    public UnreadableLineException(string message, Exception inner) : base(message, inner) { }
}

/// <summary>Reading the protocol's fields from a parsed line, without reflection: a missing or
/// mistyped required field is an <see cref="UnreadableLineException"/>.</summary>
internal static class Json
{
    public static JsonElement Field(JsonElement obj, string name) =>
        obj.ValueKind == JsonValueKind.Object && obj.TryGetProperty(name, out var value)
            ? value
            : throw new UnreadableLineException($"no field \"{name}\"");

    public static bool Has(JsonElement obj, string name) =>
        obj.ValueKind == JsonValueKind.Object
        && obj.TryGetProperty(name, out var value)
        && value.ValueKind != JsonValueKind.Null;

    public static string Str(JsonElement obj, string name) =>
        Field(obj, name) is { ValueKind: JsonValueKind.String } value
            ? value.GetString()!
            : throw new UnreadableLineException($"\"{name}\" is not text");

    /// <summary>A field that is always sent but can be <c>null</c>: a missing one is an error.</summary>
    public static string? OptStr(JsonElement obj, string name) =>
        Field(obj, name).ValueKind == JsonValueKind.Null ? null : Str(obj, name);

    public static T? Opt<T>(JsonElement obj, string name, Func<JsonElement, T> read) where T : class =>
        Field(obj, name) is { ValueKind: not JsonValueKind.Null } value ? read(value) : null;

    public static bool Bool(JsonElement obj, string name) =>
        Field(obj, name).ValueKind switch
        {
            JsonValueKind.True => true,
            JsonValueKind.False => false,
            _ => throw new UnreadableLineException($"\"{name}\" is not true or false"),
        };

    public static int Int(JsonElement obj, string name) =>
        Field(obj, name) is { ValueKind: JsonValueKind.Number } value && value.TryGetInt32(out var number)
            ? number
            : throw new UnreadableLineException($"\"{name}\" is not a whole number");

    /// <summary>A release number: a JSON number, or text when it has a minor part (as a number
    /// 22.10 would be 22.1).</summary>
    public static string Release(JsonElement obj, string name) =>
        Field(obj, name) is { ValueKind: JsonValueKind.String } text
            ? text.GetString()!
            : Int(obj, name).ToString(CultureInfo.InvariantCulture);

    public static int? OptInt(JsonElement obj, string name) =>
        Field(obj, name).ValueKind == JsonValueKind.Null ? null : Int(obj, name);

    public static long Long(JsonElement obj, string name) =>
        Field(obj, name) is { ValueKind: JsonValueKind.Number } value && value.TryGetInt64(out var number)
            ? number
            : throw new UnreadableLineException($"\"{name}\" is not a whole number");

    public static double Double(JsonElement obj, string name) =>
        Field(obj, name) is { ValueKind: JsonValueKind.Number } value
            ? value.GetDouble()
            : throw new UnreadableLineException($"\"{name}\" is not a number");

    public static double? OptDouble(JsonElement obj, string name) =>
        Field(obj, name).ValueKind == JsonValueKind.Null ? null : Double(obj, name);

    public static IReadOnlyList<T> List<T>(JsonElement obj, string name, Func<JsonElement, T> read) =>
        Field(obj, name) is { ValueKind: JsonValueKind.Array } array
            ? array.EnumerateArray().Select(read).ToList()
            : throw new UnreadableLineException($"\"{name}\" is not a list");

    public static JsonElement Parse(string line)
    {
        try
        {
            using var document = JsonDocument.Parse(line);
            return document.RootElement.Clone();
        }
        catch (JsonException error)
        {
            throw new UnreadableLineException("not JSON", error);
        }
    }

    public static string Number(double value) => value.ToString("R", CultureInfo.InvariantCulture);
}
