from pathlib import Path
import sys


def main():
    result = Path("result.txt")
    if result.is_file() and result.read_text(encoding="utf-8").splitlines() == [
        "apple",
        "banana",
    ]:
        return 0

    print("FAIL: result.txt must contain apple and banana, one per line in that order.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
