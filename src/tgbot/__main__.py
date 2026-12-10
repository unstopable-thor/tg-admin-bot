from __future__ import annotations

import argparse

import uvicorn

from tgbot.app import create_app


def main() -> None:
    parser = argparse.ArgumentParser(description="TG Admin Bot")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--reload", action="store_true")
    args = parser.parse_args()
    if args.reload:
        uvicorn.run(
            "tgbot.app:create_app",
            factory=True,
            host=args.host,
            port=args.port,
            reload=True,
        )
        return
    uvicorn.run(create_app(), host=args.host, port=args.port)


if __name__ == "__main__":
    main()
