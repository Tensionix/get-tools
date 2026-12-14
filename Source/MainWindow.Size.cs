using System;
using Avalonia;
using Avalonia.Controls;
using Avalonia.Platform;
using Avalonia.Threading;

namespace AudionGetTools;

public partial class MainWindow
{
    internal static readonly Size StartSize = new(1280, 720);
    internal static readonly Size WorkSize = new(1600, 900);

    // Avalonia measures the client in DIPs. WorkingArea already excludes the Windows taskbar.
    internal static Size AvailableSize(PixelSize work, double scale, Size frame) => new(
        Math.Max(1, Math.Floor(work.Width / scale - frame.Width - 16)),
        Math.Max(1, Math.Floor(work.Height / scale - frame.Height - 16)));

    internal static Size FitSize(Size requested, Size available) => new(
        Math.Min(available.Width, Math.Max(StartSize.Width, requested.Width)),
        Math.Min(available.Height, Math.Max(StartSize.Height, requested.Height)));

    void InitWindowSize()
    {
        FitWindow(StartSize, beforeShow: true);
        Opened += (_, _) => FitWindow(StartSize);
        ScalingChanged += ScreenChanged;
        Screens.Changed += ScreenChanged;
        Closed += (_, _) => Screens.Changed -= ScreenChanged;
    }

    void ScreenChanged(object? sender, EventArgs args) =>
        Dispatcher.UIThread.Post(() => { if (IsVisible) FitWindow(); }, DispatcherPriority.Background);

    void ChooseSize(Size requested)
    {
        if (WindowState == WindowState.Normal) FitWindow(requested);
        else
        {
            WindowState = WindowState.Normal;
            Dispatcher.UIThread.Post(() => FitWindow(requested), DispatcherPriority.Background);
        }
    }

    void FitWindow(Size? requested = null, bool beforeShow = false)
    {
        var screen = beforeShow ? Screens.Primary : Screens.ScreenFromWindow(this) ?? Screens.Primary;
        if (screen is not { Scaling: > 0 }) return;
        var area = screen.WorkingArea;
        var frame = !beforeShow && FrameSize is { } outer
            ? new Size(Math.Max(0, outer.Width - ClientSize.Width), Math.Max(0, outer.Height - ClientSize.Height))
            : new Size(16, 40);
        var available = AvailableSize(area.Size, screen.Scaling, frame);
        var minimum = FitSize(StartSize, available);
        var current = new Size(Width, Height);
        MinWidth = minimum.Width;
        MinHeight = minimum.Height;
        if (WindowState != WindowState.Normal) return;
        var size = FitSize(requested ?? current, available);
        Width = size.Width;
        Height = size.Height;
        if (beforeShow || (requested is null && size == current)) return;
#if DEBUG
        if (Program.ShotFolder.Length > 0 && Environment.GetEnvironmentVariable("AUDION_SHOT_ON_SCREEN") != "1") return;
#endif
        Position = new PixelPoint(
            area.X + (int)Math.Max(0, (area.Width - (Width + frame.Width) * screen.Scaling) / 2),
            area.Y + (int)Math.Max(0, (area.Height - (Height + frame.Height) * screen.Scaling) / 2));
    }
}
