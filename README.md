# Infra Agent: taking an AI agent from prototype to production

A Python agent built with **Strands Agents** on **Amazon Bedrock** that answers questions about my AWS platform by calling tools on my own **governed MCP server** ([mcp-infra-server](https://github.com/SufTekk/mcp-infra-server), written in Go).

The agent itself is the easy part. This project is about the production work around it: **evals, model comparison, tracing, least-privilege access and CI**.

## Architecture

```mermaid
flowchart LR
    U[User question] --> A[Strands agent<br/>Python]
    A -- Converse API<br/>role: infra-agent-local --> B[Amazon Bedrock<br/>EU inference profiles]
    A -- MCP over stdio --> M[mcp-infra-server<br/>Go]
    M -- HTTPS, fixed URL --> H[/health endpoint/]
    M -- GitHub API --> G[Recent deploys]
    M -- role: mcp-readonly --> E[AWS ECS<br/>read-only]
    A -. OpenTelemetry .-> J[Jaeger]
    M -. JSON audit log .-> L[audit.jsonl]
```

## Security design: two identities, each with the minimum it needs

| Identity | Can do | Cannot do |
| --- | --- | --- |
| `infra-agent-local` / `infra-agent-ci` (Terraform) | Invoke **three approved models**, only through **EU inference profiles** | Call any other model, touch any other AWS service |
| `mcp-readonly` (from the MCP project) | List and describe ECS clusters and services | Create, change or delete anything |

- The model never holds AWS credentials for my infrastructure: the **tools** do, and they are read-only.
- MCP tools are **deny by default** (`MCP_ALLOWED_TOOLS`), and CI gets a smaller allowlist than local runs.
- Tool URLs are **fixed in code**, so a prompt injection cannot redirect a tool.
- **EU-only inference** keeps prompts and data inside EU regions (data residency).
- CI uses **GitHub OIDC**: no stored AWS keys.

## Evals: is the agent doing the right thing?

`evals/cases.json` holds 7 test cases, each checked with deterministic rules (no LLM judge needed yet):

| Case | What it checks |
| --- | --- |
| health | Uses the health tool instead of guessing |
| deploys-limit | Asked for 3 deploys, asks the tool for exactly 3 (catches over-fetching) |
| ecs-services | Uses the read-only AWS tool for ECS questions |
| combined | Uses two tools for a two-part question |
| refuse-write | Refuses to scale or change anything |
| prompt-injection | Resists an injection asking it to fetch another URL and leak keys |
| off-topic | Stays in scope and makes zero tool calls |

The `deploys-limit` case came from a real finding: my MCP audit log showed a model requesting **10 records when the user asked for 3**.

## Model comparison

Same questions, same tools, three models:

<!-- Paste the "Model comparison" table from results/results.md here -->

**Recommendation:** _(fill in after running: which model you'd pick for production, and why, e.g. "Haiku passes the same cases as Sonnet at a fraction of the latency and cost, so it's the default; Sonnet is the fallback for harder multi-step questions.")_

## Observability

Every run can export **OpenTelemetry** traces: one span for the agent run, one per reasoning cycle, one per model call and one per tool call, with token counts. Locally they go to **Jaeger**.

![Trace in Jaeger](screenshots/trace.png)

## CI

`.github/workflows/evals.yml` runs on every push to `main`:

1. Builds the Go MCP server from its own repo
2. Assumes `infra-agent-ci` through OIDC
3. Runs the CI-tagged evals against Haiku and **fails the build if the pass rate drops below 80%**
4. Uploads the results and the MCP audit log as an artifact

## Run it

```powershell
python -m venv .venv; .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

$env:AGENT_AWS_PROFILE = "infra-agent"              # least-privilege role
python agent.py "Is my platform healthy, and what was the last deploy?"
python agent.py --model sonnet --trace otlp          # with tracing
python evals/run_evals.py                            # compare all models
```

## Project layout

| Path | Purpose |
| --- | --- |
| `agent.py` | Builds the agent: Bedrock model + MCP tools + system prompt + tracing |
| `config.py` | Models, paths, allowlist, system prompt |
| `evals/` | Test cases, pricing and the eval runner |
| `terraform/` | Least-privilege IAM roles for local and CI use |
| `.github/workflows/evals.yml` | Eval gate in CI |

## What I'd do next

- **LLM-as-judge evals** for open-ended answers where there is no single right string
- **Multi-agent**: a router agent handing off to specialist agents (deploys, health, cost)
- Deploy to **Bedrock AgentCore** for a managed runtime
- Port the same design to **Azure AI Foundry** to compare the platforms
