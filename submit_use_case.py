"""One-time: submit the Anthropic first-time-use form for this AWS account."""
import json
import boto3

form = {
    "companyName": "Sufyaan Moalim (independent developer)",
    "companyWebsite": "https://github.com/SufTekk",
    "intendedUsers": "0",
    "industryOption": "Software as a Service",
    "otherIndustryOption": "",
    "useCases": (
        "Building and evaluating a read-only infrastructure assistant agent for a personal "
        "portfolio project. The agent uses Amazon Bedrock with the Strands Agents SDK to answer "
        "questions about my own AWS test environment through read-only tools, and I compare "
        "model quality, latency and cost with automated evaluations. No customer data, personal "
        "data or production systems are involved."
    ),
}

client = boto3.client("bedrock", region_name="eu-north-1")
client.put_use_case_for_model_access(formData=json.dumps(form).encode("utf-8"))
print("Submitted. Checking it was saved...")
saved = client.get_use_case_for_model_access()
print("Saved form found:", bool(saved.get("formData")))
