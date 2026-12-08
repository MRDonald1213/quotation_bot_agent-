# Freight quotation pilot

The pilot uses one Shenzhen–Hamburg ocean route, three fictional suppliers, and four offers. Every run uses a temporary SQLite database, supplier master, and document directory. The mailbox messages, attachment and replies are synthetic. No live mailbox is synchronized by the pilot runner.

## Expected results from a manual check

| Offer | Quoted rate per 40HC container | Freight and fees | Expected comparison |
|---|---:|---|---|
| NORTH-01 | USD 1,200 | Fuel included and no additional charges | Lowest confirmed total, USD 1,200 |
| COAST-01 | USD 1,100 | Fuel included and only USD 200 additional documentation fee on the same basis | USD 1,300 confirmed total. A numbered reply supplies the missing six-day transit time |
| COAST-02 | USD 1,350 | Fuel included and no additional charges | USD 1,350 confirmed total. An unnumbered reply requires manual linking before the eight-day transit time is applied |
| BUDGET-01 | USD 800 | Destination fees to be advised | Lowest quoted rate. Total cost stays unknown |

The automated check tests 60 expected field values against the source messages and attachment. It also checks that a conflicting quote number and email thread require review, quoted history cannot supply a missing reference, draft sending requires approval and explicit confirmation, retrying a completed send does not resend, and quotation approval and import are separate.

Replies without a reference can link automatically only when there is a single supplier quotation with a matching thread and sender in that mailbox. Manual linking presents current quotations with their supplier, reference and route. The comparison shows the quoted rate and the confirmed total separately. Sums require explicit evidence about the fuel surcharge and additional fees. A fee with unclear coverage, amount, currency or pricing basis keeps the total unknown.

Run the deterministic check from `freight-agent`:

```bash
python3 -m pytest -q -s tests/integration/test_professor_pilot.py
```

That test uses a deterministic model response and simulated Gmail delivery. It exercises the application from the stored inbox queue through the comparison API.

## Run with the hosted model

Set the following in the private `.env` file in `freight-agent`. Create a fresh OpenAI project key in the [API dashboard](https://platform.openai.com/api-keys), then paste it directly into the file.

```dotenv
LLM_BASE_URL=https://api.openai.com/v1
LLM_MODEL=gpt-5.4-mini
LLM_API_KEY=<your private project key>
```

```bash
python3 scripts/run_professor_pilot.py --provider openai
```

The runner verifies the configured endpoint before submitting the synthetic documents. It reports the chosen model and observed phase times. To exercise the local model explicitly, start Ollama and run `python3 scripts/run_professor_pilot.py --provider ollama`.

## Measure operator time

Have an operator complete the same worksheet by hand, then use the app on the same fixtures in a fresh workspace. Record hands-on time separately from wall clock time. Exclude identical supplier response delays from both runs and count time spent reviewing, correcting, linking replies, approving and comparing.

| Check | Manual | With app |
|---|---|---|
| Hands-on minutes | | |
| Elapsed minutes excluding supplier wait | | |
| Correct fields / fields checked | | |
| Correct reply links / replies linked | | |
| Corrections and unresolved items | | |
| Lowest confirmed total and exclusions | | |

Calculate time saved from the two hands-on measurements. Automated runtimes are software timings and cannot establish human time savings. Repeat with a dedicated Gmail test mailbox to verify real receiving and delivery. For a follow-up trial, use authorized anonymized source messages and record any data-handling constraints before choosing the provider.
