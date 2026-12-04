using System;
using System.Collections.Generic;
using System.Xml.Linq;
using Avalonia.Controls;
using Avalonia.Layout;
using Avalonia.Media;
using Avalonia.Platform;

namespace AudionGetTools;

public static partial class Icons
{
    static readonly Dictionary<string, Geometry> BrandGeometry = new(StringComparer.Ordinal);

    public static Control? Brand(string name, double size = 16)
    {
        const string prefix = "brand-";
        if (!name.StartsWith(prefix, StringComparison.Ordinal)) return null;
        if (!BrandGeometry.TryGetValue(name, out var geometry))
        {
            var uri = new Uri($"avares://AudionGetTools/Assets/Brands/{name[prefix.Length..]}.svg");
            if (!AssetLoader.Exists(uri)) return null;
            using var stream = AssetLoader.Open(uri);
            XNamespace svg = "http://www.w3.org/2000/svg";
            if (XDocument.Load(stream).Root?.Element(svg + "path")?.Attribute("d") is not { } path) return null;
            BrandGeometry[name] = geometry = Geometry.Parse("F1 " + path.Value);
        }
        var mark = new Avalonia.Controls.Shapes.Path { Data = geometry, IsHitTestVisible = false };
        mark.Bind(Avalonia.Controls.Shapes.Shape.FillProperty, new Avalonia.Data.Binding("Foreground")
        {
            RelativeSource = new Avalonia.Data.RelativeSource(Avalonia.Data.RelativeSourceMode.FindAncestor)
            {
                AncestorType = typeof(Avalonia.Controls.Presenters.ContentPresenter),
            },
            FallbackValue = Brushes.Gray,
        });
        var canvas = new Canvas { Width = 24, Height = 24, Children = { mark } };
        return new Viewbox { Width = size, Height = size, Child = canvas, VerticalAlignment = VerticalAlignment.Center, IsHitTestVisible = false };
    }
}
