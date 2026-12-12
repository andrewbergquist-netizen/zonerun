"""Run with: python -m zonerun [--simulate] [--port 8080]"""

import argparse
import logging
import os

import uvicorn


def main() -> None:
    parser = argparse.ArgumentParser(prog="zonerun")
    parser.add_argument("--host", default="0.0.0.0", help="0.0.0.0 lets your phone reach it over Wi-Fi")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--simulate", action="store_true", help="use a fake heart rate band")
    parser.add_argument("--data", help="folder for settings and history (default ~/.local/share/zonerun)")
    args = parser.parse_args()

    if args.simulate:
        os.environ["ZONERUN_SIMULATE"] = "1"
    os.environ["ZONERUN_PORT"] = str(args.port)
    if args.data:
        os.environ["ZONERUN_DATA"] = args.data
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    uvicorn.run("zonerun.server:create_app", factory=True, host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
