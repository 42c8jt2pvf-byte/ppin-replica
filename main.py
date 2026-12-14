"""兼容入口：python main.py / python -m ppin。"""
from ppin.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
