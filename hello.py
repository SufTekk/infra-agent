"""Smoke test: can we call a Bedrock model at all? (No tools yet.)"""
from strands import Agent
from strands.models import BedrockModel

model = BedrockModel(
    model_id="eu.anthropic.claude-haiku-5-5",
    region_name="eu-north-1",
)

agent = Agent(model=model)
agent("In one sentence, what is an MCP server?")
print()
