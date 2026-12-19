"""Find a region + profile combination this account can actually use."""
import boto3
from botocore.config import Config

TESTS = [
    ("eu-north-1",   "eu.anthropic.claude-haiku-4-5-20251001-v1:0"),
    ("eu-west-1",    "eu.anthropic.claude-haiku-4-5-20251001-v1:0"),
    ("eu-central-1", "eu.anthropic.claude-haiku-4-5-20251001-v1:0"),
    ("eu-west-1",    "global.anthropic.claude-haiku-4-5-20251001-v1:0"),
    ("eu-west-1",    "eu.amazon.nova-2-lite-v1:0"),
    ("eu-central-1", "eu.amazon.nova-2-lite-v1:0"),
]
cfg = Config(retries={"max_attempts": 1})
for region, model_id in TESTS:
    client = boto3.client("bedrock-runtime", region_name=region, config=cfg)
    try:
        client.converse(modelId=model_id,
                        messages=[{"role": "user", "content": [{"text": "Reply with OK"}]}],
                        inferenceConfig={"maxTokens": 10})
        print(f"OK       {region:13} {model_id}")
    except Exception as e:
        print(f"BLOCKED  {region:13} {model_id}\n         {e}\n")
