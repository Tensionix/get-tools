using System;
using System.Collections.Generic;
using Avalonia;
using Avalonia.Controls;
using Avalonia.Controls.Primitives;
using Avalonia.Media;
using Avalonia.Media.Imaging;
using Avalonia.Platform;

namespace AudionGetTools.Views;

internal static class Hairline
{
    static readonly Dictionary<string, Bitmap> Masks = new();

    public static Border Icon(string name, ToggleButton? selected = null)
    {
        var icon = new Border { Width = 20, Height = 20, IsHitTestVisible = false };
        icon.Bind(Border.BackgroundProperty, icon.GetResourceObservable("TextMain"));
        void Paint()
        {
            var key = selected?.IsChecked == true ? name + "-solid" : name;
            if (!Masks.TryGetValue(key, out var glyph))
            {
                using var stream = AssetLoader.Open(new Uri($"avares://AudionGetTools/Assets/Hairline/{key}.png"));
                glyph = new Bitmap(stream);
                Masks[key] = glyph;
            }
            icon.OpacityMask = new ImageBrush(glyph) { Stretch = Stretch.Uniform };
        }
        if (selected is not null) selected.IsCheckedChanged += (_, _) => Paint();
        Paint();
        return icon;
    }
}
