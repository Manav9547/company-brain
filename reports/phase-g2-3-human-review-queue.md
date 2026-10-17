# Phase G2.3.1 — human review queue

**31 rows awaiting review.** None has been reviewed yet.

For each row: read the context, check the proposed labels against
[`docs/phase-g2-gold-set-guidelines.md`](../docs/phase-g2-gold-set-guidelines.md),
then record one of `human_confirmed`, `human_corrected` or
`needs_second_review` in the CSV beside this file. Correcting a row
means editing `reports/phase-g2-3-gold-set-v2.jsonl`, setting
`review_status`, and appending the previous labels to
`audit_history` — never overwriting them.

The span is marked 《like this》 inside its surrounding text.
Rows where the validator and the proposed label disagree come
first: those are the ones that change conclusions.

---

## 1. `gold_a4efc7bb25552856` ⚠ VALIDATOR ADMITS, LABEL SAYS NO

**Credits decisions —DEPENDS_ON→ contract terms**

- origin: `gold_v1_migrated` · category: `stated_dependency_non_system_endpoints`
- document: Support SLA Policy by Customer Tier (Hosted, Dedicated, Private, Enterprise) (`confluence`, chars 9734–9838)

**Source context**

> …emind after **2 business days** - If the customer responds with partial info, move back to **In Progress** and re-commit to the next update time.  ---  ## Credits requests (guidance + approvals) ### Principles - Do **not** promise credits in a Support ticket.  《- Credits decisions depend on: contract terms, measured impact, prior credits, and Finance/CS approvals.》  - Support’s responsibility is to provide an accurate timeline and impact summary and route the request correctly.  ### When to route for credits consideration Route to CS lead / account team when any of the following are true: - Customer explicitly requests c…

**Proposed labels**

| dimension | proposed |
|---|---|
| relationship_present | yes |
| endpoint_identity_correct | yes |
| predicate_supported | yes |
| direction_correct | yes |
| modality | asserted |
| source_support | supported |
| technical_impact_eligible | no |
| **strong_impact_eligible** | **no** |

*Rationale:* A correct, asserted DEPENDS_ON, but neither endpoint is a system component. A change cannot propagate through 'contract terms'. Guidelines clause 6: the predicate policy alone would admit this, and it must not.

*Validator (for comparison only, not a label):* `source_backed`, eligible=`True`, predicate=`supported`, direction=`as_stated`

- [ ] confirmed  - [ ] corrected  - [ ] needs second review

---

## 2. `gold_00511954eb10e802` ⚠ VALIDATOR ADMITS, LABEL SAYS NO

**Restore time —DEPENDS_ON→ data size**

- origin: `quote_first_occurrence` · category: `stated_dependency_non_system_endpoints`
- document: Private upgrades technical deep dive (design partner) - upgrade plan, backups, rollback (`fireflies`, chars 24110–24160)

**Source context**

> …beta: if upgrade fails, we can restore to pre-upgrade state within the maintenance window. That’s the goal.  [22:58] Jake Miller: Like < 60 minutes to restore.  [23:01] Marisol Chen: And evidence of what happened.  [23:04] Sean Gallagher: We can aim for that.  《Restore time depends on backup type and data size.》   [23:11] Irene Choi: We might want to measure your DB size and estimate restore time.  [23:15] Evan Wu: It’s around 180 GB.  [23:18] Irene Choi: Okay, logical restore might be slower. Snapshot restore would be faster if available.  [23:26] Evan Wu: In our Cep…

**Proposed labels**

| dimension | proposed |
|---|---|
| relationship_present | yes |
| endpoint_identity_correct | yes |
| predicate_supported | yes |
| direction_correct | yes |
| modality | asserted |
| source_support | supported |
| technical_impact_eligible | no |
| **strong_impact_eligible** | **no** |

*Rationale:* Linguistically a perfect DEPENDS_ON. But 'Restore time' is a measured duration and 'data size' a property; neither is a component a change propagates through. Second instance of the 'Credits decisions' class, and this one the current policy would admit.

*Validator (for comparison only, not a label):* `source_backed`, eligible=`True`, predicate=`supported`, direction=`as_stated`

- [ ] confirmed  - [ ] corrected  - [ ] needs second review

---

## 3. `gold_b250a28a37494b49` ⚠ VALIDATOR ADMITS, LABEL SAYS NO

**Restore time —DEPENDS_ON→ backup type**

- origin: `quote_first_occurrence` · category: `stated_dependency_non_system_endpoints`
- document: Private upgrades technical deep dive (design partner) - upgrade plan, backups, rollback (`fireflies`, chars 24110–24160)

**Source context**

> …beta: if upgrade fails, we can restore to pre-upgrade state within the maintenance window. That’s the goal.  [22:58] Jake Miller: Like < 60 minutes to restore.  [23:01] Marisol Chen: And evidence of what happened.  [23:04] Sean Gallagher: We can aim for that.  《Restore time depends on backup type and data size.》   [23:11] Irene Choi: We might want to measure your DB size and estimate restore time.  [23:15] Evan Wu: It’s around 180 GB.  [23:18] Irene Choi: Okay, logical restore might be slower. Snapshot restore would be faster if available.  [23:26] Evan Wu: In our Cep…

**Proposed labels**

| dimension | proposed |
|---|---|
| relationship_present | yes |
| endpoint_identity_correct | yes |
| predicate_supported | yes |
| direction_correct | yes |
| modality | asserted |
| source_support | supported |
| technical_impact_eligible | no |
| **strong_impact_eligible** | **no** |

*Rationale:* Same span, second object. Correctly split into two occurrences by the extractor. Same type objection.

*Validator (for comparison only, not a label):* `source_backed`, eligible=`True`, predicate=`supported`, direction=`as_stated`

- [ ] confirmed  - [ ] corrected  - [ ] needs second review

---

## 4. `gold_54990734d2303dc5` ⚠ VALIDATOR ADMITS, LABEL SAYS NO

**It —DEPENDS_ON→ where you are**

- origin: `source_derived` · category: `cue_without_entities`
- document: Private upgrades technical deep dive (design partner) - upgrade plan, backups, rollback (`fireflies`, chars 10799–10851)

**Source context**

> … [09:05] Fatima Noor: Yep. We’re adding explicit timeouts and fail-fast behavior. And more importantly we persist state so if it fails, the rollback command knows what happened.  [09:18] Jake Miller: What does rollback actually do? Like “helm rollback” only?   《[09:22] Sean Gallagher: It depends on where you are.》  If it’s an early failure before migrations, it’s basically revert chart versions. If migrations have run, rollback may involve restoring from backups or switching to a compatible older app version that can still read the newer schema (that’s the backwards-com…

**Proposed labels**

| dimension | proposed |
|---|---|
| relationship_present | no |
| endpoint_identity_correct | no |
| predicate_supported | no |
| direction_correct | unclear |
| modality | unclear |
| source_support | unsupported |
| technical_impact_eligible | no |
| **strong_impact_eligible** | **no** |

*Rationale:* Contains 'depends on' and nothing else of use. Both endpoints are pronouns. Correctly skipped by both extractors; counting it as a recall miss would be wrong.

*Validator (for comparison only, not a label):* `source_backed`, eligible=`True`, predicate=`supported`, direction=`as_stated`

- [ ] confirmed  - [ ] corrected  - [ ] needs second review

---

## 5. `gold_dd925826738fca46` ⚠ VALIDATOR ADMITS, LABEL SAYS NO

**rollback —DEPENDS_ON→ restore**

- origin: `source_derived` · category: `conditional_technical_requirement`
- document: Private upgrades technical deep dive (design partner) - upgrade plan, backups, rollback (`fireflies`, chars 11261–11345)

**Source context**

> … or switching to a compatible older app version that can still read the newer schema (that’s the backwards-compat work).  [09:41] Priya Raman: And if you can’t go back, you’ll tell us?  [09:44] Sean Gallagher: Exactly. The plan has rollback metadata per step.  《Some steps are “non-reversible” and then rollback requires restore, not just “undo.”》   [09:55] Marisol Chen: That needs to be very clear. We can’t have ambiguity in a change window.  [09:59] Markus Klein: Agree. That’s why the plan is meant to be human-readable too, not just machine.  [10:04] Evan Wu: Also, artifact mismatch is a common proble…

**Proposed labels**

| dimension | proposed |
|---|---|
| relationship_present | yes |
| endpoint_identity_correct | yes |
| predicate_supported | yes |
| direction_correct | yes |
| modality | conditional |
| source_support | ambiguous |
| technical_impact_eligible | no |
| **strong_impact_eligible** | **no** |

*Rationale:* A genuine requirement, but scoped by 'some steps are non-reversible and then'. It holds in a subset of cases, so it is conditional rather than asserted. Missed by both extractors; a defensible miss.

*Validator (for comparison only, not a label):* `source_backed`, eligible=`True`, predicate=`supported`, direction=`as_stated`

- [ ] confirmed  - [ ] corrected  - [ ] needs second review

---

## 6. `gold_f33ef431aca3498d` ⚠ VALIDATOR ADMITS, LABEL SAYS NO

**security questionnaire —DEPENDS_ON→ audit log delivery details**

- origin: `source_derived` · category: `process_requirement_not_technical`
- document: SOP: intake and coordination for customer-managed audit log export requests (`confluence`, chars 298–397)

**Source context**

> …mer Success (CS) and Support intake, scope, and coordinate **customer-managed audit log export** requests across Hosted, Dedicated, and Private deployments.  # When to use - A customer asks to export Redwood audit logs to their cloud storage or SIEM pipeline.  《- A security questionnaire requires audit log delivery details and customer wants automated export.》   # Request intake checklist (CS/Support) Collect the following in the internal-support Jira ticket: - Customer company - Deployment mode: Hosted | Dedicated | Private - Regions in use - Desired sink: S3 | GCS | Azure Blob - Destination details:   - bucket/con…

**Proposed labels**

| dimension | proposed |
|---|---|
| relationship_present | yes |
| endpoint_identity_correct | yes |
| predicate_supported | yes |
| direction_correct | yes |
| modality | asserted |
| source_support | supported |
| technical_impact_eligible | no |
| **strong_impact_eligible** | **no** |

*Rationale:* A real, asserted requirement between a document and the information it needs. Not a technical dependency: no code change propagates along this edge. Third instance of the business/process class.

*Validator (for comparison only, not a label):* `source_backed`, eligible=`True`, predicate=`supported`, direction=`as_stated`

- [ ] confirmed  - [ ] corrected  - [ ] needs second review

---

## 7. `gold_22e9fe58b5d289a9` ⚠ VALIDATOR REFUSES, LABEL SAYS YES

**Private control-plane components —AFFECTS→ events**

- origin: `gold_v1_migrated` · category: `passive_voice_correct_direction`
- document: Security review - Private upgrades: audit logs, backup encryption, rollback evidence (Cascade) (`fireflies`, chars 4928–5062)

**Source context**

> …, rollback.step.completed, rollback.completed.  [02:19] Daniel Cho: When you say audit events, is this in your control plane or in the Private cluster?  [02:24] Kevin Osei: In Private deployments we treat audit logs as first-class in the customer environment.  《So the events are emitted by the Private control-plane components running in your cluster, and they can be forwarded out to your SIEM.》  For VPC, you can also mirror to your logging stack—CloudWatch or Splunk.  [02:41] Daniel Cho: That’s good. We need logs to stay inside our account. Forwarding is fine as long as we control the destination.  [02:48] Priya Nair: We also need actor attribution. …

**Proposed labels**

| dimension | proposed |
|---|---|
| relationship_present | yes |
| endpoint_identity_correct | yes |
| predicate_supported | yes |
| direction_correct | yes |
| modality | asserted |
| source_support | supported |
| technical_impact_eligible | yes |
| **strong_impact_eligible** | **yes** |

*Rationale:* Passive voice: the components are the actor even though 'events' appears first. Subject and object as given are correct. A positional direction rule would read this backwards.

*Validator (for comparison only, not a label):* `extracted_not_verified`, eligible=`False`, predicate=`not_supported`, direction=`unclear`

- [ ] confirmed  - [ ] corrected  - [ ] needs second review

---

## 8. `gold_d1ccea06dd07a5a7` ⚠ VALIDATOR REFUSES, LABEL SAYS YES

**pre-upgrade jobs —AFFECTS→ Helm**

- origin: `quote_first_occurrence` · category: `causal_sequence_supported`
- document: Private upgrades technical deep dive (design partner) - upgrade plan, backups, rollback (`fireflies`, chars 2906–2956)

**Source context**

> … etcd snapshots and PV snapshots where we can, but not all clusters have the same storage. Sometimes we revert the whole node pool image. It’s… it’s messy.  [01:01] Evan Wu: Yeah and the charts have hooks but they don’t always run in the order we expect. Like  《pre-upgrade jobs time out and then Helm rolls back》  but the DB already got migrated.  [01:16] Sean Gallagher: Yep, that’s the exact class of issue we’re trying to kill. Partial upgrades + schema migration side effects.  [01:23] Markus Klein: Great context. Fatima, do you wanna give the 2-minute overview of the…

**Proposed labels**

| dimension | proposed |
|---|---|
| relationship_present | yes |
| endpoint_identity_correct | yes |
| predicate_supported | yes |
| direction_correct | yes |
| modality | asserted |
| source_support | supported |
| technical_impact_eligible | yes |
| **strong_impact_eligible** | **yes** |

*Rationale:* 'X times out and then Y rolls back' is a stated causal sequence, which is what AFFECTS means. Both endpoints are real parts of the upgrade machinery, so a change can propagate. The clearest true positive in the arm.

*Validator (for comparison only, not a label):* `extracted_not_verified`, eligible=`False`, predicate=`not_supported`, direction=`unclear`

- [ ] confirmed  - [ ] corrected  - [ ] needs second review

---

## 9. `gold_30cdd0da796d0ea9`

**incident response —CALLS→ Engineering**

- origin: `gold_v1_migrated` · category: `conditional_process_routing`
- document: Support SLA Policy by Customer Tier (Hosted, Dedicated, Private, Enterprise) (`confluence`, chars 8282–8418)

**Source context**

> …ed/Private/Enterprise:**   - **P0/P1:** covered **24/7** for acknowledgement, coordination, and customer updates.   - **P2–P4:** handled during **business hours** unless explicitly upgraded to P0/P1. - **Self-serve:**   - Default is **business hours only**.    《- If a widespread incident is detected after-hours via monitoring/on-call processes, incident response proceeds through Engineering/SRE.》  Support will provide customer updates when staffed; do not promise 24/7 comms for Self-serve.  ### Handoffs and continuity - Use the escalation playbook handoff rules: summarize current state, what changed since last update, customer impact statement, and nex…

**Proposed labels**

| dimension | proposed |
|---|---|
| relationship_present | yes |
| endpoint_identity_correct | ambiguous |
| predicate_supported | no |
| direction_correct | yes |
| modality | conditional |
| source_support | unsupported |
| technical_impact_eligible | no |
| **strong_impact_eligible** | **no** |

*Rationale:* 'proceeds through' is process routing, not invocation. 'Engineering/SRE' is a slash-joined pair of two teams, so the object is ambiguous. Conditional clause.

*Validator (for comparison only, not a label):* `extracted_not_verified`, eligible=`False`, predicate=`not_supported`, direction=`unclear`

- [ ] confirmed  - [ ] corrected  - [ ] needs second review

---

## 10. `gold_5976f9afd3e085a4`

**mitigation —DEPENDS_ON→ config change**

- origin: `gold_v1_migrated` · category: `conditional_requirement`
- document: Support SLA Policy by Customer Tier (Hosted, Dedicated, Private, Enterprise) (`confluence`, chars 6454–6564)

**Source context**

> …d risk is high. | | **P1** | Escalate if: sustained errors/latency beyond 30 minutes affecting multiple customers OR no meaningful next step after 1 BH. | Escalate if no mitigation path within 60 min or if dashboard signals indicate continued customer impact.  《| Escalate if mitigation requires config change/rollback or installer/deploy actions beyond Support playbooks.》  | Escalate if customer indicates business-critical impact, legal/compliance risk, or explicit SLA language invoked. | | **P2–P4** | Escalate only when: reproducible product defect with clear evidence, or repeated tickets indicate a known issue needing publica…

**Proposed labels**

| dimension | proposed |
|---|---|
| relationship_present | yes |
| endpoint_identity_correct | no |
| predicate_supported | yes |
| direction_correct | yes |
| modality | conditional |
| source_support | unsupported |
| technical_impact_eligible | no |
| **strong_impact_eligible** | **no** |

*Rationale:* 'requires' is real but sits inside an 'if' clause describing when to escalate. 'mitigation' is not a named entity. Conditional, so not an asserted fact.

*Validator (for comparison only, not a label):* `extracted_not_verified`, eligible=`False`, predicate=`not_supported`, direction=`unclear`

- [ ] confirmed  - [ ] corrected  - [ ] needs second review

---

## 11. `gold_5a672a016a00fcce`

**Redwood Inference —DEPENDS_ON→ AWS Marketplace**

- origin: `gold_v1_migrated` · category: `procurement_mislabelled_as_dependency`
- document: Northpeak Analytics - procurement via AWS Marketplace (security + next steps) (`fireflies`, chars 9–168)

**Source context**

> summary:  《Northpeak Analytics wants to purchase Redwood Inference through AWS Marketplace (preferably via private offer) so spend can count toward their AWS commitments.》  They asked detailed security questionnaire items (SOC 2 posture, encryption/KMS, retention, audit logs, data residency, incident response, SSO/RBAC) and clarified shared responsibility for Hosted vs Dedicated vs Private. Redwood outlined marketplace subscript…

**Proposed labels**

| dimension | proposed |
|---|---|
| relationship_present | no |
| endpoint_identity_correct | ambiguous |
| predicate_supported | no |
| direction_correct | unclear |
| modality | planned |
| source_support | unsupported |
| technical_impact_eligible | no |
| **strong_impact_eligible** | **no** |

*Rationale:* Same span, wrong predicate. Buying a product through a marketplace is not a runtime dependency on it. Must not enter an impact path.

*Validator (for comparison only, not a label):* `ambiguous`, eligible=`False`, predicate=`uncertain`, direction=`unclear`

- [ ] confirmed  - [ ] corrected  - [ ] needs second review

---

## 12. `gold_77d9e892c2f7927d`

**Dedicated —PART_OF_SYSTEM→ product surface**

- origin: `gold_v1_migrated` · category: `slash_joined_not_a_path`
- document: Support SLA Policy by Customer Tier (Hosted, Dedicated, Private, Enterprise) (`confluence`, chars 10416–10490)

**Source context**

> …here is clear unavailability/degradation beyond SLO targets. - Enterprise account signals renewal risk due to operational impact.  ### What Support should provide (copy/paste) Include in the internal escalation summary: - Ticket ID(s) and incident/bridge link  《- Affected product surface (Hosted/Dedicated/Private), region(s), model(s)》  - Impact window (start/end time in UTC) and customer-confirmed symptoms - Mitigation steps attempted and final resolution state - Comms timeline (first response time, update cadence adherence) - Any contractual notes (if known) + link to CRM record  ### Appro…

**Proposed labels**

| dimension | proposed |
|---|---|
| relationship_present | unclear |
| endpoint_identity_correct | yes |
| predicate_supported | no |
| direction_correct | unclear |
| modality | asserted |
| source_support | not_enough_context |
| technical_impact_eligible | no |
| **strong_impact_eligible** | **no** |

*Rationale:* KEY CASE for the path-fragment rule. 'Dedicated' is a genuine product tier here, not a directory, even though it is surrounded by slashes. A rule that rejects any slash-adjacent name as a path fragment will wrongly discard this mention. The predicate is still unsupported: it is a form field, not a statement.

*Validator (for comparison only, not a label):* `ambiguous`, eligible=`False`, predicate=`not_supported`, direction=`unclear`

- [ ] confirmed  - [ ] corrected  - [ ] needs second review

---

## 13. `gold_79049f875b1832f6`

**Redwood —DEPENDS_ON→ log event signing**

- origin: `gold_v1_migrated` · category: `negation`
- document: Security review - Private upgrades: audit logs, backup encryption, rollback evidence (Cascade) (`fireflies`, chars 17346–17421)

**Source context**

> … mid-way?  [15:36] Naomi Feldman: Yes. rollback.invoked is emitted at start, then rollback.step events. If it fails, rollback.failed with reason. That’s the intention.  [15:48] Daniel Cho: Okay.  [15:50] Samir Gupta: On tamper evidence: do you sign the logs?   《[15:54] Marcus Lin: We do not cryptographically sign every log event today.》  In practice customers rely on their centralized log pipeline with access controls and immutability. For on-prem, we’re exploring signing the upgrade plan artifact itself (manifest signature). But per-event log signing is heavy.  [16:16] Priya Nair: That’s acc…

**Proposed labels**

| dimension | proposed |
|---|---|
| relationship_present | no |
| endpoint_identity_correct | no |
| predicate_supported | no |
| direction_correct | unclear |
| modality | negated |
| source_support | unsupported |
| technical_impact_eligible | no |
| **strong_impact_eligible** | **no** |

*Rationale:* Explicitly denies the capability exists. 'We' is not resolved to an entity in the span. Must never become a positive dependency.

*Validator (for comparison only, not a label):* `ambiguous`, eligible=`False`, predicate=`not_supported`, direction=`unclear`

- [ ] confirmed  - [ ] corrected  - [ ] needs second review

---

## 14. `gold_7d8d68e5a92d68ea`

**Redwood Inference —DEPENDS_ON→ customer data**

- origin: `gold_v1_migrated` · category: `negation`
- document: Northpeak Analytics - procurement via AWS Marketplace (security + next steps) (`fireflies`, chars 8141–8282)

**Source context**

> …mmend Private (VPC) where key management and network boundaries are customer-controlled.  [04:17] Ravi Deshpande: Data retention: do you store prompts and completions? If yes, default retention and can we set it to zero. [04:26] Naomi Feldman: Great question.  《By default we retain limited request metadata for operational purposes and abuse prevention, and we do not use customer data to train models.》  For content retention—prompts/outputs—we have configuration knobs depending on the product mode. We can support reduced retention and in some cases “no storage” modes with logging disabled except what’s required for billing and security. [04:49] Ravi Deshpand…

**Proposed labels**

| dimension | proposed |
|---|---|
| relationship_present | no |
| endpoint_identity_correct | ambiguous |
| predicate_supported | no |
| direction_correct | unclear |
| modality | negated |
| source_support | unsupported |
| technical_impact_eligible | no |
| **strong_impact_eligible** | **no** |

*Rationale:* The clause about customer data is negated. A validator that reads only 'retain ... metadata' could wrongly assert a positive data dependency.

*Validator (for comparison only, not a label):* `ambiguous`, eligible=`False`, predicate=`not_supported`, direction=`unclear`

- [ ] confirmed  - [ ] corrected  - [ ] needs second review

---

## 15. `gold_964e004bb81d98dc`

**Redwood —DEPENDS_ON→ GCP Marketplace team**

- origin: `gold_v1_migrated` · category: `generic_cooccurrence`
- document: GCP Marketplace onboarding + billing review (Redwood Inference) (`fireflies`, chars 9–190)

**Source context**

> summary:  《Redwood and the GCP Marketplace team reviewed how Redwood’s new marketplace SKUs map to GCP billing dimensions (usage-based token/embedding meters vs subscription/commit dimensions)》 , and what identifiers must be carried end-to-end (consumerId/entitlement) to ensure correct metering. GCP emphasized keeping dimension names stable, ensuring aggregation and rounding are consistent, and making the onboarding flow resilient to entitlement prop…

**Proposed labels**

| dimension | proposed |
|---|---|
| relationship_present | no |
| endpoint_identity_correct | ambiguous |
| predicate_supported | no |
| direction_correct | unclear |
| modality | asserted |
| source_support | unsupported |
| technical_impact_eligible | no |
| **strong_impact_eligible** | **no** |

*Rationale:* Both parties attended a review. Meeting together is not a dependency. The canonical co-occurrence false positive.

*Validator (for comparison only, not a label):* `ambiguous`, eligible=`False`, predicate=`not_supported`, direction=`unclear`

- [ ] confirmed  - [ ] corrected  - [ ] needs second review

---

## 16. `gold_9c4d66092de19235`

**marketplace subscription —DEPENDS_ON→ entitlement**

- origin: `gold_v1_migrated` · category: `arrow_notation_not_prose`
- document: Northpeak Analytics - procurement via AWS Marketplace (security + next steps) (`fireflies`, chars 390–527)

**Source context**

> …an count toward their AWS commitments. They asked detailed security questionnaire items (SOC 2 posture, encryption/KMS, retention, audit logs, data residency, incident response, SSO/RBAC) and clarified shared responsibility for Hosted vs Dedicated vs Private.  《Redwood outlined marketplace subscription → entitlement → Redwood org provisioning flow and noted typical entitlement propagation delays.》  Next steps include sending the marketplace security packet, confirming which SKU matches their target deployment (Hosted initially; Dedicated later), and starting an AWS private offer request with required buyer details.  topics: Why AWS Marketplace purchase …

**Proposed labels**

| dimension | proposed |
|---|---|
| relationship_present | unclear |
| endpoint_identity_correct | unclear |
| predicate_supported | no |
| direction_correct | unclear |
| modality | asserted |
| source_support | not_enough_context |
| technical_impact_eligible | no |
| **strong_impact_eligible** | **no** |

*Rationale:* An arrow diagram inside prose. It may describe ordering rather than dependency, and the sentence does not say which. Needs the surrounding transcript to settle.

*Validator (for comparison only, not a label):* `extracted_not_verified`, eligible=`False`, predicate=`not_supported`, direction=`unclear`

- [ ] confirmed  - [ ] corrected  - [ ] needs second review

---

## 17. `gold_b6fb020435ac3676`

**Northpeak Analytics —PROCURED_VIA→ AWS Marketplace**

- origin: `gold_v1_migrated` · category: `procurement_intent`
- document: Northpeak Analytics - procurement via AWS Marketplace (security + next steps) (`fireflies`, chars 9–168)

**Source context**

> summary:  《Northpeak Analytics wants to purchase Redwood Inference through AWS Marketplace (preferably via private offer) so spend can count toward their AWS commitments.》  They asked detailed security questionnaire items (SOC 2 posture, encryption/KMS, retention, audit logs, data residency, incident response, SSO/RBAC) and clarified shared responsibility for Hosted vs Dedicated vs Private. Redwood outlined marketplace subscript…

**Proposed labels**

| dimension | proposed |
|---|---|
| relationship_present | yes |
| endpoint_identity_correct | yes |
| predicate_supported | yes |
| direction_correct | yes |
| modality | planned |
| source_support | ambiguous |
| technical_impact_eligible | no |
| **strong_impact_eligible** | **no** |

*Rationale:* KEY CASE. 'wants to purchase' is an intention, not a completed procurement, so modality is planned rather than asserted. The G2.2 pilot graded this exact triple source_backed, which means the validator's modality list misses 'wants to'.

*Validator (for comparison only, not a label):* `extracted_not_verified`, eligible=`False`, predicate=`uncertain`, direction=`unclear`

- [ ] confirmed  - [ ] corrected  - [ ] needs second review

---

## 18. `gold_babc004a482a81d6`

**events —AFFECTS→ Private control-plane components**

- origin: `gold_v1_migrated` · category: `passive_voice_reversed`
- document: Security review - Private upgrades: audit logs, backup encryption, rollback evidence (Cascade) (`fireflies`, chars 4928–5062)

**Source context**

> …, rollback.step.completed, rollback.completed.  [02:19] Daniel Cho: When you say audit events, is this in your control plane or in the Private cluster?  [02:24] Kevin Osei: In Private deployments we treat audit logs as first-class in the customer environment.  《So the events are emitted by the Private control-plane components running in your cluster, and they can be forwarded out to your SIEM.》  For VPC, you can also mirror to your logging stack—CloudWatch or Splunk.  [02:41] Daniel Cho: That’s good. We need logs to stay inside our account. Forwarding is fine as long as we control the destination.  [02:48] Priya Nair: We also need actor attribution. …

**Proposed labels**

| dimension | proposed |
|---|---|
| relationship_present | yes |
| endpoint_identity_correct | yes |
| predicate_supported | yes |
| direction_correct | no |
| modality | asserted |
| source_support | unsupported |
| technical_impact_eligible | no |
| **strong_impact_eligible** | **no** |

*Rationale:* The reversed reading of the row above. Events do not emit components. This is the direction trap that surface order creates.

*Validator (for comparison only, not a label):* `extracted_not_verified`, eligible=`False`, predicate=`not_supported`, direction=`unclear`

- [ ] confirmed  - [ ] corrected  - [ ] needs second review

---

## 19. `gold_d9cfe70d8dfcb472`

**Dedicated —PART_OF_SYSTEM→ Enterprise**

- origin: `gold_v1_migrated` · category: `slash_joined_not_a_path`
- document: Support SLA Policy by Customer Tier (Hosted, Dedicated, Private, Enterprise) (`confluence`, chars 9374–9456)

**Source context**

> …egion, model/version)   - why it’s needed   - a suggested safe way to share (no secrets; redact tokens) - **SLA clock policy (internal):** While Waiting on Customer, we do not count the period toward “next update due,” but we still send a reminder per tier:    《- Enterprise/Dedicated/Private: remind after **1 business day** (or sooner for P1)》    - Self-serve: remind after **2 business days** - If the customer responds with partial info, move back to **In Progress** and re-commit to the next update time.  ---  ## Credits requests (guidance + approvals) ### Principles - Do **not** promise credits in …

**Proposed labels**

| dimension | proposed |
|---|---|
| relationship_present | no |
| endpoint_identity_correct | yes |
| predicate_supported | no |
| direction_correct | unclear |
| modality | asserted |
| source_support | unsupported |
| technical_impact_eligible | no |
| **strong_impact_eligible** | **no** |

*Rationale:* A slash-joined enumeration of sibling tiers. Siblings in a list are not components of one another.

*Validator (for comparison only, not a label):* `ambiguous`, eligible=`False`, predicate=`not_supported`, direction=`unclear`

- [ ] confirmed  - [ ] corrected  - [ ] needs second review

---

## 20. `gold_dabb3a19b6f28817`

**Support —CALLS→ Private Deployments**

- origin: `gold_v1_migrated` · category: `imperative_no_subject`
- document: Support SLA Policy by Customer Tier (Hosted, Dedicated, Private, Enterprise) (`confluence`, chars 5963–6042)

**Source context**

> …th/outage patterns, (4) safety/compliance concern. Start Support bridge and move to **#incidents** if it qualifies as an incident. | **Page immediately** per routing matrix. Start Support bridge within 15 min. If SRE declares incident, move to **#incidents**.  《| **Page immediately** to Private Deployments/Platform on-call + SRE as needed.》  Start bridge within 15 min. | **Page immediately** + notify CS lead. Start bridge within 15 min. Consider executive escalation protocol if revenue/brand risk is high. | | **P1** | Escalate if: sustained errors/latency beyond 30 minutes affecting multiple cust…

**Proposed labels**

| dimension | proposed |
|---|---|
| relationship_present | no |
| endpoint_identity_correct | no |
| predicate_supported | no |
| direction_correct | unclear |
| modality | unclear |
| source_support | unsupported |
| technical_impact_eligible | no |
| **strong_impact_eligible** | **no** |

*Rationale:* An imperative instruction with no grammatical subject. 'Support' does not appear in the span at all, so no relationship between the two named entities is stated.

*Validator (for comparison only, not a label):* `extracted_not_verified`, eligible=`False`, predicate=`not_supported`, direction=`unclear`

- [ ] confirmed  - [ ] corrected  - [ ] needs second review

---

## 21. `gold_e06b12ba3e761f75`

**Broad impact —DEPENDS_ON→ public comms**

- origin: `gold_v1_migrated` · category: `hypothetical_requirement`
- document: Executive Escalation Protocol (Support/CS → Leadership) (`confluence`, chars 2839–2946)

**Source context**

> …alation Initiate an exec escalation if **any** of the triggers below are met.  ### A) Severity / customer impact triggers Escalate when any of the following are true: 1) **P0/P1 for an Enterprise, Dedicated, or Private customer** with material business impact  《2) Broad impact across multiple customers/regions that may require **public comms** (status page or banner)》  3) Incident duration is likely to exceed customer expectations (see SLA policy) and requires leadership visibility 4) Security/compliance risk is suspected (e.g., audit log integrity concerns, access/auth anomalies)  ### B) Contractual / SLA / financial trigg…

**Proposed labels**

| dimension | proposed |
|---|---|
| relationship_present | unclear |
| endpoint_identity_correct | no |
| predicate_supported | unclear |
| direction_correct | unclear |
| modality | hypothetical |
| source_support | unsupported |
| technical_impact_eligible | no |
| **strong_impact_eligible** | **no** |

*Rationale:* 'may require' is hypothetical. Neither 'Broad impact' nor 'public comms' is an entity; this is a criterion in a checklist, not a dependency.

*Validator (for comparison only, not a label):* `extracted_not_verified`, eligible=`False`, predicate=`uncertain`, direction=`unclear`

- [ ] confirmed  - [ ] corrected  - [ ] needs second review

---

## 22. `gold_ebdeb9c6ac5d3940`

**Redwood Inference —OWNS→ Support SLAs**

- origin: `gold_v1_migrated` · category: `cross_type_ambiguity`
- document: Support SLA Policy by Customer Tier (Hosted, Dedicated, Private, Enterprise) (`confluence`, chars 11–133)

**Source context**

> ## Purpose  《This page defines Redwood Inference Support SLAs by customer tier (Self-serve Hosted API, Dedicated, Private, Enterprise).》  It standardizes: - **First response targets** (time to first human acknowledgement) - **Update cadence** (how often we provide meaningful progress updates) - **Escalation thresholds** (when Support must page Engineering/SRE and/or start a bridge) - **After-ho…

**Proposed labels**

| dimension | proposed |
|---|---|
| relationship_present | unclear |
| endpoint_identity_correct | ambiguous |
| predicate_supported | no |
| direction_correct | unclear |
| modality | asserted |
| source_support | ambiguous |
| technical_impact_eligible | no |
| **strong_impact_eligible** | **no** |

*Rationale:* 'Redwood Inference' is the company here, but the graph holds Team, Service and Customer nodes of that name and the sentence does not disambiguate. Must stay ambiguous, never auto-merged.

*Validator (for comparison only, not a label):* `ambiguous`, eligible=`False`, predicate=`not_supported`, direction=`unclear`

- [ ] confirmed  - [ ] corrected  - [ ] needs second review

---

## 23. `gold_f13189b2d41586d7`

**Support —OWNS→ customer communication**

- origin: `gold_v1_migrated` · category: `ownership_of_an_activity`
- document: Support SLA Policy by Customer Tier (Hosted, Dedicated, Private, Enterprise) (`confluence`, chars 4951–4995)

**Source context**

> … | **First response:** 2 business days \| **Updates:** as available | **First response:** 2 business days \| **Updates:** as available |  Notes: - For **Dedicated/Private/Enterprise P0/P1**, updates are expected **even if Engineering is still investigating**.  《Support owns keeping the customer looped in.》  - For **Self-serve**, Support does not run 24/7 coverage. If a Self-serve incident is **widespread** (multiple customers, multi-region, status-page-worthy), Support should follow the incident process and escalation triggers below.  ---  ## Escalation threshol…

**Proposed labels**

| dimension | proposed |
|---|---|
| relationship_present | yes |
| endpoint_identity_correct | no |
| predicate_supported | yes |
| direction_correct | yes |
| modality | asserted |
| source_support | ambiguous |
| technical_impact_eligible | no |
| **strong_impact_eligible** | **no** |

*Rationale:* 'owns' is stated and directed correctly, but the object as written ('customer communication') is a paraphrase of 'keeping the customer looped in', not a span entity. OWNS is not an impact predicate regardless.

*Validator (for comparison only, not a label):* `extracted_not_verified`, eligible=`False`, predicate=`not_supported`, direction=`unclear`

- [ ] confirmed  - [ ] corrected  - [ ] needs second review

---

## 24. `gold_c25df13974409e1e`

**installer —AFFECTS→ K8s version**

- origin: `quote_first_occurrence` · category: `wrong_predicate_checking_is_not_affecting`
- document: Private upgrades technical deep dive (design partner) - upgrade plan, backups, rollback (`fireflies`, chars 21250–21308)

**Source context**

> …sign, and then we validate.  [19:47] Fatima Noor: Makes sense.  [19:49] Evan Wu: Quick question: What about Kubernetes version compatibility? We’re on 1.28.  [19:55] Irene Choi: That should be supported. We’ll confirm with the matrix.  [19:59] Sean Gallagher:  《The installer will check K8s version as part of prechecks.》   [20:05] Priya Raman: Okay.  [20:06] Markus Klein: Any competitor solutions you evaluated for this? Just to understand baseline.  [20:12] Priya Raman: For inference we looked at Bedrock, Azure OpenAI, but we can’t use them. For internal we looked at KServe. B…

**Proposed labels**

| dimension | proposed |
|---|---|
| relationship_present | yes |
| endpoint_identity_correct | yes |
| predicate_supported | no |
| direction_correct | yes |
| modality | planned |
| source_support | unsupported |
| technical_impact_eligible | no |
| **strong_impact_eligible** | **no** |

*Rationale:* The installer READS the K8s version; it does not affect it. Reading a value is not change propagation, and the direction of impact would in fact be the reverse. 'will check' is also future tense.

*Validator (for comparison only, not a label):* `extracted_not_verified`, eligible=`False`, predicate=`not_supported`, direction=`unclear`

- [ ] confirmed  - [ ] corrected  - [ ] needs second review

---

## 25. `gold_8ea2d85efa38aadc`

**Oncall SRE —OWNS→ Redwood API**

- origin: `sdk_default_edge` · category: `fabricated_predicate_fact_does_not_match_triple`
- document: Go-Live Protocols: Cross-Org Communications & Escalation (`confluence`, chars 2681–2729)

**Source context**

> …- Primary communications protocol:   - All updates posted to #cs-<customer>-go-live every 10 minutes during the first hour, then every 30 minutes until stable.   - The CSM posts customer-facing status updates; technical details posted to private channel only.  《- Live monitoring dashboard (owner: Oncall SRE):》    - Tenant-specific dashboard showing throughput, p50/p95/p99 latency, error rate, KV cache hits, token consumption. - Escalation triggers (first responder must escalate within 5 minutes if triggered):   1) P0: service unavailable for customer routes — immedi…

**Proposed labels**

| dimension | proposed |
|---|---|
| relationship_present | no |
| endpoint_identity_correct | no |
| predicate_supported | no |
| direction_correct | unclear |
| modality | unclear |
| source_support | unsupported |
| technical_impact_eligible | no |
| **strong_impact_eligible** | **no** |

*Rationale:* The source says '- Live monitoring dashboard (owner: Oncall SRE):'. The SRE owns a DASHBOARD. The default extractor's own generated fact says the same thing, yet it wrote the edge against Redwood API. The triple and its justification disagree, and no sentence anywhere asserts SRE ownership of the API.

*Validator (for comparison only, not a label):* `extracted_not_verified`, eligible=`False`, predicate=`not_supported`, direction=`unclear`

- [ ] confirmed  - [ ] corrected  - [ ] needs second review

---

## 26. `gold_d08eab1dbf7dddb4`

**Customer —CALLS→ Redwood API**

- origin: `sdk_default_edge` · category: `arrow_notation_plausible_unverified`
- document: Go-Live Protocols: Cross-Org Communications & Escalation (`confluence`, chars 1781–1876)

**Source context**

> …for ingress, API contract verification.    - Oncall SRE/Platform owner: PagerDuty schedule and runbook owner.    - Slack channels: #cs-<customer>-go-live (private channel), #oncall-redwood, #se-ops. 2. Telemetry sanity checks — must pass before proceeding:     《- Synthetic journey (happy path) passes end-to-end: <customer> -> Redwood API -> response < 1s.》     - PromQL checks: error_rate/instance < 0.005 for 10m; p95_latency_query < 1500ms. 3. Canary plan and acceptance criteria    - Canary traffic: route 1% of production for 30 minutes with zero critical errors.    - Acceptance: no P0/P1 incidents during canary…

**Proposed labels**

| dimension | proposed |
|---|---|
| relationship_present | unclear |
| endpoint_identity_correct | yes |
| predicate_supported | unclear |
| direction_correct | yes |
| modality | asserted |
| source_support | not_enough_context |
| technical_impact_eligible | no |
| **strong_impact_eligible** | **no** |

*Rationale:* The default extractor's fact claims 'the customer routes requests to the Redwood API'. The nearest source text is an arrow diagram in a telemetry check. An arrow may denote a call or merely a sequence; the document does not say. The extractor recorded no quote, so this cannot be settled from its output at all.

*Validator (for comparison only, not a label):* `extracted_not_verified`, eligible=`False`, predicate=`not_supported`, direction=`unclear`

- [ ] confirmed  - [ ] corrected  - [ ] needs second review

---

## 27. `gold_1ab86a3b49a87674`

**non-resumable streams —DEPENDS_ON→ caller opt-in**

- origin: `source_derived` · category: `review_request_not_a_statement`
- document: typed errors + ergonomic iterable reconnect API across SDKs (`github`, chars 2493–2572)

**Source context**

> …/redwood/issue/ENG-1987/stream-reconnect-typed-errors (internal link).  review_comments: Ethan Park (request changes): The StreamIterable reconnect loop looks like it could retry non-idempotent streams when the model resumed in a different conversation state.  《Please add a guard for non-resumable streams or require explicit caller opt-in.》  Anya Patel (reply): Added an explicit 'resumable' flag to the StreamIterable constructor and documented the caller opt-in behavior. Default remains conservative (single reconnect only for resumable streams). Lina Gomez (nit): Could you flatten the error_code …

**Proposed labels**

| dimension | proposed |
|---|---|
| relationship_present | no |
| endpoint_identity_correct | no |
| predicate_supported | no |
| direction_correct | unclear |
| modality | desired |
| source_support | unsupported |
| technical_impact_eligible | no |
| **strong_impact_eligible** | **no** |

*Rationale:* A reviewer asking for a change to be made. Describes something that does not exist yet, so modality is 'desired'. Correctly skipped.

*Validator (for comparison only, not a label):* `extracted_not_verified`, eligible=`False`, predicate=`uncertain`, direction=`unclear`

- [ ] confirmed  - [ ] corrected  - [ ] needs second review

---

## 28. `gold_29aeb2cd014561d0`

**upgrade —DEPENDS_ON→ intermediate upgrades**

- origin: `source_derived` · category: `conditional_and_hypothetical`
- document: Private upgrades technical deep dive (design partner) - upgrade plan, backups, rollback (`fireflies`, chars 15158–15252)

**Source context**

> …  [13:31] Sean Gallagher: And prechecks can output severity: block / warn / info.  [13:36] Jake Miller: Version compatibility matrix—what’s supported? We’re usually behind.  [13:42] Sean Gallagher: Initially we’re optimizing for N-1 to N. Like one minor step.  《If you’re multiple versions behind, we might require intermediate upgrades, and we’ll flag it.》   [13:54] Priya Raman: That’s going to be a challenge. We’re on… I think 1.11? and you’re talking 1.14.  [14:00] Markus Klein: That’s good to know. For beta, we can target one hop to validate the machinery, but longer term we’ll add multi-hop guidance.  [14:10…

**Proposed labels**

| dimension | proposed |
|---|---|
| relationship_present | unclear |
| endpoint_identity_correct | no |
| predicate_supported | unclear |
| direction_correct | unclear |
| modality | hypothetical |
| source_support | unsupported |
| technical_impact_eligible | no |
| **strong_impact_eligible** | **no** |

*Rationale:* Both conditional ('if') and hedged ('might require'). Correctly skipped.

*Validator (for comparison only, not a label):* `extracted_not_verified`, eligible=`False`, predicate=`not_supported`, direction=`unclear`

- [ ] confirmed  - [ ] corrected  - [ ] needs second review

---

## 29. `gold_838f6c922f733240`

**rollback —DEPENDS_ON→ un-migrating data**

- origin: `source_derived` · category: `negation`
- document: Private upgrades technical deep dive (design partner) - upgrade plan, backups, rollback (`fireflies`, chars 5981–6095)

**Source context**

> …abase migrated? Was it halfway? And then we get stuck.  [04:08] Sean Gallagher: Right. So we’re defining “rollback hooks” as part of the plan. The critical part is: schema migrations have to be guarded. We’re implementing idempotency checks and lock timeouts.  《Also, we’re biasing to backwards-compatible changes when possible so rollback doesn’t require “un-migrating” data.》   [04:28] Jake Miller: That’s good in theory but we’ve seen migration jobs hold locks for a long time.  [04:32] Sean Gallagher: Yep. We’ve been tuning defaults—like statement timeouts and lock timeouts—so a bad migration doesn’t freeze the cluster. And the pre…

**Proposed labels**

| dimension | proposed |
|---|---|
| relationship_present | no |
| endpoint_identity_correct | yes |
| predicate_supported | no |
| direction_correct | unclear |
| modality | negated |
| source_support | unsupported |
| technical_impact_eligible | no |
| **strong_impact_eligible** | **no** |

*Rationale:* 'doesn't require' explicitly denies the dependency. Correctly skipped. A cue-only recall metric would wrongly score this as a miss.

*Validator (for comparison only, not a label):* `extracted_not_verified`, eligible=`False`, predicate=`not_supported`, direction=`unclear`

- [ ] confirmed  - [ ] corrected  - [ ] needs second review

---

## 30. `gold_b4798409b9ae2e8a`

**Hosted —DEPENDS_ON→ Eng Platform**

- origin: `source_derived` · category: `operational_routing_not_runtime_dependency`
- document: SOP: intake and coordination for customer-managed audit log export requests (`confluence`, chars 1659–1712)

**Source context**

> …gal/Privacy approval (conditional) Escalate to Legal/Privacy if: - cross-region export is requested - customer requests additional PII fields beyond standard audit schema - contract includes bespoke data residency clauses  # Execution routing After approvals:  《- Hosted: route to Eng Platform oncall / platform ops》  - Dedicated: route to Eng Infra - Private: route to Private Deployments engineering (and the customer’s operator)  # Customer communication template (email) Subject: Audit log export enablement – next steps  Body: - Thanks for the request. We can enable autom…

**Proposed labels**

| dimension | proposed |
|---|---|
| relationship_present | yes |
| endpoint_identity_correct | ambiguous |
| predicate_supported | no |
| direction_correct | unclear |
| modality | asserted |
| source_support | unsupported |
| technical_impact_eligible | no |
| **strong_impact_eligible** | **no** |

*Rationale:* Escalation routing: who to page for a Hosted issue. That is an ownership/triage fact, not a runtime dependency of Hosted on the team. 'Hosted' is also cross-type ambiguous in this corpus.

*Validator (for comparison only, not a label):* `ambiguous`, eligible=`False`, predicate=`supported`, direction=`as_stated`

- [ ] confirmed  - [ ] corrected  - [ ] needs second review

---

## 31. `gold_d035bd20bef08db8`

**Redwood Private —DEPENDS_ON→ KMS/HSM**

- origin: `source_derived` · category: `real_dependency_missed_by_both`
- document: Private upgrades technical deep dive (design partner) - upgrade plan, backups, rollback (`fireflies`, chars 9017–9154)

**Source context**

> …ike, pg_dump?  [07:16] Irene Choi: Yes, for Postgres. Or whatever backing DB is in your Private deployment—most folks are Postgres. Plus we back up config and the installer state.  [07:26] Priya Raman: What about secrets? We don’t want secrets copied around.   《[07:30] Irene Choi: We don’t copy raw secret values if we can avoid it; we store references and rely on your KMS/HSM for actual material.》  But for on-prem, it depends—if you’re using Kubernetes secrets, we need to be explicit about what’s included.  [07:46] Marisol Chen: Yeah, we use an internal secrets manager, not just K8s secrets. We can’t have the installer dumping secrets in cleartext.  [07…

**Proposed labels**

| dimension | proposed |
|---|---|
| relationship_present | yes |
| endpoint_identity_correct | ambiguous |
| predicate_supported | yes |
| direction_correct | yes |
| modality | asserted |
| source_support | ambiguous |
| technical_impact_eligible | yes |
| **strong_impact_eligible** | **no** |

*Rationale:* 'rely on your KMS/HSM for actual material' is a real runtime dependency and the strongest technical miss in the set. Not eligible as written because the subject is 'we', never resolved to a named entity in the span. A true recall loss, caused by pronoun subjects rather than by the quote requirement.

*Validator (for comparison only, not a label):* `extracted_not_verified`, eligible=`False`, predicate=`not_supported`, direction=`unclear`

- [ ] confirmed  - [ ] corrected  - [ ] needs second review

---
