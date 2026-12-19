"""Smoke test: can we reach a model at all? (No tools yet.)
Default: local Ollama model. Use --bedrock to test Amazon Bedrock instead."""
import sys

from strands import Agent

if "--bedrock" in sys.argv:
    from strands.models import BedrockModel
    model = BedrockModel(model_id="eu.anthropic.claude-haiku-4-5-20251001-v1:0", region_name="eu-north-1")
else:
    from strands.models.ollama import OllamaModel
    model = OllamaModel(host="http://localhost:11434", model_id="qwen3:1.7b")

agent = Agent(model=model)
agent("In one sentence, what is an MCP server?")
print()
