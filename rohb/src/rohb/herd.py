from fleet_manager.cli.node_cli import app as herd_node_app

from rohb.models import HerdConfig


def start_herd(
    config: HerdConfig | None = None,
    ollama_host: str | None = None,
) -> None:
    """
    Start herd-node using the installed ollama-herd CLI.

    We invoke the Typer app instead of calling the callback directly because
    ollama-herd >=0.12 exposes `start` as a Typer command callback (it expects
    a Click/Typer context and uses OptionInfo defaults).
    """
    config = config if config is not None else HerdConfig.from_env()

    if ollama_host is not None:
        config.ollama_host = ollama_host

    args: list[str] = []

    if config.node_id:
        args.extend(["--node-id", config.node_id])

    if config.ollama_host:
        args.extend(["--ollama-host", config.ollama_host])

    if config.router_url:
        args.extend(["--router-url", config.router_url])

    if config.learn_capacity:
        args.append("--learn-capacity")

    if config.log_level:
        args.extend(["--log-level", config.log_level])

    # Typer/Click may raise SystemExit; let it propagate so exit codes are preserved.
    herd_node_app(args, prog_name="herd-node")