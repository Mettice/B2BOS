"""Score a finished review.

Run from backend/:  python -m evaluation.score_review [FILE]
Without FILE, it takes the newest review_results file in Downloads.
"""
import json
import sys
from collections import Counter
from pathlib import Path


def find_results() -> Path:
    if len(sys.argv) > 1:
        return Path(sys.argv[1])

    files = list((Path.home() / "Downloads").glob("review_results*.json"))

    if not files:
        sys.exit("No review_results file in Downloads. Give its path instead.")

    return max(files, key=lambda file: file.stat().st_mtime)


def percent(part: int, whole: int) -> str:
    return f"{100 * part / whole:.0f}%" if whole else "-"


def score(emails: list[dict]) -> tuple[Counter, Counter, Counter]:
    right, wrong, missing = Counter(), Counter(), Counter()

    for email in emails:
        for fact in email["facts"]:
            (right if fact["mark"] == "right" else wrong)[fact["field"]] += 1

        for fact in email["missing"]:
            missing[fact["field"]] += 1

    return right, wrong, missing


def main() -> None:
    path = find_results()
    emails = json.loads(path.read_text(encoding="utf-8"))["emails"]
    done = [email for email in emails if email["done"]]

    print("File:", path.name)
    print(f"Emails finished: {len(done)} of {len(emails)}")

    if not done:
        return

    right, wrong, missing = score(done)
    r, w, m = right.total(), wrong.total(), missing.total()

    print(f"\nCorrect: {percent(r, r + w)} of the facts Claude found ({r} of {r + w})")
    print(f"Found:   {percent(r, r + m)} of the facts in the emails ({r} of {r + m})")
    print(f"\n{'Field':<18}{'right':>7}{'wrong':>7}{'missed':>8}")

    for field in sorted(
        right.keys() | wrong.keys() | missing.keys(),
        key=lambda name: -(wrong[name] + missing[name])
    ):
        print(f"{field:<18}{right[field]:>7}{wrong[field]:>7}{missing[field]:>8}")


if __name__ == "__main__":
    main()
