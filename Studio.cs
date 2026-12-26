using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Markup;
using System.Windows.Media;
using Rectangle = System.Windows.Shapes.Rectangle;
using System.Windows.Threading;
using Microsoft.Win32;

[assembly: AssemblyTitle("Alam Voice Studio")]
[assembly: AssemblyProduct("Alam Voice Studio")]
[assembly: AssemblyVersion("2.1.0.0")]

sealed class Studio
{
    const string ExampleScript = "Aaj hum ek nayi kahani shuru karte hain. Ab kahani mein ek naya mod aata hai.";
    static readonly string AppPath = AppDomain.CurrentDomain.BaseDirectory;
    static readonly string DataPath = Path.Combine(AppPath, "data");
    static readonly string RenderPath = Path.Combine(DataPath, "renders");
    static readonly string SamplePath = Path.Combine(AppPath, "Alam voice sample.wav");
    static readonly string ReferencePath = Path.Combine(DataPath, "voice", "reference.wav");
    static readonly Brush Ink = new SolidColorBrush(Color.FromRgb(223, 240, 213));
    static readonly Brush ErrorInk = new SolidColorBrush(Color.FromRgb(255, 178, 158));
    static readonly Brush WaveInk = new SolidColorBrush(Color.FromRgb(116, 153, 95));
    static readonly Brush WavePlayed = new SolidColorBrush(Color.FromRgb(207, 248, 161));

    readonly Window window;
    readonly JavaScriptSerializer json = new JavaScriptSerializer();
    readonly MediaPlayer player = new MediaPlayer();
    readonly DispatcherTimer timer = new DispatcherTimer();
    readonly TextBox script;
    readonly ComboBox language;
    readonly ComboBox history;
    readonly Button playOutput;
    readonly Button playReference;
    readonly Canvas waveform;
    readonly Stopwatch elapsed = new Stopwatch();
    string source;
    string approved;
    string takePath;
    string takeTitle;
    string stage;
    double takeSeconds;
    double[] peaks = new double[0];
    bool playing;
    bool busy;
    bool cancelled;
    Process running;

    [STAThread]
    static void Main()
    {
        try
        {
            var application = new Application();
            using (var markup = Assembly.GetExecutingAssembly().GetManifestResourceStream("Studio.xaml"))
            {
                var studio = new Studio((Window)XamlReader.Load(markup));
                application.Run(studio.window);
            }
        }
        catch (Exception error)
        {
            MessageBox.Show(error.Message, "Alam Voice Studio", MessageBoxButton.OK, MessageBoxImage.Error);
        }
    }

    Studio(Window view)
    {
        window = view;
        window.Height = Math.Min(window.Height, SystemParameters.WorkArea.Height);
        window.Width = Math.Min(window.Width, SystemParameters.WorkArea.Width);
        script = Control<TextBox>("Script");
        language = Control<ComboBox>("Language");
        history = Control<ComboBox>("History");
        waveform = Control<Canvas>("Waveform");
        playOutput = Control<Button>("PlayOutput");
        playReference = Control<Button>("PlayReference");
        Directory.CreateDirectory(RenderPath);
        var draft = Path.Combine(DataPath, "draft.txt");
        if (File.Exists(draft))
        {
            var saved = File.ReadAllText(draft);
            script.Text = saved.Substring(0, Math.Min(saved.Length, script.MaxLength));
        }
        script.TextChanged += delegate { InvalidateReview(); };
        language.SelectionChanged += delegate { InvalidateReview(); };
        Control<Button>("Example").Click += delegate
        {
            if (script.Text.Trim().Length != 0 && MessageBox.Show(window, "Replace this draft with the example?",
                "Use example", MessageBoxButton.YesNo, MessageBoxImage.Question) != MessageBoxResult.Yes) return;
            language.SelectedIndex = 0;
            script.Text = ExampleScript;
            script.Focus();
        };
        Control<Button>("Pronounce").Click += async delegate { await Review(); };
        Control<Button>("Preview").Click += async delegate { await Generate(true); };
        Control<Button>("Generate").Click += async delegate { await Generate(false); };
        Control<Button>("Cancel").Click += delegate { CancelWorker(); };
        Control<Button>("Save").Click += delegate { Save(); };
        playReference.Click += delegate { TogglePlayback(ReferencePath); };
        playOutput.Click += delegate { TogglePlayback(takePath); };
        history.SelectionChanged += delegate
        {
            var item = history.SelectedItem as Take;
            if (item != null) LoadTake(item.Title, item.Path);
        };
        waveform.SizeChanged += delegate { DrawWaveform(); };
        waveform.MouseLeftButtonUp += delegate(object sender, System.Windows.Input.MouseButtonEventArgs args)
        {
            if (source != takePath || takeSeconds <= 0 || !player.NaturalDuration.HasTimeSpan) return;
            double position = args.GetPosition(waveform).X / waveform.ActualWidth;
            player.Position = TimeSpan.FromSeconds(takeSeconds * Math.Min(1, Math.Max(0, position)));
            DrawWaveform();
        };
        player.MediaEnded += delegate
        {
            player.Stop();
            playing = false;
            UpdatePlayer();
        };
        player.MediaFailed += delegate
        {
            playing = false;
            source = null;
            UpdatePlayer();
            Notify("Playback failed. Save the WAV to open it in your audio editor.", true);
        };
        timer.Interval = TimeSpan.FromMilliseconds(200);
        timer.Tick += delegate
        {
            if (playing) UpdatePlayer();
            if (busy && elapsed.IsRunning) WriteStage();
        };
        timer.Start();
        window.Closing += delegate
        {
            CancelWorker();
            player.Close();
            timer.Stop();
            try { File.WriteAllText(draft, script.Text, new UTF8Encoding(false)); }
            catch (IOException) {}
            catch (UnauthorizedAccessException) {}
        };
        RefreshHistory(null);
        UpdateEditor();
    }

    T Control<T>(string name) where T : class { return (T)window.FindName(name); }

    string Choice(string name)
    {
        return (string)((ComboBoxItem)Control<ComboBox>(name).SelectedItem).Tag;
    }

    void InvalidateReview()
    {
        approved = null;
        UpdateEditor();
    }

    void UpdateEditor()
    {
        int words = Regex.Matches(script.Text, @"\S+").Count;
        Control<TextBlock>("WordCount").Text = words.ToString("N0") + (words == 1 ? " word" : " words");
        Control<Button>("Pronounce").Content = approved == null ? "Review pronunciation" : "Pronunciation saved";
        Control<Button>("Pronounce").IsEnabled = Control<Button>("Preview").IsEnabled =
            Control<Button>("Generate").IsEnabled = !busy && words != 0;
    }

    Dictionary<string, object> Request(string action, string text)
    {
        return new Dictionary<string, object> { { "action", action }, { "text", text }, { "mode", Choice("Language") } };
    }

    async Task Review()
    {
        SetBusy(true);
        string draft = script.Text;
        string mode = Choice("Language");
        try
        {
            var answer = await Run(Request("pronounce", draft), null);
            if (draft != script.Text || mode != Choice("Language")) return;
            var dialog = new Window
            {
                Owner = window, Title = "Review pronunciation", Width = 645, Height = 365,
                MinWidth = 480, MinHeight = 295, WindowStartupLocation = WindowStartupLocation.CenterOwner,
                Background = window.Background, Foreground = window.Foreground, FontFamily = window.FontFamily
            };
            var panel = new DockPanel { Margin = new Thickness(19) };
            var label = new TextBlock
            {
                Text = "Edit how names and words should sound.", Foreground = Ink,
                Margin = new Thickness(0, 0, 0, 10)
            };
            DockPanel.SetDock(label, Dock.Top);
            panel.Children.Add(label);
            var buttons = new StackPanel
            {
                Orientation = Orientation.Horizontal, HorizontalAlignment = HorizontalAlignment.Right,
                Margin = new Thickness(0, 12, 0, 0)
            };
            DockPanel.SetDock(buttons, Dock.Bottom);
            var close = new Button { Content = "Cancel", IsCancel = true, Padding = new Thickness(11, 7, 11, 7) };
            var apply = new Button
            {
                Content = "Use pronunciation", IsDefault = true, Padding = close.Padding,
                Margin = new Thickness(8, 0, 0, 0)
            };
            buttons.Children.Add(close);
            buttons.Children.Add(apply);
            panel.Children.Add(buttons);
            var edit = new TextBox { Style = script.Style, Text = approved ?? (string)answer["text"], MaxLength = 24000 };
            panel.Children.Add(edit);
            apply.Click += delegate { if (edit.Text.Trim().Length != 0) dialog.DialogResult = true; };
            dialog.Content = panel;
            dialog.Loaded += delegate { edit.Focus(); };
            if (dialog.ShowDialog() == true) approved = edit.Text.Trim();
        }
        catch (Exception error) { Notify(error.Message, true); }
        finally { SetBusy(false); }
    }

    async Task Generate(bool preview)
    {
        if (busy) return;
        string id = Guid.NewGuid().ToString("N");
        var request = Request("render", approved ?? script.Text);
        request["id"] = id;
        request["reviewed"] = approved != null;
        request["preview"] = preview;
        request["style"] = Choice("Delivery");
        request["pacing"] = Choice("Pacing");
        request["quality"] = Choice("Quality");
        cancelled = false;
        Notify("", false);
        SetBusy(true);
        Control<StackPanel>("WorkPanel").Visibility = Visibility.Visible;
        Control<Button>("Cancel").IsEnabled = true;
        Control<ProgressBar>("Progress").Value = 0;
        elapsed.Restart();
        stage = "Preparing render";
        WriteStage();
        try
        {
            await Run(request, UpdateWork);
            if (cancelled) return;
            RefreshHistory(id);
            Notify("WAV ready · " + FormatTime(takeSeconds) + " · Generated in " + FormatTime(elapsed.Elapsed.TotalSeconds), false);
        }
        catch (Exception error)
        {
            Notify(cancelled ? "Render cancelled." : error.Message, !cancelled);
        }
        finally
        {
            elapsed.Stop();
            Control<StackPanel>("WorkPanel").Visibility = Visibility.Collapsed;
            SetBusy(false);
            if (!File.Exists(Path.Combine(RenderPath, id + ".json")))
            {
                DeleteTemporary(id + ".partial");
                DeleteTemporary(id + ".pending");
                DeleteTemporary(id + ".wav");
            }
        }
    }

    void DeleteTemporary(string name)
    {
        try { File.Delete(Path.Combine(RenderPath, name)); }
        catch (IOException) {}
        catch (UnauthorizedAccessException) {}
    }

    void SetBusy(bool value)
    {
        busy = value;
        UpdateEditor();
    }

    void UpdateWork(Dictionary<string, object> message)
    {
        if (cancelled || !message.ContainsKey("stage")) return;
        stage = (string)message["stage"];
        if (message.ContainsKey("part") && message.ContainsKey("total"))
            stage += " · " + message["part"] + "/" + message["total"];
        if (message.ContainsKey("progress")) Control<ProgressBar>("Progress").Value = Convert.ToDouble(message["progress"], CultureInfo.InvariantCulture);
        WriteStage();
    }

    void WriteStage() { Control<TextBlock>("Stage").Text = stage + " · " + FormatTime(elapsed.Elapsed.TotalSeconds); }

    void CancelWorker()
    {
        var job = running;
        if (job == null) return;
        cancelled = true;
        stage = "Cancelling";
        Control<Button>("Cancel").IsEnabled = false;
        try { if (!job.HasExited) job.Kill(); }
        catch (InvalidOperationException) {}
        catch (System.ComponentModel.Win32Exception) {}
    }

    async Task<Dictionary<string, object>> Run(Dictionary<string, object> request, Action<Dictionary<string, object>> progress)
    {
        string payload = Regex.Replace(json.Serialize(request), @"[^\x00-\x7F]",
            match => "\\u" + ((int)match.Value[0]).ToString("x4", CultureInfo.InvariantCulture));
        var start = new ProcessStartInfo
        {
            FileName = Path.Combine(AppPath, ".venv", "Scripts", "python.exe"),
            Arguments = "-u \"" + Path.Combine(AppPath, "desktop_worker.py") + "\"",
            WorkingDirectory = AppPath, UseShellExecute = false, CreateNoWindow = true,
            RedirectStandardInput = true, RedirectStandardOutput = true, RedirectStandardError = true,
            StandardOutputEncoding = Encoding.UTF8, StandardErrorEncoding = Encoding.UTF8
        };
        start.EnvironmentVariables["PYTHONUTF8"] = "1";
        using (var job = new Process { StartInfo = start })
        {
            Dictionary<string, object> last = null;
            var errors = new StringBuilder();
            job.OutputDataReceived += delegate(object sender, DataReceivedEventArgs args)
            {
                if (args.Data == null) return;
                try
                {
                    var fields = new JavaScriptSerializer().Deserialize<Dictionary<string, object>>(args.Data);
                    if (fields == null) return;
                    if (fields.ContainsKey("error") || fields.ContainsKey("result") || fields.ContainsKey("text")) last = fields;
                    if (progress != null && fields.ContainsKey("stage"))
                        window.Dispatcher.BeginInvoke(new Action(() => progress(fields)));
                }
                catch (ArgumentException) {}
            };
            job.ErrorDataReceived += delegate(object sender, DataReceivedEventArgs args)
            {
                if (args.Data != null && errors.Length < 4000) errors.AppendLine(args.Data);
            };
            running = job;
            try
            {
                job.Start();
                job.BeginOutputReadLine();
                job.BeginErrorReadLine();
                job.StandardInput.WriteLine(payload);
                job.StandardInput.Close();
                await Task.Run(() => job.WaitForExit());
                if (last != null && last.ContainsKey("error")) throw new InvalidOperationException((string)last["error"]);
                if (job.ExitCode != 0 || last == null)
                {
                    var detail = errors.ToString().Trim().Split('\n').LastOrDefault();
                    throw new InvalidOperationException(String.IsNullOrWhiteSpace(detail) ?
                        "The audio engine stopped before the operation finished." : detail);
                }
                return last;
            }
            finally { running = null; }
        }
    }

    void Notify(string message, bool error)
    {
        var block = Control<TextBlock>("Message");
        block.Text = message;
        block.Foreground = error ? ErrorInk : Ink;
        block.Visibility = String.IsNullOrEmpty(message) ? Visibility.Collapsed : Visibility.Visible;
    }

    sealed class Take
    {
        public string Id, Title, Path;
        public double Seconds;
        public override string ToString() { return Title + " · " + FormatTime(Seconds); }
    }

    void RefreshHistory(string selected)
    {
        var list = new List<Take>();
        if (File.Exists(SamplePath)) list.Add(new Take { Id = "sample", Title = "Alam voice sample", Path = SamplePath, Seconds = 9.487 });
        foreach (var file in new DirectoryInfo(RenderPath).GetFiles("*.json").OrderByDescending(item => item.LastWriteTimeUtc))
        {
            string id = Path.GetFileNameWithoutExtension(file.Name);
            string wav = Path.Combine(RenderPath, id + ".wav");
            if (!Regex.IsMatch(id, "^[0-9a-f]{32}$") || !File.Exists(wav)) continue;
            try
            {
                var data = json.Deserialize<Dictionary<string, object>>(File.ReadAllText(file.FullName));
                list.Add(new Take { Id = id, Title = (string)data["title"], Path = wav, Seconds = Convert.ToDouble(data["seconds"], CultureInfo.InvariantCulture) });
            }
            catch (ArgumentException) {}
            catch (KeyNotFoundException) {}
            catch (IOException) {}
        }
        history.ItemsSource = list;
        history.SelectedItem = list.FirstOrDefault(take => take.Id == selected) ?? list.FirstOrDefault();
    }

    void LoadTake(string title, string path)
    {
        if (source == takePath && playing)
        {
            player.Stop();
            playing = false;
        }
        if (source == takePath) source = null;
        takeTitle = title;
        takePath = path;
        Control<TextBlock>("TakeTitle").Text = title;
        peaks = ReadPeaks(path, out takeSeconds);
        UpdatePlayer();
    }

    void TogglePlayback(string path)
    {
        if (String.IsNullOrEmpty(path) || !File.Exists(path)) return;
        if (playing && source == path)
        {
            player.Pause();
            playing = false;
        }
        else
        {
            if (source != path)
            {
                player.Open(new Uri(path));
                source = path;
            }
            player.Play();
            playing = true;
        }
        UpdatePlayer();
    }

    static string FormatTime(double seconds)
    {
        int count = (int)Math.Round(Math.Max(0, seconds));
        return (count / 60).ToString() + ":" + (count % 60).ToString("00");
    }

    void UpdatePlayer()
    {
        playReference.Content = playing && source == ReferencePath ? "Pause reference" : "Play reference";
        playOutput.Content = playing && source == takePath ? "Pause output" : "Play output";
        double position = source == takePath && player.Position.TotalSeconds > 0 ? player.Position.TotalSeconds : takeSeconds;
        Control<TextBlock>("AudioTime").Text = FormatTime(position);
        DrawWaveform();
    }

    void DrawWaveform()
    {
        double width = waveform.ActualWidth;
        if (width < 1 || peaks.Length == 0) return;
        waveform.Children.Clear();
        double active = source == takePath && takeSeconds > 0 ? player.Position.TotalSeconds / takeSeconds : 0;
        double step = width / peaks.Length;
        for (int index = 0; index < peaks.Length; ++index)
        {
            var bar = new Rectangle
            {
                Width = Math.Max(1, step * .56), Height = Math.Max(2, peaks[index] * 35),
                RadiusX = .7, RadiusY = .7, Fill = index < active * peaks.Length ? WavePlayed : WaveInk,
                IsHitTestVisible = false
            };
            Canvas.SetLeft(bar, step * index);
            Canvas.SetTop(bar, (38 - bar.Height) / 2);
            waveform.Children.Add(bar);
        }
    }

    static double[] ReadPeaks(string path, out double seconds)
    {
        const int columns = 75;
        var result = new double[columns];
        seconds = 0;
        try
        {
            using (var file = File.OpenRead(path))
            using (var reader = new BinaryReader(file))
            {
                // The engine and the packaged sample use the same mono PCM WAV header.
                file.Position = 24;
                int rate = reader.ReadInt32();
                file.Position = 40;
                long frames = Math.Min(reader.ReadUInt32(), file.Length - 44) / 2;
                if (rate <= 0 || frames < columns) return result;
                seconds = (double)frames / rate;
                for (int index = 0; index < columns; ++index)
                {
                    long start = frames * index / columns;
                    long end = frames * (index + 1) / columns;
                    int peak = 0;
                    for (long frame = start; frame < end; frame += Math.Max(1, (end - start) / 110))
                    {
                        file.Position = 44 + frame * 2;
                        peak = Math.Max(peak, Math.Abs((int)reader.ReadInt16()));
                    }
                    result[index] = Math.Sqrt(peak / 32768d);
                }
            }
        }
        catch (IOException) {}
        return result;
    }

    void Save()
    {
        if (String.IsNullOrEmpty(takePath) || !File.Exists(takePath)) return;
        var dialog = new SaveFileDialog
        {
            Title = "Save voiceover", FileName = takeTitle + ".wav", Filter = "WAV audio (*.wav)|*.wav",
            DefaultExt = ".wav", AddExtension = true, OverwritePrompt = true
        };
        if (dialog.ShowDialog(window) != true) return;
        if (String.Equals(Path.GetFullPath(dialog.FileName), takePath, StringComparison.OrdinalIgnoreCase)) return;
        try
        {
            File.Copy(takePath, dialog.FileName, true);
            Notify("Saved " + Path.GetFileName(dialog.FileName), false);
        }
        catch (IOException error) { Notify(error.Message, true); }
        catch (UnauthorizedAccessException error) { Notify(error.Message, true); }
    }
}
