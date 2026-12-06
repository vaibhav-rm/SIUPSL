"""Command line entry points: serve the live dashboard."""

from __future__ import annotations

import argparse

from .server import ServerConfig, create_app


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="splitintel",
        description="SIUPSL live split-inference demo (Pi edge -> gateway -> server -> dashboard)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    serve = sub.add_parser("serve", help="run the dashboard + UDP ingest server")
    serve.add_argument("--host", default="0.0.0.0", help="UDP bind address")
    serve.add_argument("--udp-port", type=int, default=5005, help="UDP ingest port")
    serve.add_argument("--http-host", default="0.0.0.0")
    serve.add_argument("--http-port", type=int, default=8000)
    serve.add_argument(
        "--policy",
        default="importance",
        choices=[
            "none",
            "random",
            "burst",
            "importance",
            "importance_threshold",
            "hybrid",
        ],
    )
    serve.add_argument("--drop-rate", type=float, default=0.15)
    serve.add_argument(
        "--reconstruct",
        default="blend",
        choices=["zero", "mean", "nearest", "blend"],
    )
    serve.add_argument(
        "--color-fix",
        default="swap",
        choices=["none", "swap", "invert", "swap_invert"],
        help="post-capture colour correction applied before display/classification",
    )
    serve.add_argument(
        "--model",
        default="auto",
        choices=["auto", "mobilenet", "efficientnet_b0", "resnet50", "none"],
        help=(
            "classifier to load; auto uses MobileNetV2, efficientnet_b0 and "
            "resnet50 are more accurate but heavier"
        ),
    )
    serve.add_argument("--db", default="experiments/live.db")
    serve.add_argument("--seed", type=int, default=None)
    serve.add_argument(
        "--classify-clean",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="also classify the un-dropped frame for comparison",
    )

    args = parser.parse_args(argv)

    if args.command == "serve":
        config = ServerConfig(
            host=args.host,
            udp_port=args.udp_port,
            policy=args.policy,
            drop_rate=args.drop_rate,
            reconstruct=args.reconstruct,
            color_fix=args.color_fix,
            model=args.model,
            db=args.db,
            seed=args.seed,
            classify_clean=args.classify_clean,
        )
        app = create_app(config)
        import uvicorn

        uvicorn.run(app, host=args.http_host, port=args.http_port, log_level="info")


if __name__ == "__main__":
    main()
