import csv
import hashlib
from datetime import datetime, timezone
from pathlib import Path


MANIFEST_FIELDS = [
    "file",
    "source_url",
    "retrieved_at_utc",
    "sha256",
    "rows",
    "notes",
]


def utc_now_iso():
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def file_mtime_utc(path):
    timestamp = Path(path).stat().st_mtime
    return (
        datetime.fromtimestamp(timestamp, tz=timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def calculate_sha256(file_path):
    sha256 = hashlib.sha256()

    with Path(file_path).open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            sha256.update(chunk)

    return sha256.hexdigest()


def make_manifest_record(
    file_path,
    project_root,
    source_url,
    rows,
    notes="",
    retrieved_at_utc=None,
):
    file_path = Path(file_path)
    project_root = Path(project_root)

    return {
        "file": file_path.resolve().relative_to(project_root.resolve()).as_posix(),
        "source_url": source_url,
        "retrieved_at_utc": retrieved_at_utc or utc_now_iso(),
        "sha256": calculate_sha256(file_path),
        "rows": int(rows),
        "notes": notes,
    }


def load_manifest(manifest_path):
    manifest_path = Path(manifest_path)
    if not manifest_path.exists():
        return {}

    with manifest_path.open("r", encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        return {row["file"]: row for row in reader if row.get("file")}


def update_manifest(manifest_path, records):
    manifest_path = Path(manifest_path)
    manifest_path.parent.mkdir(parents=True, exist_ok=True)

    existing = load_manifest(manifest_path)

    for record in records:
        relative_path = record["file"]

        if relative_path in existing:
            old_hash = existing[relative_path].get("sha256")
            if old_hash != record["sha256"]:
                raise RuntimeError(
                    f"Raw file changed after it was recorded in MANIFEST.csv: "
                    f"{relative_path}. Do not overwrite raw snapshots."
                )
            # Keep the original retrieval timestamp and notes for an unchanged snapshot.
            continue

        existing[relative_path] = {
            key: str(record.get(key, ""))
            for key in MANIFEST_FIELDS
        }

    with manifest_path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=MANIFEST_FIELDS)
        writer.writeheader()
        for key in sorted(existing):
            writer.writerow(existing[key])


def verify_manifest(manifest_path, project_root):
    manifest_path = Path(manifest_path)
    project_root = Path(project_root)

    if not manifest_path.exists():
        return []

    records = load_manifest(manifest_path)
    problems = []

    for relative_path, record in records.items():
        file_path = project_root / relative_path

        if not file_path.exists():
            problems.append(f"MISSING: {relative_path}")
            continue

        actual_hash = calculate_sha256(file_path)
        expected_hash = record.get("sha256", "")

        if actual_hash != expected_hash:
            problems.append(f"HASH MISMATCH: {relative_path}")

    if problems:
        raise RuntimeError(
            "Raw-file integrity check failed:\n- " + "\n- ".join(problems)
        )

    return list(records.values())
