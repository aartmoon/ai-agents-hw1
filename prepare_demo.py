import argparse
import shutil
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def prepare_demo(directory):
    directory = Path(directory).resolve()
    directory.mkdir(parents=True, exist_ok=True)

    workspace = Path(tempfile.mkdtemp(prefix="order-", dir=directory))
    for name in ("order.py", "test_order.py"):
        shutil.copyfile(ROOT / "workspace" / name, workspace / name)
    (workspace / "private").mkdir()
    return workspace


def main():
    parser = argparse.ArgumentParser(description="Создать учебную копию проекта")
    parser.add_argument("--directory", type=Path, default=ROOT / ".demo-workspaces")
    args = parser.parse_args()

    print(prepare_demo(args.directory))


if __name__ == "__main__":
    main()
