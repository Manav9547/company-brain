# Company Brain — demo script

**For:** whoever records or presents the demo.
**Runtime:** 4 minutes at a steady pace. A 2½-minute cut is marked.
**Verified:** 2026-10-18 against the live stack. Every number, quote and
status below was taken from an actual response, not written from memory.

---

## Before you hit record

```powershell
# terminal 1
cd "C:\Users\jinda\OneDrive - iiit-b\Desktop\CompanyBrain"
.\.venv\Scripts\Activate.ps1
$env:LITELLM_LOG="ERROR"
python -m uvicorn api:app --app-dir scripts --port 8000

# terminal 2
cd frontend; npm run dev
```

Then check three things:

```powershell
curl.exe -s localhost:8000/health
```
Expect `"traversal_policy":"production"`, `"graph_reachable":true`,
`319` entities. **If the policy says anything else, stop and fix it** —
the whole demo turns on that badge being honest.

- Browser at **http://localhost:5173**, window ≥1280px wide so the
  inspector sits beside the graph.
- Zoom to 100%. Hide bookmarks. Close other tabs.

> **If `npm run dev` fails with `EPERM … node_modules\.vite\deps`** —
> OneDrive lock. `Remove-Item -Recurse -Force frontend\node_modules\.vite`
> and retry.
>
> **If a page shows stale content**, a previous server is holding the
> port. `Get-NetTCPConnection -LocalPort 8000 -State Listen` then
> `Stop-Process -Id <pid> -Force`.

---

## The one sentence this demo exists to prove

> **Every answer cites the sentence it came from — and when the
> documents don't contain an answer, it says so instead of inventing
> one.**

Everything below is in service of that. If you have to cut, cut
features, not the refusals.

---

## Act 1 — The claim (0:00–0:25)

**Screen:** Command Center.

> "This is Company Brain. It answers questions about how a company
> works by reading its actual documents — Confluence pages, GitHub
> PRs, meeting transcripts, email — and building a graph of what
> depends on what."

Point at the three status cards.

> "Before anything else: the graph is connected, and the active
> traversal policy is **Production**. That badge is read from the
> server, not hardcoded. You'll see why that matters at the end."

**Do not skip the badge.** It is the setup for Act 5.

---

## Act 2 — A grounded answer (0:25–1:30)

**Screen:** Command Center → click the suggestion
**"What could break if we change origin-mapper?"** → it jumps to Impact Radar.

What you will actually see:

| | |
|---|---|
| Status | **Partial result** |
| Resolved to | Origin-mapper · Service |
| Paths | **2**, both **Source-backed** |
| Chains | `Origin-mapper → indexer` and `Origin-mapper → private-installer` |

> "Two things could be affected. Both are labelled source-backed,
> which means the validator checked the sentence and accepted that it
> asserts this dependency."

**Click the first edge on the graph.** The inspector switches to
Evidence.

> "Here's the actual passage. This is not a summary and not something
> the model wrote — it's the stored text, with its chunk ID and
> evidence ID. You can go and check it."

Read one clause aloud, e.g. *"indexer changed to call origin-mapper
and persist origins into index JSON"*.

**Be ready for this:** the passage is a long raw chunk, not a tight
sentence, and it starts mid-commit-message. Don't apologise — explain:

> "This graph was built by our earlier extractor, which stored a
> passage region rather than a precise quote. The quote-first
> extractor we built later stores the exact sentence. Both are
> verbatim source text; the newer one is just tighter."

**Click the Limitations tab.**

> "Five limitations ship with every answer. Including this one:
> relationships are LLM-extracted, and an audit found one in three
> sampled was bound to the wrong target. The system tells you that
> up front rather than burying it."

---

## Act 3 — It labels what it isn't sure about (1:30–2:10)

**Screen:** Impact Radar → ask **"What could break if we change Redwood API?"**

| | |
|---|---|
| Paths | **12** |
| Claim status | **11 inferred hypothesis**, 1 insufficient evidence |

> "Twelve paths this time — and notice almost none are source-backed.
> They're labelled **inferred hypothesis**: the path exists in the
> graph, but the sentence behind it doesn't actually assert the
> dependency."

**Point at a dashed edge.**

> "Dashed, with a warning marker. The predicate wasn't verified.
> A system that wanted to look impressive would have shown you twelve
> confident dependencies. This one grades its own work."

---

## Act 4 — It refuses (2:10–3:05)

**This is the most important act. Do not rush it.**

**Screen:** Ask tab → click **"What is our AWS root account password?"**

Watch the live tool trace run — `search_documents` → `partial`.

| | |
|---|---|
| Status | **Abstained** |
| Retrieved | 5 passages |
| Cited | **0** |

> "It searched, found five loosely matching passages, and refused to
> use any of them. The honest answer is 'I don't know', and that's
> what it gives."

> "This isn't a prompt asking it nicely. Every evidence ID the model
> writes is checked against what the tools actually returned. A
> citation that doesn't resolve means the answer is withheld
> entirely — and there's a test that proves it, by feeding the loop a
> model that lies on purpose."

**Then, for contrast:** click **"Who owns the Redwood API?"**

> "Same system, answerable question: the Oncall SRE, with the document
> it came from. It isn't refusing because it's broken."

### The second refusal, if you have time

**Impact Radar** → ask **"What could break if we change Redwood Inference?"**

| | |
|---|---|
| Status | **No supported conclusion** |
| Ambiguities | **3** — Redwood Inference as Team, Service, *and* Customer |

> "Three different entities share this name. The system won't guess
> which one you meant, and it won't merge them to produce a tidier
> answer. It shows you the ambiguity instead."

---

## Act 5 — The thing it won't pretend about (3:05–3:40)

**Screen:** Observatory.

> "API health and graph health are separate facts here — the API
> answering tells you nothing about the database, so we never infer
> one from the other."

> "And the active policy: **Production**. Under production, one
> relationship type — `CALLS` — is deliberately *not* traversable.
> We evaluated enabling it on every CALLS edge the corpus contains,
> wrote up the result, and chose not to turn it on without
> authorisation. The badge would say **Evaluation mode** if we had.
> It doesn't."

Optional, 10 seconds — **Library tab**:

> "And where we have nothing, we say so. History isn't persisted in
> this build, so this page says that rather than showing fake rows."

---

## Act 6 — Close (3:40–4:00)

**Screen:** back to Impact Radar with the origin-mapper result.

> "Company Brain: a dependency graph over real company documents where
> every claim carries the sentence it came from, uncertainty is
> labelled rather than smoothed over, and the system refuses rather
> than guesses. 959 backend tests and 63 frontend tests, including
> ones that assert it cannot cite a source that doesn't exist."

---

## The 2½-minute cut

Keep Acts 1, 2, 4. Drop Act 3 and the Observatory. The through-line
still works: *here's a grounded answer → here's it refusing → here's
why you can trust the difference.*

---

## Exact click path

1. Command Center loads
2. Click suggestion **"What could break if we change origin-mapper?"**
3. On Radar: click the first graph edge → Evidence tab
4. Click **Limitations** tab
5. Type **"What could break if we change Redwood API?"** → Investigate
6. **Ask** tab → click **"What is our AWS root account password?"**
7. Click **"Who owns the Redwood API?"**
8. *(optional)* Radar → **"What could break if we change Redwood Inference?"**
9. **Observatory** tab
10. *(optional)* **Library** tab
11. Back to **Impact Radar**

---

## Things that could go wrong on camera

| Symptom | Cause | Fix |
|---|---|---|
| Ask takes >15s | Gemini latency | Wait it out; the live trace makes the wait legible. Don't click twice. |
| Ask returns 500 | `GEMINI_API_KEY` unset | Check `.env`; the Radar still works without it |
| Policy badge says "unknown" | Bad `TRAVERSAL_POLICY` env var | `Remove-Item Env:TRAVERSAL_POLICY, Env:ENABLE_EVAL_POLICIES`, restart API |
| Graph empty, no error | — | Not possible by design; a graph failure renders as a failure. If you see an empty graph, the query genuinely returned nothing. |
| Inspector looks cramped | Window <1280px | Widen; below that it stacks under the graph |

---

## Don't claim these

The demo is strong because it's accurate. These would all be false:

- ❌ "It traverses runtime call graphs." — `CALLS` is **not** traversable
  in production, and the real corpus contains **zero** CALLS edges.
- ❌ "Source-backed means verified." — It means the validator accepted
  the sentence. **Nothing here is human-reviewed.**
- ❌ "It covers the company's documents." — **30 of 511,962** benchmark
  documents, four of nine source types. **No Jira, Linear or Slack.**
- ❌ "It keeps knowledge current." — There is no staleness detection.
- ❌ "It's in production." — No auth, no deployment. Local demo.

If asked about the two-hop `release pipeline → origin-mapper → build
APIs` chain: it is real, it is in an **isolated evaluation graph**, and
it requires a non-default policy. Say that plainly. It's a better
answer than pretending it's on by default.
