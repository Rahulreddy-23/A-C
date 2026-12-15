# DHF Automation

Drafts IEC 62304 Design History File (DHF) documents from Azure DevOps (ADO) evidence. Traceability is computed deterministically and every draft goes through human review.

The tool reads requirements, risks, tests and design documents from ADO (read-only) or from local exports. It computes traceability, coverage and gaps in code. AI drafts only the narrative sections, as typed claims that cite source artifacts and are validated against the evidence. Drafts reach reviewers as pull requests in a separate docs repository, as Word documents with a provenance manifest.

## What it does

- **Ingests evidence** from ADO work items, test runs and repositories, or from existing DHF Word documents and ADO CSV exports.
- **Traces and finds gaps**: requirements trace matrix (RTM), coverage, and rule-based gap and consistency findings.
- **Drafts documents**: SSTR, SUTR, RTM, SAD, SDD, DRR and sFMEA, as Word and Markdown.
- **Supports review**: draft PRs, a readiness check, controlled baselines and tracked-change redlines.
- **Tracks change impact**: finds stale sections after evidence changes and regenerates only those sections.
- **Exports**: an offline HTML evidence explorer and an audit pack with verified hashes.

## Set up on Windows

Use **Windows PowerShell** (Start menu → type *PowerShell*). Every command below runs there.

### 1. Install Git and uv (once)

```powershell
winget install --id Git.Git -e
winget install --id astral-sh.uv -e
```

Close PowerShell and open a new window so both commands are found, then check:

```powershell
git --version
uv --version
```

uv installs Python 3.12 for the project, so you do not need to install Python. Without winget, use [Git for Windows](https://git-scm.com/download/win) and the [uv installer](https://docs.astral.sh/uv/getting-started/installation/).

### 2. Get the code and run setup

```powershell
cd $HOME
git clone https://github.com/Rahulreddy-23/A-C.git
cd A-C
powershell -ExecutionPolicy Bypass -File .\setup.ps1
```

`setup.ps1`:
- installs uv with winget if it is missing
- installs Python and the project libraries (`uv sync`)
- creates `.env` from `.env.example` with a key that encrypts saved Azure DevOps tokens (`uv run dhf setup`)

`-ExecutionPolicy Bypass` lets this one script run without changing any Windows setting. Running setup again is safe: it never replaces an existing key.

- **Folder:** clone into your home folder, as above, not into a OneDrive-synced Desktop or Documents folder. Syncing can lock files under `.venv` and `out`.
- **Without the script:** `uv sync` then `uv run dhf setup` do the same steps.

### 3. Start the workspace

```powershell
uv run dhf serve --project-id my-project
```

- **Browser:** your default browser opens the workspace. The PowerShell window also shows the access link (`Open this link in your browser (it works once): …`). If the page asks for it, or you use another browser, copy that link into the address bar.
- **Stopping:** keep the PowerShell window open while you work, and press **Ctrl+C** in it to stop.
- **Restarting:** run the same command again. Each start opens a new one-time link in a new tab, and a link works only once, so close tabs from earlier starts.
- **This computer only:** the workspace listens only on this computer (`http://127.0.0.1:8765`). If Windows asks whether Python may use networks, you can choose **Cancel**.
- **Saved work:** projects, inputs and drafts are saved under `out\workspaces\`. They are still there after you stop, and the next start lists every project.

### 4. Your first project

1. The **Projects** page opens and lists `my-project`, with no release yet. Open it, then enter its name and release under **Settings → Project**, or select **Create project** for a new one. The release (for example `1.1`) decides which test results count.
2. Under **Inputs → Azure DevOps**, enter:
   - the organization URL (`https://dev.azure.com/<org>`)
   - the project name
   - how to select requirements: a saved query, WIQL, an area path or work item IDs
   - a PAT with **Work Items (Read)**, plus **Test Management (Read)** for the SSTR

   Then **Save connection** and **Test connection**.
3. Open a document from the left menu, or from a cell on the Projects page. Select **Fetch requirements**, then **Add files** for its inputs (see [Document inputs](#document-inputs)).
4. Under **AI review**, select **Run AI review**. GitHub Copilot reads the document part by part next to the requirements that concern each part and proposes exact edits; rule checks add coverage and placeholder findings. Sign in with `gh auth login` (or save a Copilot token under **Inputs → GitHub**). To turn AI off, choose **Offline rules** under **Settings → AI review**.
5. Approve, reject or mark each finding *Needs clarification*, one at a time or in bulk with one rationale. Then generate the tracked-change copy under **Redline** and finalize it (see [Review an existing document](#review-an-existing-document)).

### Update to the latest version

```powershell
cd $HOME\A-C
git pull
powershell -ExecutionPolicy Bypass -File .\setup.ps1
```

Your `.env` and everything under `out\` are kept.

### Troubleshooting on Windows

| Problem | Fix |
|---|---|
| `git` or `uv` is not recognized | Open a new PowerShell window after installing. |
| `running scripts is disabled on this system` | Run the script as shown: `powershell -ExecutionPolicy Bypass -File .\setup.ps1`. |
| `uv sync` fails with a certificate error, such as `UnknownIssuer` | Your network inspects HTTPS. Run `powershell -ExecutionPolicy Bypass -File .\setup.ps1 -NativeTls`. |
| `Access is denied` for a file in `.venv` | Stop any running workspace (Ctrl+C) and keep the folder out of OneDrive. |
| The page says "Open the access link shown in the window running dhf serve to sign in." | Copy the link from the PowerShell window running `dhf serve` into the browser's address bar. |
| The page says "This access link was already used, or the workspace restarted." | Each link works once. Close the tab. In the window running `dhf serve`, press Ctrl+C, start it again, and use the new link. |
| The page shows any other sign-in message, such as "Open the one-time access link that dhf serve printed" | That page comes from older code. Stop every window running `dhf serve`, then [update to the latest version](#update-to-the-latest-version) and start once. |
| "Port 8765 is already in use, probably by another DHF workspace." | A workspace is still running, for example from `setup.ps1 -Start` in another window. Stop it with Ctrl+C there, or add `--port 8766`. |
| "Saving a PAT needs APP_ENCRYPTION_KEY in .env" | Stop the workspace, run `uv run dhf setup`, then start it again. |
| "The saved PAT cannot be decrypted. Save a replacement." | The key in `.env` changed. Enter the PAT again under **Inputs → Azure DevOps**. |
| `dhf` is not recognized | Run it through `uv run` from the `A-C` folder. |

To run the real project from the command line on the office laptop (read-only Azure DevOps, drafting through GitHub Copilot), follow [docs/OFFICE_LAPTOP_GUIDE.md](docs/OFFICE_LAPTOP_GUIDE.md).

## Set up on macOS

```bash
xcode-select --install   # Git, once
brew install uv          # once
git clone https://github.com/Rahulreddy-23/A-C.git
cd A-C
uv sync
uv run dhf setup
uv run dhf serve --project-id my-project
```

Then follow [Your first project](#4-your-first-project). Press Ctrl+C in Terminal to stop the workspace.

## The workspace

It opens on **Projects**: one row per project and one cell per document (SAD, SDD, SSTR, DRR, sFMEA). Each cell shows the draft version, its review blockers and its status, and opens that document. Inside a project, the left rail names the project and its release. The address always carries the project (`#/p/<project>/documents/sstr`), so Back, bookmarks and shared links open the right one. Select the project name in the top bar to switch; you stay on the same page in the other project.

| Area | What you do there |
|---|---|
| **Projects** | See every project and the state of each of its documents, create, open, archive and restore projects. Each keeps its own Azure DevOps connections, inputs, drafts and approvals. |
| **Overview** | See one project's requirements, coverage at each trace level, latest results, documentation and traceability completeness, gaps by category, and each document's status. |
| **Documents** | For SAD, SDD, SSTR, DRR and sFMEA, five steps: Inputs, Evidence, Draft, Review, Approve. Read what changed since the last version in the browser, or download Word with tracked changes. DRR collects inputs only for now. |
| **Sources** | Every uploaded file, by document, with the secrets redacted from it. |
| **Azure DevOps** | The project's read-only connection and PAT. |
| **GitHub** | The Copilot token for AI review and the repository token for code, with their checks, expiry and GitHub's monthly Copilot allowance. Under **Repositories**, add `owner/name` and select **Read now**: code, docs, commits and merged pull requests become cited evidence at one pinned commit. GitHub is only read. |
| **Traceability** | **Graph** shows one requirement, file or test and everything that traces to it, code included; select a card to see its source and why each link exists. Check coverage in a filterable RTM and gaps grouped by what is missing. Export the RTM as CSV. |
| **Review** | Accept or reject AI suggestions one at a time or in bulk with one rationale, write the sections only people can write, see tracked changes, and record the eQMS approval. |
| **Questions** | Answer rule-based and AI-asked questions (`Q01`–`Q05`, `claims.v2`). Answers become cited `ANS-<n>` evidence and **Apply answers** redrafts only their sections. |
| **Changes** | Chronological timeline of Azure reads, repository reads, drafts, applied answers, review decisions, tracked-change copies, finalizations and eQMS approvals, with per-section redlines and reasons. |
| **Settings** | Choose Offline rules or GitHub Copilot for drafting, see the credits left, and edit or archive the project. |

### Document inputs

Each input accepts multiple files, including multiple existing SDDs. Word `.docx` and the listed UTF-8 text, code and CSV formats are supported, up to 40 MB per file. The workspace warns when it redacts a likely secret.

- **SAD, SDD and sFMEA** accept an SRD or PRD in place of Azure requirements.
- **SSTR:** a results CSV with `Test Case ID` and `Outcome` columns, and optional `Release` and `Completed Date` columns.
- **sFMEA:** it analyses only Class C units, so every unit needs a recorded IEC 62304 class.
  - When the design documents do not state one, add a **Safety classification** CSV with `Item` (unit or component ID or title) and `Safety class` (`A`, `B` or `C`) columns.
  - The file fills only classes the evidence does not state, and a unit's own class wins over its component's.
  - Drafting stops and names the units still missing a class; it never guesses.

### Code from GitHub

Code links to a requirement only where a person wrote the ID, so every link can be checked:

- a comment such as `# Implements: SRS-012` in the file;
- `AB#1013` in a commit message, a merged pull request or its branch name;
- a GitHub commit link on the Azure DevOps work item.

For example, a commit "Latch unsafe alarms AB#1013" links that commit to work item 1013, and the files it changed join the AI context of sections about 1013. IDs that name no requirement and pull requests not merged yet are listed under the repository, not linked. Folders such as `node_modules`, binaries and very large files are skipped and counted. Sections of the SAD and SDD that describe structure and behaviour receive the linked code, plus a few search matches, as cited evidence.

### Keeping drafts current

Drafts are saved under `out/workspaces/<project-id>/<document>/drafts/`. After evidence changes, the document page lists which sections went stale, and why.

- **Update draft** redrafts only the stale sections, and the Word file shows the changes as tracked changes.
- **After a release change,** **Update draft** redrafts every section. **Redraft from scratch** does the same on demand, as a new version.
- **Approval:** a recorded eQMS reference makes that version the baseline. A later change needs approval again.

### Questions

When required human inputs are empty, a unit lacks a safety class, a requirement has an unlinked code candidate, a review finding needs clarification, or an AI section lacks evidence (`claims.v2`), the workspace asks a question instead of guessing.

- Open questions appear in the top bar (with an orange badge when any are open) and on **Work → Questions**, grouped by document and section.
- Each answer is saved with who answered and when, and enters the evidence graph as `ANS-<n>`.
- Selecting **Apply answers** writes `Q01` answers into their human sections and triggers a selective redraft of only the sections targeted by other answers, keeping all other sections byte-identical.
- Confirming a `Q03` code candidate adds a `human_confirmed` `implements` link to the traceability graph.

### Changes

**Work → Changes** shows a day-grouped timeline combining Azure DevOps fetches, GitHub repository reads, draft updates, applied answers, review decisions, redline copies, finalizations and eQMS approvals. Every draft version is archived under `history/v<N>.md` and `v<N>.manifest.json`; expanding a draft entry renders its per-section redline alongside the specific causes (for example `Answer ANS-3 by peer` or `SRS-012 revision 1 → 2`).

### Review an existing document

Every document page is this review flow; the workspace does not write drafts.

1. **Inputs:** Upload an existing `.docx` (`existing_<doc>`). The original bytes are stored encrypted at rest with `APP_ENCRYPTION_KEY`; the page displays its heading outline, table count and referenced IDs. Switching the target resets open findings.
2. **Requirements:** Review or refresh the Azure DevOps snapshot and uploaded requirement files.
3. **AI review:** Select **Run AI review**. Copilot proposes edits that quote the document (replace, insert after, comment) with a reason, kind, confidence and the evidence it cites. Edits whose quote is not found exactly once, or that cite unknown IDs or numbers not in the evidence, are dropped with a reason. Version history and approval sections are skipped. Alongside them are deterministic findings (missing template sections, requirement coverage Covered/Partial/Missing, unknown IDs, placeholders such as `TBD`/`TODO`, missing components/code files and SSTR totals). Approve, reject or mark findings *Needs clarification* (which creates a `Q04` question) in bulk with one rationale, or add manual find-and-replace edits.
4. **Redline:** Write approved findings into a tracked-change copy (`DHF Assistant (AI review)`, Track Changes enabled, Word comments citing finding and evidence), preview insertions/deletions in the browser and download the `.docx`.
5. **Finalize:** Upload the Word-reviewed copy to inspect remaining open revisions and comments, then finalize with confirmation to accept remaining changes and strip comments into `<doc>_FINAL_v<N>.docx`. Nothing decrypted stays on disk outside a short-lived temporary directory.

### Access and tokens

- **Access link:** the local workspace uses a one-time access link for the owner. Add local members with repeated `--member` flags; each member gets their own link.
- **PATs and GitHub tokens:** they are encrypted with `APP_ENCRYPTION_KEY` and never shown again; the page shows only the last four characters. PAT changes are attributed to the signed-in local session, and the browser shows an expiry when you supply one from Azure DevOps.
- **Future work:** hosted organization sign-in and Key Vault integration. See the [Microsoft PAT documentation](https://learn.microsoft.com/en-us/azure/devops/organizations/accounts/use-personal-access-tokens-to-authenticate?view=azure-devops).

## Configuration

Settings are read from `.env`, which git ignores and `dhf setup` creates. The defaults work for the browser workspace with the mock AI provider.

| Setting | Purpose |
|---|---|
| `APP_ENCRYPTION_KEY` | Encrypts saved PATs and GitHub tokens. `dhf setup` fills it in; keep it unchanged. |
| `APP_ADO_MAPPING` | Optional custom Azure DevOps work-item mapping for the browser workspace. |
| `DHF_PROVIDER` | The default AI provider (see [AI providers](#ai-providers)); the workspace defaults to `copilot`. A project's choice under **Settings → AI review** overrides it. |
| `DHF_REVIEW_MAX_CALLS`, `DHF_REVIEW_PART_CHARS` | AI review limits: Copilot calls per review (default 8) and characters per part (default 14000). |
| `ADO_*`, `APP_ADO_PAT` | Command-line ingest only. The defaults point at the local Azure DevOps mock. |

Enter Azure DevOps and GitHub credentials in the browser, never in `.env`. Other AI credentials go in `.env`.

## Commands

Run every command from the repository root. `uv run dhf --help` lists all commands, and `uv run dhf <command> --help` shows the options of one.

| Command | What it does |
|---|---|
| `uv run mock-ado serve` | Starts the local ADO mock on port 8089. Keep it running in a second terminal. |
| `uv run dhf ingest` | Reads evidence from ADO into a versioned snapshot (`--source fixtures` works offline). |
| `uv run dhf import-docs <folder>` | Imports an existing DHF (Word documents and ADO CSV exports) offline. |
| `uv run dhf gaps` | Writes gap findings and coverage to `out/gaps.md`. |
| `uv run dhf rtm` | Writes the requirements trace matrix to `out/rtm.md`. |
| `uv run dhf generate <doc>` | Drafts `sstr`, `sutr`, `rtm`, `sad`, `sdd`, `drr` or `sfmea` into `out/documents/`. |
| `uv run dhf generate <doc> --open-pr` | Opens a draft PR in the docs repository. |
| `uv run dhf check <doc> --pr-id <id>` | Rechecks the edited PR and posts its readiness status. |
| `uv run dhf baseline <doc> --pr-id <id>` | Tags a merged document as a controlled baseline. |
| `uv run dhf impact --since baseline` | Reports which sections are stale after evidence changes. |
| `uv run dhf regenerate --stale --open-pr` | Regenerates only the stale sections. |
| `uv run dhf explore` | Writes the offline evidence explorer to `out/explorer.html`. |
| `uv run dhf refresh` | Reads ADO again, records changes and stale sections, and updates the gap reports and explorer. |
| `uv run dhf setup` | Creates `.env` from `.env.example` with a PAT encryption key; never replaces an existing key. |
| `uv run dhf serve` | Opens the DHF workspace in the browser: projects, documents, traceability, review and settings. |
| `uv run dhf serve --explorer-only` | Opens the existing CLI evidence explorer and its **Refresh from ADO** action. |
| `uv run dhf audit-pack` | Exports drafts, provenance and verified hashes as a ZIP. |

## Review workflow

1. `generate --open-pr` opens a draft PR with Markdown, Word and a manifest.
2. Reviewers edit the Markdown in the PR. AI suggestions are marked `[Suggested — review required]`. To accept one, remove that prefix; to reject it, remove the claim. In both cases, record the decision with the claim's `dhf-claim` ID, as `accepted` or `rejected`:
   ```md
   <!-- dhf-resolution:<claim-id> accepted reviewer=Name rationale=Why -->
   ```
3. `check --pr-id` rebuilds the Word document and posts the `DHF review readiness` status.
4. A person merges the PR. `baseline` tags it (`sstr-v1`, `sstr-v2`, …), and later drafts show Word redlines against that baseline.

The tool never merges PRs and never writes to ADO work items or source repositories. Approvals and e-signatures stay in the eQMS.

## AI providers

Set `DHF_PROVIDER` in `.env` or choose a provider per command with `--provider`. The command line defaults to `mock`; the workspace defaults to `copilot`.

| Provider | Use |
|---|---|
| `mock` | Offline. Copies source text to test the pipeline, not the prose. |
| `copilot` | The approved path: GitHub Copilot through the Copilot SDK. Sign in once with `gh auth login`. Uses your Copilot AI credits. |
| `openai`, `anthropic` | Development rehearsals on **synthetic data only**. Set `OPENAI_API_KEY` or `ANTHROPIC_API_KEY`. |

Paid calls go through a cost ledger (`out/ledger.json`) with per-run and total spending caps (Copilot credits are capped per run and per month). Responses are cached, and cache hits are free. Company evidence reaches only GitHub Copilot, and only with a recorded clearance and the fingerprint of the cleared account. Personal API providers require synthetic evidence.

The Copilot SDK downloads its runtime from GitHub on first use, so the first draft needs network access. It has no temperature setting, so a redraft without the cache can be worded differently.

**Two modes.** Copilot Fusion picks the model. Ordinary sections use `fusion:standard`; judgement-heavy ones (risk analysis, release conclusion, design review, proposals) use `fusion:high`, or standard if your Copilot plan lacks it. Each section's manifest records the model and level that ran.

**Sign in with GitHub.** In `.env`, set `DHF_GITHUB_CLIENT_ID` and `DHF_GITHUB_CLIENT_SECRET` from a GitHub OAuth App (callback `http://127.0.0.1:8765/api/github/callback`) and list allowed usernames in `DHF_GITHUB_ALLOWED`. The workspace then replaces its one-time links with a sign-in button, and each person's drafts use their own Copilot credits. Tokens stay in memory. The workspace still listens on this computer only; hosting it for a team is not built yet.

## Scripted CLI onboarding

For direct CLI ingest from a real organization, set `ADO_BASE_URL`, `ADO_PROJECT`, `APP_ADO_PAT` and `ADO_SCOPE` in `.env`. Real organizations are read-only by default. `uv run dhf discover` drafts a field mapping for review. Company data is processed on your machine and stays under `out/`. [Onboard a real project](docs/REAL_DATA_ONBOARDING.md)

## Development

These commands are the same in PowerShell and macOS Terminal:

```bash
uv run pytest
uv run ruff check .
uv run ruff format --check .
```

Tests use the mock provider and an in-process ADO mock. CI runs the tests and the offline demo on Ubuntu and Windows. Run `uv run python tools/demo.py` explicitly to rehearse with synthetic data.

```
src/dhf/      product: ingest, graph, trace, generate, llm, render, review, impact, cli
specs/        document templates, prompts, schemas, rules and ADO mapping (data, not code)
tools/        local ADO mock, synthetic seeder and demo (test tooling, not product)
data/         synthetic Kestrel dataset
tests/        unit and contract tests
docs/         specification, decisions, progress and onboarding
```

## Rules

- Counts, coverage, IDs and dates are computed in code, never by AI.
- Every AI claim is typed and cited, and claims with unknown citations are rejected.
- Source systems are read-only. The only write is a branch, commit or PR in the docs repository.
- Only synthetic data goes to external AI APIs.
- Browser PATs are encrypted in local SQLite. Encryption and provider keys stay in the environment or ignored `.env`.

The full rulebook for contributors is in [AGENTS.md](AGENTS.md).

## Documentation

- [Product brief](docs/BRIEF.md): specification and milestones
- [Onboard a real project](docs/REAL_DATA_ONBOARDING.md)
- [Decisions](docs/DECISIONS.md): architecture decision log
- [Progress](docs/PROGRESS.md): milestone evidence and known issues
- [Review](docs/REVIEW.md): review findings
