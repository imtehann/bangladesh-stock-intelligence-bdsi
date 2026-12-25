"""Build a clean, shareable BDSI project archive beside this project folder."""
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT.parent / "BDSI-project.zip"
EXCLUDED_DIRS = {".git", ".venv", "__pycache__", ".pytest_cache", ".mypy_cache", "node_modules"}
EXCLUDED_SUFFIXES = {".pyc", ".pyo", ".tmp", ".log"}


def main():
    files = []
    for path in ROOT.rglob("*"):
        if not path.is_file():
            continue
        relative = path.relative_to(ROOT)
        if any(part in EXCLUDED_DIRS for part in relative.parts):
            continue
        if path.suffix.casefold() in EXCLUDED_SUFFIXES:
            continue
        files.append((path, relative))

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(OUTPUT, "w", compression=ZIP_DEFLATED, compresslevel=7) as archive:
        for path, relative in sorted(files, key=lambda item: item[1].as_posix().casefold()):
            archive.write(path, Path("BDSI") / relative)
    print(f"Built {OUTPUT} with {len(files)} project files")


if __name__ == "__main__":
    main()
