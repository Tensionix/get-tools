"""Review WinGet IDs and pass selected actions to the Get Tools console."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "runtime" / "python.exe"
CLI = ROOT / "system_core" / "cli.py"
SCHEMA = "audion-get-tools-plan/v1"
PROVIDERS = ("agent", "openai", "gemini")
DOWNLOAD_ACTIONS = {"download": "package_download", "archive": "package_archive"}

sys.path.insert(0, str(ROOT))
from system_core.services.winget_service import PACKAGE_ID_PATTERN  # noqa: E402


def read_json(path: Path) -> dict:
    with path.open(encoding="utf-8-sig") as stream:
        value = json.load(stream)
    if not isinstance(value, dict):
        raise ValueError(f"Ожидался объект JSON в {path}")
    return value


def write_new(path: Path, content: str) -> None:
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(content)


def dump(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2)


def cli(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [str(RUNTIME), "-B", "-X", "utf8", str(CLI), "--language", "ru", *args],
        cwd=ROOT, stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8", errors="replace",
    )


def invoke(operation: str, values: dict, target: Path | None = None) -> tuple[int, dict]:
    with TemporaryDirectory(prefix="AudionGetTools-") as temp_dir:
        params = Path(temp_dir) / "params.json"
        result = Path(temp_dir) / "result.json"
        write_new(params, dump(values))
        form = ["--operation", operation, "--params", str(params)]
        if target is not None:
            form.extend(["--target", str(target.resolve())])
        gate = cli("gate", *form)
        if gate.returncode:
            return gate.returncode, {"operation": operation, "outcome": "gated", "ok": False}
        state = json.loads(gate.stdout)
        if state["blocked"]:
            return 2, {"operation": operation, "outcome": "gated", "ok": False, "message": state["text"]}
        run = cli("run", *form, "--result", str(result))
        if not result.is_file():
            return run.returncode or 1, {"operation": operation, "outcome": "no_result", "ok": False}
        return run.returncode, read_json(result)


def operation_report(result: dict, name: str) -> tuple[Path, dict]:
    value = result.get("data", {}).get("report", {}).get("json", "")
    path = Path(value).resolve()
    if path.name != name or not path.is_relative_to((ROOT / "report").resolve()):
        raise ValueError(f"Get Tools не вернул ожидаемый отчёт {name}.")
    return path, read_json(path)


def exact_ids(values: object) -> list[str]:
    if not isinstance(values, list):
        raise ValueError("`ids` должен быть списком точных WinGet ID.")
    ids = {}
    for package_id in values:
        if not isinstance(package_id, str) or not PACKAGE_ID_PATTERN.fullmatch(package_id):
            raise ValueError("Нужен точный WinGet ID вида 7zip.7zip.")
        ids.setdefault(package_id.casefold(), package_id)
    return list(ids.values())


def search_exact(package_id: str) -> dict:
    missing = {"id": package_id, "name": package_id, "version": "", "status": "unverified"}
    code, result = invoke("ai_search_winget", {"search_query": package_id, "exact_id_search": True})
    if code or not result.get("ok"):
        return missing
    _, report = operation_report(result, "winget_search.json")
    for row in report["rows"]:
        if row.get("value", "").casefold() == package_id.casefold():
            return {
                "id": row["value"], "name": row.get("name") or package_id,
                "version": row.get("version") or "", "status": "verified",
            }
    return missing


def cloud_packages(request: dict, provider: str, task: str) -> tuple[dict, str]:
    values = {
        "provider": provider,
        "package_request": task,
        "include_installed_scan": request.get("includeInstalled") is True,
        "include_known_packages": request.get("includeCatalog") is True,
    }
    if request.get("model"):
        values[f"{provider}_model_override"] = str(request["model"])
    code, result = invoke("ai_plan_packages", values)
    if code or not result.get("ok"):
        raise ValueError(f"План {provider} не построен ({result.get('outcome', 'failed')}). Проверь статус провайдера в WinGet → AI.")
    path, report = operation_report(result, "ai_package_plan.json")
    return report, str(path)


def build_plan(request: dict) -> dict:
    task = str(request.get("task", "")).strip()
    if not task:
        raise ValueError("Укажи задачу подбора программ.")
    provider = request.get("provider", "agent")
    if provider not in PROVIDERS:
        raise ValueError("Выбери агент, OpenAI или Gemini.")
    ids = exact_ids(request.get("ids", []))
    report_path = ""
    model = ""
    unresolved = []
    if provider == "agent" and not ids:
        raise ValueError("Сначала подбери WinGet ID в режиме агента.")
    if provider != "agent":
        report, report_path = cloud_packages(request, provider, task)
        model = str(report.get("model", ""))
        for item in report["packages"]:
            package_id = str(item.get("winget_id", ""))
            if item.get("validation_status") in {"validated_exact", "single_search_candidate"} and PACKAGE_ID_PATTERN.fullmatch(package_id):
                ids.append(package_id)
                continue
            candidates = [row.get("value", "") for row in item.get("candidates", [])]
            unresolved.append({
                "name": str(item.get("query") or item.get("name") or "Неизвестный пакет"),
                "status": "needs_id",
                "candidates": exact_ids([value for value in candidates if PACKAGE_ID_PATTERN.fullmatch(value)])[:5],
            })
    return {
        "schema": SCHEMA, "task": task, "provider": provider, "source": "winget",
        "model": model, "sourceReport": report_path,
        "packages": [search_exact(package_id) for package_id in exact_ids(ids)] + unresolved,
    }


def load_plan(path: Path) -> dict:
    plan = read_json(path)
    if plan.get("schema") != SCHEMA or plan.get("source") != "winget" or not isinstance(plan.get("packages"), list):
        raise ValueError("Сначала создай JSON-план этой версией скилла.")
    return plan


def run_selection(args: argparse.Namespace) -> int:
    plan = load_plan(args.review)
    verified = {row["id"].casefold() for row in plan["packages"] if row["status"] == "verified"}
    ids = exact_ids(args.ids)
    if any(package_id.casefold() not in verified for package_id in ids):
        raise ValueError("Все выбранные пакеты должны быть подтверждены в указанном плане.")
    checks = [search_exact(package_id) for package_id in ids]
    failed = [row["id"] for row in checks if row["status"] != "verified"]
    if failed:
        raise ValueError(f"WinGet не подтвердил точные ID: {', '.join(failed)}")
    ids = [row["id"] for row in checks]
    if args.action in DOWNLOAD_ACTIONS:
        jobs = [(DOWNLOAD_ACTIONS[args.action], {"download_package_id": package_id}) for package_id in ids]
    else:
        jobs = [("ai_run_selected_plan_packages", {"package_action": args.action, "packages_ai_plan": ids})]
    results = []
    for operation, values in jobs:
        code, result = invoke(operation, values, args.target)
        results.append({"exitCode": code, "selection": values, **result})
    print(dump(results))
    return next((result["exitCode"] or 1 for result in results if result["exitCode"] or not result["ok"]), 0)


def latest_resolve_studio() -> tuple[dict, str]:
    architecture = os.environ.get("PROCESSOR_ARCHITEW6432") or platform.machine()
    values = {
        "vendor": "blackmagic",
        "bmd_platform": "Windows ARM" if architecture.upper() == "ARM64" else "Windows",
        "bmd_product": "DaVinci Resolve Studio",
        "vendor_extract": False,
    }
    options = cli("options", "--operation", "vendor_downloads", "--field", "vendor_versions",
                  "--set", "vendor=blackmagic", "--set", f"bmd_platform={values['bmd_platform']}",
                  "--set", f"bmd_product={values['bmd_product']}")
    if options.returncode:
        raise ValueError("Не удалось прочитать каталог Blackmagic.")
    builds = json.loads(options.stdout)["options"]
    latest = next((build for build in builds if build.get("latest") and not build.get("header") and build.get("value")), None)
    if latest is None:
        raise ValueError("В каталоге Blackmagic нет стабильной сборки Resolve Studio для этой Windows.")
    return values | {"vendor_versions": [latest["value"]]}, latest["label"]


def run_quick(args: argparse.Namespace) -> int:
    if args.action == "resolve-studio":
        values, label = latest_resolve_studio()
        operation = "vendor_download"
    else:
        values, label = {}, "Обновить всё доступное через WinGet"
        operation = "update_all_available_packages"
    code, result = invoke(operation, values, args.target)
    print(dump({"title": label, "exitCode": code, **result}))
    return code or (0 if result["ok"] else 1)


def render(args: argparse.Namespace) -> None:
    if args.example and args.review is None:
        raise ValueError("Примеру нужен проверенный план.")
    context = {
        "root": str(ROOT), "reviewPath": str(args.review.resolve()) if args.review else "",
        "plan": load_plan(args.review) if args.review else None, "example": args.example,
        "relatedProjects": [str(ROOT.parent / name) for name in ("Audion Dev Manager", "Audion System Manager")],
    }
    data = dump(context).replace("<", "\\u003c").replace("&", "\\u0026")
    template = (ROOT / "Skill" / "package-planner.html").read_text(encoding="utf-8")
    write_new(args.out, template.replace("__AUDION_GET_TOOLS_DATA__", data))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    plan = commands.add_parser("plan")
    plan.add_argument("--request", type=Path, required=True)
    plan.add_argument("--out", type=Path, required=True)
    run = commands.add_parser("run")
    run.add_argument("--review", type=Path, required=True)
    run.add_argument("--action", choices=("check", "install", "update", *DOWNLOAD_ACTIONS), required=True)
    run.add_argument("--ids", nargs="+", required=True)
    run.add_argument("--target", type=Path)
    quick = commands.add_parser("quick")
    quick.add_argument("action", choices=("resolve-studio", "winget-update-all"))
    quick.add_argument("--target", type=Path)
    view = commands.add_parser("render")
    view.add_argument("--review", type=Path)
    view.add_argument("--out", type=Path, required=True)
    view.add_argument("--example", action="store_true")
    args = parser.parse_args()
    try:
        if args.command == "plan":
            if args.out.exists():
                raise FileExistsError(args.out)
            write_new(args.out, dump(build_plan(read_json(args.request))) + "\n")
        elif args.command == "run":
            return run_selection(args)
        elif args.command == "quick":
            return run_quick(args)
        else:
            render(args)
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f"{error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
