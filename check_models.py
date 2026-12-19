"""Check which Bedrock models this account can actually call."""
import boto3

CANDIDATES = [
    "eu.anthropic.claude-sonnet-5-5",
    "eu.anthropic.claude-haiku-5-5",
    "eu.anthropic.claude-sonnet-4-6",
    "eu.anthropic.claude-sonnet-4-5-20250929-v1:0",
    "eu.anthropic.claude-haiku-4-5-20251001-v1:0",
    "eu.amazon.nova-pro-v1:0",
    "eu.amazon.nova-2-lite-v1:0",
    "eu.amazon.nova-micro-v1:0",
]

client = boto3.client("bedrock-runtime", region_name="eu-north-1")
for model_id in CANDIDATES:
    try:
        client.converse(
            modelId=model_id,
            messages=[{"role": "user", "content": [{"text": "Reply with OK"}]}],
            inferenceConfig={"maxTokens": 10},
        )
        print(f"OK      {model_id}")
    except Exception as e:
        print(f"BLOCKED {model_id}  ->  {str(e)[:90]}")
