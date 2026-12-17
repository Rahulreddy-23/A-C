# Architecture Decision Log

Append-only. Format: `ADR-NNN — Title` · date · status · context · decision · consequences.

## ADR-001 — Evidence graph first, LLM second
2026-10-12 · Accepted
- **Context:** Scoring weights traceability, workflow fit and sourced-vs-inferred accuracy at 70%.
- **Decision:** All IDs, links, counts and coverage are computed deterministically from an evidence graph. LLMs only write prose and suggestions as typed, cited claims that a validator checks.
- **Consequences:** Invented IDs are impossible by construction. The design is cheap, and prompts are portable across models.

## ADR-002 — Pull-request review as the change-tracking backbone; DOCX redlines on top
2026-10-12 · Accepted
- **Context:** Change tracking for human review is mandatory. Power Automate can fill Word templates but can't produce tracked changes.
- **Decision:** Generated documents (md + docx + manifest) go to a docs repo via ADO PRs. The PR diff is the redline, required reviewers handle review, and baseline tags mark approved versions. The reference implementation also emits DOCX with real tracked changes.
- **Consequences:** Works in both the reference implementation and Copilot Studio (ADO REST). DOCX redlines in Copilot Studio need an Azure Function or fall back to Word Compare.

## ADR-003 — Python reference implementation + Copilot Studio port pack
2026-10-12 · Accepted
- **Context:** The final submission must run in Copilot Studio. Prototyping uses paid APIs with a $5 budget per provider.
- **Decision:** Build a Python reference implementation and prompt lab. Prompts, specs, schemas and rules live as data, and each step is a pure JSON function so it maps 1:1 to flows and prompt tools. A port pack documents the mapping.
- **Consequences:** No second product to maintain. The port to Copilot Studio is mechanical.

## ADR-004 — Free ADO org on the CMMI process for development
2026-10-12 · Superseded by ADR-005
- **Context:** The hackathon dataset isn't available yet, and ADO integration is mandatory.
- **Decision:** Seed a free ADO org (CMMI process: Requirement, Risk, Review, Bug, Test Case) from a synthetic dataset. All mapping lives in `specs/ado_mapping.yaml`.
- **Consequences:** Real ADO integration is testable now. Swapping in the company process means changing config, not code.

## ADR-005 — Contract-faithful local ADO mock instead of a real org (for now)
2026-10-12 · Accepted · Supersedes ADR-004
- **Context:** No ADO org is available yet. ADO integration is mandatory and must be credible in the demo.
- **Decision:** Build `tools/mock_ado/`, a stdlib HTTP server implementing the subset of the ADO REST API (api-version 7.1) we use, with real response shapes, real revision history, git-backed repos, clickable HTML pages, scenario injection, and a PAT guardrail that refuses product writes outside the docs repo. The product's ADO adapter is the real one and points at `ADO_BASE_URL`. One contract test suite runs against the mock, and against a real org via `pytest -m live_ado`.
- **Consequences:** No dependency on credentials or network. The demo is deterministic and repeatable. Moving to a real org (M11) means changing config and running the seeder. Risk: the mock drifts from real ADO behavior, mitigated by following the official response shapes and running the live contract suite once an org exists.

## ADR-006 — Conservative pre-call reservations
2026-10-12 · Accepted
- **Context:** Paid requests may fail after consumption; token estimates must not allow budget overruns.
- **Decision:** Reserve cost using UTF-8 bytes as an upper bound on input tokens and the maximum output tokens. Persist under an exclusive file lock before the request; retain reservations after failures. The ledger reports reserved cost, not a fabricated invoice amount.
- **Consequences:** Budget enforcement is conservative. Models and prices remain config; owner verifies live pricing before live checks. External requests reject evidence not explicitly synthetic.

## ADR-007 — Structured provider output and settled spend
2026-10-12 · Accepted (owner requested R-003–R-005 fixes)
- **Context:** Current Haiku 5.5 rejects temperature zero and emits thinking blocks; successful requests expose actual usage. See https://platform.claude.com/docs/en/models/haiku-5-5/migration-guide and https://platform.claude.com/docs/en/models/haiku-5-5/overview.
- **Decision:** Both adapters request the claims JSON schema, reject truncation/refusal and return usage. Haiku uses low effort and default sampling (necessary exception to temperature zero requested by the owner); OpenAI uses temperature zero. SDK retries are disabled so one budget reservation covers one request. Successful usage settles reservations into actual_usd; failures retain reserved_usd. Persist actual + outstanding for cap enforcement.
- **Consequences:** Cache and validator provide repeatability for Haiku. Paid input is bounded to the configured small-prompt pricing tier. Credentials are read via config without entering process globals. No live calls have been made.

## ADR-008 — Synthetic fixture metadata and source-write guard
2026-10-12 · Accepted
- **Context:** The real org process has not been configured. Contracts must use ordinary ADO fields and Git transport.
- **Decision:** Encode stable IDs in DHF tags, fixture-only structured attributes in the description/comment following DHF-META, and typed Related relation names in DHF metadata. Use native Parent and Tests relation reference names where applicable. Device Git's pre-receive hook independently rejects non-seeder pushes. Public mock HTML contains only synthetic fixtures.
- **Consequences:** No custom ADO fields are required for the demo. Real-org field/tag mapping remains data configuration; source without synthetic markers cannot be sent to paid providers.

## ADR-009 — Immutable JSON snapshots and stable per-file revisions
2026-10-12 · Accepted
- **Context:** A commit affecting one unit must not mark all units changed. Pure JSON transformations must remain portable.
- **Decision:** Validate/normalize evidence, diff graphs and extract code as pure functions. SQLite persists complete immutable JSON snapshots transactionally. Git unit revision is its blob object ID, with citation URLs pinned to the last commit touching that file. Link changes also flag their source artifact.
- **Consequences:** Fixture/HTTP parity preserves semantic fields and source revisions, normalizing transport URL/native ID, retrieval time and link-evidence descriptions. Historical snapshots remain readable; selective impact can compare any pair.

## ADR-010 — Native ADO fields and explicit code traces
2026-10-12 · Accepted · Supersedes ADR-008's structured-attribute encoding
- **Context:** Reviewer R-009 showed that fixture JSON descriptions hid real integration problems; R-010 required substantive source evidence for credible DHF drafts.
- **Decision:** Normalize native rev/ChangedDate/revision-history, AreaPath, acceptance criteria, severity, state, residual-anomaly tags, test steps XML, completedDate, testRun, associatedBugs and PR work-item references. Configured work-item type pairs determine Related semantics. Extract explicit Implements annotations from unit source. Fixture metadata holds only the synthetic marker; stripping it changes no semantic graph data. Assigned fictional harm severities and their scale live in the risk fixture; sixteen safety modules now have substantive state, validation and recovery behavior.
- **Consequences:** G11 derives staleness from native completion times/history, with no verified_revision field. Ordinary source narratives retain context, measurable acceptance criteria, test steps, anomaly impact and ADR reasoning. Source schemas and area/tag mappings remain configurable. R-011 contract fixes are included while this area is being changed.

## ADR-011 — Declarative gaps and latest-result counts
2026-10-12 · Accepted
- **Context:** Trace quality must be measurable against independent planted issues and cope with retests.
- **Decision:** Store rule predicates in YAML and evaluate only explicit/human-confirmed links. RTM joins requirements to components, completed PRs, units, tests and the latest result for each case in a release. G11 compares native history/change time to the last pass time. All summary statistics are deterministic.
- **Consequences:** Sixteen findings exactly match eleven rule answer keys. Orphan tests still count in release totals but cannot improve requirement coverage. A retest replaces a case's prior result rather than inflating totals.

## ADR-012 — Bounded evidence packs and section manifests
2026-10-12 · Accepted
- **Context:** Narrative source text can name artifacts outside a query's initial selection. Each prompt must stay bounded without discarding referenced context.
- **Decision:** Named queries compute facts and expand source-body ID references. Partitioning preserves each artifact's referenced context within the conservative byte budget, failing explicitly on oversized artifacts. Claims pass the same unknown-ID, number, citation and kind rules on every provider. Sections store query fingerprints, cited revisions, rendered text and validation events.
- **Consequences:** Retrieval timestamps cannot invalidate response caches. Deterministic Markdown has exact golden comparisons. Single-section CLI runs support the owner-run cross-provider check without paying for a complete document.

## ADR-013 — Provider-compatible schemas and manual fallback
2026-10-12 · Accepted (R-019/R-020)
- **Context:** The live check found unsupported numeric bounds in Anthropic's schema and a refusal on residual anomalies.
- **Decision:** Strip numeric-bound keywords recursively from the provider schema, retaining Pydantic's local bounds. Refusal, truncation, malformed output, provider failure or exhausted drafting budget yields an ai_unavailable section with a manual-authoring placeholder, safe reason metadata and no automatic retry. The document and manifest still persist; the readiness gate blocks the section.
- **Consequences:** A refused section cannot become a completed draft. The single live residual-anomaly recheck still refused with category bio, so its placeholder is retained. Failed calls retain conservative ledger reservations. SDK failure metadata excludes provider messages and payloads.

## ADR-014 — Single-call synthesis and readable evidence views
2026-10-12 · Accepted (R-016/R-017/R-021/R-022/R-023)
- **Context:** The live conclusion restated requirements across many calls and misclassified coverage terminology as artifact IDs; provider errors also exposed message text.
- **Decision:** Scope conclusions to adverse outcomes, linked defects, open anomalies and deterministic gap/coverage facts. Purpose and conclusion use one bounded call; other sections may partition. Specs cap accepted claims globally; excess claims are rejected and audited. Model-facing views retain artifact IDs, body, revision and human-labelled properties. Numeric ID shapes and unit IDs are recognized, with explicit citations always checked against the pack. Table labels and columns come from specs; links belong in cells, displayed hashes are short, and manifests retain complete provenance. SDK errors become safe metadata; CLI diagnostics omit exception messages and show sanitized stack details only with --debug. Ledger entries retain previous token counters before accumulating new usage.
- **Consequences:** No cross-chunk citation loss in synthesis sections. Query and full provenance remain auditable even when compact provider inputs omit transport metadata. Existing pre-fix ledger token totals cannot be reconstructed; subsequent calls accumulate correctly.

## ADR-015 — Exact citation normalization and guarded OpenAI tuning
2026-10-12 · Accepted (R-024)
- **Context:** Nano cited a known source URL instead of its artifact ID, and relationships were absent from model inputs.
- **Decision:** Normalize only unique exact source URL matches to artifact IDs and audit each transformation. Unknown, ambiguous and modified URLs still fail validation. Model views omit URLs; the original chunk provenance is used for validation. Failed-result queries inject explicit defect relationships as facts. OpenAI dev defaults are GPT-4.1 mini at $0.40 input/$1.60 output per million tokens (https://developers.openai.com/api/docs/models/gpt-4.1-mini, checked 2026-10-12). Never rewrite the owner's .env.
- **Consequences:** A single guarded live check returned six validated claims; inspection found a false missing-link statement, prompting the explicit relationship facts. Clone remotes are checked and isolated when ADO configuration changes. Docs review gates remain human-controlled; mock merge simulation is test tooling only.

## ADR-016 — Visible-text redlines and synthesis token budgets
2026-10-13 · Accepted (R-025/R-026/R-027/R-028)
- **Context:** The end-to-end change scenario redlined whole tables and overflowed a byte limit labelled as tokens.
- **Decision:** Match paragraphs on visible text and align table rows by source ID (rule plus artifact for repeated gap rows). Compare matched cells independently. Link-target changes update hyperlinks without a redline; Git revision labels remain visible. Hyperlinks enclose tracked run markup so their labels render in Word-compatible local previews. Keep comments for inferred/suggested/manual review items; inferred comments include the basis and confidence footnote.
- **Decision:** Use ceil(UTF-8 bytes / 3) for all section token-budget comparisons, including prompt/schema overhead, with 12k-token synthesis limits. The spend ledger retains its stricter byte-as-token worst-case reservations. Oversized synthesis views retain adverse results, defects and gap facts; omit supporting context with deterministic counts and audit IDs, then excerpt critical narratives if required. Full evidence stays in the source graph. Impossible minimum facts/configuration limits report evidence_over_budget; output validation and spend caps have distinct reasons and safe internal messages. Prompt versions are bumped; conclusion instructions stay in the conclusion.
- **Consequences:** change_1 produces no unavailable sections and only 46/744 paragraphs and 15/175 rows carry changes. Invalid or exhausted drafting still blocks human readiness. No paid calls are needed for this regression.

## ADR-017 — Repeated design sections and source diagram fallback
2026-10-13 · Accepted
- **Context:** SAD and SDD must expose every source component and unit without oversized monolithic prompts.
- **Decision:** YAML repeat declarations expand adjacent sections together per component or unit. AST extraction returns callable signatures and class fields. Allocation tables use explicit traces. Architecture diagrams emit local Mermaid source with a manifest checksum; no remote renderer is used. C01 compares the document component inventories to code. Missing unit-test traces are stated explicitly.
- **Consequences:** All six components and twenty units are represented. Mock unit prose is structural smoke-test output, not a live narrative-quality claim. Mock model revision v2 invalidates prior cached fixture prose. R-029 adds a deterministic adverse-result table before AI drafting, including when drafting fails.

## ADR-018 — Section impact and approved-baseline consistency

Direct cited revisions and authoritative query-fact changes trigger regeneration; added result IDs and confirmed dependency paths identify the cause. Numeric validation context alone does not trigger staleness. One-hop neighbors remain explicitly possibly affected. The checked-in scenario expectations are frozen, reviewed cause records, not computed by the evaluation harness. Untouched edited section bytes are retained using stable section boundaries. Impact marks stale evidence in manifests so readiness blocks until regeneration. C01–C04 inspect both drafts and the latest approved docs-repository tags, importing the older Markdown SAD inventory when no manifest exists. A selective PR requires an existing reviewed baseline; the product never creates approval or merges it.

## ADR-019 — Structural design evidence before narrative synthesis

Component records now have distinct responsibilities, declared collaborators and interfaces; these records are also the generated architecture.yaml source. AST resolves imported function calls to source units and components. The synthetic pressure_alarm integration actually calls the shared latch, providing an evidenced COMP-03 → COMP-04 dependency. Narrative packs contain unit allocations, signatures, extracted dependencies, ADRs and traced hazard/control context. Declared collaborators are not promoted to code dependency links. Purpose, behavior and error prompts have separate duties and bumped versions. Source revisions in the deterministic golden are refreshed for the intentional dataset changes; IDs and trace links are unchanged.

## ADR-020 — Human review and risk-analysis boundaries

DRR identity is supplied in JSON; the source diff uses an explicit earlier snapshot. Missing baseline evidence is labelled, never guessed. Deterministically grouped consistency/impact facts keep review synthesis bounded. Risk rows copy severity, allocation, controls and verification from the graph; separate suggested cells cover failure mode/cause/effects/actions. A local contract rejects risk-rating terminology in AI cells. Residual-risk acceptance is a human field. F01–F03 rules are data; proposed failure modes remain F03 gaps until reviewer-confirmed. L01–L03 use bounded jobs, cited JSON claims and separate local proposal files. No source writes occur.

Readability changes preserve section IDs: one H2 per unit/component/hazard and H3 subsections; structures have name/bases/fields columns; hazards and controls show names. Reviewer-requested G12 extends the answer key by the five SOUP evidence gaps. Optional sibling impact is grouped by unit rather than twenty-one separate rows. Generic query-level filtering is available before adding the unit-report spec in M10; absent unit results are explicitly stated.

## ADR-021 — Clinically meaningful synthetic risk traces

Risk bundles follow hazard functions, not fixture indices. Source code annotations, requirements' component allocations and historical PR work-item links use those same functions. Occlusion includes pressure threshold/filtering and the critical latch; verification includes TC-021. RC-12 deliberately remains an unrealised independent pressure plausibility control. A duplicate test now verifies audit export, while residual-anomaly display is the non-risk G01 gap. Risk draft packs include revision dependencies so changed code or retest evidence invalidates their analysis. Frozen change expectations and hand-checked goldens reflect the intentional dataset correction; the exact graph has 248 artifacts and 413 confirmed links.

## ADR-022 — Function-level risk drafts and focused review findings

Class C units each have a configured primary safety function, checked against the AST. Source hazard/control/requirement/test traces and severity sit beside five distinct suggested analysis cells; the hazard summary points back to unit analysis rows. This bounds cost while retaining a bottom-up function view. DRR includes a complete deterministic G/C/F table before safety-prioritized drafting and explicitly says when its named baseline has no source changes. L01 pre-screens missing implementations deterministically and emits only likely gaps; agreement returns no proposal. Mock checksum-gap prose is a fixture check, not an external-model quality claim.

## ADR-023 — Port blueprint with explicit tenant capability gates

The pack maps every pipeline step and data-defined rule/query, preserving prompt bodies exactly and shipping frozen synthetic parity contracts. Dataverse immutable revision keys include content hash because native test records have no incrementing source revision. Canonical hashing, numeric validation, AST and OOXML remain explicit approved function boundaries or verified manual fallbacks, never substitute prompts. Entra-based ADO connections enforce source-read/docs-write scope; tenant DLP and residency require admin verification. Generation uses a queued run and status tool, with channel-specific async callbacks only after verification. Local completeness checks do not imply tenant parity.


## ADR-024 — Local repeatable figures and audit payloads
2026-10-13 · Accepted (M10, R-030)

Render the graph's supported component grid with a small versioned bitmap glyph set and stdlib PNG encoding. This introduces no dependency or online renderer. Keep Mermaid and PNG hashes, embed a numbered Word figure and commit both assets in the docs PR. Audit exports validate Markdown, Word and diagram hashes and every manifest source revision against complete stored snapshots, then emit a deterministic ZIP with safe paths and exhaustive checksums. Share the cited RTM and per-rule action report between CLI and audit exports.

## ADR-025 — Evaluation, declarative extensions and cautious clause evidence
2026-10-13 · Accepted (M10)

Evaluate synthetic baseline gaps and historical consistency independently from the current changed graph; score a saved pre-regeneration impact report against the reviewer-audited expectation and report missing inputs as pending. Deterministic SSTR/design sections have exact visible-text goldens with only deployment URLs normalized. SUTR and RTM are YAML-only document additions; absent recorded unit tests stay explicit. Clause coverage is an evidence index with uncovered verification/human assessment flags, not a compliance decision. A fresh offline demo owns its mock, cache and source snapshots; human draft completion/merge occurs only in labelled test tooling.

## ADR-026 — Complete fact context and native sandbox governance
2026-10-13 · Accepted (R-041–R-043)

Every known artifact ID referenced by query facts joins the evidence closure. Synthesis reduction preserves compact ID/title/revision records for these references while retaining adverse-result priority, with regression coverage before and after reduction. FMEA v2 prompts define failure-present effects and a worked function example. The port uses text JSON prompt inputs and native citation/kind/confidence/numeric checks, with a blocked numeric compensation when tenant capabilities are missing. Three capability tiers state the MVP, estimates, cut line and limited parity scope; no tenant result is inferred from the offline reference.

## ADR-027 — Latest owner cumulative spend limit
2026-10-13 · Accepted

The updated AGENTS.md sets a $2.50 per-provider hard cap, covering actual plus outstanding reservations from engineer, reviewer and demo calls. Enforce this in addition to run/build/legacy configured provider limits; a stale higher config cannot lift it. The older BRIEF M0 acceptance mentions an 80% stop and historical progress retains that evidence, but the current, stricter owner cap governs all future paid work. This M10 development/demo uses the mock provider only and preserves owner .env.


## ADR-028 — Provider caps and analytical section routing (owner/PM update)
2026-10-13 · Accepted (R-044/R-045)

The later owner instruction supersedes ADR-027's uniform $2.50 limit: Anthropic remains $2.50 and OpenAI is $4.00 including the additional $1.50 for model comparisons. Enforce provider-specific caps, actual plus reservations, and show remaining headroom after paid commands; legacy higher values cannot lift them. Build/run caps remain. The PM bake-off selects GPT-4.1 mini for default prose and GPT-5.4 mini only for analytical section data; no nano models, GPT-5.5 only on explicit comparison config. GPT-5 omits temperature and uses low reasoning effort, reserving the complete visible-plus-reasoning token ceiling and reconciling inclusive completion usage once. Prices are versioned per model, unknown models require overrides, and caches/section manifests retain actual routing. The tenant Prompt model mapping is a capability gate, not a claim of availability.

## ADR-029 — Native synthetic seeding and mapping discovery
2026-10-13 · Accepted (M11)

Seed sources only from separate tools/ authority and credentials, after an exact organization confirmation. A topological work-item order includes relations at creation, retaining the fixture's first revision. Native run/results and Git push/PR APIs carry the fixture without product mock endpoints. Stable tags/names/seed markers and exact file comparisons make reruns idempotent; duplicate identities fail. Discovery is a JSON-only inventory/candidate-mapping step with read-only orchestration. It preserves the active mapping and marks renamed/unknown fields and link semantics for human confirmation. Real ADO process/readonly-date/PR-completion behavior remains a live contract check, not inferred from mock tests.

## ADR-030 — Advisory support schema and explicit effort assumptions
2026-10-13 · Accepted (M12)

The existing provider/cache/ledger layer accepts one additional typed output schema, support.v1. Each verdict references an exact claim key and has a suggested, cited rationale checked by the same numeric/ID validator. Default-model sample checks inspect only the claim's cited evidence at its recorded revision, retain every original claim and flag unavailable or partial/unsupported assessments. Word comments and manifests carry advice; readiness does not use model support as a gate. Per-type manual authoring hours are YAML assumptions; generation time is measured, human review is excluded, and estimated savings are labelled rather than claimed as measured labor.

R-046 collaborator closure is limited to component-design/runtime narratives and compact provider context. Quantity parsing accepts explicit unit suffixes (3s, 256bytes) without treating sha256 or artifact IDs as quantities; unsourced 256 remains rejected. Conclusion prompt v3 explicitly requires suggested kinds throughout, avoiding contradictory generic sourced guidance.


## ADR-031 — Safe native chronology and nonempty inventory
2026-10-13 · Accepted (R-047)

Default seeding uses native work-item timestamps and ordered run/result completion times, then plants the post-pass SRS-030 revision. Historical readonly dates are opt-in with --bypass-rules and the corresponding permission; the mock rejects them otherwise. Inventory refusal covers foreign items, repos and runs before writes; an explicit --allow-nonempty override requires a reviewed sandbox. This supersedes ADR-029's historical-date caveat, not its separate tooling authority. Real tenant execution remains pending.

## ADR-032 — Offline explorer and explicit source navigation
2026-10-13 · Accepted (M13)

Build a single inline SVG/JS page from a JSON-only graph/findings/impact payload. Base64 holds untrusted source text inert, including URLs; no external URL literals or resource fetch exists in the generated HTML. Source URLs become anchors only through safe DOM property assignment, opened by a user click. CSP blocks network connections. Filters retain G/C/F rule identities and direct stale cause records, not inferred trace edges. Latest results are explicitly marked; all source nodes remain present. Audit exports rebuild this view from the same current snapshots and manifests. Browser local-file inspection was rejected by the tool's protocol policy; do not bypass it. Automated DOM-contract performance is distinct from layout/paint; owner visual confirmation is requested. Skill context launcher was unavailable; supplied BRIEF governs direction, and the sole-engineer rule keeps review inline.

## ADR-033 — Focused trace presentation and frozen demo evidence
2026-10-13 · Accepted (R-049, M14)

Keep the full evidence graph in the single offline HTML, then lay out only the selected requirement chain or filtered matches with direct neighbours. Trace membership follows confirmed typed links and current results in code; the UI never invents an edge. The inspector embeds a bounded source excerpt because demo mock URLs are ephemeral. Fade all non-chain edges. Freeze fallback files only from a completed mock run, index them by SHA256, and verify the actual tracked Word redline plus audit ZIP. The stage script distinguishes the offline reference from native tenant execution; `--live` is an explicit paid option under the shared ledger and a whole-demo cap.

## ADR-034 — Day-1 native slice under BD credit and connector gates
2026-10-13 · Accepted (M15, R-050/R-051)

The Experiment sandbox receives one thin Standard-harness agent topic, two start/status actions and two Basic-tier GPT prompts. Item loops run in Power Automate cloud flows; no reasoning/Premium model or Anthropic option enters the tenant plan. The 20-rehearsal estimate is for a two-section MVP, with a conservative 400-credit local M16 guard beneath BD's 600-credit monthly limit and separate Monitor checks. If ADO is unavailable, an immutable canonical JSON/CSV export with SHA256 index becomes the reviewed synthetic import; post-change evidence is a second snapshot. Cloud flow/Dataverse/OneDrive capability and real data clearance stay day-1 decisions. Power Fx snippets are reference-matched offline and explicitly require tenant validation before a parity claim. The offline explorer wraps IDs, follows filtered selection and offers full-width projection without changing graph evidence.

## ADR-035 — BD-approved model transport with bounded local credits
2026-10-13 · Accepted (M16, R-052/R-053)

The local engine delegates only typed section drafting to one tenant Basic GPT prompt. The exact versioned section body, computed facts, bounded synthetic evidence and strict schema travel as text inputs. HTTP is the first transport; if DLP blocks it, the OneDrive-synced fallback exchanges one batch file per document. Both use the same section cache keys, model-output validation and human-placeholder path. The local ledger reserves conservative Basic-tier credit estimates before dispatch, retains reservations on uncertain failure and reconciles only reported usage. A 400-credit hard cap leaves headroom beneath BD's 600-credit monthly per-agent limit; tenant Monitor is authoritative. The 250-credit per-run guard accommodates the offline full-doc estimate of about 142 credits (conservative UTF-8 byte bound, before change/drr work); the smaller earlier 60-credit setting would preempt the SDD document. These estimates are not tenant billing. The document manifest records the tenant-reported model per successful section and estimated local credits. A dry-run payload is read-only and makes no tenant or budget call. No tenant availability or usage is inferred from offline tests.

Power Automate cloud-flow validation uses WDL for citation, kind and confidence. `MatchAll` numeric/ID extraction requires a supported Dataverse instant plug-in or an agent topic handoff; if neither is available, `numeric_unverified` remains blocked. The official demo uses only BD-approved AI text, with the native two-section MVP as last fallback; checked-in mock and personal-API drafts are labelled development artifacts.

## ADR-036 — Focused relationship map and complete evidence index
2026-10-13 · Accepted (owner-requested explorer redesign)

Replace the fixed SVG lanes with a three-column map of confirmed incoming links, the selected artifact and confirmed outgoing links. Link cards retain exact direction/type and recenter selection. The selected trace is grouped by evidence stage without implying links between adjacent cards. A full searchable artifact table keeps every source node accessible; the sidebar offers progressive browsing. Text badges supplement status colors, and the source inspector keeps exact provenance behind a compact display. This supersedes ADR-033's lane layout and ADR-034's graph-expansion control, while retaining their evidence-selection and offline constraints. The payload and Python trace calculation remain unchanged. No rendering dependency, network resource or new service is introduced. Automated DOM interaction timing is distinct from the owner browser/projector visual check.


## ADR-037 — Evidence review workspace and directed local canvas
2026-10-14 · Accepted for implementation (owner-requested redesign; visual acceptance pending)

The owner's wider-product instruction supersedes ADR-036's graph-only presentation. Keep a single offline artifact, enriching its pure JSON payload with existing deterministic coverage/verification/risk queries, rule titles/actions and validated manifest sections. Provide six read-only review views with Overview first. These controls inspect embedded snapshots; they never impersonate source editing, generation or approval. Cited revisions remain distinct from current snapshot excerpts, and mock/personal-provider text remains labelled.

The direct canvas draws only anchor-incident edges, with ports sorted by peer position and relationship labels in peer footers. Full traces preserve every scoped native relationship using topological ranks where acyclic, type-group fallback for cycles, unique skip tracks and label exclusion from node/label rectangles. DOM height determines node spacing. Fit preserves readable scale and frames the selected artifact on both axes. Light neutral chrome is the explicit default after the owner's rejection of the dark-blue/dot-grid version. Browser visual acceptance remains unperformed under the local-file tool restriction; geometry contracts and supplied screenshot review are not paint measurements.


## ADR-038 — Explicit missing-usage fallback for tenant drafting
2026-10-14 · Accepted (R-054)

Keep reported token counts mandatory by default. With `DHF_COPILOT_USAGE=estimated`, missing/null counts use the shared rounded-up UTF-8 bytes ÷ 3 estimate for the eight prompt text inputs and serialized output; supplied invalid counts still fail. Prefer valid reported counts in either mode. Source metadata is local and cannot be set by model prose. Cache entries preserve their original usage source across mode changes; cache hits remain free. The ledger retains cumulative credits by source and reports `mixed` when both kinds occur, while old successful ledger/cache entries retain their reported provenance. Section/document manifests and metrics preserve source labels; all credits remain local estimates, with tenant Monitor authoritative. Selective regeneration records only its new run's credits and no USD cost for Copilot, preserving sources on reused/cached sections. These are offline contracts, not tenant execution.


## ADR-039 — Real organizations are read-only and scoped
2026-11-03 · Accepted (owner's first real-project trial; owner instruction "read only, never write")

The first attempt against a real project showed the adapter assumed a small synthetic project: it read every work item, required the Kestrel code repository and crashed on test results for cases outside the ingest. Read-only is now a property of the organization, not of convention. Any non-loopback organization defaults to `ADO_READ_ONLY=auto` → read-only, enforced twice: `request()` refuses docs-repo PRs, and an httpx request hook refuses everything except GET and the WIQL/batch read POSTs before the network. Docs-repo pushes are refused too. Opting out (`ADO_READ_ONLY=0`) is reserved for a docs repository the owner controls.

Ingest scope is configuration (`ADO_SCOPE` YAML):
- **Seeds:** IDs or files of work-item URLs, an optional WIQL query, and link expansion with a depth and named relation types.
- **Caps:** a hard `max_items` limit, and test-plan-filtered runs.
- **Optional parts:** a repository and revision history.

Results and bugs outside the scope are counted and skipped. Discovery treats the reciprocal end of a mapped link type as known, and lists document-ID-like and custom fields so the mapping can name a human ID field (`id_fields`) rather than inventing one. The mock now shows links on both ends, honours `errorPolicy=Omit` and filters runs by plan, as real ADO does.

## ADR-040 — Existing DHF documents as a local evidence baseline
2026-11-03 · Accepted

Real datasets arrive as the existing DHF (requirements, specification, architecture, per-item designs) plus ADO CSV exports. `dhf import-docs` turns them into ordinary artifacts and explicit `allocated_to` links. A YAML profile drives it: file globs, table headers, heading structure, "latest issue only", and exclusion of redlines and reference copies. The extraction step is a pure function over parsed blocks. Provenance is the file name plus a content hash. Columns listed under `drop` (personal data) are removed before rows are read. No LLM is involved and nothing leaves the machine.

Baseline rules D01–D05 check internal consistency of the documents themselves:
- requirements the architecture matrix does not allocate;
- matrix names with no architecture item;
- items without design;
- units without an item;
- units missing template sections.

They are reported for document-sourced artifacts only. This is the "after-the-fact" baseline that continuous ADO evidence can later be compared against; it does not replace ADO ingestion.

## ADR-041 — Assessability is declared by sources, not guessed from links
2026-11-03 · Accepted. Revised during the PR #1 review: the first version guessed from missing links and was replaced.

A missing-link rule cannot be evaluated against evidence whose source can never hold that link. Documents carry no ADO Tested By or Parent links, and listing every imported requirement as a gap produced thousands of misleading findings. The first version inferred "not assessable" from the absence of any link of the class in the graph. The review showed why that is wrong: an ADO project with nothing yet linked, which is the worst real gap, would then also read "not assessable".

Sources therefore declare what they can carry. The document-import profile states `provides_links: [allocated_to]` and stamps imported artifacts with `link_classes`. `evaluate_rules` skips a missing-link subject whose `link_classes` exclude the rule's link, and `unassessable_rules` names a rule only when every one of its subjects is skipped. ADO, git and fixture artifacts declare no classes and are always assessed.

Because this happens inside the engine, every consumer agrees:
- `dhf gaps` and its JSON;
- the explorer;
- the audit pack's gap report;
- the SSTR verification-gaps and SAD design-gaps sections;
- release-readiness facts, the DRR and PR descriptions.

Rule files may also scope themselves by source (`sources: [file]` on the document-baseline rules), replacing a filter that lived in the explorer.

## ADR-042 — Template sets for the owner's document structure
2026-11-03 · Accepted (R-062). Revised during the PR #1 review: sets became overlays instead of copied specs.

Reviewers judge drafts against the documents they already use. `DHF_TEMPLATE_SET=<name>` selects `specs/documents/<name>/<doc>.yaml` and falls back to the default spec.

A set is an overlay (`extends: <doc>`):
- **Shared sections are referenced by ID.** They may change only their title, heading level and group heading; `load_spec` rejects any other key. Queries, prompts, allowed kinds and validators are therefore the defaults by construction and cannot drift.
- **Headings only the owner's document has are human sections.** These are headings whose content needs records outside the evidence graph.
- **Group headings render one level above their section.** No separate `group_level` setting is needed.

Each manifest records the template path, and impact and regeneration reload it. A manifest written before template sets has no path and keeps the default spec. The template hash covers the overlay together with its base, so a change to a shared base section still marks overlay documents stale. Recorded paths and set names are validated against the specs folder.


## ADR-043 — Live ADO trial: scoped ADO ingests declare what they could read
2026-11-03 · Accepted (first live read-only ingest of the owner's project)

The live trial ingested the hackathon scope read-only: 43 seed items, their direct links and three test plans. It showed three gaps between configuration and evidence.

- **Partially configured ingests declare their link classes.** A scope without a repository, or without test plans, cannot see code links or results. Its artifacts now carry `link_classes`: the mapping's trace links as `link:peer` pairs for its work-item types (a work-item link never reaches a code change or a result), Related pairs typed the same way, plus `implements`/`allocated_to` with a repository and `executes`/`reports_defect` with test runs. G02 then reads "not assessable", not 33 gaps. A seeded scope declares only the link types its expansion follows, so Related pairs (never followed by default) are not assessable there. A rule with no subjects is not assessable when no source can read its link, or what it `requires` (G11 requires results), so a scope without test plans reads "not assessable" for result rules rather than zero. A fully configured ingest declares nothing and is assessed in full, as in ADR-041.
- **Scope expansion follows the mapping's own trace links by default.** That is Parent/Child and Tested By, plus both ends of every mapped link type except the overly broad Related. An explicit `relations` list replaces the default, and `[]` follows no links. The owner's project traces requirements to specifications with Dependency links, and parent requirements were otherwise reported missing (G09).
- **In a seeded scope, runs are evidence only through in-scope results.** A run with none is not stored: the active automation plan has hundreds of runs, most for other test cases. A whole-project read keeps every run, including empty or aborted ones. When run names carry no "Release x.y", the scope's quoted `release` labels the runs of its test plans, and only those; the ingest report counts them, because every such run of a listed plan is attributed to that release.

## ADR-044 — Without code, the design documents supply the architecture
2026-11-03 · Accepted (owner: no source-code evidence is needed for the hackathon; closes R-061)

The SAD and SDD queries assumed code extraction: signatures, data structures, a component safety class and an interface declaration written for the synthetic product. On a document baseline they crashed, so only the SSTR could be drafted for the owner's project.

- **Design queries read either source.** Document-derived software items and units carry no signatures, structures or safety class. Those cells read "Not recorded in the source", or a notice names the heading where the design document describes them. Only the heading path enters the facts, never the versioned file name, so re-issuing an unchanged document stales nothing. "Responsibility" quotes the opening sentence of the documented description, skipping labels and table rows. Nothing is invented.
- **Documented design is evidence.** Each unit keeps the text of its design sections (processing logic, error handling and so on, bounded like a body) and a digest of the full text. Drafts read them, and any edit is an evidence change for impact. A documented software item's hazards and risk controls come through the requirements the SAD matrix allocates to it.
- **Data errors still stop generation.** A unit naming a component the evidence does not hold, or a safety-class filter (sFMEA) that meets an item with no recorded class, raises with the IDs instead of silently dropping the item.
- **A real-project scope may name `documents:`** — a local folder read with the document-import profile on every ingest.
  - ADO stays the source for every artifact it holds.
  - The documents add only software items and units (`types`, configurable) and the `allocated_to` links whose two ends the merged graph holds. That includes SAD matrix rows for ADO requirements that no imported PRD or SRS lists. The SAD allocation tables list the system requirements the architecture allocates, as well as every software requirement.
  - The ingest report carries everything `dhf import-docs` reports: unreadable files, duplicate IDs, older issues and unresolved names. The folder and profile are checked when an ingest starts, before any ADO read.
  - Adding documents (or any scope change) changes the link classes the ADO artifacts declare. Those stay inside the content hash, because assessability, and with it the gap sections, can change; the ingest report says how many changes are configuration-only.
  - Because every ingest re-reads the folder, the impact engine sees architecture changes like any other evidence change.
- **The component diagram lays out any inventory.** Components are found by role rather than by the synthetic `COMP_nn` pattern. Boxes list up to ten units ("AND n MORE" beyond that), units without a software item are counted on the figure, dotted unit names abbreviate their leading segments (`Ks.FleetMonitorService.Api` → `K.F.Api`), and the DOCX figure scales to fit the page. The synthetic diagram is byte-identical.

Consequences: SAD and SDD drafts and change tracking work for the owner's project without a repository or a Code-scoped PAT. Unit-level allocation and unit tests read "not recorded", because the design documents don't record them. Personal API keys still never receive company evidence (R-059).

## ADR-045 — Windows: text is UTF-8 with LF line endings on every platform
2026-11-03 · Accepted (owner: the project must work on Windows; that is the priority)

On Windows, Python reads and writes text in the ANSI code page (usually cp1252) and writes CRLF line endings, and Git can convert line endings on checkout. The LLM layer also imported `fcntl`, which Windows lacks, so no `dhf` command could start.

- **Every text read and write states `encoding="utf-8"`, and every write also states `newline="\n"`.** Reports, manifests, docs-repo commits and git hook scripts are then byte-identical on every OS, so Windows and macOS reviewers see the same diffs and hashes. `tests/test_portability.py` enforces this from the syntax tree. Ruff's PLW1514 is not used: it cannot tell that most variables are `Path` objects, so it missed most of them.
- **Git keeps exact bytes.** `.gitattributes` checks out every file with LF. Git subprocesses run with `core.autocrlf=false` and decode their output as UTF-8.
- **The ledger and cache lock** is `flock` on macOS and Linux, and a one-byte `msvcrt` lock on Windows.
- **Console output is UTF-8.** Windows pipes and redirects default to the legacy code page, and help text and reports print arrows and dashes. The `dhf` entry point (`dhf.cli:run`) and the demo therefore reconfigure stdout and stderr (`errors="replace"`).
- **Paths that become evidence keys use `/`** (`as_posix()`), so code-file keys match across platforms.
- **Shell scripts stay shell scripts.** Git for Windows runs `#!/bin/sh` hooks and the askpass helper with its bundled shell. The mock's reset clears git's read-only file attribute before deleting.
- **CI runs the tests and the offline demo on `ubuntu-latest` and `windows-latest`.**

Consequences: Windows needs only Git for Windows and uv, and the commands are the same as on macOS. `scripts/demo.sh` remains a macOS/Linux convenience; `uv run python tools/demo.py` works everywhere.

## ADR-046 — Project inputs and scoped snapshots in the local workspace

2026-11-19 · Product input workflow

The default browser entry point starts an empty project. Azure connections and uploaded evidence are scoped to the local project and document type. A document can use the project connection, its own override, or uploaded inputs. Fetch creates a versioned Azure requirements snapshot. Saving evidence combines the selected snapshot with that document's uploads and produces a canonical evidence database for existing trace and generation commands.

- `cryptography` provides Fernet authenticated encryption for PATs. The key comes from `APP_ENCRYPTION_KEY`. The API exposes the last four characters in a mask, the saved date and a supplied expiry. Credential mutations record the project, connection, actor, operation and timestamp. PAT-based access checks report verified capabilities. Microsoft Entra identity and managed key storage belong to a hosted deployment.
- The local owner provisions per-launch browser access for authorized members. The server listens on loopback and checks project binding, session membership and the request origin before mutations. Azure requests use the selected cloud organization over HTTPS and the existing read-only adapter.
- Uploads are decoded in memory. Likely secrets are redacted from extracted Word text or decoded UTF-8 before evidence extraction. SQLite stores sanitized blocks and their digest. The existing structured document profile is matched by the checklist role and all explicitly supplied documents are kept.
- The browser workspace uses a general Azure work-item mapping with a configuration override for custom processes. No fixture dataset or demo project configuration is loaded into this entry point.

## ADR-047 — One browser workspace for the whole DHF loop

2026-11-19 · Product frontend (owner: the inputs page and the demo explorer were confusing and did not meet the requirements; a colleague's platform specification was the input)

The browser collected inputs only. Drafting, gaps, the RTM, review and approval needed the CLI or a separate explorer page. We adopt the specification's information architecture and workflow, not its stack: React, Fluent UI, FastAPI and the Azure services stay out (AGENTS stack, rules 8 and 11).

- **One page, six areas.**
  - Dashboard and Projects.
  - Documents: SAD, SDD, SSTR, DRR and sFMEA.
  - Traceability: requirements, design, code, verification and risk coverage, plus gap analysis.
  - Review Center: AI suggestions, tracked changes, review queue and approval workflow.
  - Settings: Azure DevOps and AI configuration.

  `specs/render/workspace.html` is a single template with plain JavaScript and no external resource. It sets evidence text as text, never as HTML, and links only web URLs. The stdlib server stays on loopback with the existing origin and session checks.
- **Numbers are computed in Python** (`src/dhf/workspace/insights.py`), never in the page.
  - Coverage per trace level is measured over software requirements, or system requirements when there are none:
    - architecture: `allocated_to` a software item
    - design: a unit `implements` it
    - code: a change `implements` it
    - verification: a test `verifies` it
    - risk: it `implements` a risk control
  - A level reads "not assessable" when no input can hold that link.
  - Documentation completeness counts drafted sections with no review blocker.
  - Traceability completeness counts requirements that are both allocated and verified.
  - Gap analysis groups the existing finding rules by `specs/rules/categories.yaml`, which is data. Every rule belongs to exactly one category, and a test checks this.
- **Drafting runs from the browser.** It uses the same `generate_document` and `impact` + `regenerate` steps, `DHF_PROVIDER` and the guarded LLM layer, one draft at a time.
  - The first draft is generated in full. Later updates redraft only stale sections, keeping the reviewer's bytes everywhere else.
  - The Word file redlines against the reviewed version.
- **Review edits are the docs-PR edits, as pure functions:** `resolve_suggestion`, `author_section` and `review_validation` in `dhf.review`. `readiness()` is unchanged, so the browser and the PR flow agree on what blocks a document. Decisions record the signed-in reviewer and a required rationale.
- **Approval stays in the eQMS.** The workspace records the eQMS reference against a ready version and keeps that version as the baseline. A document whose text changes afterwards needs approval again.
- **Projects:** one server serves every workspace the launching user owns in the workspaces folder. Archiving hides a project and deletes nothing.
- **Not adopted:** GitHub and SharePoint connectors, Entra sign-in, hosted multi-user deployment, agent frameworks, and Azure SQL, Blob and Search. DRR drafting in the browser stays future work (ADR-046).

Consequences: The docs-repo PR flow and its controlled baselines remain for the CLI. The browser's approval record is local evidence of an eQMS decision, not the decision itself.

## ADR-048 — Workbench layout, bulk review, redraft and scale fixes

- **Date:** 2026-11-20
- **Context:** The owner judged the first workspace UI generic. The owner then asked for bulk review, a way to redraft after a release change, and a check of every button against a real project.
- **Decision:**
  - The workspace follows the evidence explorer: a left rail of areas and documents, a status bar with provenance, flat tables and DESIGN.md tokens. Light is the default; dark is a toggle.
  - Review decides many suggestions at once with one rationale. The server accepts only suggested-claim keys, at most 2,000 per call, under the project's edit lock.
  - A changed project release, or **Redraft from scratch**, regenerates every section as a new version. The previous text stays the redline base.
  - sFMEA reads an owner-recorded **Safety classification** CSV. It fills only classes the evidence does not state, and records the file as their source. Without a class for every unit, drafting still stops and names the units. A curated function map is optional; an unmapped unit uses its own title as its function.
  - Gap rules and trace chains index links once. Each subject no longer scans every link.
  - The RTM CSV prefixes cells that start with `=`, `+`, `-`, `@`, a tab or a carriage return with `'`, so spreadsheets never run them as formulas.
- **Consequences:**
  - A project with thousands of artifacts answers document pages in under a second, where it took 12 to 39 s before. Rule findings and trace chains are unchanged, checked against the previous code.
  - Uploads accept Word files up to 40 MB, because real architecture documents carry many diagrams.

## ADR-049 — Projects dashboard and project-scoped addresses

- **Date:** 2026-11-20
- **Context:** The owner could not see the projects with their own documents, or tell which project a page belonged to. A design critique, an accessibility review and a UX-copy review (Anthropic's design skills) agreed that the navigation model was the main problem.
- **Decision:**
  - **Projects is the home page.** It shows one row per project and one cell per document (version, blockers, status); each cell opens that project's document. The projects API returns each project's document stages.
  - **Addresses carry the project** (`#/p/<project>/<page>/<tab>`). Older project-less links redirect to the last project used.
  - **Navigation names the project.** The rail starts with "All projects" and the project's name and release. The top bar shows the project as a breadcrumb menu of links, which keeps the same page when you switch. It is not a select that navigates on change, because arrow keys would fire one change per press (WCAG 3.2.2).
  - **Settings has a Project tab** for details and archiving.
  - **One word set for status everywhere**, and one primary action per document page.
  - **Every gap finding has an artifact, a message and an action.** Consistency and risk findings were previously shown as blank rows.
- **Consequences:**
  - Form controls get their own border token with at least 3:1 contrast (WCAG 1.4.11).
  - Repeated links and buttons carry the project or document in hidden text, so screen readers can tell them apart.

## ADR-050 — GitHub Copilot SDK replaces Copilot Studio (2026-12-10)

- **Context:** The owner dropped Copilot Studio in favour of GitHub Copilot, which is billed in monthly AI credits, and decided that company evidence may be sent to it under the same clearance record as before.
- **Decision:**
  - One `copilot` provider on `microsoft-copilot-sdk` (the replacement for the deprecated `github-copilot-sdk`). The `copilotstudio` provider, its flow and folder transports, its generic prompt and `dhf copilot-request` are removed.
  - Sessions use `mode="empty"`: no tools, no custom instructions, no kept history, telemetry off. The section prompt replaces the system message, and the output schema is passed as the response schema.
  - Company evidence needs the clearance reference and the fingerprint of the cleared GitHub account, re-checked on the client that sends.
  - Credits are reserved from an estimate, settled from the SDK's reported billing, and capped per run and per calendar month.
- **Consequences:**
  - Supersedes the Copilot Studio target in BRIEF §0, §13 and §18 and in ADR-003.
  - No temperature or output-token limit exists, so drafts are reproducible only through the cache, and the reservation is an estimate rather than a hard bound.
  - The SDK is young (PyPI marks it alpha) and downloads a native runtime on first use.
  - Manifests with provider `copilotstudio` can no longer be regenerated.

## ADR-051 — Copilot Fusion levels and GitHub sign-in (2026-12-12)

- **Context:** The owner wants a normal model for easy work and a strong one for hard work, chosen by Copilot rather than by our own router, and a GitHub sign-in for a website that will later be shared. The demo runs on a laptop.
- **Decision:**
  - The existing section tiers map to Fusion levels: default to `fusion:standard`, analytical to `fusion:high`, falling back to standard when the plan refuses it.
  - GitHub OAuth web flow, admitting only the usernames in `DHF_GITHUB_ALLOWED`. It replaces access links when configured. The user's token is held in memory and is the only identity used for that user's drafts.
- **Consequences:**
  - Hosting is a separate piece of work: HTTPS and a public URL, session expiry, per-person credit caps (they are shared today), and the local-processing rule for company data on a server.
  - Each person who drafts company data needs their account fingerprint in `DHF_REAL_DATA_DESTINATION_SHA256`.
  - Fusion may use models from several vendors; the company's Copilot policy decides which.

## ADR-052 — BD workspace shell and visible connections (2026-12-15)

- **Context:** The owner could not find their GitHub tokens or Copilot credits, and found the workspace hard to follow. They asked for the layout of a reference review app in BD colours, with every connection visible.
- **Decision:**
  - The page is written as separate HTML, CSS and JS files under `specs/render/workspace/` and assembled into one response at start-up. The strict content policy (inline only, no external resources) is unchanged.
  - Each project holds two GitHub token slots, encrypted like Azure PATs. The **Copilot** slot drafts; Copilot accepts only fine-grained tokens owned by a personal account with Copilot Requests, so classic `ghp_` tokens are refused there. The **repositories** slot is for the code knowledge base, needs read-only Contents and Metadata, and may reuse the Copilot token. GitHub is only read: the client refuses any non-GET request.
  - **Check Copilot** records the account fingerprint, whether it is cleared for company data, and GitHub's own monthly allowance (`account.getQuota`). The top bar, Settings → AI, Overview and the GitHub page show what is left.
  - Each project chooses Offline rules or GitHub Copilot. A draft uses the person's GitHub sign-in first, then the project Copilot token, then `COPILOT_GITHUB_TOKEN`.
  - Each document opens on a five-step page (Inputs, Evidence, Draft, Review, Approve), and the latest draft's redline is readable in the browser.
- **Consequences:**
  - UI changes need a server restart, because the page is assembled once at start-up.
  - The allowance is GitHub's count, read at Check Copilot, not live. The app's own credit cap still applies on top.
  - Reading the allowance opens a second Copilot session per check.

## ADR-053 — GitHub repositories as a cited knowledge base (2026-12-15)

- **Context:** The owner wants the repository token used as a knowledge base, "as accurate as possible", and the code trace graph back. ADR-047 did not adopt a GitHub connector; code evidence came only from the Azure DevOps repository.
- **Decision:**
  - A project lists repositories (owner/name, optional branch and folders). **Read** pins the branch head and reads that commit's tarball, the last 365 days of commits and the merged pull requests, with GET requests only. The archive redirect is followed by a client that sends no token. Caps live in `specs/github_mapping.yaml`.
  - Each source file becomes a `code_file` artifact (`CODE:<repo>/<path>`) with symbols, language, the blob SHA as its revision and a GitHub link pinned to the commit. Markdown becomes document sections; a file in an ADR folder becomes one `adr`. Commits and merged pull requests become `code_change`.
  - **Links are explicit only.** A code comment links when a keyword introduces the ID (`Implements: SRS-012`). `AB#<n>` counts in commit messages, pull request titles, bodies and branch names, after URLs are removed. A GitHub commit link on an Azure DevOps item counts by SHA; a pull request link counts by number only when the project has one repository. Links resolve when the graph is built, so requirements fetched later still link. Unknown IDs and unmerged pull requests are reported, never linked. Commits and pull requests that link nothing are dropped.
  - Text is redacted (Azure PATs and both GitHub tokens) before it is stored. Search chunks go to `<project>/knowledge.sqlite` (FTS5).
  - Sections that opt in (`knowledge: {code: true}` in the template spec) receive linked code first and search matches second, at most eight chunks, with a quarter of the budget kept for search. The index path travels in the draft params as `knowledge_db` and is removed from packs and manifests. The code reaches the model as cited evidence; the prompts are unchanged.
  - **Traceability → Graph** shows one artifact and what traces to it in columns by kind, including Code, with an inspector for the source link, revision, excerpt and the evidence of each link.
- **Consequences:**
  - Supersedes ADR-047's "not adopted: GitHub connector" for repositories (read-only). SharePoint and the rest stay not adopted.
  - Repository code is company evidence: it reaches only the cleared Copilot account, like every other input.
  - Code the authors did not tag does not link. AI-suggested links become questions in the next PR.
  - Changing the repositories marks drafts stale through the graph fingerprint. Reading again marks stale only what changed: a file's content and its blob SHA, not the commit it was read at.
  - Code context fills only the prompt room the section's own evidence leaves; it never truncates that evidence.
  - Requirements whose Azure DevOps item carries GitHub links change once, at the first fetch after this update, so drafts citing them go stale once. The links are never sent to the model.
  - Reading, removing and drafting take turns on the project lock, so a draft never sees half a read and a removed repository leaves no evidence or index rows behind.


## ADR-054 — AI questions, version history and existing-document review (2026-12-15)

- **Context:** Reviewers need the AI to ask when evidence is missing rather than guess, need answers to become cited evidence that redraft only the affected sections, need a single timeline explaining every change and why it happened, and need a mode to review an existing Word document into a tracked-change copy and clean final version.
- **Decision:**
  - **Model and rule questions (`claims.v2`, `specs/rules/questions.yaml`):** Drafting prompts opt in to `claims.v2` with an optional `questions[]` array (capped at 3 per section; any question naming an ID outside the evidence pack is dropped without blocking readiness). Rule questions Q01–Q05 cover empty human sections, sFMEA units without safety class, FTS code candidates, review findings marked *Needs clarification*, and unknown IDs found in code.
  - **Answers as cited evidence:** Each answer is stored per project with actor and timestamp and enters the document graph as a `review` artifact (`ANS-<n>`, `system: derived`, `url: workspace://answers/<n>`, revision = content hash). `section_pack()` places matching section answers at the front of evidence and includes their numbers in `source_numbers`. `impact()` marks a section stale with cause `section_input` when an answer targets `answers_section`, so Apply answers redrafts only those sections. Confirming a Q03 code candidate adds a `human_confirmed` `implements` link.
  - **Version history and Changes timeline:** Every draft and update archives `history/v<N>.md` and `v<N>.manifest.json` and records a `document_events` row. `timeline()` merges document events, Azure fetches, GitHub repository reads and eQMS approvals newest-first, and `version_redline()` attaches per-section impact reasons (answer ID + author, revision transition, or finding).
  - **Existing-document review mode (narrows ADR-046):** ADR-046's "no original bytes on disk" is narrowed strictly for review-mode `.docx` uploads: original `.docx` files and derived review copies (`redline`, `reviewed`, `final`) are stored encrypted at rest with `APP_ENCRYPTION_KEY` (Fernet) in `original_documents`. Nothing decrypted is written outside a request-scoped temporary directory that is immediately removed.
  - **Tracked-change Word engine (`src/dhf/render/redline_docx.py`):** Adapted from the reference application's `Redliner` (`doc-review-app/backend/app/redline.py`) with credit to that implementation. Approved deterministic findings (`specs/rules/review_existing.yaml`) are written as genuine `w:ins`/`w:del` revisions and Word comments by `DHF Assistant (AI review)` with Track Changes enabled. Unplaceable anchors are reported explicitly. Finalize checks for unrelated uploads (requiring explicit confirmation) and accepts all remaining revisions and strips all comments into `<doc>_FINAL_v<N>.docx`.
- **Consequences:**
  - All prompt text, question templates and finding templates remain data in `specs/`.
  - Answers and review decisions never write to Azure DevOps or GitHub.
  - Review mode requires `APP_ENCRYPTION_KEY` to store and process encrypted `.docx` originals.
  - `lxml` (already installed via `python-docx`) is used directly in `src/dhf/render/redline_docx.py` for OOXML revision inspection and acceptance.


## ADR-055 — AI review of existing documents replaces drafting in the workspace (2026-12-15)

- **Context:** Owners review existing Word documents; they do not want the workspace to write drafts. ADR-054's review mode found gaps only by rule, and its "missing requirement" and "missing section" findings inserted template prose ("Document how this design addresses …") into the copy, often under the revision history. A Test connection could pass while the fetch failed, because the fetch also read ADO Git from a leftover `ADO_DEVICE_REPO` with a PAT that has no Code scope.
- **Decision:**
  - **Existing documents only in the UI.** The "Write a draft | Review an existing document" switch is gone; every document page is the review flow (Inputs → Requirements → AI review → Redline → Finalize). The draft API and CLI stay for tests and scripted use.
  - **AI review (`review.edits@1`, `edits.v1`, `src/dhf/review/ai.py`).** The document is split into parts (`DHF_REVIEW_PART_CHARS`, default 14000); each part goes to the model with the evidence that shares its words, at most `DHF_REVIEW_MAX_CALLS` calls (default 8). The model returns edits that quote the document (`replace`, `insert_after`, `comment`) with category, severity, kind, citations and confidence. Code keeps an edit only if its quote is at least 12 characters, occurs exactly once in the document, every citation is in the evidence it was sent, every ID it writes is in that evidence or the part, and every number it writes is in the quote's part or the cited evidence. `sourced` without a valid citation becomes `inferred`. Kept edits become `AI-NNN` findings; a rerun replaces only undecided AI findings.
  - **Evidence never includes the reviewed document itself,** and administrative sections (version history, approvals, table of contents; pattern in `specs/rules/review_existing.yaml`) are neither reviewed nor used as evidence.
  - **Rule findings comment only.** They never insert template prose. Coverage gaps are one summary comment per kind (missing, partial) listing the first 15 IDs. Rule findings are recomputed against current evidence on every load; a decision stays with a finding whose content is unchanged.
  - **Default provider is GitHub Copilot** for the workspace (`DHF_PROVIDER` or the project's Settings choice overrides it). With the mock provider the AI review is refused with a message pointing to Settings, and rule checks still run. Sending company text still needs the recorded clearance and account fingerprint (`require_evidence_access`).
  - **ADO fetch.** Workspace fetches never read ADO Git (code comes from GitHub). The workspace mapping reads `Specification` as a software requirement, and the document-facing ID field (for example a custom prefix-and-ID field) is detected from the fetched items, so document citations match ADO items.
  - **Redline placement** compares quotes on the same whitespace-collapsed text that extraction produces (no-break and repeated spaces), and supports inserting a paragraph after a quoted sentence.
- **Consequences:**
  - The AI proposes; a person approves every edit before it reaches the copy, and every edit shows its quote, reason, kind, confidence and evidence.
  - A long document beyond the call cap lists the parts not reached instead of silently stopping.
  - Wrong or unplaceable model output is dropped with a reason, never forced into the document.

## ADR-056 — Hackathon simplification: Copilot only, no local caps, no clearance settings (2026-12-17)

- **Context:** The owner found the setup guards slowed the hackathon down. On a second laptop the AI review stopped with "External APIs require exclusively synthetic evidence" because that laptop's `.env` lacked the clearance reference and account fingerprint. BD has cleared GitHub Copilot for project data (ADR-050), and the hackathon uses only Copilot.
- **Decision (owner, 2026-12-17):**
  - **No company-data approval settings.** `DHF_REAL_DATA_APPROVAL`, `DHF_REAL_DATA_DESTINATION_SHA256`, the account fingerprint (`destination_fingerprint`, `office_check.py --destination-fingerprint`) and `require_evidence_access` are removed. Manifests no longer record `real_data_approval`. The workspace's Copilot check now reports the signed-in login and GitHub's allowance.
  - **No local Copilot credit caps.** `DHF_COPILOT_CREDIT_CAP`, `DHF_COPILOT_CREDITS_PER_RUN`, `DHF_COPILOT_CREDITS_PER_1K` and the `out/ledger.json` reservation ledger are removed. Copilot's own plan limit is the only cap; commands print the credits they used and manifests keep `copilot_credits`.
  - **Copilot and mock only.** The OpenAI and Anthropic adapters, their price table (`specs/llm/prices.yaml`), the dollar budget guards (`DHF_MAX_USD_PER_RUN`, `DHF_BUILD_BUDGET_USD`, `DHF_PROVIDER_BUDGET_USD`, `DHF_HARD_CAP_USD_*`) and the `openai`/`anthropic` dependencies are removed. `tools/demo.py --live` uses Copilot.
  - **Kept:** the response cache, claim validation and citations, ADO read-only, tracked changes and approvals, PAT encryption, GitHub sign-in and project members, and the one-time access link.
  - An empty `DHF_PROVIDER` means the defaults: the workspace reviews with Copilot, the command line runs offline.
- **Consequences:** No AI settings are needed beyond a Copilot sign-in. Nothing stops a long run before Copilot's own limit, so watch the Copilot allowance in Settings. AGENTS.md rules 6–8 were updated to match.

## ADR-058 — Copilot model picker, one Inputs step, selected requirements as the trace scope (2026-12-17)

- **Context:** The owner asked to choose the AI model, found the document page cluttered (document outline, source choices, four upload slots, glossary) and asked whether traceability works. On the owner's real project, the trace and the document's coverage counted 458 requirements: the 43 work items picked in Azure DevOps plus 415 IDs parsed from an uploaded specification, none in common. No test cases were fetched, so verification was empty.
- **Decision:**
  - **Model:** Settings → AI review lists the Auto tiers and models the account's Copilot plan offers (`rpc.models.list`; ones the plan blocks are shown disabled). The choice is saved per project (`project_settings.ai_model`, added to older workspaces when they open) and used for every AI step: `LLM(model=...)` overrides both tiers. The cache key already includes the model.
  - **Trace scope:** when Azure DevOps requirements exist, they are the scope of the trace, the RTM and the document's requirement coverage. Requirements parsed from uploaded files stay evidence for the AI review.
  - **Tests:** every document's fetch follows Tested By links to the test cases (before, only an SSTR with test plans did), so verification links exist.
  - **Document page:** Inputs and Requirements are one step: the Word file, a requirements summary with Fetch again, and supporting files folded away. Removed the outline panel, the encryption wording, the source selector (kept only to move a document back to the project connection) and the glossary.
- **Consequences:** The trace shows the selected requirements with their real verification. Design, code and risk stay "not assessable" until a source records those links. Choosing a model changes cache keys, so the next run calls Copilot again.
