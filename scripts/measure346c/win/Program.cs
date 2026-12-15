// Task 346c, temporary: every MP3 of a folder read as the Windows app reads a song
// (win/Stickler/Sound.cs, Song()): Media Foundation with float output, decoded once to the end
// into DecodedSamples (the file the player then seeks in), here written out as raw floats.
using System.Runtime.InteropServices;
using NAudio.Wave;
using Stickler.Audio;

string input = args[0];
string output = args[1];
Directory.CreateDirectory(output);
Console.WriteLine($"{Environment.OSVersion} .NET {Environment.Version}");

foreach (string path in Directory.GetFiles(input, "*.mp3").Order(StringComparer.Ordinal))
{
    string name = Path.GetFileNameWithoutExtension(path);
    try
    {
        using MediaFoundationReader reader = new(path, new MediaFoundationReader.MediaFoundationReaderSettings
        {
            RequestFloatOutput = true,
        });
        using DecodedSamples samples = DecodedSamples.Copy(reader.ToSampleProvider(), Path.GetTempPath());
        WaveFormat format = samples.WaveFormat;
        using (FileStream file = File.Create(Path.Combine(output, name + ".f32")))
        {
            float[] buffer = new float[format.SampleRate * format.Channels];
            int count;
            while ((count = samples.Read(buffer)) > 0)
            {
                file.Write(MemoryMarshal.AsBytes(buffer.AsSpan(0, count)));
            }
        }

        File.WriteAllText(Path.Combine(output, name + ".txt"), $"{format.SampleRate} {format.Channels}\n");
        Console.WriteLine($"{name}: {samples.Frames} frames at {format.SampleRate} Hz, {format.Channels} ch; reader.Length {reader.Length} bytes, {reader.TotalTime}");
    }
    catch (Exception e)
    {
        Console.WriteLine($"{name}: FAILED {e.GetType().Name}: {e.Message}");
    }
}
