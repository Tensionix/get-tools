using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.Json;
using System.Threading.Tasks;
using AudionGetTools.Core;

namespace AudionGetTools;

public partial class MainWindow
{
    Dictionary<string, Door.PackageState> _packageInventory = new(StringComparer.OrdinalIgnoreCase);
    DateTime _packageChecked;
    bool _readingPackages, _loadedPackageCache, _readPackagesAgain;
    Values? _packageRunValues;

    async Task ReadPackageInventory(bool force = false)
    {
        if (_readingPackages)
        {
            _readPackagesAgain |= force;
            return;
        }
        var cache = Path.Combine(Paths.Runtime, "package-inventory.json");
        if (!_loadedPackageCache)
        {
            _loadedPackageCache = true;
            try
            {
                if (JsonSerializer.Deserialize<Door.PackageState[]>(File.ReadAllText(cache)) is { } saved)
                {
                    _packageInventory = IndexPackages(saved);
                    _packageChecked = File.GetLastWriteTimeUtc(cache);
                }
            }
            catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or JsonException) { }
        }
        if (!force && DateTime.UtcNow - _packageChecked < TimeSpan.FromMinutes(2)) return;
        _readingPackages = true;
        try
        {
            if (await Door.Packages() is not { } found) return;
            _packageChecked = DateTime.UtcNow;
            _packageInventory = IndexPackages(found);
            foreach (var view in _views.Values) view.Stale = true;
            if (_view is not null && _section?.Id == "winget") RebuildSoon();
            try
            {
                Directory.CreateDirectory(Paths.Runtime);
                var temporary = cache + ".tmp";
                File.WriteAllText(temporary, JsonSerializer.Serialize(found));
                File.Move(temporary, cache, overwrite: true);
            }
            catch (Exception ex) when (ex is IOException or UnauthorizedAccessException) { }
        }
        finally
        {
            _readingPackages = false;
            if (_readPackagesAgain) { _readPackagesAgain = false; _ = ReadPackageInventory(force: true); }
        }
    }

    static Dictionary<string, Door.PackageState> IndexPackages(IEnumerable<Door.PackageState> packages) => packages
        .GroupBy(package => package.Id, StringComparer.OrdinalIgnoreCase)
        .ToDictionary(group => group.Key, group => group.First(), StringComparer.OrdinalIgnoreCase);

    void TakePackageResults()
    {
        var selection = _packageRunValues;
        _packageRunValues = null;
        try
        {
            using var result = JsonDocument.Parse(File.ReadAllText(Door.ResultFile));
            if (!result.RootElement.TryGetProperty("data", out var data)
                || !data.TryGetProperty("action", out var action) || action.GetString() is not ("install" or "update" or "uninstall")) return;
            if (action.GetString() != "uninstall" && data.TryGetProperty("results", out var rows) && selection is not null)
            {
                var complete = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
                foreach (var row in rows.EnumerateArray())
                    if (row.GetProperty("status").GetString() is "installed" or "updated" or "already_installed"
                        && row.GetProperty("package").GetString() is { } package) complete.Add(package);
                selection.ClearCompletedPackages(complete);
            }
            _ = ReadPackageInventory(force: true);
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or JsonException or KeyNotFoundException or InvalidOperationException) { }
    }
}
