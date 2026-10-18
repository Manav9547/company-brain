# SYNTHETIC TEST FIXTURE — NOT REAL COMPANY DATA

**This document is fictional.** Every component, person and incident below
was invented to exercise the Change Impact Radar evidence pipeline. It is
**not** drawn from EnterpriseRAG-Bench or any real corpus, and no result
derived from it may be presented as a finding about real company systems.

It is ingested only into the isolated graph `CompanyBrainChainFixture`.

Purpose: provide a source document that genuinely contains a two-edge
dependency chain with explicit, directional, technically meaningful
statements — plus negative controls the system must *not* promote.

---

## Payments platform — service topology notes

Source type: internal engineering wiki (fictional)
Owner: Payments Platform team (fictional)

### Overview

The payments platform is made up of three services. Checkout API accepts
customer payment requests at the edge. Ledger Service records every
settled transaction in the double-entry ledger. Vault Keystore holds the
encryption keys used to sign ledger entries.

### Stated dependencies

Checkout API depends on Ledger Service for every settled transaction.
Each payment request is written to the ledger synchronously before a
confirmation is returned to the customer.

Ledger Service depends on Vault Keystore for signing material. Every
ledger write is signed with a key fetched from Vault Keystore at write
time, and no entry is committed without a valid signature.

### Failure propagation

If Vault Keystore is unavailable, Ledger Service cannot sign entries and
fails closed. Checkout API then returns HTTP 503 to the customer, because
it cannot obtain a settled-transaction confirmation from Ledger Service.

### Negative control 1 — path prefix is not the subject

Files changed in this release: checkout-api/cmd/reconciler: the nightly
reconciler job queries Vault Keystore for key rotation metadata.

(The component performing the query is the *reconciler job*. "checkout-api"
appears only as a directory prefix. Checkout API itself does not query
Vault Keystore, and the system must not report that it does.)

### Negative control 2 — negated dependency

Checkout API does not depend on Reporting Warehouse. Settlement reporting
is produced asynchronously from a nightly ledger export, so a Reporting
Warehouse outage has no effect on the checkout path.

### Negative control 3 — hypothetical dependency

We may move Ledger Service onto Stream Bus next quarter if the write
volume keeps growing. Nothing depends on Stream Bus today.

### Negative control 4 — procurement is not a runtime dependency

Vault Keystore was procured through the CloudSecure Marketplace under an
annual agreement. The marketplace is a billing relationship only and is
not in the request path.

### Negative control 5 — mere co-occurrence

Checkout API and Reporting Warehouse were both reviewed in the Q3
architecture audit.

### Unrelated context

Priya Raman owns the Payments Platform runbook. Escalations go to the
payments on-call rota.
