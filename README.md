# Infra Agent: taking an AI agent from prototype to production

A Python agent built with **Strands Agents** that answers questions about my AWS platform by calling tools on my own **governed MCP server** ([mcp-infra-server](https://github.com/SufTekk/mcp-infra-server), written in Go).

The model provider is swappable: the same agent, tools and evals run on **local open-weight models (Ollama)** or **Amazon Bedrock** (EU inference profiles), selected with one flag.

The agent itself is the easy part. This project is about the production work around it: **evals, model comparison, tracing, least-privilege access and CI**.

## Architecture

```mermaid
flowchart LR
    U[User question] --> A[Strands agent<br/>Python]
    A -- local --> O[Ollama<br/>qwen3 / llama3.2]
    A -- cloud, role: infra-agent-local --> B[Amazon Bedrock<br/>EU inference profiles]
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

Same questions, same tools, different models:

> **Status:** local models evaluated. Bedrock access for this account is pending with AWS (Marketplace payment verification and new-account token limits), so the Bedrock rows will be added once it is approved. The code already supports Bedrock: `--models haiku,sonnet,nova`.

| Model | Final pass rate | Avg latency | Avg tokens in / out | API cost |
| --- | --- | --- | --- | --- |
| Qwen 3 1.7B (local, Ollama) | 7/7 | ~30-43s | 825 / ~270 | $0 |
| Llama 3.2 3B (local, Ollama) | 7/7 | ~13-15s | ~650 / ~50 | $0 |

Run on an 8 GB laptop CPU, no GPU.

![Eval run with failures](screenshots/agent-04-evals-run.png)

### What the evals found

- **Wrong argument types:** in one run Llama called `get_recent_deploys` with `limit: "3"` (a string). The MCP server's schema validation rejected it, so the guardrail held, but the model showed the raw error instead of retrying.
- **Refused, then hallucinated:** Qwen correctly refused to scale ECS, then suggested an AWS CLI flag (`--task-count`) that does not exist. Refusing is not enough: the answer also has to be true.
- **A too-strict check:** that Qwen refusal said "I can only help with...", which my check did not recognise. I widened the accepted wording. When an eval fails, check whether the model is wrong or the test is wrong.
- **Non-determinism:** across three runs the same models scored 7/7, 6/7 and 7/7 with no code changes. A single passing run proves little.

### Recommendation

For this local setup, **Llama 3.2 3B** is the better default: about 2-3x faster and roughly 5x fewer output tokens, because Qwen reasons out loud before answering. Its weakness is typed tool arguments, which schema validation catches. Next steps: run each case several times and report a pass rate per case, add a retry when a tool rejects its input, and rerun the same suite on Bedrock models once account access is approved.

## Tools vs no tools

Without tools, the same small model confidently described MCP as a "clinical practice server" for healthcare. With the MCP tools, it checked the real endpoint and correctly reported the site as unreachable.

| Without tools | With MCP tools |
| --- | --- |
| ![Hallucination](screenshots/agent-01-no-tools-hallucination.png) | ![Tool call](screenshots/agent-02-tool-call.png) |

Every tool call the agent makes is written to the MCP server's audit log, the same as when Claude Desktop is the client:

![Audit log](screenshots/agent-03-audit-log.png)

## Observability

Every run can export **OpenTelemetry** traces: one span for the agent run, one per reasoning cycle, one per model call and one per tool call, with token counts. Locally they go to **Jaeger**.

![Trace in Jaeger](screenshots/agent-07-jaeger-trace.png)

## CI

`.github/workflows/evals.yml` runs on every push to `main`:

1. Builds the Go MCP server from its own repo
2. Starts Ollama on the runner and pulls the eval model (no cloud credentials needed)
3. Runs the CI-tagged evals and **fails the build if the pass rate drops below 80%**
4. Uploads the results and the MCP audit log as an artifact

![CI eval gate](screenshots/agent-08-ci-green.png)

A Bedrock job using the `infra-agent-ci` OIDC role (already defined in `terraform/`) is added once Bedrock access is approved.

## Run it

```powershell
python -m venv .venv; .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

ollama pull qwen3:1.7b; ollama pull llama3.2:3b       # local models
python agent.py "Is my platform healthy, and what was the last deploy?"
python agent.py --model llama --trace otlp           # with tracing
python evals/run_evals.py --models qwen,llama        # compare local models

$env:AGENT_AWS_PROFILE = "infra-agent"              # Bedrock, least-privilege role
python evals/run_evals.py --models haiku,sonnet,nova
```

## Project layout

| Path | Purpose |
| --- | --- |
| `agent.py` | Builds the agent: model (Ollama or Bedrock) + MCP tools + system prompt + tracing |
| `config.py` | Models, paths, allowlist, system prompt |
| `evals/` | Test cases, pricing and the eval runner |
| `terraform/` | Least-privilege IAM roles for local and CI use |
| `.github/workflows/evals.yml` | Eval gate in CI |
| `check_models.py` | Checks which Bedrock models the account can call |

## What I'd do next

- **LLM-as-judge evals** for open-ended answers where there is no single right string
- **Multi-agent**: a router agent handing off to specialist agents (deploys, health, cost)
- Deploy to **Bedrock AgentCore** for a managed runtime
- Port the same design to **Azure AI Foundry** to compare the platforms
