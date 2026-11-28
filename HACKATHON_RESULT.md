# ExaThon India 2026: result

Milaan won the **Biggest Impact Idea** award at ExaThon India 2026, the Exasol Open Build Challenge, organised by Exasol Chennai. The award goes to the entry with the strongest problem statement and real-world impact.

| | |
|---|---|
| Event | ExaThon India 2026, the Exasol Open Build Challenge |
| Track | Track 1: Money, Risk & Regulation |
| Team | The Singleton (Hemanth Chilakala, solo) |
| Award | Biggest Impact Idea |
| Certificate signed by | Balajee Rajaram, Head of Exasol India |
| Final round | Live presentation and demo to the jury, 6 November 2026 |

## The problem the jury recognised

A reconciliation analyst at a mid-sized Indian NBFC can't close the day's books on time because UPI, NACH and payment-gateway settlement files arrive in different formats with mismatched references, so they chase breaks by hand in Excel. If this worked, they'd close the books before noon and spend their time only on the exceptions that actually matter.

## What was built during the challenge

- A seeded generator for four synthetic collection files (ledger, bank statement, gateway settlement and NACH returns) with twelve injected break types and separate ground truth.
- Bulk IMPORT and SQL normalisation inside Exasol Personal.
- Seven matching and classification passes inside the database: exact reference, gateway batch, fee-aware, timing and reference, name similarity (Python UDF), split payments (Lua SET UDF with bounded subset-sum) and classification.
- Evidence-based explanations generated inside Exasol, with no external AI service.
- A Streamlit dashboard for the analyst: close overview, an exceptions queue with an evidence panel, review decisions written to an Exasol audit table, and an accuracy and performance page.

## Measured results

All data is synthetic. Each figure comes from a logged run; see [benchmarks](docs/benchmarks.md) and the [README](README.md) for run IDs.

| Measurement | Result |
|---|---|
| Month of source records | 10,000,000 across four files |
| Reconciliation time, 4-core Codespace (published benchmark) | 88.23 s |
| Records automatically grouped | 98.54% |
| Link precision / recall (seed 42, 10M) | 100.000% / 100.000% |
| False links | 0 |
| Exceptions left for review | 101,785, ranked by amount, age and risk |

On the 16-vCPU machine used for the final demo, the same month ran in about 36 seconds in the dashboard. On the two harder synthetic test sets, precision stayed at 100.000% and recall was about 85.9%; the remaining items are left for analyst review rather than matched on a guess.

These are controlled synthetic results. Production accuracy and close-time improvements still need validation on an independently labelled NBFC dataset.

## Changes since the submission

- The exceptions queue now opens each exception's evidence in a panel beside the table, replacing the separate Exception detail page. Summary tiles, issue tabs with counts, search and filters sit above the table.
- The demo readiness check also opens the 37-payment batch in the panel.

## Links

- Repository: https://github.com/Hemanth-Chilakala/milaan
- Demo video (2:10): https://drive.google.com/file/d/1kGAxMMSWJb37wQ_lMM5eHd7PreDVZaOq/view?usp=sharing
- Deck: [PDF](docs/deck/milaan_deck.pdf) · [PowerPoint](docs/deck/milaan_deck.pptx)
- Event page: https://www.exasol.com/events/exathon-india-2026/
