"""Infra agent: a Strands agent on Amazon Bedrock that uses a governed MCP server as its tools.

Usage:
    python agent.py                                   # default question, default model
    python agent.py "What were my last 3 deploys?" --model sonnet
    python agent.py --trace console                   # print OpenTelemetry spans
    python agent.py --trace otlp                      # send spans to Jaeger (localhost:4318)
    python agent.py "hi" --model-id eu.anthropic.claude-opus-5-5   # least-privilege proof
"""
import argparse
import os

import boto3
from strands import Agent
from strands.models import BedrockModel
from strands.tools.mcp import MCPClient

try:
    from mcp import StdioServerParameters, stdio_client
except ImportError:  # newer mcp layouts
    from mcp.client.stdio import StdioServerParameters, stdio_client

import config


def setup_tracing(mode: str) -> None:
    """Turn on OpenTelemetry tracing: 'none', 'console' or 'otlp'."""
    if mode == "none":
        return
    os.environ.setdefault("OTEL_SERVICE_NAME", "infra-agent")
    from strands.telemetry import StrandsTelemetry

    telemetry = StrandsTelemetry()
    if mode == "console":
        telemetry.setup_console_exporter()
    else:
        os.environ.setdefault("OTEL_EXPORTER_OTLP_ENDPOINT", "http://localhost:4318")
        telemetry.setup_otlp_exporter()


def make_mcp_client() -> MCPClient:
    """Start the Go MCP server over stdio, passing the tool allowlist."""
    env = {**os.environ, "MCP_ALLOWED_TOOLS": config.ALLOWED_TOOLS}
    return MCPClient(
        lambda: stdio_client(
            StdioServerParameters(command=config.MCP_SERVER_PATH, args=[], env=env)
        )
    )


def make_model(provider: str, model_id: str):
    """Same agent, swappable model provider: local (Ollama) or cloud (Bedrock)."""
    if provider == "ollama":
        from strands.models.ollama import OllamaModel

        return OllamaModel(host=config.OLLAMA_HOST, model_id=model_id)
    # Bedrock uses the agent's own AWS identity (separate from the MCP server's)
    session = boto3.Session(profile_name=config.AGENT_AWS_PROFILE, region_name=config.AWS_REGION)
    return BedrockModel(model_id=model_id, boto_session=session)


def build_agent(provider: str, model_id: str, tools, quiet: bool = False, alias: str = "custom") -> Agent:
    kwargs = {"callback_handler": None} if quiet else {}
    return Agent(
        model=make_model(provider, model_id),
        tools=tools,
        system_prompt=config.SYSTEM_PROMPT,
        trace_attributes={"agent.name": "infra-agent", "model.alias": alias},
        **kwargs,
    )


def summarise(result) -> dict:
    usage = result.metrics.accumulated_usage
    tools_used = {name: m.call_count for name, m in result.metrics.tool_metrics.items()}
    return {
        "input_tokens": usage.get("inputTokens", 0),
        "output_tokens": usage.get("outputTokens", 0),
        "tool_calls": tools_used,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Ask the infra agent a question.")
    parser.add_argument("question", nargs="?", default="Is my platform healthy, and what was the last deploy?")
    parser.add_argument("--model", default=config.DEFAULT_MODEL, choices=list(config.MODELS))
    parser.add_argument("--model-id", help="Override with a raw Bedrock model/profile ID")
    parser.add_argument("--trace", default="none", choices=["none", "console", "otlp"])
    args = parser.parse_args()

    setup_tracing(args.trace)
    if args.model_id:
        provider, model_id, alias = "bedrock", args.model_id, "custom"
    else:
        provider, model_id, alias = config.MODELS[args.model]["provider"], config.MODELS[args.model]["id"], args.model
    print(f"Model: {model_id} ({provider})\n")

    mcp_client = make_mcp_client()
    with mcp_client:
        tools = mcp_client.list_tools_sync()
        agent = build_agent(provider, model_id, tools, alias=alias)
        result = agent(args.question)

    print("\n\n--- run summary ---")
    for key, value in summarise(result).items():
        print(f"{key}: {value}")


if __name__ == "__main__":
    main()
