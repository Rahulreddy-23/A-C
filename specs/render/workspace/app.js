'use strict';
(() => {
const $ = id => document.getElementById(id);
const DOCS = ['sad', 'sdd', 'sstr', 'drr', 'sfmea'];
const SHORT = {sad: 'SAD', sdd: 'SDD', sstr: 'SSTR', drr: 'DRR', sfmea: 'sFMEA'};
const DOC_FULL = {
  sad: 'Software Architecture Document',
  sdd: 'Software Detailed Design',
  sstr: 'Software System Test Report',
  drr: 'Design Review Record',
  sfmea: 'Software FMEA'
};
const GLOSSARY = {
  evidence: {term: 'Evidence', meaning: 'The requirements, design files, code and test results this app reads from your sources. e.g. Work item SRS-012 from Azure DevOps or a test results CSV.'},
  trace_link: {term: 'Trace link', meaning: 'A confirmed connection between two items, such as a requirement and the test that verifies it. e.g. TC-114 verifies SRS-012.'},
  gap: {term: 'Gap', meaning: 'A requirement with nothing linked to it yet, such as no design or no test. e.g. "SRS-012 has no test."'},
  rtm: {term: 'RTM', meaning: 'Requirement Traceability Matrix: a table showing each requirement alongside its design, code, tests and risk controls. e.g. Export RTM (CSV) downloads this table for review.'},
  blocker: {term: 'Blocker', meaning: 'Something a person must decide or write before the document can be approved. e.g. An AI suggestion that still needs to be accepted or rejected.'},
  claim_kinds: {term: 'Sourced / inferred / suggested', meaning: 'Taken straight from evidence / concluded from evidence / proposed by the AI for a person to decide. e.g. A release conclusion is always marked Suggested.'},
  redline: {term: 'Redline', meaning: 'A copy showing what changed since the previous version, as Word tracked changes. e.g. Updating a draft after SRS-012 changes marks only the edited text.'},
  validator: {term: 'Validator', meaning: 'The automatic check that verifies every AI sentence cites real IDs and matches computed numbers before it reaches a document. e.g. A claim citing an unknown ID is rejected for review.'},
  eqms_ref: {term: 'eQMS reference', meaning: 'The document control or change-request number from your quality management system. e.g. DCR-1234.'},
  ai_question: {term: 'Question', meaning: 'A question raised when evidence is missing or unclear, instead of letting the app guess. e.g. Asking for the maximum infusion rate when the spec says TBD.'},
  stale: {term: 'Stale section', meaning: 'A document section whose source requirement, code or test result changed after the draft was written. e.g. Editing SRS-012 marks the Architecture section stale.'},
  anchor: {term: 'Anchor', meaning: 'The heading or sentence in an existing Word document where a finding or tracked change will be placed. e.g. The "Alarm handling" heading in an existing SAD.'},
  pat: {term: 'PAT', meaning: 'A personal access token: a password-like key that lets this app read Azure DevOps or GitHub on your behalf, read-only. e.g. A token with Work Items (Read).'},
  wiql: {term: 'WIQL', meaning: 'Azure DevOps\'s query language. Use it only if you already have a query written. e.g. SELECT [System.Id] FROM WorkItems WHERE [System.TeamProject] = \'Kestrel\'.'}
};
const STAGE = {
  no_inputs: ['No inputs yet', 'muted'], inputs_ready: ['Ready to review', ''], draft: ['Needs review', 's-warn'],
  in_review: ['In review', 's-warn'], ready: ['Ready for approval', 's-ok'], approved: ['Approved', 's-ok']
};
const REASON = {
  section_integrity: 'Section markers were edited or removed', ai_unavailable: 'Sections AI could not draft',
  stale: 'Sections out of date with the evidence', human_input_required: 'Sections only a person can write',
  unresolved_suggestion: 'AI suggestions to decide', rejected_text_present: 'Rejected text still in the document',
  suggestion_label_present: 'Sections still marked [Suggested]', unreviewed_validator_rejection: 'Validator rejections to acknowledge'
};
const CAUSE = {
  query_facts_changed: 'computed facts changed', entity_removed: 'the item it describes was removed',
  one_hop_neighbor: 'a linked item changed', revision_changed: 'source revision changed', content_changed: 'source content changed'
};
const HINTS = {
  project_name: {placeholder: 'e.g. Kestrel Infusion Pump', help: 'The name people know this product release by.'},
  project_product: {placeholder: 'e.g. Kestrel IP-200', help: 'Optional.'},
  project_version: {placeholder: 'e.g. 2.1', help: 'Optional. The product version this documentation is for.'},
  project_release: {placeholder: 'e.g. 2.1.0', help: 'Letters, digits, dots or dashes, such as 2.1.0. It selects which test results count.'},
  project_repository_url: {placeholder: 'e.g. https://github.com/kestrel-dev/pump', help: 'Optional HTTPS link, for reference only.'},
  project_ado_project: {placeholder: 'e.g. Kestrel', help: 'Optional. The project name shown at the top of Azure DevOps.'},
  project_business_unit: {placeholder: 'e.g. Medication Delivery', help: 'Optional.'},
  project_description: {placeholder: 'e.g. Infusion pump software, release 2.1: alarm latching and dose limits.', help: 'Optional. One or two sentences.'},
  ado_org: {placeholder: 'https://dev.azure.com/your-org', help: 'The address you open Azure DevOps at, up to the organization name.'},
  ado_project: {placeholder: 'e.g. Kestrel', help: 'Exactly as written in Azure DevOps.'},
  ado_query_type: {
    help: {
      saved_query: 'Saved query: use when your team already maintains a shared query in Azure DevOps.',
      wiql: 'WIQL: use only if you already have an Azure DevOps query written in WIQL.',
      area_path: 'Area path: use to read every work item under one product or team folder.',
      work_item_ids: 'Work item IDs: use when you want a specific list of work item numbers.'
    }
  },
  ado_query_saved_query: {placeholder: 'e.g. 7f3c2a1e-… (copy it from the query\'s web address)'},
  ado_query_wiql: {placeholder: 'e.g. SELECT [System.Id] FROM WorkItems WHERE [System.TeamProject] = \'Kestrel\''},
  ado_query_area_path: {placeholder: 'e.g. Kestrel\\Pump Software'},
  ado_query_work_item_ids: {placeholder: 'e.g. 1201, 1202, 1215'},
  ado_plans: {placeholder: 'e.g. 4021, 4022', help: 'Optional; only for the Software System Test Report. The number is in the plan\'s web address.'},
  ado_runs: {placeholder: 'e.g. 4021, 4022', help: 'Optional; only for the Software System Test Report. The number is in the run\'s web address.'},
  ado_pat: {placeholder: 'e.g. paste the token Azure DevOps showed you', help: 'Create one in Azure DevOps → User settings → Personal access tokens, read-only, with Work Items (Read) and Test Management (Read).'},
  ado_expiry: {help: 'Optional. Copy the expiry Azure DevOps shows when you save a new token.'},
  github_copilot_token: {placeholder: 'github_pat_…', help: 'Create it in GitHub → Settings → Developer settings → Personal access tokens. A fine-grained token owned by your personal account, with the account permission Copilot Requests. Classic tokens (ghp_) do not work with Copilot.'},
  github_repo_token: {placeholder: 'github_pat_… or ghp_…', help: 'Create it in GitHub → Settings → Developer settings → Personal access tokens. Read-only access to the repositories this project uses: Contents and Metadata (fine-grained), or the repo scope (classic).'},
  github_expiry: {help: 'Optional. So the app can warn you a week before it stops working. Test fills this in when GitHub reports it.'},
  github_api_url: {placeholder: 'https://api.github.com', help: 'Leave as it is unless your company runs GitHub Enterprise Server (then e.g. https://github.kestrel.example/api/v3).'},
  repo_name: {placeholder: 'e.g. kestrel-dev/pump', help: 'Owner and name, as in the repository\'s web address.'},
  repo_branch: {placeholder: 'e.g. main — blank reads the default branch', help: 'Optional.'},
  repo_paths: {placeholder: 'e.g. src, docs — blank reads the whole repository', help: 'Optional, comma-separated.'},
  review_bulk_rationale: {placeholder: 'e.g. Matches SRS-012 and the latest alarm test run'},
  review_section_manual: {placeholder: 'e.g. Alarm latching is managed by the Alarm Manager per SRS-012.'},
  review_section_human: {placeholder: 'e.g. Approved at design review DCR-1234; see eQMS for signatures.'},
  review_why: {placeholder: 'e.g. Rewrote to cite the latest test run'},
  review_approval_ref: {placeholder: 'e.g. DCR-1234'},
  review_approval_comment: {placeholder: 'e.g. Approved at design review, minutes in DCR-1234', help: 'Optional.'},
  existing_rationale: {placeholder: 'e.g. Matches SRS-012 and the latest alarm test run'},
  existing_find: {placeholder: 'Exact text in document to replace'},
  existing_replace: {placeholder: 'Replacement text (leave blank to delete)', help: 'Optional. Leave blank to delete the matched text.'},
  question_answer: {placeholder: 'Write the factual answer and name its source, e.g. The limit is 999 mL/h, from PRD section 4.2'},
  projects_search: {placeholder: 'Search by name, product or release'},
  graph_search: {placeholder: 'Find an ID, file or title'},
  matrix_search: {placeholder: 'Filter by ID or title'}
};
const SELECTORS = {
  saved_query: ['Saved query ID', HINTS.ado_query_saved_query.placeholder],
  wiql: ['WIQL', HINTS.ado_query_wiql.placeholder],
  area_path: ['Area path', HINTS.ado_query_area_path.placeholder],
  work_item_ids: ['Work item IDs', HINTS.ado_query_work_item_ids.placeholder]
};
const TYPES = {
  user_need: 'User need', system_req: 'System requirement', software_req: 'Software requirement', component: 'Software item',
  software_unit: 'Software unit', code_change: 'Code change', code_file: 'Code file', test_case: 'Test case', test_result: 'Test result', test_run: 'Test run',
  risk_control: 'Risk control', hazard: 'Hazard', defect: 'Defect', review: 'Review', action_item: 'Action item',
  adr: 'Architecture decision', soup: 'SOUP', document_section: 'Document section'
};
const ctx = {session: null, projects: [], pid: null, project: null, questions: null};
let view = 0, busy = false, flash = null;

function h(tag, props, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props || {})) {
    if (value === undefined || value === null || value === false) continue;
    if (key === 'class') node.className = value;
    else if (key === 'text') node.textContent = value;
    else if (key.startsWith('on')) node.addEventListener(key.slice(2), value);
    else if (key in node && typeof value !== 'string') node[key] = value;
    else node.setAttribute(key, value === true ? '' : value);
  }
  for (const child of children.flat(Infinity)) {
    if (child === undefined || child === null || child === false) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}
function icon(d, size = 14) {
  const ns = 'http://www.w3.org/2000/svg', svg = document.createElementNS(ns, 'svg'), path = document.createElementNS(ns, 'path');
  for (const [k, v] of [['width', size], ['height', size], ['viewBox', '0 0 16 16'], ['aria-hidden', 'true']]) svg.setAttribute(k, v);
  for (const [k, v] of [['d', d], ['fill', 'none'], ['stroke', 'currentColor'], ['stroke-width', '1.6'], ['stroke-linecap', 'round'], ['stroke-linejoin', 'round']]) path.setAttribute(k, v);
  svg.append(path);
  return svg;
}
const CHECK = 'M3 8.5l3 3 7-7', CIRCLE = 'M8 2.5a5.5 5.5 0 1 0 0 11a5.5 5.5 0 1 0 0-11';
// One stroke family for the shell, drawn on a 16-unit grid.
const ICON = {
  overview: 'M2.5 2.5h4.5v4.5h-4.5zM9 2.5h4.5v4.5H9zM2.5 9h4.5v4.5h-4.5zM9 9h4.5v4.5H9z',
  sources: 'M3 9.5v3a1 1 0 0 0 1 1h8a1 1 0 0 0 1-1v-3M8 2.5v7.5M5 5.5l3-3 3 3',
  azure: 'M6.5 9.5l3-3M5.2 7.8L3.8 9.2a2.1 2.1 0 0 0 3 3l1.4-1.4M7.8 5.2l1.4-1.4a2.1 2.1 0 0 1 3 3l-1.4 1.4',
  github: 'M5 2.75v7M5 10.25a1.75 1.75 0 1 0 0 3.5a1.75 1.75 0 1 0 0-3.5M11 2.25a1.75 1.75 0 1 0 0 3.5a1.75 1.75 0 1 0 0-3.5M11 5.75c0 3.25-6 1.75-6 4.5',
  traceability: 'M4 4.75a1.75 1.75 0 1 0 0-3.5a1.75 1.75 0 1 0 0 3.5M12 9.75a1.75 1.75 0 1 0 0-3.5a1.75 1.75 0 1 0 0 3.5M4 14.75a1.75 1.75 0 1 0 0-3.5a1.75 1.75 0 1 0 0 3.5M5.5 4l5 3M5.5 12l5-3',
  review: 'M3 2.5h10v11H3zM5.5 8.2l1.8 1.8 3.2-3.5',
  questions: 'M8 2a6 6 0 1 0 0 12a6 6 0 1 0 0-12M6.2 6.2a1.8 1.8 0 0 1 3.5.6c0 1.2-1.7 1.5-1.7 2.4M8 11.6h.01',
  changes: 'M8 3.5v4.5l3 2M8 2a6 6 0 1 0 0 12a6 6 0 1 0 0-12',
  setup: 'M3 4.5h1.5M7 4.5h6M3 8h1.5M7 8h6M3 11.5h1.5M7 11.5h6',
  settings: 'M2.5 4.5h11M2.5 11.5h11M10.5 3v3M5.5 10v3',
  moon: 'M13.5 9.6A5.6 5.6 0 0 1 6.4 2.5a5.6 5.6 0 1 0 7.1 7.1z',
  sun: 'M8 5.25a2.75 2.75 0 1 0 0 5.5a2.75 2.75 0 1 0 0-5.5M8 1.5v1.25M8 13.25v1.25M1.5 8h1.25M13.25 8h1.25M3.4 3.4l.9.9M11.7 11.7l.9.9M3.4 12.6l.9-.9M11.7 4.3l.9-.9',
  spark: 'M8 2v3M8 11v3M2 8h3M11 8h3M4.5 4.5l1.6 1.6M9.9 9.9l1.6 1.6M4.5 11.5l1.6-1.6M9.9 6.1l1.6-1.6',
  plus: 'M8 3v10M3 8h10',
  copy: 'M5.5 5.5h7v7h-7zM3.5 10.5v-7h7',
  x: 'M4.5 4.5l7 7M11.5 4.5l-7 7',
  dash: 'M4.5 8h7'
};
const AI_NAME = {mock: 'Offline rules', copilot: 'GitHub Copilot'};
const daysLeft = iso => iso ? Math.ceil((new Date(iso) - Date.now()) / 86400000) : null;
const expiryText = d => d < 0 ? 'Expired' : d === 0 ? 'Expires today' : 'Expires in ' + plural(d, 'day');
const shortDate = iso => new Date(iso).toLocaleDateString([], {day: 'numeric', month: 'short', year: 'numeric'});
const QUOTA = {premium_interactions: 'Premium requests', chat: 'Chat requests', completions: 'Code completions'};
// GitHub reports several Copilot quotas. Premium requests count when the plan includes them,
// otherwise chat requests: those are what drafting spends.
function allowanceMain(a) {
  if (!a) return null;
  const premium = a.premium_interactions;
  const key = premium && (premium.included > 0 || premium.unlimited) ? 'premium_interactions' : a.chat ? 'chat' : null;
  if (!key) return null;
  const q = a[key];
  return {label: QUOTA[key].toLowerCase(), included: q.included, used: q.used, unlimited: q.unlimited, left: q.unlimited ? null : Math.max(0, q.included - q.used), reset: q.reset};
}
const allowanceText = m => m.unlimited ? 'Unlimited ' + m.label : m.left.toLocaleString() + ' of ' + m.included.toLocaleString() + ' ' + m.label + ' left this month' + (m.reset ? ' · resets ' + shortDate(m.reset) : '');
const copilotRow = () => ctx.project?.provenance.github?.find(g => g.slot === 'copilot');
const web = url => /^https?:\/\//i.test(url || '') ? url : null;
const when = value => value ? new Date(value).toLocaleString([], {dateStyle: 'medium', timeStyle: 'short'}) : '—';
const pct = value => value === null || value === undefined ? '—' : (Math.round(value * 10) / 10).toLocaleString() + '%';
const plural = (n, one, many = one + 's') => n.toLocaleString() + ' ' + (n === 1 ? one : many);
const stage = s => h('span', {class: (STAGE[s] || [s, ''])[1], text: (STAGE[s] || [s])[0]});
const note = (text, tone = '') => h('p', {class: 'note ' + tone, role: tone === 'error' ? 'alert' : 'status', text});
function say(node, text, tone = '') { node.textContent = text; node.className = 'note ' + tone; node.setAttribute('role', tone === 'error' ? 'alert' : 'status'); }
const btn = (text, onclick, cls = '') => h('button', {class: 'btn ' + cls, type: 'button', text, onclick});
const link = (href, text, cls = 'btn') => h('a', {class: cls, href, text});
const download = (href, text, cls = 'btn') => h('a', {class: cls, href, text, download: ''});
const section = (title, meta, ...body) => h('section', {class: 'section'}, h('div', {class: 'section-head'}, h('h2', {text: title}), meta ? h('span', {text: meta}) : null), ...body);
const head = (title, text, ...actions) => h('div', {class: 'head'}, h('div', {}, h('h1', {text: title}), text ? h('p', {text}) : null), actions.some(Boolean) ? h('div', {class: 'actions'}, actions) : null);
const empty = (title, text, ...actions) => h('div', {class: 'empty'}, h('h2', {text: title}), h('p', {text}), actions.length ? h('div', {class: 'actions'}, actions) : null);
const docTitle = d => ctx.session?.profile?.documents?.[d]?.title || DOC_FULL[d] || SHORT[d] || d;
const docCode = d => h('abbr', {title: docTitle(d), text: SHORT[d] || d.toUpperCase()});
function glossaryPanel(keys) {
  const items = keys.map(k => GLOSSARY[k]).filter(Boolean);
  if (!items.length) return null;
  return h('details', {class: 'glossary'},
    h('summary', {text: 'What do these words mean?'}),
    h('dl', {class: 'glossary-list'}, items.flatMap(item => [h('dt', {text: item.term}), h('dd', {text: item.meaning})])));
}
function clearFieldError(input) {
  input.removeAttribute('aria-invalid');
  const wrap = input.closest('.field');
  const err = wrap?.querySelector('.field-error');
  if (err) err.textContent = '';
}
function clearFormErrors(root) {
  if (!root) return;
  for (const el of root.querySelectorAll('[aria-invalid=true]')) clearFieldError(el);
}
function setFieldError(input, message) {
  const wrap = input.closest('.field');
  if (wrap) {
    let err = wrap.querySelector('.field-error');
    if (!err) {
      err = h('small', {id: (input.id || 'field') + '-error', class: 'field-error', role: 'alert'});
      wrap.append(err);
    }
    err.textContent = message;
    input.setAttribute('aria-invalid', 'true');
    const described = (input.getAttribute('aria-describedby') || '').split(/\s+/).filter(Boolean);
    if (!described.includes(err.id)) described.push(err.id);
    input.setAttribute('aria-describedby', described.join(' '));
    input.addEventListener('input', () => clearFieldError(input), {once: true});
  }
  input.focus();
}
function supportedExts(preferred) {
  const allowed = new Set(ctx.session?.file_types || []);
  const matched = preferred.filter(ext => allowed.has(ext));
  return matched.length ? matched : [...allowed].slice(0, 4);
}
function formatExts(exts) {
  return exts.length > 1 ? exts.slice(0, -1).join(', ') + ' or ' + exts[exts.length - 1] : exts[0] || '';
}
function uploadRoleHint(role, label) {
  const byRole = {
    requirements: supportedExts(['.csv', '.docx', '.md', '.txt']),
    specification: supportedExts(['.docx', '.md', '.txt']),
    architecture: supportedExts(['.docx', '.md', '.py', '.c', '.cs']),
    sad: supportedExts(['.docx', '.md']),
    existing_sad: supportedExts(['.docx', '.md']),
    existing_sdd: supportedExts(['.docx', '.md']),
    existing_sstr: supportedExts(['.docx', '.md']),
    existing_sfmea: supportedExts(['.docx', '.md', '.csv']),
    test_evidence: supportedExts(['.xml', '.csv', '.json', '.docx']),
    safety_classification: supportedExts(['.csv'])
  };
  const list = formatExts(byRole[role] || supportedExts(['.docx', '.md', '.csv', '.txt']));
  return 'Choose ' + label + (list ? ' (' + list + ').' : '.');
}
function table(columns, rows, emptyText = 'Nothing to show.') {
  if (!rows.length) return h('p', {class: 'muted', text: emptyText});
  return h('div', {class: 'table-wrap'}, h('table', {}, h('thead', {}, h('tr', {}, columns.map(c => typeof c === 'string' ? h('th', {scope: 'col', text: c}) : c))), h('tbody', {}, rows)));
}
const ref = item => web(item.url)
  ? h('a', {class: 'id', href: item.url, target: '_blank', rel: 'noopener', title: [TYPES[item.type] || '', item.title || '', item.revision ? 'revision ' + item.revision : ''].filter(Boolean).join(' · '), text: item.id})
  : h('span', {class: 'id', title: item.title || '', text: item.id});
function ids(list, titles = {}, types = {}) {
  if (!list.length) return h('span', {text: '—'});
  return h('span', {class: 'ids'}, list.map(id => h('span', {class: 'id', title: [TYPES[types[id]], titles[id]].filter(Boolean).join(': '), text: id})));
}
function bars(rows) {
  return h('div', {}, rows.map(r => {
    const value = r.assessable === false ? null : r.percent;
    return h('div', {class: 'bar'}, r.href ? h('a', {href: r.href, text: r.label}) : h('span', {text: r.label}),
      h('div', {class: 'track', role: 'img', 'aria-label': r.label + ': ' + (value === null ? 'not assessable' : r.covered + ' of ' + r.total)},
        h('i', {class: r.total && r.covered === r.total ? 'full' : '', style: 'width:' + (value ?? 0) + '%'})),
      h('span', {class: 'fig num', text: value === null ? 'not assessable' : r.covered + ' / ' + r.total + ' · ' + pct(value)}));
  }));
}

async function api(path, options = {}) {
  const response = await fetch(path, {credentials: 'same-origin', ...options});
  const type = response.headers.get('Content-Type') || '';
  const result = type.includes('json') ? await response.json() : {};
  if (!response.ok) throw Object.assign(new Error(result.error || 'The request failed.'), {action: result.action, status: response.status, github: result.github, url: result.url});
  return result;
}
const send = (method, value) => ({method, headers: {'Content-Type': 'application/json'}, body: JSON.stringify(value ?? {})});
const base = () => '/api/projects/' + encodeURIComponent(ctx.pid);
const docRoute = doc => base() + '/documents/' + doc;
async function act(button, fn, onError) {
  if (busy) return;
  busy = true;
  if (button) { button.disabled = true; button.setAttribute('aria-busy', 'true'); }
  try { await fn(); }
  catch (error) { if (onError) onError(error); else window.alert(error.message); }
  finally { busy = false; if (button?.isConnected) { button.disabled = false; button.removeAttribute('aria-busy'); } }
}

/* shell */
const PROJECT_PAGES = ['overview', 'setup', 'documents', 'sources', 'azure', 'github', 'traceability', 'review', 'questions', 'changes', 'settings'];
const PAGE_TITLE = {overview: 'Overview', setup: 'Setup guide', sources: 'Sources', azure: 'Azure DevOps', github: 'GitHub', traceability: 'Traceability', review: 'Review', questions: 'Questions', changes: 'Changes', settings: 'Settings'};
// Project pages carry their project in the address (#/p/<project>/<page>/<tab>), so Back,
// bookmarks and shared links always open the same project.
function route() {
  const parts = location.hash.replace(/^#\/?/, '').split('/').map(part => { try { return decodeURIComponent(part); } catch { return part; } });
  if (parts[0] === 'p' && parts[1]) {
    const [, pid, name = 'overview', sub = '', extra = ''] = parts;
    return {pid, name: name === 'dashboard' ? 'overview' : name || 'overview', sub, extra};
  }
  const [name = '', sub = '', extra = ''] = parts;
  return {pid: null, name: name === 'dashboard' ? 'overview' : name || 'projects', sub, extra};
}
const at = (path = 'overview', pid = ctx.pid) => '#/p/' + encodeURIComponent(pid) + '/' + path;
const compact = d => ({type: d.type, stage: d.stage, future: d.future, version: d.draft ? d.draft.version : null,
  blockers: d.draft ? d.draft.readiness.blockers.length : 0, approval: d.approvals?.[0]?.reference || null});
function docMark(d) {
  const label = d.future && !d.version ? 'Inputs only' : (STAGE[d.stage] || [d.stage])[0];
  const title = label + (d.version ? ' · draft v' + d.version : '') + (d.blockers ? ' · ' + plural(d.blockers, 'review blocker') : '') + (d.stage === 'approved' && d.approval ? ' · ' + d.approval : '');
  if (d.stage === 'approved') return ['v' + d.version + ' approved', 'ok', title, label];
  if (d.version) return ['v' + d.version + (d.blockers ? ' · ' + d.blockers : ''), d.blockers ? 'needs' : '', title, label];
  return [d.future ? 'Inputs only' : d.stage === 'inputs_ready' ? 'Ready to review' : 'No inputs', '', title, label];
}
const BACK = 'M10 3L5 8l5 5';
const navLink = (path, label, glyph, extra = null) => h('a', {href: at(path), 'data-route': path}, icon(ICON[glyph], 16), h('span', {class: 'grow', text: label}), extra);
function paintRail() {
  const r = route();
  if (!r.pid) {
    const active = ctx.projects.filter(p => !p.archived);
    $('rail').replaceChildren(...[
      h('a', {href: '#/projects', 'data-route': 'projects'}, icon(ICON.overview, 16), h('span', {class: 'grow', text: 'All projects'}), h('span', {class: 'mark', text: String(active.length)})),
      active.length ? h('h2', {text: 'Projects'}) : null,
      ...active.map(p => h('a', {href: at('overview', p.id), title: p.name}, h('span', {class: 'grow clip', text: p.name}), p.release ? h('span', {class: 'mark', text: p.release}) : null)),
      h('h2', {text: 'Start'}),
      h('a', {href: '#/projects/new', 'data-route': 'projects/new'}, icon(ICON.plus, 16), h('span', {class: 'grow', text: 'Create project'}))].filter(Boolean));  // replaceChildren would print null
  } else {
    const d = ctx.project.details, profile = ctx.session.profile.documents;
    const docs = Object.fromEntries(ctx.project.documents.map(x => [x.type, compact(x)]));
    const qOpen = ctx.questions?.counts?.open || 0;
    $('rail').replaceChildren(
      h('a', {href: '#/projects', class: 'back'}, icon(BACK, 14), 'All projects'),
      h('div', {class: 'rail-project'}, h('strong', {text: d.name || ctx.pid}), h('span', {text: [d.product, d.release ? 'Release ' + d.release : 'No release set'].filter(Boolean).join(' · ')})),
      navLink('overview', 'Overview', 'overview'),
      h('h2', {text: 'Documents'}),
      ...DOCS.filter(x => profile[x] && docs[x]).map(x => {
        const [text, cls, title] = docMark(docs[x]);
        return h('a', {href: at('documents/' + x), 'data-route': 'documents/' + x, class: 'doc', title: profile[x].title + ': ' + title},
          h('span', {class: 'doc-top'}, h('b', {text: SHORT[x]}), h('span', {class: 'mark ' + cls, text})), h('small', {text: profile[x].title}));
      }),
      h('h2', {text: 'Inputs'}),
      navLink('sources', 'Sources', 'sources', ctx.project.provenance.uploads ? h('span', {class: 'mark', text: String(ctx.project.provenance.uploads)}) : null),
      navLink('azure', 'Azure DevOps', 'azure', ctx.project.provenance.azure ? null : h('span', {class: 'mark', text: 'Not set'})),
      navLink('github', 'GitHub', 'github', githubMark()),
      h('h2', {text: 'Work'}),
      navLink('traceability', 'Traceability', 'traceability'),
      navLink('questions', 'Questions', 'questions', qOpen ? h('span', {class: 'mark needs', title: plural(qOpen, 'open question'), text: String(qOpen)}) : null),
      navLink('changes', 'Changes', 'changes'),
      h('h2', {text: 'Project'}),
      navLink('setup', 'Setup guide', 'setup'),
      navLink('settings', 'Settings', 'settings'));
  }
  markRail();
}
function githubMark() {
  const rows = ctx.project.provenance.github || [];
  if (!rows.some(r => r.mask)) return h('span', {class: 'mark', text: 'Not set'});
  const soon = rows.map(r => daysLeft(r.expiry)).filter(d => d !== null && d <= 7).sort((a, b) => a - b)[0];
  return soon === undefined ? null : h('span', {class: 'mark needs', title: expiryText(soon), text: soon < 0 ? 'Expired' : plural(soon, 'day')});
}
function markRail() {
  const r = route();
  const key = r.name === 'documents' || (r.name === 'projects' && r.sub) ? r.name + '/' + r.sub : r.name;
  for (const a of $('rail').querySelectorAll('a[data-route]')) { if (a.dataset.route === key) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current'); }
}
// The top bar keeps two facts in view on every page: how sensitive the evidence is, and which AI drafts.
function paintTop() {
  const p = route().pid ? ctx.project?.provenance : null;
  $('data-class').textContent = p?.artifacts ? (p.synthetic ? 'Synthetic evidence' : 'Confidential evidence · local only') : '';
  $('data-class').className = 'class' + (p?.artifacts && !p.synthetic ? ' confidential' : '');
  const chip = $('ai-chip');
  chip.hidden = !p;
  const qPop = $('q-pop');
  qPop.hidden = !p;
  qPop.open = false;
  if (!p) return;
  const copilot = p.provider === 'copilot';
  const name = copilot ? 'Copilot' + (p.ai_login ? ' · @' + p.ai_login : '') : AI_NAME[p.provider] || p.provider;
  const main = copilot ? allowanceMain(copilotRow()?.checked.copilot?.allowance) : null;
  chip.href = at('settings/ai');
  chip.title = 'AI review: ' + name + (main ? '. ' + allowanceText(main) : '') + '. Change it in Settings.';
  const low = main && !main.unlimited && main.left <= main.included * 0.1;
  chip.replaceChildren(...[icon(ICON.spark, 14), h('span', {text: 'AI · '}), name,
    main && !main.unlimited ? h('span', {class: 'chip-count' + (low ? ' low' : ''), text: main.left.toLocaleString() + ' left'}) : null].filter(Boolean));  // replaceChildren would print null
  const qData = ctx.questions || {questions: [], counts: {open: 0}};
  const qOpen = qData.counts?.open || 0;
  const openList = (qData.questions || []).filter(q => q.status === 'open');
  const qLabel = qOpen ? plural(qOpen, 'open question') : 'Questions';
  $('q-btn').setAttribute('aria-label', qLabel);
  $('q-btn').title = qLabel;
  $('q-btn').replaceChildren(...[icon(ICON.questions, 14), h('span', {text: 'Questions'}),
    qOpen ? h('span', {class: 'badge needs', text: String(qOpen)}) : null].filter(Boolean));
  $('q-menu').replaceChildren(...[
    h('div', {class: 'q-menu-head'}, h('span', {text: (ctx.project.details.name || ctx.pid) + ' · Open questions'}), h('span', {class: 'num', text: String(qOpen)})),
    ...(openList.length ? openList.slice(0, 5).map(q => h('a', {class: 'q-menu-item', href: at('questions'), onclick: () => { qPop.open = false; }},
      h('small', {}, q.document ? docCode(q.document) : 'Project-wide', q.section ? ' · ' + q.section : ''),
      h('span', {text: q.text}))) : [h('p', {class: 'muted', style: 'padding:8px 10px', text: 'No open questions.'})]),
    h('div', {class: 'q-menu-foot'}, h('a', {href: at('questions'), class: 'btn quiet', text: openList.length > 5 ? 'View all ' + openList.length + ' open questions' : 'Open Questions page', onclick: () => { qPop.open = false; }}))
  ].filter(Boolean));
}
async function loadProjects() { ctx.projects = (await api('/api/projects')).projects; }
const CHEVRON = 'M4 6l4 4 4-4';
function paintSwitch() {
  const r = route();
  $('switch').hidden = !r.pid;
  $('picker').open = false;
  if (!r.pid) return;
  const current = ctx.projects.find(p => p.id === ctx.pid);
  const here = [r.name, r.sub].filter(Boolean).join('/');  // the same page in the other project
  $('picker-label').replaceChildren(h('span', {class: 'sr-only', text: 'Project: '}), h('span', {class: 'clip', text: current?.name || ctx.pid}), h('span', {class: 'sr-only', text: '. Switch project'}), icon(CHEVRON, 12));
  $('picker-menu').replaceChildren(h('p', {text: 'Switch project'}),
    ...ctx.projects.filter(p => !p.archived || p.id === ctx.pid).map(p => h('a', {href: at(here, p.id), 'aria-current': p.id === ctx.pid ? 'true' : null},
      h('span', {class: 'clip', text: p.name + (p.archived ? ' (archived)' : '')}), h('small', {text: p.release ? 'Release ' + p.release : ''}))),
    h('a', {class: 'all', href: '#/projects'}, 'All projects'));
  $('crumb-page').textContent = r.name === 'documents' ? (SHORT[r.sub] || 'Documents') : PAGE_TITLE[r.name] || 'Overview';
  $('crumb-page').title = r.name === 'documents' ? docTitle(r.sub) : '';
}
function choose(pid) {
  ctx.pid = pid;
  replacing = null;
  lastRedlinePreview = null;
  lastReviewedState = null;
  setupReqChoice = null;
  setupFetchSummary = null;
  graphFocus = null;
  graphPick = null;
  try { localStorage.setItem('dhf-project', pid); } catch {}
  paintSwitch();
}
async function render(focus = true) {
  const token = ++view;
  let r = route();
  // Links from before projects were in the address open the last project used.
  if (!r.pid && (PROJECT_PAGES.includes(r.name) || (r.name === 'projects' && r.sub === 'edit'))) {
    const rest = r.name === 'projects' ? 'settings/project' : [r.name, r.sub, r.extra].filter(Boolean).join('/');
    history.replaceState(null, '', ctx.pid ? at(rest) : '#/projects');
    r = route();
  }
  if (r.pid && r.name === 'settings' && (r.sub === 'azure' || !r.sub)) {  // Azure DevOps moved under Inputs
    history.replaceState(null, '', at(r.sub ? 'azure' : 'settings/project', r.pid));
    r = route();
  }
  $('rail').classList.remove('open'); $('menu').setAttribute('aria-expanded', 'false');
  const main = $('main');
  markRail();
  main.replaceChildren(h('div', {class: 'page'}, h('div', {class: 'skeleton', role: 'status', 'aria-label': 'Loading'}, h('i'), h('i'), h('i'), h('i'), h('i'))));
  const pages = {projects: projectsPage, overview: overviewPage, setup: setupPage, documents: documentPage, sources: sourcesPage, azure: azurePage, github: githubPage, traceability: tracePage, review: reviewPage, questions: questionsPage, changes: changesPage, settings: settingsPage};
  try {
    if (r.pid) {
      if (!ctx.projects.some(p => p.id === r.pid)) await loadProjects();
      if (!ctx.projects.some(p => p.id === r.pid)) {
        $('switch').hidden = true; $('ai-chip').hidden = true; $('q-pop').hidden = true;  // never leave another project's navigation on screen
        $('rail').replaceChildren(h('a', {href: '#/projects'}, 'All projects'));
        throw new Error('This project is not on this computer. Open one from All projects.');
      }
      if (r.pid !== ctx.pid) choose(r.pid);
      const [project, questions] = await Promise.all([api(base()), api(base() + '/questions')]);
      ctx.project = project;
      ctx.questions = questions;
    } else {
      ctx.project = null;
      ctx.questions = null;
      await loadProjects();  // the dashboard always shows current document stages
    }
    if (token !== view) return;
    paintSwitch(); paintRail(); paintTop();
    const page = r.pid ? (PROJECT_PAGES.includes(r.name) && pages[r.name]) || overviewPage : projectsPage;
    const content = await page(r.sub, r.extra);
    if (token !== view) return;
    main.replaceChildren(h('div', {class: 'page'}, content));
  } catch (error) {
    if (token !== view) return;
    main.replaceChildren(h('div', {class: 'page'}, head('This page could not load', ''), note(error.message, 'error'),
      h('div', {class: 'actions', style: 'margin-top:12px'}, btn('Try again', () => render()), link('#/projects', 'All projects', 'btn quiet'))));
  }
  if (focus) {
    const target = main.querySelector('[data-autofocus]');
    (target || main).focus({preventScroll: true});
  }
  main.scrollTop = 0;
  const title = main.querySelector('h1')?.textContent || 'Workspace';
  const project = r.pid && r.pid === ctx.pid && ctx.project ? ctx.project.details.name || ctx.pid : null;
  document.title = [title, project !== title ? project : null, 'DHF Automation'].filter(Boolean).join(' · ');
}
function needsRelease() {
  if (ctx.project?.details.release) return null;
  return h('p', {class: 'note warn', role: 'status', style: 'margin-bottom:16px'}, 'Set the project release before reviewing. ', h('a', {href: at('settings/project'), text: 'Edit project details'}));
}

/* overview */
async function overviewPage() {
  const data = await api(base() + '/dashboard');
  const d = ctx.project.details, r = data.requirements;
  const total = r.user_need + r.system_req + r.software_req;
  const subject = data.subject === 'system_req' ? 'system requirement' : 'software requirement';
  const meta = [d.product, d.version && 'Version ' + d.version, d.release && 'Release ' + d.release].filter(Boolean).join(' · ');
  const title = head(d.name || ctx.pid, meta || 'Project overview: track document stages, coverage and open review work.', total ? link(at('traceability/graph'), 'Open trace graph') : null);
  const banner = finishSetupBanner();
  if (!total) return [title, banner, needsRelease(), documentCards(), empty('No evidence yet', 'Connect Azure DevOps under Inputs, or open a document and add its input files. Coverage, results and review work appear here as soon as evidence exists.', link(at('azure'), 'Connect Azure DevOps', 'btn primary'), link(at('documents/sdd'), 'Review a document')), connectionsSection()];
  const res = data.results;
  const gaps = data.gaps.reduce((n, g) => n + g.count, 0);
  const t = data.traceability;
  const left = h('div', {},
    section('Coverage', 'of ' + plural(data.coverage[0].total, subject), bars(data.coverage.map(c => ({...c, href: at('traceability/') + (c.id === 'architecture' ? 'design' : c.id)})))),
    section('Latest results', d.release ? 'release ' + d.release : 'no release set', res && res.total
      ? h('div', {class: 'figures'}, [['passed', res.passed, ''], ['failed', res.failed, 's-gap'], ['blocked', res.blocked, 's-warn'], ['not run', res.not_run, '']].map(([label, n, tone]) => h('div', {}, h('b', {class: n ? tone : '', text: String(n)}), label)))
      : h('p', {class: 'muted', text: 'No test results recorded for this release.'})),
    section('Gaps', plural(gaps, 'finding'), table(['Kind', h('th', {scope: 'col', class: 'r', text: 'Findings'})], data.gaps.map(g => h('tr', {},
      h('td', {}, h('a', {href: at('traceability/gaps'), text: g.label})), h('td', {class: 'r num ' + (g.count ? 's-warn' : 's-ok'), text: String(g.count)}))))));
  const right = h('div', {},
    section('Completeness', null, h('ul', {class: 'rows'},
      h('li', {}, h('span', {text: 'Traceability'}), h('span', {class: 'num', text: t.percent === null ? 'not assessable' : pct(t.percent) + ' · ' + t.complete + '/' + t.total + ' ' + (t.levels.length === 2 ? 'allocated and verified' : t.levels[0] === 'verification' ? 'verified' : 'allocated')})))),
    connectionsSection(),
    section('Provenance', null, h('dl', {class: 'kv'}, provenanceRows())));
  return [title, banner, needsRelease(), documentCards(), h('div', {class: 'cols'}, left, right)];
}

/* setup guide */
const SETUP_STEPS = [
  {key: 'project', title: 'About the project', optional: false,
    what: 'Name this project and set the release number you are documenting.',
    why: 'The release decides which test results count. If your test runs are for 2.1.0, enter 2.1.0.'},
  {key: 'requirements', title: 'Where your requirements come from', optional: true,
    what: 'Choose where this app reads your requirements, tests and existing files.',
    why: 'Every statement in a generated document must trace back to a real source so reviewers can audit it.'},
  {key: 'ai', title: 'AI review', optional: true,
    what: 'Connect GitHub Copilot so AI can review your existing documents against the evidence.',
    why: 'Copilot proposes exact, cited edits; you approve each before it becomes a tracked change. Without it only the rule checks run.'},
  {key: 'code', title: 'Code from GitHub', optional: true,
    what: 'Connect a GitHub repository so source files, commits and pull requests become cited evidence.',
    why: 'Code that names a requirement (e.g. # Implements: SRS-012) gets linked to it automatically.'},
  {key: 'ready', title: "You're ready", optional: false,
    what: 'Check what is set up for this project and open your first document.',
    why: 'Anything you skipped can be added later from the sidebar without losing your work.'}
];
const setupHiddenKey = (pid = ctx.pid) => 'dhf-setup-hidden:' + pid;
const setupSkippedKey = (pid = ctx.pid) => 'dhf-setup-skipped:' + pid;
function isSetupHidden(pid = ctx.pid) {
  try { return localStorage.getItem(setupHiddenKey(pid)) === '1'; } catch { return false; }
}
function setSetupHidden(value, pid = ctx.pid) {
  try { if (value) localStorage.setItem(setupHiddenKey(pid), '1'); else localStorage.removeItem(setupHiddenKey(pid)); } catch {}
}
function getSetupSkipped(pid = ctx.pid) {
  try { return new Set(JSON.parse(localStorage.getItem(setupSkippedKey(pid)) || '[]')); } catch { return new Set(); }
}
function setSetupSkipped(stepKey, skipped = true, pid = ctx.pid) {
  const set = getSetupSkipped(pid);
  if (skipped) set.add(stepKey); else set.delete(stepKey);
  try { localStorage.setItem(setupSkippedKey(pid), JSON.stringify([...set])); } catch {}
}
function requiredSetupMissing() {
  const d = ctx.project?.details, p = ctx.project?.provenance;
  if (!d || !p) return false;
  return !d.name || !d.release || (!p.fetched_at && !p.uploads);
}
function finishSetupBanner() {
  if (!requiredSetupMissing() || isSetupHidden()) return null;
  const d = ctx.project.details, p = ctx.project.provenance;
  const missing = [];
  if (!d.name || !d.release) missing.push('project details');
  if (!p.fetched_at && !p.uploads) missing.push('a requirements source (Azure DevOps or uploaded files)');
  return h('section', {class: 'section setup-banner', 'aria-label': 'Finish setting up'},
    h('div', {},
      h('h2', {text: 'Finish setting up'}),
      h('p', {text: 'Still needed: ' + missing.join(' and ') + '. Complete the guided setup so this project can draft and trace documents.'})),
    h('div', {class: 'actions'},
      link(at('setup'), 'Continue setup', 'btn primary'),
      btn('Hide', () => { setSetupHidden(true); render(false); }, 'quiet')));
}
let setupReqChoice = null, setupFetchSummary = null;
async function setupPage(sub) {
  const [settings, {repos}] = await Promise.all([api(base() + '/settings'), api(base() + '/github/repos')]);
  const d = ctx.project.details, p = ctx.project.provenance;
  const rows = Object.fromEntries(settings.github.map(r => [r.slot, r]));
  const connection = settings.connections.find(c => c.document_type === null);
  const skipped = getSetupSkipped();
  const doneMap = {
    project: Boolean(d.name && d.release),
    requirements: Boolean(p.fetched_at || p.uploads > 0),
    ai: Boolean(rows.copilot?.mask),
    code: Boolean(repos.some(r => r.fetched)),
    ready: Boolean(d.name && d.release && (p.fetched_at || p.uploads > 0))
  };
  const stepState = key => doneMap[key] ? 'Done' : skipped.has(key) ? 'Skipped' : 'To do';
  let index = SETUP_STEPS.findIndex(s => s.key === sub);
  if (index < 0) index = 0;
  const step = SETUP_STEPS[index];
  const shown = flash ? note(flash.text, flash.tone) : null;
  flash = null;
  const stepper = h('nav', {class: 'stepper setup-stepper', 'aria-label': 'Project setup steps'},
    SETUP_STEPS.map((s, i) => {
      const st = stepState(s.key);
      const isDone = st === 'Done', isSkipped = st === 'Skipped';
      return h('a', {href: at('setup/' + s.key), class: isDone ? 'done' : isSkipped ? 'skipped' : null, 'aria-current': i === index ? 'step' : null},
        h('span', {class: 'n', 'aria-hidden': 'true'}, isDone ? icon(CHECK, 14) : String(i + 1)),
        h('span', {class: 'grow'},
          h('b', {text: s.title}),
          h('small', {text: st})));
    }));
  const stepHeader = h('div', {class: 'setup-head'},
    h('span', {class: 'setup-progress', text: 'Step ' + (index + 1) + ' of ' + SETUP_STEPS.length}),
    h('h2', {id: 'setup-step-heading', tabindex: '-1', 'data-autofocus': 'step', text: step.title + (step.optional && step.key !== 'requirements' ? ' (optional)' : '')}),
    h('p', {text: step.what + ' ' + step.why}));

  let body;
  if (step.key === 'project') {
    body = section('Project details', doneMap.project ? 'Done' : 'Required', projectForm(d, () => render(false)));
  } else if (step.key === 'requirements') {
    if (!setupReqChoice) setupReqChoice = connection ? 'azure' : p.uploads ? 'upload' : skipped.has('requirements') ? 'later' : 'azure';
    const choices = [
      ['azure', 'Azure DevOps (recommended)', 'Best when your team tracks work items in Azure DevOps. Read-only.'],
      ['upload', 'Upload files', 'Add Word files, requirement exports or test results from this computer.'],
      ['later', 'Decide later', 'Skip connecting requirements for now and explore the workspace first.']
    ];
    const panelSlot = h('div', {});
    const renderChoicePanel = () => {
      let panel;
      if (setupReqChoice === 'azure') {
        const fetchedNote = setupFetchSummary ? note(setupFetchSummary, 'ok')
          : (p.fetched_at && connection ? note('Requirements were read from ' + connection.project_name + ' on ' + when(p.fetched_at) + '.', 'ok') : null);
        panel = section('Azure DevOps connection', 'read-only',
          settings.encryption_configured ? null : note('Saving a PAT needs APP_ENCRYPTION_KEY in .env. Stop the workspace, run uv run dhf setup, then start it again.', 'warn'),
          fetchedNote,
          connectionForm(null, connection, () => render(false), {
            showFetch: true, prefix: 'setup-c-',
            onFetched: (_res, summary) => { setupFetchSummary = summary; setSetupSkipped('requirements', false); }
          }));
      } else if (setupReqChoice === 'upload') {
        const profile = ctx.session.profile;
        const docRows = DOCS.filter(x => profile.documents[x]).map(x => {
          const info = profile.documents[x];
          const needed = info.inputs.map(r => profile.inputs[r]?.label || r).join(', ');
          return h('li', {},
            h('span', {}, h('strong', {text: info.title + ' (' + SHORT[x] + ')'}), h('div', {class: 'help', text: 'Upload: ' + needed})),
            link(at('documents/' + x + '/inputs'), 'Open Inputs', 'btn'));
        });
        panel = section('Upload document files', p.uploads ? plural(p.uploads, 'file') + ' uploaded' : 'Choose a document',
          h('p', {class: 'lead', text: 'Accepted formats: ' + (ctx.session.file_types || []).join(', ') + '. Open a document\'s Inputs step to upload its files.'}),
          p.uploads ? note('Uploaded ' + plural(p.uploads, 'file') + ' so far.', 'ok') : null,
          h('ul', {class: 'rows'}, docRows));
      } else {
        panel = section('Decide later', 'Set up anytime',
          h('p', {class: 'lead', text: 'You can connect Azure DevOps or upload document files whenever you are ready from the Inputs section in the sidebar.'}),
          h('div', {class: 'actions'}, btn('Skip for now and continue', () => { setSetupSkipped('requirements', true); location.hash = at('setup/ai'); }, 'primary')));
      }
      panelSlot.replaceChildren(panel);
    };
    const choiceBtns = choices.map(([k, title, desc]) => {
      const b = h('button', {type: 'button', class: 'setup-choice', 'aria-pressed': String(setupReqChoice === k)}, h('b', {text: title}), h('small', {text: desc}));
      b.addEventListener('click', () => {
        setupReqChoice = k;
        choiceBtns.forEach(([key, node]) => node.setAttribute('aria-pressed', String(key === k)));
        renderChoicePanel();
      });
      return [k, b];
    });
    const switcher = h('div', {class: 'setup-choices', role: 'group', 'aria-label': 'Requirements source choice'}, choiceBtns.map(([, b]) => b));
    renderChoicePanel();
    body = [switcher, panelSlot];
  } else if (step.key === 'ai') {
    const cp = rows.copilot?.checked?.copilot;
    const main = allowanceMain(cp?.allowance);
    body = [
      settings.encryption_configured ? null : note('Saving a token needs APP_ENCRYPTION_KEY in .env. Stop the workspace, run uv run dhf setup, then start it again.', 'warn'),
      main ? note('GitHub Copilot allowance: ' + allowanceText(main), 'ok') : null,
      tokenCard('copilot', rows)
    ];
  } else if (step.key === 'code') {
    body = [
      settings.encryption_configured ? null : note('Saving a token needs APP_ENCRYPTION_KEY in .env. Stop the workspace, run uv run dhf setup, then start it again.', 'warn'),
      tokenCard('repositories', rows),
      repoSection(repos, rows)
    ];
  } else {
    const checklist = [
      {key: 'project', label: 'Project details', detail: d.name && d.release ? d.name + ' · Release ' + d.release : 'Name and release missing', laterLabel: 'Settings', laterHref: at('settings/project')},
      {key: 'requirements', label: 'Requirements', detail: p.fetched_at ? 'Read from Azure DevOps (' + when(p.fetched_at) + ')' : p.uploads ? plural(p.uploads, 'file') + ' uploaded' : 'Not connected yet', laterLabel: 'Azure DevOps', laterHref: at('azure')},
      {key: 'ai', label: 'AI review', detail: rows.copilot?.mask ? 'GitHub Copilot token saved' : 'Using offline rules', laterLabel: 'GitHub', laterHref: at('github')},
      {key: 'code', label: 'Code from GitHub', detail: repos.some(r => r.fetched) ? plural(repos.filter(r => r.fetched).length, 'repository', 'repositories') + ' read' : repos.length ? plural(repos.length, 'repository', 'repositories') + ' added (not read yet)' : 'No repositories connected', laterLabel: 'GitHub', laterHref: at('github')}
    ];
    const profile = ctx.session.profile;
    const readyDoc = ctx.project.documents.find(doc => !doc.future && doc.stage === 'inputs_ready') || ctx.project.documents.find(doc => doc.type === 'sad');
    const firstHref = at('documents/' + (readyDoc?.type || 'sad'));
    const cards = h('div', {class: 'doc-grid'}, ctx.project.documents.filter(doc => profile.documents[doc.type]).map(doc => {
      const c = compact(doc);
      const [, , title, label] = docMark(c);
      const needs = profile.documents[doc.type].inputs.map(r => profile.inputs[r]?.label || r).join(', ');
      return h('a', {class: 'doc-card', href: at('documents/' + doc.type), title: doc.title + ': ' + title},
        h('span', {class: 'code'}, docCode(doc.type), h('span', {class: 'badge ' + (c.blockers ? 'needs' : STAGE_TONE[doc.stage] || ''), text: label})),
        h('span', {class: 'title', text: doc.title}),
        h('span', {class: 'setup-doc-needs', text: 'Needs: ' + needs}),
        h('span', {class: 'meta'}, h('span', {text: c.version ? 'Draft v' + c.version : doc.future ? 'Inputs only' : 'Not reviewed'})));
    }));
    body = [
      section('Setup checklist', null, h('ul', {class: 'rows'}, checklist.map(item => {
        const st = stepState(item.key);
        const tone = st === 'Done' ? 'ok' : '';
        return h('li', {},
          h('span', {}, h('strong', {text: item.label}), h('div', {class: 'help'}, item.detail, st !== 'Done' ? [' · Set up later at ', h('a', {href: item.laterHref, text: item.laterLabel})] : null)),
          h('span', {class: 'badge ' + tone, text: st}));
      }))),
      section('Documents in this project', 'choose one to begin', cards),
      h('div', {class: 'actions'}, link(firstHref, 'Draft your first document', 'btn primary'), link(at('overview'), 'Go to Overview', 'btn quiet'))
    ];
  }

  const prev = SETUP_STEPS[index - 1], next = SETUP_STEPS[index + 1];
  const skipBtn = step.optional && !doneMap[step.key] && next
    ? btn('Skip for now', () => { setSetupSkipped(step.key, true); location.hash = at('setup/' + next.key); }, 'quiet')
    : null;
  const nav = h('div', {class: 'step-nav'},
    prev ? link(at('setup/' + prev.key), 'Back: ' + prev.title, 'btn quiet') : h('span'),
    h('div', {class: 'actions'}, skipBtn,
      next ? btn('Next: ' + next.title, () => { if (doneMap[step.key]) setSetupSkipped(step.key, false); location.hash = at('setup/' + next.key); }, 'primary') : null));

  return [
    head('Setup guide', 'Set up ' + (d.name || ctx.pid) + ' step by step. You can come back to this guide at any time from the sidebar.'),
    stepper, shown, stepHeader, h('div', {class: 'step-body'}, body), nav
  ];
}
const STAGE_TONE = {no_inputs: '', inputs_ready: 'primary', draft: 'warn', in_review: 'warn', ready: 'primary', approved: 'ok'};
function documentCards() {
  const profile = ctx.session.profile.documents;
  return h('div', {class: 'doc-grid'}, ctx.project.documents.filter(doc => profile[doc.type]).map(doc => {
    const c = compact(doc);
    const [, , title, label] = docMark(c);
    return h('a', {class: 'doc-card', href: at('documents/' + doc.type), title: doc.title + ': ' + title},
      h('span', {class: 'code'}, docCode(doc.type), h('span', {class: 'badge ' + (c.blockers ? 'needs' : STAGE_TONE[doc.stage] || ''), text: label})),
      h('span', {class: 'title', text: doc.title}),
      h('span', {class: 'meta'}, h('span', {text: c.version ? 'Draft v' + c.version : doc.future ? 'Inputs only' : 'Not reviewed'}),
        c.blockers ? h('span', {class: 's-needs', text: plural(c.blockers, 'blocker')}) : c.approval ? h('span', {class: 'mono', text: c.approval}) : null));
  }));
}
function connectionsSection() {
  const p = ctx.project.provenance;
  const row = (name, detail, state) => h('li', {}, h('span', {}, h('strong', {text: name}), h('div', {class: 'help', text: detail})), state);
  return section('Connections', 'read-only', h('ul', {class: 'rows'},
    row('Azure DevOps', p.azure ? p.azure.org_url.replace(/^https:\/\//, '') + ' · ' + p.azure.project + (p.fetched_at ? ' · read ' + when(p.fetched_at) : ' · not read yet') : 'Requirements, tests and results',
      p.azure ? h('a', {class: 'badge ok', href: at('azure'), text: 'Connected'}) : link(at('azure'), 'Connect')),
    githubConnection(row),
    row('Uploaded files', plural(p.uploads, 'file') + ' across documents', link(at('sources'), 'View', 'btn quiet'))));
}
function githubConnection(row) {
  const cp = copilotRow(), main = allowanceMain(cp?.checked.copilot?.allowance), days = daysLeft(cp?.expiry);
  if (!cp?.mask) return row('GitHub', 'Copilot token for AI review, repository token for code', link(at('github'), 'Add token'));
  const detail = [cp.checked.login ? '@' + cp.checked.login : null, 'token ' + cp.mask, main ? allowanceText(main) : 'credits appear after Check Copilot'].filter(Boolean).join(' · ');
  return row('GitHub · Copilot token', detail, days !== null && days <= 7 ? h('a', {class: 'badge needs', href: at('github'), text: expiryText(days)}) : h('a', {class: 'badge ok', href: at('github'), text: 'Saved'}));
}
function provenanceRows() {
  const p = ctx.project.provenance;
  return [h('dt', {text: 'Last Azure read'}), h('dd', {text: when(p.fetched_at)}),
    h('dt', {text: 'Evidence'}), h('dd', {text: plural(p.artifacts, 'artifact') + ' · ' + (p.synthetic ? 'synthetic' : 'confidential, local only')}),
    h('dt', {text: 'AI review'}), h('dd', {text: AI_NAME[p.provider] || p.provider})];
}

/* projects */
const PROJECT_FIELDS = [
  ['name', 'Project name', 'text', true, 'project_name'], ['product', 'Product', 'text', false, 'project_product'],
  ['version', 'Version', 'text', false, 'project_version'], ['release', 'Release', 'text', true, 'project_release'],
  ['repository_url', 'Repository URL', 'url', false, 'project_repository_url'], ['ado_project', 'Azure DevOps project', 'text', false, 'project_ado_project'],
  ['business_unit', 'Business unit', 'text', false, 'project_business_unit'], ['description', 'Description', 'textarea', false, 'project_description']
];
async function projectsPage(sub) {
  if (sub === 'new') return [head('Create project', 'A project is one product release. Enter the name and release, then follow the setup guide to connect your sources.'), h('section', {class: 'section'}, projectForm(null))];
  const active = ctx.projects.filter(p => !p.archived), archived = ctx.projects.filter(p => p.archived);
  const profile = ctx.session.profile.documents;
  const docs = DOCS.filter(d => profile[d]);
  const chip = (p, d) => {
    const doc = p.documents.find(x => x.type === d);
    if (!doc) return null;
    const [, , title, label] = docMark(doc);
    return h('a', {class: 'doc-chip', href: at('documents/' + d, p.id), title: profile[d].title + ': ' + title},
      h('span', {class: 'sr-only', text: p.name + ', '}), h('b', {}, docCode(d)),
      h('span', {class: doc.stage === 'approved' ? 's-ok' : '', text: doc.version ? 'v' + doc.version + (doc.stage === 'approved' ? ' approved' : '') : label}),
      doc.blockers ? h('span', {class: 'count', text: String(doc.blockers), title: plural(doc.blockers, 'review blocker')}) : null);
  };
  const card = p => {
    const open = p.documents.reduce((n, d) => n + d.blockers, 0);
    const archive = p.release ? btn(p.archived ? 'Restore' : 'Archive', event => act(event.currentTarget, async () => {
      await api('/api/projects/' + encodeURIComponent(p.id) + '/archive', send('POST', {archived: !p.archived}));
      render(false);
    }), 'quiet') : null;
    archive?.append(h('span', {class: 'sr-only', text: ' ' + p.name}));
    const about = [p.product, p.description].filter(Boolean).join(' · ');
    return h('article', {class: 'card', 'aria-label': p.name},
      h('div', {class: 'card-title'}, h('a', {href: at('overview', p.id), text: p.name}), h('span', {class: 'badge ' + (p.release ? 'primary' : ''), text: p.release ? 'Release ' + p.release : 'No release set'})),
      about ? h('p', {class: 'desc', title: about, text: about}) : null,
      h('div', {class: 'chips'}, docs.map(d => chip(p, d))),
      h('div', {class: 'card-foot'}, h('span', {text: p.fetched_at ? 'Azure read ' + when(p.fetched_at) : p.uploads ? plural(p.uploads, 'uploaded file') : 'No evidence yet'}),
        h('div', {class: 'actions'}, open ? h('a', {class: 'badge needs', href: at('review', p.id), text: plural(open, 'blocker')}) : null, archive,
          h('a', {class: 'btn', href: at('overview', p.id)}, 'Open', h('span', {class: 'sr-only', text: ' ' + p.name})))));
  };
  const search = h('input', {type: 'search', placeholder: HINTS.projects_search.placeholder, 'aria-label': 'Search projects'});
  const grid = h('div', {class: 'grid'});
  const draw = () => {
    const term = search.value.trim().toLowerCase();
    const shown = active.filter(p => !term || [p.name, p.product, p.release, p.description].filter(Boolean).join(' ').toLowerCase().includes(term));
    grid.replaceChildren(...(shown.length ? shown.map(card) : [h('p', {class: 'muted', text: 'No project matches “' + search.value.trim() + '”.'})]));
  };
  search.addEventListener('input', draw);
  draw();
  return [head('Projects', 'Each project is one product release with its own evidence and DHF documents. Open one, or go straight to a document.', link('#/projects/new', 'Create project', 'btn primary')),
    active.length ? [active.length > 3 ? h('div', {class: 'toolbar'}, search) : null, grid]
      : empty('No projects yet', 'Create a project for the product release you are documenting, then connect Azure DevOps or upload its documents.', link('#/projects/new', 'Create project', 'btn primary')),
    archived.length ? h('details', {}, h('summary', {text: 'Archived projects (' + archived.length + ')'}), h('div', {class: 'grid'}, archived.map(card))) : null];
}
function projectForm(details, onSaved) {
  const status = h('p', {class: 'note'});
  const inputs = {};
  const fields = PROJECT_FIELDS.map(([key, label, type, required, hintKey]) => {
    const id = 'p-' + key;
    const hint = HINTS[hintKey] || {};
    const input = type === 'textarea'
      ? h('textarea', {id, maxlength: '2000', placeholder: hint.placeholder})
      : h('input', {id, type, required: !!required, maxlength: key === 'repository_url' ? '300' : '120', placeholder: hint.placeholder});
    input.value = details?.[key] || '';
    if (hint.help) input.setAttribute('aria-describedby', id + '-help');
    inputs[key] = input;
    return h('div', {class: 'field' + (type === 'textarea' ? ' wide' : '')}, h('label', {for: id, text: label + (required ? ' (required)' : '')}), input, hint.help ? h('small', {id: id + '-help', text: hint.help}) : null);
  });
  const submit = h('button', {class: 'btn primary', type: 'submit', text: details ? 'Save details' : 'Create project'});
  const form = h('form', {class: 'form', novalidate: true, onsubmit: event => {
    event.preventDefault();
    clearFormErrors(form);
    say(status, '');
    const value = Object.fromEntries(Object.entries(inputs).map(([k, input]) => [k, input.value.trim()]));
    if (!value.name) { setFieldError(inputs.name, 'Enter a project name, such as Kestrel Infusion Pump.'); return; }
    if (!value.release || !/^[\w.-]+$/.test(value.release)) { setFieldError(inputs.release, 'Enter a release such as 2.1.0 (letters, digits, dots or dashes).'); return; }
    if (value.repository_url && !/^https:\/\/\S+$/.test(value.repository_url)) { setFieldError(inputs.repository_url, 'Enter an HTTPS link, such as https://github.com/kestrel-dev/pump.'); return; }
    act(submit, async () => {
      if (details) {
        await api(base() + '/details', send('POST', value));
        await loadProjects();
        flash = {text: 'Project details saved.', tone: 'ok'};
        if (onSaved) onSaved(); else render(false);
        return;
      }
      const saved = await api('/api/projects', send('POST', value));
      await loadProjects();
      location.hash = at('setup', saved.id);
    }, error => say(status, error.message, 'error'));
  }}, h('div', {class: 'fields'}, fields), status, h('div', {class: 'actions'}, submit, details ? null : link('#/projects', 'Cancel', 'btn quiet')));
  return form;
}

/* documents */
const STEPS = [['inputs', 'Inputs'], ['evidence', 'Evidence'], ['draft', 'Draft'], ['review', 'Review'], ['approve', 'Approve']];
const EXISTING_STEPS = [
  ['existing-inputs', 'Inputs'], ['existing-gaps', 'AI review'], ['existing-redline', 'Redline'], ['existing-finalize', 'Finalize']
];
const STAGE_STEP = {no_inputs: 0, inputs_ready: 2, draft: 3, in_review: 3, ready: 4, approved: 4};
let lastRedlinePreview = null, lastReviewedState = null;
async function documentPage(doc, step) {
  if (!DOCS.includes(doc)) doc = 'sad';
  const profile = ctx.session.profile.documents[doc];
  const row = ctx.project.documents.find(d => d.type === doc);
  const future = !!profile.future;
  // Every document is reviewed from its existing Word file; there is no draft mode.
  if (!future) return existingDocumentPage(doc, step, profile);
  const steps = future ? STEPS.slice(0, 2) : STEPS;
  const reached = Math.min(STAGE_STEP[row?.stage] ?? 0, steps.length - 1);
  let index = steps.findIndex(([key]) => key === step);
  if (index < 0) {  // no step in the address: open where the work is, and stay there when the page refreshes
    index = reached;
    history.replaceState(null, '', at('documents/' + doc + '/' + steps[index][0]));
  }
  const key = steps[index][0];
  const shown = flash ? note(flash.text, flash.tone) : null;
  flash = null;
  const [state, drafting] = await Promise.all([api(docRoute(doc) + '/inputs'), api(docRoute(doc) + '/draft')]);
  const draft = drafting.draft, approved = row?.stage === 'approved';
  const hasInputs = state.snapshot || state.uploads.length;
  const done = i => (i < reached && (i > 1 || hasInputs)) || (approved && i === 4);  // inputs removed after drafting: no tick
  const sub = {
    inputs: [state.snapshot ? 'Azure DevOps' : null, state.uploads.length ? plural(state.uploads.length, 'file') : null].filter(Boolean).join(' + ') || 'None yet',
    evidence: state.snapshot ? plural(state.snapshot.items.length, 'work item') : state.uploads.length ? plural(state.uploads.length, 'input file') : 'Nothing yet',
    draft: draft ? 'v' + draft.version + ' · ' + plural(draft.sections.length, 'section') : 'Not drafted',
    review: draft ? draft.readiness.ready ? 'Ready to approve' : plural(draft.readiness.blockers.length, 'blocker') : 'After the draft',
    approve: approved ? (draft ? 'v' + draft.version + ' approved' : 'Approved') : 'eQMS reference'};
  const stepper = h('nav', {class: 'stepper', 'aria-label': 'Document steps', style: 'grid-template-columns:repeat(' + steps.length + ',minmax(0,1fr))'}, steps.map(([k, label], i) =>
    h('a', {href: at('documents/' + doc + '/' + k), class: done(i) ? 'done' : null, 'aria-current': i === index ? 'step' : null},
      h('span', {class: 'n', 'aria-hidden': 'true'}, done(i) ? icon(CHECK, 14) : String(i + 1)),
      h('span', {class: 'grow'}, h('b', {}, label, done(i) ? h('span', {class: 'sr-only', text: ' (done)'}) : null),
        h('small', {class: k === 'review' && draft && !draft.readiness.ready ? 'needs-text' : null, text: sub[k]})))));
  const connection = state.source !== 'none' && state.connections.find(c => c.document_type === (state.source === 'override' ? doc : null));
  let body;
  if (key === 'inputs') body = h('div', {class: 'cols'}, h('div', {}, sourceSection(doc, state)), h('div', {}, uploadSection(doc, state)));
  else if (key === 'evidence') {
    body = h('div', {class: 'cols'}, h('div', {}, evidenceSection(state)),
      h('div', {}, connection ? section('Azure DevOps', 'read-only', connectionSummary(doc, connection, !state.snapshot)) : null,
        section('All evidence', null, h('p', {class: 'muted', text: 'Inspect every requirement, test, code file and link in the workspace Traceability views.'}),
          hasInputs ? h('div', {class: 'actions', style: 'margin-top:10px'}, link(at('traceability/graph'), 'Open trace graph', 'btn primary'), link(at('traceability/requirements'), 'Requirements table', 'btn quiet')) : h('p', {}, link(at('documents/' + doc + '/inputs'), 'Add inputs first', 'btn quiet')))));
  } else if (key === 'draft') {
    const [changes, redline] = draft ? await Promise.all([api(docRoute(doc) + '/changes').catch(() => null), api(docRoute(doc) + '/redline').catch(() => null)]) : [null, null];
    body = [h('div', {class: 'cols'}, h('div', {}, draftSection(doc, drafting, changes)), h('div', {}, evidenceSection(state))), redline ? redlineSection(doc, redline) : null];
  } else if (key === 'review') {
    const [data, redline] = await Promise.all([api(base() + '/review'), draft ? api(docRoute(doc) + '/redline').catch(() => null) : null]);
    const mine = {...data, queue: data.queue.filter(q => q.document === doc), suggestions: data.suggestions.filter(x => x.document === doc),
      sections: data.sections.filter(x => x.document === doc), rejections: data.rejections.filter(x => x.document === doc)};
    body = !mine.queue.length ? empty('Nothing to review yet', 'Generate a draft first. Its AI suggestions and review tasks appear here.', link(at('documents/' + doc + '/draft'), 'Go to Draft', 'btn primary'))
      : [mine.suggestions.length ? section('AI suggestions', 'decide each one', suggestionsView(mine)) : null, queueView(mine, true), redline ? redlineSection(doc, redline) : null];
  } else {
    const data = await api(base() + '/review');
    const mine = data.queue.filter(q => q.document === doc);
    body = mine.length ? approvalView({...data, queue: mine}, true) : empty('Nothing to approve yet', 'Draft the document and clear its review blockers first.', link(at('documents/' + doc + '/draft'), 'Go to Draft', 'btn primary'));
  }
  const prev = steps[index - 1], next = steps[index + 1];
  const nav = h('div', {class: 'step-nav'},
    prev ? link(at('documents/' + doc + '/' + prev[0]), 'Back: ' + prev[1], 'btn quiet') : h('span'),
    next ? link(at('documents/' + doc + '/' + next[0]), 'Next: ' + next[1], index < reached ? 'btn primary' : 'btn') : null);
  const [, tone, , label] = row ? docMark(compact(row)) : ['', '', '', ''];
  const title = h('div', {class: 'head'},
    h('div', {}, h('div', {class: 'title-row'}, h('h1', {text: profile.title + ' (' + SHORT[doc] + ')'}), label ? h('span', {class: 'badge ' + tone, text: label}) : null),
      h('p', {text: future ? 'Collect this document\'s inputs now. Drafting it from the browser is not available yet.' : draft ? 'Draft v' + draft.version + ' · generated ' + when(draft.generated_at) + ' with ' + (AI_NAME[draft.model.provider] || draft.model.provider) : 'Inputs, a cited draft, review and approval for this document.'})),
    draft ? h('div', {class: 'actions'}, download(docRoute(doc) + '/files/' + doc + '.docx', 'Word'), download(docRoute(doc) + '/files/' + doc + '.md', 'Markdown', 'btn quiet')) : null);
  return [title, modeSwitch, needsRelease(), stepper, shown, h('div', {class: 'step-body'}, body), nav];
}
async function existingDocumentPage(doc, step, profile) {
  const projectName = ctx.project.details.name || ctx.pid;
  let index = EXISTING_STEPS.findIndex(([k]) => k === step);
  if (index < 0) {  // old draft-mode addresses and bare document links open the first step
    index = 0;
    history.replaceState(null, '', at('documents/' + doc + '/' + EXISTING_STEPS[0][0]));
  }
  const key = EXISTING_STEPS[index][0];
  const shown = flash ? note(flash.text, flash.tone) : null;
  flash = null;
  const [exState, inputs] = await Promise.all([api(docRoute(doc) + '/existing'), api(docRoute(doc) + '/inputs')]);
  const hasOrig = exState.originals.length > 0 && Boolean(exState.target_id);
  const redlines = exState.files.filter(f => f.kind === 'redline');
  const reviewed = exState.files.filter(f => f.kind === 'reviewed');
  const finals = exState.files.filter(f => f.kind === 'final');
  const sub = {
    'existing-inputs': [hasOrig ? 'Word file' : 'Upload a .docx', inputs.snapshot ? plural(inputs.snapshot.requirements, 'requirement') : null].filter(Boolean).join(' · '),
    'existing-gaps': hasOrig ? 'AI edits + rule checks' : 'Choose a file first',
    'existing-redline': redlines.length ? 'v' + redlines[0].version + ' generated' : 'After AI review',
    'existing-finalize': finals.length ? 'FINAL v' + finals[0].version : reviewed.length ? 'Reviewed uploaded' : 'Upload & finalize'
  };
  const stepper = h('nav', {class: 'stepper', 'aria-label': 'Existing document review steps', style: 'grid-template-columns:repeat(' + EXISTING_STEPS.length + ',minmax(0,1fr))'},
    EXISTING_STEPS.map(([k, label], i) => h('a', {href: at('documents/' + doc + '/' + k), 'aria-current': i === index ? 'step' : null},
      h('span', {class: 'n', 'aria-hidden': 'true'}, String(i + 1)),
      h('span', {class: 'grow'}, h('b', {text: label}), h('small', {text: sub[k]})))));
  let body;
  if (key === 'existing-inputs') body = existingInputsView(doc, exState, inputs);
  else if (key === 'existing-gaps') body = hasOrig ? await existingGapsView(doc) : empty('Upload an existing Word document first', 'Add an existing ' + SHORT[doc] + ' (.docx) on the Inputs step to run gap analysis.', link(at('documents/' + doc + '/existing-inputs'), 'Go to Inputs', 'btn primary'));
  else if (key === 'existing-redline') body = hasOrig ? existingRedlineView(doc, redlines) : empty('Upload an existing Word document first', 'Choose the document and approve findings before generating a tracked-change copy.', link(at('documents/' + doc + '/existing-inputs'), 'Go to Inputs', 'btn primary'));
  else body = existingFinalizeView(doc, exState.files, redlines, reviewed, finals);
  const prev = EXISTING_STEPS[index - 1], next = EXISTING_STEPS[index + 1];
  const nav = h('div', {class: 'step-nav'},
    prev ? link(at('documents/' + doc + '/' + prev[0]), 'Back: ' + prev[1], 'btn quiet') : h('span'),
    next ? link(at('documents/' + doc + '/' + next[0]), 'Next: ' + next[1], 'btn primary') : null);
  const title = head(profile.title + ' (' + SHORT[doc] + ')', projectName + ': upload the existing Word document. AI reviews it against the requirements and proposes exact edits; the ones you approve become tracked changes in a copy.');
  return [title, stepper, shown, h('div', {class: 'step-body'}, body), nav];
}
// One step: the Word file under review, where its requirements come from, and optional supporting files.
function existingInputsView(doc, exState, inputs) {
  const status = h('p', {class: 'note'});
  const role = 'existing_' + doc;
  const target = exState.originals.find(o => o.id === exState.target_id);
  const picker = h('input', {type: 'file', accept: '.docx', 'aria-label': 'Upload ' + SHORT[doc] + ' (.docx)'});
  const uploadBtn = h('label', {class: target ? 'btn file-pick' : 'btn primary file-pick'}, target ? 'Upload a newer version' : 'Upload the .docx', picker);
  picker.addEventListener('change', () => {
    const file = picker.files?.[0];
    if (!file) return;
    act(uploadBtn, async () => {
      say(status, 'Reading ' + file.name + '…');
      await api(docRoute(doc) + '/uploads/' + role, {method: 'POST', headers: {'Content-Type': 'application/octet-stream', 'X-Input-Filename': encodeURIComponent(file.name)}, body: file});
      flash = {text: 'Uploaded ' + file.name + '.', tone: 'ok'};
      render(false);
    }, error => say(status, error.message, 'error'));
  });
  // A choice only when there is one to make.
  const targetPicker = exState.originals.length > 1 ? h('div', {class: 'field', style: 'margin-top:12px'},
    h('label', {for: 'ex-target', text: 'Version to review'}),
    h('select', {id: 'ex-target', onchange: event => act(null, async () => {
      await api(docRoute(doc) + '/existing', send('POST', {original_id: event.target.value}));
      lastRedlinePreview = null; lastReviewedState = null;
      flash = {text: 'Switched the version under review; its findings start fresh.', tone: 'ok'};
      render(false);
    }, error => say(status, error.message, 'error'))},
      exState.originals.map(o => h('option', {value: o.id, selected: o.id === exState.target_id, text: o.filename + ' · ' + when(o.created_at)})))) : null;
  const word = section('Word document', target ? 'uploaded ' + when(target.created_at) : 'not uploaded',
    target ? h('p', {}, h('strong', {text: target.filename})) : h('p', {class: 'muted', text: 'Upload the current ' + SHORT[doc] + ' as a Word file (.docx). Approved edits go into a copy; this file is never changed.'}),
    h('div', {class: 'actions'}, uploadBtn), targetPicker, status);
  const files = inputs.uploads.length;
  const extra = h('details', {style: 'margin-top:16px', open: !inputs.snapshot && !files},
    h('summary', {text: 'Supporting files (' + (files ? plural(files, 'file') : 'optional') + ')'}), uploadSection(doc, inputs));
  return h('div', {class: 'cols'}, h('div', {}, word), h('div', {}, requirementsCard(doc, inputs), extra));
}
function requirementsCard(doc, state) {
  const status = h('p', {class: 'note'});
  const s = state.snapshot;
  const connection = state.source !== 'none' && state.connections.find(c => c.document_type === (state.source === 'override' ? doc : null));
  const parts = [];
  if (s) parts.push(h('p', {}, h('strong', {text: plural(s.requirements, 'requirement')}), ' from Azure DevOps', connection ? ' (' + connection.project_name + ')' : '', ', read ' + when(s.created_at) + '.'));
  if (connection) {
    parts.push(h('div', {class: 'actions'}, fetchButton(doc, connection, !s, status), link(at('azure'), 'Change connection', 'btn quiet'),
      s ? link(at('traceability/requirements'), 'See requirements', 'btn quiet') : null));
  } else if (state.source === 'none') {
    parts.push(h('p', {class: 'muted', text: 'Azure DevOps is off for this document; requirements come from supporting files.'}));
  } else {
    parts.push(h('p', {class: 'note warn'}, 'No Azure DevOps connection yet. ', h('a', {href: at('azure'), text: 'Set up Azure DevOps'}), '.'));
  }
  // The document-level source switch stays reachable only for documents already moved off the default.
  if (state.source !== 'default') parts.push(h('p', {class: 'help'}, h('a', {href: '#', onclick: event => {
    event.preventDefault();
    act(null, async () => { await api(docRoute(doc) + '/source', send('POST', {mode: 'default'})); render(false); }, error => say(status, error.message, 'error'));
  }, text: 'Use the project connection instead'})));
  return section('Requirements', 'read-only', parts, status);
}
function fetchButton(doc, c, primary, status) {
  const button = h('button', {class: primary ? 'btn primary' : 'btn', type: 'button', text: primary ? 'Fetch requirements' : 'Fetch again', disabled: !c.pat_mask});
  button.addEventListener('click', () => act(button, async () => {
    say(status, 'Reading work items from Azure DevOps…');
    const result = await api(base() + '/azure-connections/' + c.id + '/fetch', send('POST', {document_type: doc}));
    flash = {text: 'Fetched ' + plural(result.requirements, 'requirement') + ' among ' + plural(result.items.length, 'work item') + '.', tone: 'ok'};
    render(false);
  }, error => say(status, error.message, 'error')));
  return button;
}
let gapStatusFilter = 'all';
function aiReviewSection(doc, job) {
  const status = h('p', {class: 'note'});
  const box = h('section', {class: 'section'});
  const copilot = ctx.project.provenance.provider !== 'mock';
  const running = job.state === 'running';
  const run = h('button', {class: 'btn primary', type: 'button', text: job.state === 'done' ? 'Run AI review again' : 'Run AI review', disabled: running || !copilot});
  run.addEventListener('click', () => act(run, async () => {
    await api(docRoute(doc) + '/existing/ai-review', send('POST', {}));
    render(false);
  }, error => say(status, error.message, 'error')));
  const parts = [h('div', {class: 'section-head'}, h('h2', {text: 'AI review'}), h('span', {text: copilot ? 'GitHub Copilot' : 'off'})),
    h('p', {class: 'lead', text: 'Copilot reads the document part by part next to the requirements that concern each part, and proposes exact edits: wrong values or names, requirements the text misses, vague or unfinished wording. Each edit quotes the document and cites its evidence; edits that do not quote the document exactly or cite unknown evidence are dropped.'}),
    h('div', {class: 'actions'}, run)];
  if (!copilot) parts.push(note('AI is off for this project. Choose GitHub Copilot in Settings → AI review.', 'warn'), h('p', {}, link(at('settings/ai'), 'Open AI settings')));
  if (running) {
    parts.push(note('Reviewing with Copilot since ' + when(job.started_at) + '. A long document takes a few minutes; this page updates when it finishes.'));
    setTimeout(async () => {
      if (!box.isConnected) return;
      const next = await api(docRoute(doc) + '/existing/ai-review').catch(() => ({job}));
      if (!box.isConnected) return;
      if (next.job.state === 'running') box.replaceWith(aiReviewSection(doc, next.job)); else render(false);
    }, 2000);
  } else if (job.state === 'failed') parts.push(note(job.error, 'error'));
  else if (job.state === 'done') {
    const r = job.result;
    parts.push(note('Copilot proposed ' + plural(r.proposed, 'edit') + ' from ' + r.reviewed_parts + ' of ' + plural(r.parts, 'part') + ' of the document' + (r.rejected.length ? '; ' + plural(r.rejected.length, 'edit') + ' dropped by the checks' : '') + '. Decide them below.', 'ok'));
    if (r.not_reached.length) parts.push(note('Not reviewed (per-run limit DHF_REVIEW_MAX_CALLS): ' + r.not_reached.join(', ') + '.', 'warn'));
    if (r.failed.length) parts.push(note(plural(r.failed.length, 'part') + ' could not be reviewed: ' + r.failed.map(f => 'part ' + f.part + ' (' + f.reason + ')').join(', ') + '. Run the review again.', 'warn'));
  }
  parts.push(status);
  box.replaceChildren(...parts);
  return box;
}
async function existingGapsView(doc) {
  const [data, ai] = await Promise.all([api(docRoute(doc) + '/existing/findings'), api(docRoute(doc) + '/existing/ai-review')]);
  const status = h('p', {class: 'note'});
  const covCounts = {Covered: 0, Partial: 0, Missing: 0};
  for (const r of data.coverage) covCounts[r.status] = (covCounts[r.status] || 0) + 1;
  const selected = new Set();
  const rationale = h('input', {id: 'ex-rationale', maxlength: '2000', placeholder: HINTS.existing_rationale.placeholder});
  const countLabel = h('span', {class: 'muted'});
  const bulkAct = (nextStatus, button) => {
    if (!selected.size) return;
    clearFieldError(rationale);
    if (!rationale.value.trim()) { setFieldError(rationale, 'Enter a rationale, such as Matches SRS-012 and the latest alarm test run.'); return; }
    act(button, async () => {
      await api(docRoute(doc) + '/existing/findings', send('POST', {ids: [...selected], status: nextStatus, rationale: rationale.value}));
      flash = {text: 'Updated ' + plural(selected.size, 'finding') + ' to ' + nextStatus.replace('_', ' ') + '.', tone: 'ok'};
      render(false);
    }, error => say(status, error.message, 'error'));
  };
  const approveBtn = btn('Approve selected', e => bulkAct('approved', e.currentTarget), 'primary');
  const rejectBtn = btn('Reject selected', e => bulkAct('rejected', e.currentTarget), 'danger');
  const clarifyBtn = btn('Needs clarification', e => bulkAct('needs_clarification', e.currentTarget));
  const body = h('tbody', {});
  const allBox = h('input', {type: 'checkbox', 'aria-label': 'Select all shown findings'});
  let shown = [];
  const sync = () => {
    countLabel.textContent = selected.size ? selected.size + ' selected' : '';
    approveBtn.disabled = rejectBtn.disabled = clarifyBtn.disabled = !selected.size;
    const picked = shown.filter(f => selected.has(f.id)).length;
    allBox.checked = shown.length > 0 && picked === shown.length;
    allBox.indeterminate = picked > 0 && picked < shown.length;
  };
  const F_TONE = {proposed: '', approved: 'ok', rejected: 'bad', needs_clarification: 'needs'};
  const draw = () => {
    shown = data.findings.filter(f => gapStatusFilter === 'all' || f.status === gapStatusFilter);
    for (const id of [...selected]) if (!shown.some(f => f.id === id)) selected.delete(id);
    body.replaceChildren(...(shown.length ? shown.map(row => {
      const f = row.finding;
      const box = h('input', {type: 'checkbox', 'aria-label': 'Select ' + row.id, checked: selected.has(row.id)});
      box.addEventListener('change', () => { if (box.checked) selected.add(row.id); else selected.delete(row.id); sync(); });
      const quote = f.anchor?.text || f.anchor?.after;
      const anchorText = [f.section || f.anchor?.heading, quote ? '“' + quote + '”' : null].filter(Boolean).join(' · ') || 'Document start';
      const verb = f.action === 'replace' ? 'Replace with: ' : f.action === 'insert_paragraph' ? 'Insert after it: ' : 'Proposed: ';
      const origin = f.source === 'ai' ? 'AI · ' + f.kind + (f.confidence != null ? ' · confidence ' + Math.round(f.confidence * 100) + '%' : '') + (f.evidence?.length ? ' · evidence ' + f.evidence.join(', ') : '') : 'Rule check';
      return h('tr', {},
        h('td', {}, box),
        h('td', {class: 'id', text: row.id}),
        h('td', {}, h('span', {class: 'badge ' + (f.severity === 'major' ? 'bad' : 'warn'), text: f.severity})),
        h('td', {text: f.category.replaceAll('_', ' ')}),
        h('td', {class: 'muted', text: anchorText}),
        h('td', {}, h('p', {text: f.comment}), f.proposed_text ? h('p', {class: 'help', text: verb + f.proposed_text}) : null, h('p', {class: 'help', text: origin}),
          row.rationale ? h('p', {class: 'help', text: row.decided_by + ': ' + row.rationale}) : null),
        h('td', {}, h('span', {class: 'badge ' + (F_TONE[row.status] || ''), text: row.status.replace('_', ' ')})));
    }) : [h('tr', {}, h('td', {colspan: '7', class: 'muted', text: 'No findings match this filter.'}))]));
    sync();
  };
  allBox.addEventListener('change', () => { for (const f of shown) { if (allBox.checked) selected.add(f.id); else selected.delete(f.id); } draw(); });
  const filters = h('div', {class: 'seg', role: 'group', 'aria-label': 'Filter findings'},
    [['all', 'All (' + data.findings.length + ')'], ['proposed', 'Proposed'], ['approved', 'Approved'], ['rejected', 'Rejected'], ['needs_clarification', 'Needs clarification']].map(([k, label]) => {
      const b = h('button', {type: 'button', text: label, 'aria-pressed': String(gapStatusFilter === k)});
      b.addEventListener('click', () => { gapStatusFilter = k; filters.querySelectorAll('button').forEach(x => x.setAttribute('aria-pressed', String(x === b))); draw(); });
      return b;
    }));
  draw();
  const findInput = h('input', {id: 'ex-find', placeholder: HINTS.existing_find.placeholder});
  const replaceInput = h('input', {id: 'ex-replace', placeholder: HINTS.existing_replace.placeholder, 'aria-describedby': 'ex-replace-help'});
  const addReplace = btn('Add replacement', e => {
    clearFieldError(findInput);
    if (!findInput.value.trim()) { setFieldError(findInput, 'Enter the exact text from the document to replace, such as TBD.'); return; }
    act(e.currentTarget, async () => {
      await api(docRoute(doc) + '/existing/findings/replace', send('POST', {find: findInput.value, replace: replaceInput.value}));
      flash = {text: 'Added approved find-and-replace finding.', tone: 'ok'};
      render(false);
    }, error => say(status, error.message, 'error'));
  });
  return [
    data.coverage.length ? section('Requirement coverage', plural(data.coverage.length, 'requirement'),
      h('div', {class: 'figures'}, [['Covered', covCounts.Covered, 's-ok'], ['Partial', covCounts.Partial, 's-warn'], ['Missing', covCounts.Missing, 's-gap']].map(([lbl, n, tone]) => h('div', {}, h('b', {class: n ? tone : '', text: String(n)}), lbl)))) : null,
    aiReviewSection(doc, ai.job || {}),
    section('Findings', data.filename,
      h('div', {class: 'bulk'}, h('div', {class: 'field'}, h('label', {for: 'ex-rationale', text: 'Rationale (required for bulk decision)'}), rationale),
        h('div', {class: 'actions'}, countLabel, approveBtn, rejectBtn, clarifyBtn)),
      status,
      h('div', {class: 'toolbar', style: 'margin-top:12px'}, filters),
      h('div', {class: 'table-wrap'}, h('table', {}, h('thead', {}, h('tr', {}, h('th', {}, allBox), ['ID', 'Severity', 'Category', 'Anchor', 'Finding & proposed text', 'Status'].map(t => h('th', {scope: 'col', text: t})))), body))),
    section('Manual find and replace', 'adds an approved tracked-change edit',
      h('div', {class: 'fields'}, h('div', {class: 'field'}, h('label', {for: 'ex-find', text: 'Find exact text (required)'}), findInput),
        h('div', {class: 'field'}, h('label', {for: 'ex-replace', text: 'Replace with'}), replaceInput, h('small', {id: 'ex-replace-help', text: HINTS.existing_replace.help}))),
      h('div', {class: 'actions', style: 'margin-top:10px'}, addReplace))
  ].filter(Boolean);
}
function existingRedlineView(doc, redlines) {
  const status = h('p', {class: 'note'});
  const genBtn = btn('Generate tracked-change copy', e => act(e.currentTarget, async () => {
    say(status, 'Writing approved findings into a tracked-change copy…');
    lastRedlinePreview = await api(docRoute(doc) + '/existing/redline', send('POST', {}));
    flash = {text: 'Generated ' + lastRedlinePreview.filename + ' (' + plural(lastRedlinePreview.stats.placed, 'finding') + ' placed).', tone: 'ok'};
    render(false);
  }, error => say(status, error.message, 'error')), 'primary');
  const latest = redlines[0];
  const prev = lastRedlinePreview && latest && lastRedlinePreview.file_id === latest.id ? lastRedlinePreview : null;
  const previewRows = prev?.preview?.length ? h('div', {class: 'redline', style: 'margin-top:12px'},
    prev.preview.filter(p => p.change !== 'equal' || p.comments.length).map(p => h('div', {class: 'rl-row ' + (p.change === 'insert' ? 'ins' : p.change === 'delete' ? 'del' : p.change === 'edit' ? 'edit' : '')},
      h('div', {class: 'rl-gutter', text: p.change === 'equal' ? 'Note' : p.change}),
      h('div', {class: 'rl-text'}, (p.runs || []).map(r => r.kind === 'ins' ? h('ins', {text: r.text}) : r.kind === 'del' ? h('del', {text: r.text}) : r.text)),
      h('div', {class: 'rl-side'}, p.comments.map(c => h('p', {text: c})))))) : null;
  return section('Tracked-change copy', latest ? 'latest: ' + latest.filename : 'not generated yet',
    h('p', {class: 'lead', text: 'Approved findings are written as genuine Word insertions, deletions and comments by DHF Assistant (AI review) with Track Changes turned on.'}),
    h('div', {class: 'actions'}, genBtn, latest ? download(docRoute(doc) + '/existing/files/' + latest.id, 'Download ' + latest.filename) : null),
    prev?.stats?.not_placed?.length ? note('Could not place findings: ' + prev.stats.not_placed.join(', ') + '.', 'warn') : null,
    prev ? h('p', {class: 'help', style: 'margin-top:8px', text: prev.stats.insertions + ' insertions · ' + prev.stats.deletions + ' deletions · ' + prev.stats.comments + ' comments'}) : null,
    status, previewRows);
}
function existingFinalizeView(doc, files, redlines, reviewed, finals) {
  const status = h('p', {class: 'note'});
  const picker = h('input', {type: 'file', accept: '.docx', 'aria-label': 'Upload Word-reviewed copy (.docx)'});
  const uploadBtn = h('label', {class: 'btn file-pick'}, 'Upload reviewed .docx', picker);
  picker.addEventListener('change', () => {
    const file = picker.files?.[0];
    if (!file) return;
    act(uploadBtn, async () => {
      say(status, 'Inspecting open revisions in ' + file.name + '…');
      lastReviewedState = await api(docRoute(doc) + '/existing/reviewed', {method: 'POST', headers: {'Content-Type': 'application/octet-stream', 'X-Input-Filename': encodeURIComponent(file.name)}, body: file});
      flash = {text: 'Uploaded ' + file.name + ' (' + plural(lastReviewedState.revisions.unresolved, 'open revision') + ').', tone: lastReviewedState.unrelated ? 'warn' : 'ok'};
      render(false);
    }, error => say(status, error.message, 'error'));
  });
  const confirmBox = h('input', {type: 'checkbox', id: 'ex-confirm'});
  const unrelatedBox = lastReviewedState?.unrelated ? h('input', {type: 'checkbox', id: 'ex-unrelated'}) : null;
  const finalizeBtn = btn('Finalize clean document', e => {
    if (!confirmBox.checked) { say(status, 'Confirm finalization first.', 'error'); return; }
    act(e.currentTarget, async () => {
      const done = await api(docRoute(doc) + '/existing/finalize', send('POST', {confirm: true, confirm_unrelated: Boolean(unrelatedBox?.checked)}));
      flash = {text: 'Finalized ' + done.filename + ' (' + done.accepted + ' revisions accepted; 0 remaining).', tone: 'ok'};
      render(false);
    }, error => {
      if (error.status === 409) {
        lastReviewedState = {...(lastReviewedState || {revisions: {insertions: 0, deletions: 0, comments: 0}}), unrelated: true, warning: error.message};
        render(false);
        return;
      }
      say(status, error.message, 'error');
    });
  }, 'primary');
  const latestFinal = finals[0];
  return [
    section('Upload reviewed copy & finalize', latestFinal ? 'latest: ' + latestFinal.filename : 'in review',
      h('p', {class: 'lead', text: 'Upload the Word-reviewed copy to check open revisions, then finalize to accept remaining tracked changes and strip comments into a clean document.'}),
      h('p', {class: 'help', style: 'margin-bottom:8px', text: 'Choose the reviewed ' + SHORT[doc] + ' Word file (.docx) with your team\'s accepted or rejected tracked changes.'}),
      h('div', {class: 'actions'}, uploadBtn),
      lastReviewedState?.warning ? note(lastReviewedState.warning, 'warn') : null,
      lastReviewedState ? h('p', {class: 'help', style: 'margin-top:8px', text: 'Open in uploaded copy: ' + lastReviewedState.revisions.insertions + ' insertions · ' + lastReviewedState.revisions.deletions + ' deletions · ' + lastReviewedState.revisions.comments + ' comments'}) : null,
      h('div', {class: 'stack', style: 'margin-top:12px'},
        h('label', {class: 'check', for: 'ex-confirm'}, confirmBox, 'Accept remaining tracked changes and remove all comments'),
        unrelatedBox ? h('label', {class: 'check', for: 'ex-unrelated'}, unrelatedBox, 'I confirm this file is the reviewed copy even though it differs from the redline') : null,
        h('div', {class: 'actions'}, finalizeBtn, latestFinal ? download(docRoute(doc) + '/existing/files/' + latestFinal.id, 'Download ' + latestFinal.filename) : null)),
      status),
    section('Document versions', plural(files.length, 'version'),
      table(['Kind', 'Version', 'File', 'By', 'Date', ''], files.map(f => h('tr', {},
        h('td', {}, h('span', {class: 'badge ' + (f.kind === 'final' ? 'ok' : f.kind === 'redline' ? 'ai' : ''), text: f.kind})),
        h('td', {class: 'num', text: 'v' + f.version}),
        h('td', {class: 'file-name', text: f.filename}),
        h('td', {text: f.created_by}),
        h('td', {class: 'num', text: when(f.created_at)}),
        h('td', {}, download(docRoute(doc) + '/existing/files/' + f.id, 'Download', 'btn quiet')))), 'No review files yet.'))
  ];
}
const MD_LINK = /\[([^\]]+)\]\(([^)]+)\)/g, AI_MARK = /^\*\*\[(Inferred|Suggested)[^\]]*\]\*\*\s*/;
function cite(label) {
  const [id, rev] = label.split('@');
  const short = id.includes('/') ? id.slice(id.lastIndexOf('/') + 1) : id;
  return h('span', {class: 'cite', title: label}, short, rev ? h('span', {text: '@' + rev}) : null);
}
function richText(text) {
  const out = [];
  let last = 0;
  for (const m of text.matchAll(MD_LINK)) {
    out.push(text.slice(last, m.index).replaceAll('**', ''), cite(m[1]));
    last = m.index + m[0].length;
  }
  out.push(text.slice(last).replaceAll('**', ''));
  return out;
}
function redlineTable(item) {
  return h('table', {class: 'rl-table'}, item.rows.map((row, r) => h('tr', {}, row.map((cell, c) => {
    const old = item.previous_rows?.[r]?.[c];
    const edited = item.previous_rows && old !== cell;
    return h(r === 0 ? 'th' : 'td', {}, edited ? [old ? h('del', {}, richText(old)) : null, ' ', h('ins', {}, richText(cell))] : richText(cell));
  }))));
}
// Words two versions of a paragraph share stay plain; only the changed words are marked.
function wordDiff(a, b) {
  const x = a.split(/(\s+)/), y = b.split(/(\s+)/), n = x.length, m = y.length;
  if (n * m > 40000) return null;  // shortcut: very long paragraphs keep whole-paragraph rows
  const L = Array.from({length: n + 1}, () => new Uint16Array(m + 1));
  for (let i = n - 1; i >= 0; i--) for (let j = m - 1; j >= 0; j--) L[i][j] = x[i] === y[j] ? L[i + 1][j + 1] + 1 : Math.max(L[i + 1][j], L[i][j + 1]);
  const out = [];
  const push = (tag, t) => { const last = out[out.length - 1]; if (last && last[0] === tag) last[1] += t; else out.push([tag, t]); };
  let i = 0, j = 0;
  while (i < n && j < m) {
    if (x[i] === y[j]) { push('', x[i]); i++; j++; } else if (L[i + 1][j] >= L[i][j + 1]) push('del', x[i++]); else push('ins', y[j++]);
  }
  while (i < n) push('del', x[i++]);
  while (j < m) push('ins', y[j++]);
  return out;
}
function pairEdits(items) {
  const out = [];
  for (let k = 0; k < items.length; k++) {
    const a = items[k], b = items[k + 1];
    const words = a.change === 'delete' && b?.change === 'insert' && a.type === b.type && a.text && b.text ? wordDiff(a.text.replace(AI_MARK, ''), b.text.replace(AI_MARK, '')) : null;
    if (words) { out.push({...b, change: 'edit', words, previous_text: a.text}); k++; } else out.push(a);
  }
  return out;
}
function redlineRow(item) {
  if (item.change === 'skip') {
    const more = h('button', {class: 'rl-skip', type: 'button', text: 'Show ' + plural(item.skipped, 'unchanged paragraph')});
    more.addEventListener('click', () => {
      const rows = item.hidden.map(redlineRow);
      if (rows[0]) rows[0].tabIndex = -1;
      more.replaceWith(...rows);
      rows[0]?.focus();
    });
    return more;
  }
  const kind = item.change === 'insert' ? 'ins' : item.change === 'delete' ? 'del' : item.previous_rows || item.words ? 'edit' : '';
  const text = item.text || '';
  const ai = text.match(AI_MARK);
  const body = item.words ? h('span', {}, item.words.map(([tag, t]) => tag ? h(tag, {}, richText(t)) : richText(t)))
    : item.type === 'table' ? redlineTable(item) : item.type === 'diagram' ? h('details', {}, h('summary', {class: 'muted', text: 'Diagram source · ' + plural(text.split('\n').length, 'line')}), h('pre', {class: 'rl-pre', text}))
    : h(kind === 'ins' ? 'ins' : kind === 'del' ? 'del' : 'span', {}, richText(ai ? text.slice(ai[0].length) : text));
  const cited = [...new Set([...text.matchAll(MD_LINK)].map(m => m[1]))];
  const prevCited = item.previous_text ? [...new Set([...item.previous_text.matchAll(MD_LINK)].map(m => m[1]))] : null;
  const sourcesChanged = prevCited && prevCited.join('|') !== cited.join('|');
  const sourcesView = sourcesChanged
    ? [h('b', {text: 'Sources'}), h('div', {}, prevCited.length ? prevCited.map(cite) : h('span', {class: 'muted', text: 'none'}), ' → ', cited.length ? cited.map(cite) : h('span', {class: 'muted', text: 'none'}))]
    : cited.length ? [h('b', {text: 'Sources'}), h('div', {}, cited.map(cite))] : null;
  return h('div', {class: ['rl-row', kind, item.type === 'heading' ? 'h' : ''].join(' ').trim()},
    h('div', {class: 'rl-gutter', text: {ins: 'Added', del: 'Removed', edit: 'Edited'}[kind] || ''}),
    h('div', {class: 'rl-text'}, body),
    h('div', {class: 'rl-side'},
      ai ? h('span', {class: 'badge ai', text: ai[1] === 'Inferred' ? 'AI-inferred' : 'Suggested · review required'}) : null,
      sourcesView));
}
function redlineSection(doc, data) {
  const c = data.counts, v = data.version;
  const word = download(docRoute(doc) + '/files/' + doc + '.docx', 'Download Word');
  const rows = h('div', {class: 'redline'}, pairEdits(data.items).map(redlineRow));
  if (!data.has_base) {
    return section('Draft v' + v, 'first version', h('p', {class: 'muted', text: 'Nothing to compare yet: this is the first draft. After the next update, this shows what changed, the way Word tracks it.'}),
      h('details', {class: 'rl-read'}, h('summary', {text: 'Read draft v' + v + ' here'}), rows));
  }
  const changed = c.inserted + c.deleted + c.tables_edited;
  const legend = h('span', {class: 'legend'},
    h('span', {class: 'key ins', text: 'Added'}), plural(c.inserted, 'paragraph'),
    h('span', {class: 'key del', text: 'Removed'}), plural(c.deleted, 'paragraph'),
    c.tables_edited ? [h('span', {class: 'key edit', text: 'Edited'}), plural(c.tables_edited, 'table')] : null,
    h('span', {text: '· Word shows the same changes as tracked changes.'}));
  return section('What changed in v' + v, 'against v' + (v - 1),
    h('div', {class: 'rl-toolbar'}, legend, word),
    changed ? rows : h('p', {class: 'muted', text: 'No paragraph changed. Word has nothing to track.'}));
}
function steps(stageName, draft, future) {
  const at = {no_inputs: 0, inputs_ready: 1, draft: 2, in_review: 2, ready: 3, approved: 4}[stageName] ?? 0;
  const approved = stageName === 'approved';
  const names = ['Inputs', draft ? 'Draft v' + draft.version : 'Draft', draft && !draft.readiness.ready ? 'Review · ' + plural(draft.readiness.blockers.length, 'blocker') : 'Review', approved ? 'Approved' : 'Approval'];
  return h('ol', {class: 'steps', 'aria-label': 'Document progress'}, (future ? names.slice(0, 1) : names).map((name, i) => {
    const done = i < at || (approved && i === 3);
    return h('li', {class: done ? 'done' : i === at ? 'now' : '', 'aria-current': i === at && !done ? 'step' : null}, icon(done ? CHECK : CIRCLE), name);
  }));
}
function sourceSection(doc, state) {
  const status = h('p', {class: 'note'});
  const select = h('select', {id: 'source-mode', onchange: () => act(null, async () => {
    await api(docRoute(doc) + '/source', send('POST', {mode: select.value}));
    render(false);
  }, error => { select.value = state.source; say(status, error.message, 'error'); })},
    h('option', {value: 'default', text: 'Project Azure DevOps connection'}),
    h('option', {value: 'override', text: 'A connection for this document only'}),
    h('option', {value: 'none', text: 'Uploaded files only'}));
  select.value = state.source;
  const connection = state.connections.find(c => c.document_type === (state.source === 'override' ? doc : null));
  let body;
  if (state.source === 'none') body = h('p', {class: 'muted', text: 'Azure DevOps is not read for this document.'});
  else if (state.source === 'override') body = connectionForm(doc, connection, () => render(false));
  else body = connection ? connectionSummary(doc, connection, !state.snapshot) : h('p', {class: 'note warn'}, 'No project connection yet. ', h('a', {href: at('azure'), text: 'Set up Azure DevOps'}), '.');
  return section('Requirements source', 'read-only', h('div', {class: 'field'}, h('label', {for: 'source-mode', text: 'Source'}), select), h('div', {style: 'margin-top:12px'}, body), status);
}
function connectionSummary(doc, c, first) {
  const status = h('p', {class: 'note'});
  return h('div', {}, h('dl', {class: 'kv'},
    h('dt', {text: 'Organization'}), h('dd', {text: c.org_url}), h('dt', {text: 'Project'}), h('dd', {text: c.project_name}),
    h('dt', {text: SELECTORS[c.query_type][0]}), h('dd', {class: 'mono', text: c.query_value}),
    doc === 'sstr' && (c.test_plan_ids.length || c.test_run_ids.length) ? [h('dt', {text: 'Test plans · runs'}), h('dd', {class: 'mono', text: (c.test_plan_ids.join(', ') || '—') + ' · ' + (c.test_run_ids.join(', ') || '—')})] : null,
    h('dt', {text: 'PAT'}), h('dd', {text: c.pat_mask ? c.pat_mask + (c.pat_expiry ? ' · expires ' + when(c.pat_expiry) : '') : 'Not saved'})),
    h('div', {class: 'actions', style: 'margin-top:10px'}, fetchButton(doc, c, first, status), link(at('azure'), 'Edit connection', 'btn quiet')), status);
}
function connectionForm(doc, c, saved, opts = {}) {
  const status = h('p', {class: 'note'});
  const pre = doc ? 'c-' + doc + '-' : (opts.prefix || 'c-');
  const field = (id, label, input, help) => {
    if (help) input.setAttribute('aria-describedby', id + '-help');
    return h('div', {class: 'field'}, h('label', {for: id, text: label}), input, help ? h('small', {id: id + '-help', text: help}) : null);
  };
  const org = h('input', {id: pre + 'org', type: 'url', required: true, placeholder: HINTS.ado_org.placeholder, value: c?.org_url || ''});
  const project = h('input', {id: pre + 'project', required: true, maxlength: '128', placeholder: HINTS.ado_project.placeholder, value: c?.project_name || ''});
  const kind = h('select', {id: pre + 'kind', 'aria-describedby': pre + 'kind-help'}, Object.entries(SELECTORS).map(([v, [t]]) => h('option', {value: v, text: t})));
  kind.value = c?.query_type || 'saved_query';
  const kindHelp = h('small', {id: pre + 'kind-help'});
  const query = h('textarea', {id: pre + 'query', required: true, maxlength: '40000', placeholder: HINTS.ado_query_saved_query.placeholder});
  query.value = c?.query_value || '';
  const queryLabel = h('label', {for: pre + 'query'});
  const plans = h('input', {id: pre + 'plans', placeholder: HINTS.ado_plans.placeholder, value: c?.test_plan_ids?.join(', ') || ''});
  const runs = h('input', {id: pre + 'runs', placeholder: HINTS.ado_runs.placeholder, value: c?.test_run_ids?.join(', ') || ''});
  const pat = h('input', {id: pre + 'pat', type: 'password', maxlength: '256', autocomplete: 'new-password', spellcheck: 'false', placeholder: HINTS.ado_pat.placeholder, 'aria-describedby': pre + 'pat-help'});
  const toggle = h('button', {class: 'btn', type: 'button', text: 'Show', 'aria-pressed': 'false', 'aria-controls': pre + 'pat'});
  const expiry = h('input', {id: pre + 'expiry', type: 'datetime-local', disabled: true});
  const tests = doc === 'sstr' || !doc;
  const remaining = c?.pat_expiry ? Date.parse(c.pat_expiry) - Date.now() : Infinity;
  const save = h('button', {class: 'btn primary', type: 'submit', text: 'Save connection'});
  const test = h('button', {class: 'btn', type: 'button', text: 'Test connection'});
  const fetchButton = (doc || opts.showFetch) ? h('button', {class: 'btn', type: 'button', text: 'Fetch requirements'}) : null;
  const remove = h('button', {class: 'btn quiet danger', type: 'button', text: 'Remove PAT', disabled: !c?.pat_mask});
  const dirty = value => { test.disabled = value || !c?.pat_mask; if (fetchButton) fetchButton.disabled = value || !c?.pat_mask; };
  const help = () => {
    const [label, placeholder] = SELECTORS[kind.value];
    queryLabel.textContent = label + ' (required)';
    query.placeholder = placeholder;
    kindHelp.textContent = HINTS.ado_query_type.help[kind.value] || '';
  };
  help(); dirty(false);
  kind.addEventListener('change', help);
  for (const input of [org, project, kind, query, plans, runs, pat, expiry]) input.addEventListener('input', () => dirty(true));
  pat.addEventListener('input', () => { expiry.disabled = !pat.value; });
  toggle.addEventListener('click', () => { const show = pat.type === 'password'; pat.type = show ? 'text' : 'password'; toggle.textContent = show ? 'Hide' : 'Show'; toggle.setAttribute('aria-pressed', String(show)); });
  const list = input => {
    const value = input.value.trim();
    if (!value) return [];
    const parts = value.split(',').map(p => p.trim());
    if (!parts.every(p => /^\d{1,10}$/.test(p))) {
      setFieldError(input, 'Enter comma-separated numbers, such as 4021, 4022.');
      return null;
    }
    return parts.map(Number);
  };
  const fail = error => { say(status, error.message, 'error'); if (error.action === 'Update PAT') pat.focus(); };
  const form = h('form', {class: 'form', autocomplete: 'off', novalidate: true, onsubmit: event => {
    event.preventDefault();
    clearFormErrors(form);
    say(status, '');
    if (!org.value.trim()) { setFieldError(org, 'Enter the Azure DevOps organization URL, such as https://dev.azure.com/your-org.'); return; }
    if (!project.value.trim()) { setFieldError(project, 'Enter the Azure DevOps project name, such as Kestrel.'); return; }
    if (!query.value.trim()) {
      const examples = {saved_query: '7f3c2a1e-…', wiql: 'SELECT [System.Id] FROM WorkItems WHERE …', area_path: 'Kestrel\\Pump Software', work_item_ids: '1201, 1202, 1215'};
      setFieldError(query, 'Enter a ' + SELECTORS[kind.value][0].toLowerCase() + ', such as ' + examples[kind.value] + '.');
      return;
    }
    const planIds = list(plans);
    if (planIds === null) return;
    const runIds = list(runs);
    if (runIds === null) return;
    act(save, async () => {
      const input = {document_type: doc || null, org_url: org.value, project_name: project.value, query_type: kind.value, query_value: query.value, test_plan_ids: planIds, test_run_ids: runIds};
      if (pat.value) input.pat = pat.value.trim();
      if (input.pat && expiry.value) input.pat_expiry = new Date(expiry.value).toISOString();
      await api(base() + '/azure-connections', send('POST', input));
      flash = {text: 'Connection saved.', tone: 'ok'};
      saved();
    }, fail);
  }},
    h('div', {class: 'fields'}, field(pre + 'org', 'Organization URL (required)', org, HINTS.ado_org.help), field(pre + 'project', 'Project (required)', project, HINTS.ado_project.help)),
    h('div', {class: 'field'}, h('label', {for: pre + 'kind', text: 'Which work items'}), kind, kindHelp),
    h('div', {class: 'field'}, queryLabel, query),
    tests ? h('div', {class: 'fields'}, field(pre + 'plans', 'Test plan IDs (SSTR)', plans, HINTS.ado_plans.help), field(pre + 'runs', 'Test run IDs (SSTR)', runs, HINTS.ado_runs.help)) : null,
    h('div', {class: 'field'}, h('label', {for: pre + 'pat', text: 'Personal access token'}), h('div', {class: 'pat'}, pat, toggle),
      h('small', {id: pre + 'pat-help', text: (c?.pat_mask ? 'Saved ' + c.pat_mask + ' on ' + when(c.pat_saved_at) + (c.pat_expiry ? ', expires ' + when(c.pat_expiry) : ', expiry unknown') + '. Enter a new token only to replace it. ' : 'Save a token before testing or fetching. ') + HINTS.ado_pat.help})),
    remaining <= 0 ? note('The saved PAT has expired. Enter a new one to read again.', 'warn') : remaining <= 7 * 86400000 ? note('The saved PAT expires within seven days.', 'warn') : null,
    field(pre + 'expiry', 'PAT expiry', expiry, HINTS.ado_expiry.help),
    h('div', {class: 'actions'}, save, test, fetchButton, remove), status);
  test.addEventListener('click', () => act(test, async () => {
    say(status, 'Checking access…');
    const result = await api(base() + '/azure-connections/' + c.id + '/test', send('POST', doc ? {document_type: doc} : {}));
    say(status, 'Connection works. Verified ' + result.verified_access.join(' and ') + '.', 'ok');
  }, fail));
  fetchButton?.addEventListener('click', () => act(fetchButton, async () => {
    say(status, 'Reading work items from Azure DevOps…');
    const result = await api(base() + '/azure-connections/' + c.id + '/fetch', send('POST', doc ? {document_type: doc} : {}));
    const testsCount = result.artifact_counts?.test_result || 0;
    const summary = 'Read ' + plural(result.requirements, 'requirement') + (testsCount ? ' and ' + plural(testsCount, 'test result') : '') + ' from ' + c.project_name + '.';
    flash = {text: summary, tone: 'ok'};
    if (opts.onFetched) opts.onFetched(result, summary);
    saved();
  }, fail));
  remove.addEventListener('click', () => act(remove, async () => {
    await api(base() + '/azure-connections/' + c.id + '/pat', {method: 'DELETE'});
    flash = {text: 'Saved PAT removed.', tone: 'ok'};
    saved();
  }, fail));
  return form;
}
function uploadSection(doc, state) {
  const status = h('p', {class: 'note'});
  const profile = ctx.session.profile;
  const accepted = ctx.session.file_types || [];
  // The document under review is chosen on the Inputs step, not offered again as evidence.
  const roleKeys = profile.documents[doc].inputs.filter(role => role !== 'existing_' + doc);
  const roles = roleKeys.map(role => {
    const label = profile.inputs[role].label;
    const input = h('input', {type: 'file', multiple: true, accept: accepted.join(','), 'aria-label': 'Add files: ' + label});
    const pick = h('label', {class: 'btn file-pick'}, 'Add files', input);
    input.addEventListener('change', () => upload(doc, role, Array.from(input.files), status, pick));
    const files = state.uploads.filter(u => u.role === role);
    const extra = role === 'requirements'
      ? (state.snapshot?.requirements ? ' Optional here: Azure requirements are available.' : ' Add an SRD or PRD when Azure requirements are not used.')
      : '';
    return h('li', {class: 'upload'},
      h('p', {class: 'help', style: 'margin-bottom:4px', text: uploadRoleHint(role, label) + extra}),
      h('div', {class: 'upload-head'}, h('span', {}, h('strong', {text: label}), files.length ? h('span', {class: 'muted', text: ' · ' + files.length}) : null), pick),
      files.map(file => h('div', {class: 'file'}, h('span', {}, file.filename, file.redactions ? h('span', {class: 's-warn', text: ' · secrets redacted'}) : null),
        btn('Remove', event => act(event.currentTarget, async () => {
          await api(docRoute(doc) + '/uploads/' + file.id, {method: 'DELETE'});
          flash = {text: 'Removed ' + file.filename + '.', tone: 'ok'};
          render(false);
        }, error => say(status, error.message, 'error')), 'quiet danger'))));
  });
  return section('Input files', 'up to 40 MB each', h('ul', {}, roles), status);
}
async function upload(doc, role, files, status, pick) {
  if (!files.length) return;
  await act(pick, async () => {
    const redacted = [], failed = [];
    for (const file of files) {
      say(status, 'Reading ' + file.name + '…');
      try {
        const saved = await api(docRoute(doc) + '/uploads/' + role, {method: 'POST', headers: {'Content-Type': 'application/octet-stream', 'X-Input-Filename': encodeURIComponent(file.name)}, body: file});
        if (saved.redactions) redacted.push(saved.filename);
      } catch (error) { failed.push(file.name + ': ' + error.message); }
    }
    const parts = [plural(files.length - failed.length, 'file') + ' added.'];
    if (redacted.length) parts.push('Likely secrets were redacted in ' + redacted.join(', ') + '.');
    if (failed.length) parts.push(failed.join(' '));
    flash = {text: parts.join(' '), tone: failed.length ? 'error' : redacted.length ? 'warn' : 'ok'};
    render(false);
  }, error => say(status, error.message, 'error'));
}
function evidenceSection(state) {
  const s = state.snapshot, files = state.uploads.length;
  const shown = flash ? note(flash.text, flash.tone) : null;
  flash = null;
  const counts = s ? Object.entries(s.artifact_counts).sort((a, b) => b[1] - a[1]) : [];
  return section('Evidence', s ? 'Azure read ' + when(s.created_at) : files ? plural(files, 'input file') : 'none yet', shown,
    s ? h('p', {}, plural(s.requirements, 'requirement') + ' among ' + plural(s.items.length, 'work item') + (files ? ', plus ' + plural(files, 'input file') : '') + '.') : files ? null : h('p', {class: 'muted', text: 'Fetch requirements or add input files.'}),
    counts.length ? h('ul', {class: 'rows'}, counts.map(([type, n]) => h('li', {}, h('span', {text: TYPES[type] || type.replaceAll('_', ' ')}), h('span', {class: 'num', text: String(n)})))) : null,
    s?.items.length ? h('details', {style: 'margin-top:10px'}, h('summary', {text: 'Work items (' + s.items.length + ')'}),
      s.items.length > 500 ? h('p', {class: 'help'}, 'Showing the first 500. ', h('a', {href: at('traceability/graph'), text: 'Open Traceability'}), ' to search every item.') : null,
      table(['ID', 'Type', 'Title'], s.items.slice(0, 500).map(item => h('tr', {}, h('td', {class: 'id', text: item.id}), h('td', {text: TYPES[item.type] || item.type}), h('td', {text: item.title}))))) : null);
}
function draftSection(doc, drafting, changes) {
  const status = h('p', {class: 'note'});
  const {job, draft} = drafting;
  const running = job.state === 'running';
  const box = h('section', {class: 'section'});
  const start = (fresh, button) => act(button, async () => {
    await api(docRoute(doc) + '/draft', send('POST', {fresh}));
    render(false);
  }, error => say(status, error.message, 'error'));
  // One primary action: draft or update when something changed, otherwise review.
  const behind = !draft || !!changes && (changes.release_changed || changes.sections.some(s => s.status === 'stale'));
  const update = h('button', {class: behind ? 'btn primary' : 'btn', type: 'button', text: draft ? 'Update draft' : 'Generate draft', disabled: running});
  update.addEventListener('click', () => start(false, update));
  const redraft = draft ? h('button', {class: 'btn quiet', type: 'button', text: 'Redraft from scratch', disabled: running}) : null;
  const confirm = h('div', {class: 'note warn', hidden: true},
    'Redrafting regenerates every section for release ' + (ctx.project.details.release || '—') + '. Review decisions in v' + (draft?.version || 0) + ' are replaced, and Word marks every change.',
    h('div', {class: 'actions', style: 'margin-top:8px'}, btn('Redraft as v' + ((draft?.version || 0) + 1), event => start(true, event.currentTarget), 'primary'), btn('Cancel', () => { confirm.hidden = true; redraft.focus(); }, 'quiet')));
  redraft?.addEventListener('click', () => { confirm.hidden = false; confirm.querySelector('button').focus(); });
  const parts = [h('div', {class: 'section-head'}, h('h2', {text: 'Draft'}), h('span', {text: draft ? 'v' + draft.version + ' · ' + when(draft.generated_at) : 'not drafted'}))];
  if (running) {
    parts.push(h('p', {class: 'note', role: 'status'}, 'Drafting with ' + job.provider + ' since ' + when(job.started_at) + '. This page updates when it finishes.'));
    setTimeout(async () => {
      if (!box.isConnected) return;
      const next = await api(docRoute(doc) + '/draft').catch(() => drafting);
      if (!box.isConnected) return;
      if (next.job.state === 'running') box.replaceWith(draftSection(doc, next, changes)); else render(false);
    }, 1500);
  } else if (job.state === 'failed') parts.push(note(job.error, 'error'), job.action === 'Edit project' ? h('p', {}, h('a', {href: at('settings/project'), text: 'Edit project details'})) : null);
  else if (job.state === 'done') {
    const r = job.result;
    parts.push(note(r.redrafted ? 'Redrafted as v' + r.version + '. Word shows every change as tracked changes.' : r.updated ? (r.stale.length ? 'Updated ' + plural(r.stale.length, 'stale section') + ' as v' + r.version + '. Word shows the changes as tracked changes.' : 'Drafted v' + r.version + '.') : 'Already current: no section is stale against the inputs.', 'ok'));
  }
  if (draft) {
    const blockers = draft.readiness.blockers.length;
    parts.push(h('dl', {class: 'kv', style: 'margin:4px 0 12px'},
      h('dt', {text: 'Drafted with'}), h('dd', {text: draft.model.provider + ' · ' + draft.model.name}),
      h('dt', {text: 'Sections'}), h('dd', {class: 'num', text: String(draft.sections.length)}),
      h('dt', {text: 'Validator'}), h('dd', {text: draft.validation.rejected.length + ' rejected · ' + draft.validation.downgraded.length + ' downgraded · ' + draft.validation.coerced.length + ' coerced'}),
      h('dt', {text: 'Review'}), h('dd', {}, draft.readiness.ready ? h('span', {class: 's-ok', text: 'Ready for approval'}) : h('a', {href: at('documents/' + doc + '/review'), class: 's-warn', text: plural(blockers, 'blocker') + ' to clear'})),
      draft.redline ? [h('dt', {text: 'Tracked changes'}), h('dd', {class: 'num', text: draft.docx.insertions + ' insertions · ' + draft.docx.deletions + ' deletions'})] : null));
  }
  if (changes) {
    const stale = changes.sections.filter(s => s.status === 'stale'), possible = changes.sections.filter(s => s.status !== 'stale');
    parts.push(changes.release_changed ? note('The project release changed since this draft. Update redrafts every section for the new release.', 'warn')
      : stale.length || possible.length ? h('div', {style: 'margin-bottom:12px'}, h('p', {}, h('strong', {text: 'Since v' + draft.version + ': '}), plural(stale.length, 'section') + ' stale' + (possible.length ? ', ' + possible.length + ' possibly affected' : '') + '.'),
        h('ul', {class: 'rows'}, [...stale, ...possible].slice(0, 30).map(s => h('li', {}, h('span', {}, h('span', {class: s.status === 'stale' ? 's-stale' : '', text: s.title}), h('div', {class: 'help', text: (s.causes || []).slice(0, 3).map(c => (c.artifact ? c.artifact + ': ' : '') + (CAUSE[c.reason] || (c.reason || '').replaceAll('_', ' '))).join('; ')})), h('span', {class: s.status === 'stale' ? 's-stale' : 'muted', text: s.status === 'stale' ? 'stale' : 'possibly affected'})))))
      : h('p', {class: 'muted', style: 'margin-bottom:12px', text: 'No input changed since v' + draft.version + '.'}));
  }
  parts.push(h('div', {class: 'actions'}, update,
    draft ? download(docRoute(doc) + '/files/' + doc + '.docx', 'Word') : null,
    draft ? download(docRoute(doc) + '/files/' + doc + '.md', 'Markdown') : null,
    draft ? link(at('documents/' + doc + '/review'), 'Review', !behind && draft.readiness.blockers.length ? 'btn primary' : 'btn quiet') : null, redraft), confirm, status);
  box.append(...parts.flat().filter(Boolean));
  return box;
}

/* traceability */
const TRACE = {graph: 'Graph', requirements: 'Requirements', design: 'Design', code: 'Code', verification: 'Verification', risk: 'Risk', gaps: 'Gap analysis'};
async function tracePage(tab) {
  if (!TRACE[tab]) tab = 'graph';
  const [{trace, groups}, graph] = await Promise.all([api(base() + '/traceability'), tab === 'graph' ? api(base() + '/traceability/graph') : null]);
  const title = head('Traceability', 'See how requirements connect to design, code, tests and risk controls. Open Graph or Gap analysis to find missing links.',
    trace.rows.length ? download(base() + '/rtm.csv', 'Export RTM (CSV)') : null);
  const tabs = h('nav', {class: 'tabs', 'aria-label': 'Traceability views'}, Object.entries(TRACE).map(([key, label]) => h('a', {href: at('traceability/') + key, text: label, 'aria-current': key === tab ? 'page' : null})));
  const glossary = glossaryPanel(['evidence', 'trace_link', 'gap', 'rtm']);
  if (tab === 'gaps') return [title, tabs, glossary, groups.length ? gapView(groups) : empty('No gaps checked yet', 'Fetch requirements from Azure DevOps or upload document inputs to run gap analysis.', link(at('azure'), 'Connect Azure DevOps', 'btn primary'), link(at('documents/sad/inputs'), 'Add document inputs'))];
  if (tab === 'graph') return [title, tabs, glossary, graph.nodes.length ? graphView(graph) : empty('No evidence yet', 'Fetch requirements, add inputs or read a repository to see how items trace together.', link(at('azure'), 'Fetch requirements', 'btn primary'), link(at('github'), 'Read a repository', 'btn'))];
  if (!trace.rows.length) return [title, tabs, glossary, empty('No requirements yet', 'Fetch requirements from Azure DevOps, or add an SRD, PRD or software specification to a document.', link(at('documents/sad/inputs'), 'Add inputs', 'btn primary'))];
  const levels = {requirements: null, design: ['architecture', 'design'], code: ['code'], verification: ['verification'], risk: ['risk']}[tab];
  const coverage = trace.coverage.filter(c => !levels || levels.includes(c.id));
  const blind = coverage.filter(c => !c.assessable);
  return [title, tabs, glossary,
    section('Coverage', 'of ' + plural(trace.rows.length, trace.subject === 'system_req' ? 'system requirement' : 'software requirement') + (tab === 'verification' ? ' · ' + trace.passed + ' with every latest result passed' : ''), bars(coverage),
      blind.length ? note(blind.map(c => c.label).join(', ') + ': the inputs cannot record this link, so an empty cell is not a gap. Connect the source that holds it.', 'warn') : null),
    matrix(trace, levels)];
}
/* trace graph: one artifact and what traces to it, by kind, left to right */
const GROUPS = [['Needs and system', ['user_need', 'system_req']], ['Requirements', ['software_req']], ['Design', ['component', 'software_unit', 'adr', 'soup']],
  ['Code', ['code_file', 'code_change']], ['Verification', ['test_case', 'test_run', 'test_result']], ['Risk', ['hazard', 'risk_control']], ['Other', []]];
const groupOf = type => { const i = GROUPS.findIndex(g => g[1].includes(type)); return i < 0 ? GROUPS.length - 1 : i; };
const MAX_GRAPH = 120, NODE_W = 208, NODE_H = 70, COL_GAP = 76, ROW_GAP = 12, GRAPH_TOP = 30;
let graphFocus = null, graphPick = null, graphScope = 'chain';
const shortRev = r => /^[0-9a-f]{40}$/i.test(r || '') ? r.slice(0, 7) : r;
function nodeLabel(n) {
  if (n.type === 'code_file') return [n.title.split('/').pop(), n.title];
  if (n.type === 'code_change') return [n.id.replace(/^(COMMIT|PR):[^@#]+/, m => m.startsWith('PR') ? 'PR ' : 'Commit '), n.title];
  return [n.id, n.title];
}
function graphView(data) {
  const nodes = new Map(data.nodes.map(n => [n.id, n]));
  const byNode = new Map(data.nodes.map(n => [n.id, []]));
  data.links.forEach(e => { byNode.get(e.src)?.push(e); if (e.dst !== e.src) byNode.get(e.dst)?.push(e); });
  const isReq = n => n && /_req$/.test(n.type);
  if (!nodes.has(graphFocus)) {
    const coded = data.nodes.find(n => isReq(n) && byNode.get(n.id).some(e => nodes.get(e.src)?.type === 'code_file'));
    graphFocus = (coded || data.nodes.find(isReq) || data.nodes[0]).id;
  }
  if (!nodes.has(graphPick)) graphPick = graphFocus;
  const canvas = h('div', {class: 'graph', tabindex: '-1'});
  const side = h('aside', {class: 'inspector', 'aria-label': 'Selected artifact'});
  const status = h('p', {class: 'help', role: 'status'});
  const find = h('input', {type: 'search', list: 'graph-ids', placeholder: HINTS.graph_search.placeholder, 'aria-label': 'Find an artifact'});
  const options = h('datalist', {id: 'graph-ids'}, data.nodes.slice(0, 3000).map(n => h('option', {value: n.id, label: n.title})));
  find.addEventListener('change', () => {
    const term = find.value.trim().toLowerCase();
    const hit = nodes.get(find.value.trim()) || data.nodes.find(n => (n.id + ' ' + n.title).toLowerCase().includes(term));
    if (hit) { graphFocus = graphPick = hit.id; find.value = ''; draw(); canvas.querySelector('[aria-pressed=true]')?.focus(); }
    else status.textContent = 'Nothing matches "' + find.value + '".';
  });
  const scopes = h('div', {class: 'seg', role: 'group', 'aria-label': 'What to show'},
    [['direct', 'Direct links'], ['chain', 'Trace chain']].map(([key, label]) => {
      const b = h('button', {type: 'button', text: label, 'aria-pressed': String(graphScope === key)});
      b.addEventListener('click', () => { graphScope = key; scopes.querySelectorAll('button').forEach(x => x.setAttribute('aria-pressed', String(x === b))); draw(); });
      return b;
    }));
  // Redrawing replaces the cards, so focus returns to the chosen one for keyboard users.
  const pick = id => { graphPick = id; draw(); canvas.querySelector('[aria-pressed=true]')?.focus(); };
  const refocus = id => { graphFocus = graphPick = id; draw(); canvas.querySelector('[aria-pressed=true]')?.focus(); };
  function draw() {
    const anchor = graphFocus;
    let ids = new Set([anchor]);
    byNode.get(anchor).forEach(e => { ids.add(e.src); ids.add(e.dst); });
    if (graphScope === 'chain') (data.chains[anchor] || []).forEach(id => ids.add(id));
    ids = [...ids].filter(id => nodes.has(id)).sort((a, b) => groupOf(nodes.get(a).type) - groupOf(nodes.get(b).type) || a.localeCompare(b));
    const total = ids.length;
    if (total > MAX_GRAPH) ids = [anchor, ...ids.filter(id => id !== anchor).slice(0, MAX_GRAPH - 1)];
    const shown = new Set(ids);
    if (!shown.has(graphPick)) graphPick = anchor;
    const links = data.links.filter(e => shown.has(e.src) && shown.has(e.dst) && (graphScope === 'chain' || e.src === anchor || e.dst === anchor));
    const columns = GROUPS.map(() => []);
    ids.forEach(id => columns[groupOf(nodes.get(id).type)].push(nodes.get(id)));
    const used = columns.map((c, g) => [g, c]).filter(([, c]) => c.length);
    const tallest = Math.max(...used.map(([, c]) => c.length));
    const pos = new Map();
    used.forEach(([, col], x) => {
      const offset = (tallest - col.length) * (NODE_H + ROW_GAP) / 2;
      col.forEach((n, y) => pos.set(n.id, {x: x * (NODE_W + COL_GAP), y: GRAPH_TOP + offset + y * (NODE_H + ROW_GAP), col: x}));
    });
    const width = used.length * (NODE_W + COL_GAP) - COL_GAP + 48, height = GRAPH_TOP + tallest * (NODE_H + ROW_GAP);
    const ns = 'http://www.w3.org/2000/svg', svg = document.createElementNS(ns, 'svg');
    const sv = (tag, attrs) => { const n = document.createElementNS(ns, tag); Object.entries(attrs).forEach(([k, v]) => n.setAttribute(k, v)); return n; };
    svg.setAttribute('width', width); svg.setAttribute('height', height); svg.setAttribute('aria-hidden', 'true');
    const marker = sv('marker', {id: 'graph-arrow', viewBox: '0 0 8 8', refX: 7, refY: 4, markerWidth: 6, markerHeight: 6, orient: 'auto-start-reverse'});
    marker.append(sv('path', {d: 'M0 0L8 4L0 8z', class: 'arrow'}));
    const defs = sv('defs', {}); defs.append(marker); svg.append(defs);
    links.forEach(e => {
      const a = pos.get(e.src), b = pos.get(e.dst), ay = a.y + NODE_H / 2, by = b.y + NODE_H / 2;
      let d;
      if (a.col === b.col) { const x = a.x + NODE_W, bend = x + 34; d = `M${x},${ay} C${bend},${ay} ${bend},${by} ${x},${by}`; }
      else { const right = a.col < b.col, ax = right ? a.x + NODE_W : a.x, bx = right ? b.x : b.x + NODE_W, mid = (ax + bx) / 2; d = `M${ax},${ay} C${mid},${ay} ${mid},${by} ${bx},${by}`; }
      const on = e.src === graphPick || e.dst === graphPick;
      const path = sv('path', {d, class: 'edge' + (on ? ' on' : ''), 'marker-end': 'url(#graph-arrow)'});
      const tip = sv('title', {}); tip.textContent = e.src + ' ' + e.type.replaceAll('_', ' ') + ' ' + e.dst; path.append(tip);
      svg.append(path);
    });
    const scene = h('div', {class: 'scene', style: `width:${width}px;height:${height}px`}, svg,
      used.map(([g], x) => h('span', {class: 'col-title', style: `left:${x * (NODE_W + COL_GAP)}px`, text: GROUPS[g][0]})),
      ids.map(id => {
        const n = nodes.get(id), p = pos.get(id), [label, sub] = nodeLabel(n);
        const gap = n.rules.length ? ' · gap ' + n.rules.join(', ') : '';
        return h('button', {type: 'button', class: 'gnode' + (id === anchor ? ' anchor' : ''), 'data-type': n.type, 'aria-pressed': String(id === graphPick),
          style: `left:${p.x}px;top:${p.y}px`, 'aria-label': (TYPES[n.type] || n.type) + ' ' + n.id + ': ' + n.title + gap, onclick: () => pick(id), ondblclick: () => refocus(id)},
          h('span', {class: 'gid', text: label}), h('span', {class: 'gtitle', text: sub}),
          n.rules.length ? h('span', {class: 'gflag', title: 'Gap: ' + n.rules.join(', ')}) : null);
      }));
    canvas.replaceChildren(scene);
    status.textContent = plural(shown.size, 'artifact') + ' and ' + plural(links.length, 'link') + ' around ' + anchor + (total > shown.size ? ' · the first ' + MAX_GRAPH + ' of ' + total + ' are shown; choose Direct links or find a narrower artifact' : '') + '. Select a card to inspect it; double-click to trace from it.';
    inspect(nodes.get(graphPick));
    requestAnimationFrame(() => { const p = pos.get(anchor); if (p && canvas.scrollWidth > canvas.clientWidth) canvas.scrollLeft = Math.max(0, p.x - canvas.clientWidth / 2 + NODE_W / 2); });
  }
  function inspect(n) {
    const code = n.type === 'code_file' || n.type === 'code_change';
    const peers = (byNode.get(n.id) || []).slice().sort((a, b) => a.type.localeCompare(b.type));
    side.replaceChildren(...[
      h('h3', {class: 'mono', text: n.id}), h('p', {text: n.title}),
      n.rules.length ? h('p', {}, h('span', {class: 'badge needs', text: 'Gap ' + n.rules.join(', ')})) : null,
      h('dl', {class: 'kv'},
        h('dt', {text: 'Kind'}), h('dd', {text: TYPES[n.type] || n.type}),
        h('dt', {text: 'Source'}), h('dd', {}, web(n.source.url) ? h('a', {href: n.source.url, target: '_blank', rel: 'noopener', text: code ? 'Open in GitHub' : 'Open source'}) : n.source.system),
        h('dt', {text: 'Revision'}), h('dd', {class: 'mono', text: shortRev(n.source.revision)})),
      n.body_excerpt ? h('pre', {class: code ? 'code' : '', text: n.body_excerpt}) : null,
      h('h4', {text: plural(peers.length, 'link')}),
      peers.length ? h('ul', {class: 'peers'}, peers.map(e => {
        const out = e.src === n.id, peer = out ? e.dst : e.src;
        return h('li', {}, h('span', {class: 'muted', text: (out ? e.type.replaceAll('_', ' ') + ' →' : '← ' + e.type.replaceAll('_', ' ')) + ' '}),
          h('button', {class: 'btn quiet', type: 'button', text: peer, onclick: () => pick(peer)}), e.evidence ? h('small', {text: e.evidence}) : null);
      })) : h('p', {class: 'muted', text: 'No confirmed links.'}),
      n.id !== graphFocus ? h('div', {class: 'actions'}, btn('Trace from here', () => refocus(n.id))) : null].filter(Boolean));
  }
  draw();
  return [h('div', {class: 'toolbar'}, find, options, scopes, status), h('div', {class: 'graph-wrap'}, canvas, side)];
}
function matrix(trace, levels) {
  const columns = levels || ['architecture', 'design', 'code', 'verification', 'risk'];
  const labels = {architecture: 'Architecture', design: 'Design units', code: 'Code changes', verification: 'Tests and latest results', risk: 'Risk controls'};
  const blind = new Set(trace.coverage.filter(c => !c.assessable).map(c => c.id));
  const search = h('input', {type: 'search', placeholder: HINTS.matrix_search.placeholder, 'aria-label': 'Filter requirements'});
  const only = h('input', {type: 'checkbox', id: 'only-gaps'});
  const count = h('span', {class: 'muted'});
  const body = h('tbody', {});
  const LIMIT = 300;
  const draw = () => {
    const term = search.value.trim().toLowerCase();
    const rows = trace.rows.filter(r => (!term || (r.id + ' ' + r.title).toLowerCase().includes(term)) && (!only.checked || columns.some(c => !blind.has(c) && !r[c].length)));
    count.textContent = (rows.length > LIMIT ? 'First ' + LIMIT + ' of ' + rows.length : rows.length + ' of ' + trace.rows.length) + ' requirements';
    body.replaceChildren(...rows.slice(0, LIMIT).map(r => h('tr', {},
      h('td', {}, ref(r), h('div', {text: r.title})),
      columns.map(c => h('td', {class: r[c].length || blind.has(c) ? '' : 'missing'}, c === 'verification' && r.results.length
        ? h('span', {class: 'ids'}, r.verification.map(t => { const res = r.results.find(x => x.test === t); return h('span', {class: 'id', title: trace.titles[t] || ''}, t, res ? h('span', {class: res.outcome === 'Passed' ? 's-ok' : res.outcome === 'Failed' ? 's-gap' : 's-warn', text: ' ' + res.outcome}) : ''); }))
        : r[c].length ? ids(r[c], trace.titles, trace.types) : h('span', {class: blind.has(c) ? 'muted' : '', text: blind.has(c) ? 'not recorded' : 'missing'}),
        c === 'risk' && r.hazards.length ? h('div', {class: 'help', text: 'Hazards ' + r.hazards.join(', ')}) : null)))));
  };
  search.addEventListener('input', draw); only.addEventListener('change', draw);
  draw();
  return section('Requirement traceability matrix', null, h('div', {class: 'toolbar'}, search, h('label', {class: 'check', for: 'only-gaps'}, only, 'Only rows with a gap'), count),
    h('div', {class: 'table-wrap', style: 'max-height:70vh'}, h('table', {}, h('thead', {}, h('tr', {}, h('th', {scope: 'col', text: 'Requirement'}), columns.map(c => h('th', {scope: 'col', text: labels[c]})))), body)));
}
function gapView(groups) {
  const total = groups.reduce((n, g) => n + g.findings.length, 0);
  return [h('p', {class: 'lead', text: plural(total, 'finding') + ' from the deterministic rules. Each names its rule, the artifact and the action that closes it.'}),
    groups.map(g => section(g.label, plural(g.findings.length, 'finding'), h('p', {class: 'lead', text: g.description}),
      g.not_assessable.length ? note('Not assessable from these inputs: ' + g.not_assessable.map(r => r.rule + ' ' + r.title).join('; ') + '.', 'warn') : null,
      g.findings.length ? h('details', {open: g.findings.length <= 12}, h('summary', {text: 'Findings (' + g.findings.length + ')'}),
        g.findings.length > 500 ? h('p', {class: 'help', text: 'Showing the first 500. The trace graph lists every finding.'}) : null,
        table(['Rule', 'Artifact', 'Finding', 'Action'], g.findings.slice(0, 500).map(f => h('tr', {},
          h('td', {class: 'id', text: f.rule}), h('td', {}, ref({id: f.artifact_id || '—', url: f.source_url})), h('td', {text: f.message}), h('td', {class: 'muted', text: f.action || ''}))))) : null))];
}

/* review */
const REVIEW = {suggestions: 'AI suggestions', queue: 'Review queue', changes: 'Tracked changes', approval: 'Approval'};
async function reviewPage(tab) {
  if (!REVIEW[tab]) tab = 'suggestions';
  const data = await api(base() + '/review');
  const title = head('Review', 'Review AI-drafted sections before approval. Decide each AI suggestion, write human-only sections and record your eQMS approval.');
  const tabs = h('nav', {class: 'tabs', 'aria-label': 'Review views'}, Object.entries(REVIEW).map(([key, label]) => h('a', {href: at('review/') + key, text: label, 'aria-current': key === tab ? 'page' : null})));
  const glossary = glossaryPanel(['blocker', 'claim_kinds', 'redline', 'validator', 'eqms_ref']);
  const shown = flash ? note(flash.text, flash.tone) : null;
  flash = null;
  if (!data.queue.length) return [title, tabs, glossary, empty('Nothing to review yet', 'Generate a draft on a document page; its AI suggestions and review tasks appear here.', link(at('documents/sad'), 'Open a document', 'btn primary'))];
  return [title, tabs, glossary, shown, {suggestions: suggestionsView, queue: queueView, changes: changesView, approval: approvalView}[tab](data)];
}
const DONE = {suggestion: p => (p.decision === 'accepted' ? 'Accepted' : 'Rejected') + ' the suggestion.', section: () => 'Section saved.', validation: () => 'Rejection marked reviewed.'};
function decide(doc, payload, status, button) {
  return act(button, async () => {
    await api(docRoute(doc) + '/review', send('POST', payload));
    flash = {text: DONE[payload.kind](payload), tone: 'ok'};
    render(false);
  }, error => say(status, error.message, 'error'));
}
function suggestionsView(data) {
  const status = h('p', {class: 'note'});
  const show = h('select', {'aria-label': 'Show'}, [['open', 'Open'], ['accepted', 'Accepted'], ['rejected', 'Rejected'], ['all', 'All']].map(([v, t]) => h('option', {value: v, text: t})));
  const docs = [...new Set(data.suggestions.map(s => s.document))];
  const which = h('select', {'aria-label': 'Document'}, h('option', {value: '', text: 'All documents'}), docs.map(d => h('option', {value: d, text: SHORT[d] + ' — ' + docTitle(d)})));
  const rationale = h('input', {id: 'bulk-rationale', maxlength: '500', placeholder: HINTS.review_bulk_rationale.placeholder});
  const selected = new Set();
  const count = h('span', {class: 'muted'});
  const all = h('input', {type: 'checkbox', 'aria-label': 'Select every shown open suggestion'});
  const accept = btn('Accept selected', event => bulk('accepted', event.currentTarget), 'primary');
  const reject = btn('Reject selected', event => bulk('rejected', event.currentTarget), 'danger');
  const body = h('tbody', {});
  let shown = [];
  const sync = () => {
    count.textContent = selected.size ? selected.size + ' selected' : '';
    accept.disabled = reject.disabled = !selected.size;
    const open = shown.filter(s => s.status === 'open');
    const picked = open.filter(s => selected.has(s.document + ':' + s.key)).length;
    all.checked = open.length > 0 && picked === open.length;
    all.indeterminate = picked > 0 && picked < open.length;
  };
  function bulk(decision, button) {
    clearFieldError(rationale);
    if (!rationale.value.trim()) { setFieldError(rationale, 'Enter a rationale, such as Matches SRS-012 and the latest alarm test run.'); return; }
    const byDoc = {};
    for (const id of selected) { const [doc, key] = id.split(':'); (byDoc[doc] ||= []).push(key); }
    act(button, async () => {
      for (const [doc, keys] of Object.entries(byDoc)) await api(docRoute(doc) + '/review', send('POST', {kind: 'suggestion', keys, decision, rationale: rationale.value}));
      flash = {text: (decision === 'accepted' ? 'Accepted ' : 'Rejected ') + plural(selected.size, 'suggestion') + '.', tone: 'ok'};
      render(false);
    }, error => {
      // Documents are saved one at a time; reload so earlier saved decisions show as decided.
      flash = {text: error.message + ' Decisions shown as decided were saved.', tone: 'error'};
      render(false);
    });
  }
  const draw = () => {
    shown = data.suggestions.filter(s => (show.value === 'all' || s.status === show.value) && (!which.value || s.document === which.value));
    for (const id of [...selected]) if (!shown.some(s => s.document + ':' + s.key === id && s.status === 'open')) selected.delete(id);
    body.replaceChildren(...(shown.length ? shown.map(s => {
      const id = s.document + ':' + s.key;
      const box = h('input', {type: 'checkbox', 'aria-label': 'Select suggestion in ' + s.sections[0], disabled: s.status !== 'open', checked: selected.has(id)});
      box.addEventListener('change', () => { if (box.checked) selected.add(id); else selected.delete(id); sync(); });
      const one = decision => event => {
        clearFieldError(rationale);
        if (!rationale.value.trim()) { setFieldError(rationale, 'Enter a rationale above first, such as Matches SRS-012 and the latest alarm test run.'); return; }
        decide(s.document, {kind: 'suggestion', key: s.key, decision, rationale: rationale.value}, status, event.currentTarget);
      };
      return h('tr', {class: 'suggestion'}, h('td', {}, box),
        h('td', {}, h('div', {class: 'muted'}, docCode(s.document), ' · ' + s.sections.join(' · ')), h('p', {text: s.text}),
          h('div', {class: 'sources'}, 'Sources', s.citations.length ? s.citations.map(ref) : h('span', {text: 'none recorded'}),
            s.confidence !== null && s.confidence !== undefined ? h('span', {text: '· confidence ' + Math.round(s.confidence * 100) + '%'}) : null),
          s.status !== 'open' ? h('div', {class: 'help', text: (s.status === 'accepted' ? 'Accepted' : 'Rejected') + ' by ' + s.reviewer + ': ' + s.rationale}) : null),
        h('td', {}, s.status === 'open' ? h('div', {class: 'actions'}, btn('Accept', one('accepted'), 'quiet'), btn('Reject', one('rejected'), 'quiet danger'))
          : h('span', {class: s.status === 'accepted' ? 's-ok' : 's-gap', text: s.status === 'accepted' ? 'Accepted' : 'Rejected'})));
    }) : [h('tr', {}, h('td', {colspan: '3', class: 'muted', text: 'No suggestions match.'}))]));
    sync();
  };
  all.addEventListener('change', () => { for (const s of shown) if (s.status === 'open') { if (all.checked) selected.add(s.document + ':' + s.key); else selected.delete(s.document + ':' + s.key); } draw(); });
  show.addEventListener('change', draw); which.addEventListener('change', draw);
  draw();
  const open = data.suggestions.filter(s => s.status === 'open').length;
  return [h('div', {class: 'bulk'}, h('div', {class: 'field'}, h('label', {for: 'bulk-rationale', text: 'Rationale for your decisions (required)'}), rationale),
      h('div', {class: 'actions'}, count, accept, reject)), status,
    h('div', {class: 'toolbar'}, show, which, h('span', {class: 'muted', text: plural(open, 'open suggestion')})),
    h('div', {class: 'table-wrap'}, h('table', {}, h('thead', {}, h('tr', {}, h('th', {scope: 'col'}, all), h('th', {scope: 'col', text: 'Suggestion and sources'}), h('th', {scope: 'col', text: 'Decision'}))), body))];
}
function queueView(data, inDocument = false) {
  return data.queue.map(q => {
    const sections = data.sections.filter(s => s.document === q.document);
    const rejections = data.rejections.filter(r => r.document === q.document && r.status === 'open');
    const reasons = Object.entries(q.blockers);
    return section(q.document_title + ' (' + SHORT[q.document] + ') · v' + q.version, (STAGE[q.stage] || [q.stage])[0],
      reasons.length ? h('ul', {class: 'rows'}, reasons.map(([reason, n]) => h('li', {}, h('span', {text: REASON[reason] || reason}), h('span', {class: 'num s-warn', text: String(n)})))) : note('No review blockers. Record the approval next.', 'ok'),
      !inDocument && q.blockers.unresolved_suggestion ? h('p', {style: 'margin-top:8px'}, link(at('review/suggestions'), 'Decide AI suggestions', 'btn quiet')) : null,
      sections.map(s => sectionEditor(q.document, s)), rejections.map(r => rejectionItem(q.document, r)),
      h('div', {class: 'actions', style: 'margin-top:12px'}, download(docRoute(q.document) + '/files/' + q.document + '.docx', 'Word'), inDocument ? null : link(at('documents/') + q.document, 'Open document', 'btn quiet'), !reasons.length && q.stage !== 'approved' ? link(inDocument ? at('documents/' + q.document + '/approve') : at('review/approval'), 'Record approval', 'btn primary') : null));
  });
}
function sectionEditor(doc, s) {
  const status = h('p', {class: 'note'});
  const id = 'write-' + doc + '-' + s.section;
  const text = h('textarea', {id, rows: 5, placeholder: s.manual ? HINTS.review_section_manual.placeholder : HINTS.review_section_human.placeholder});
  const why = s.manual ? h('input', {id: id + '-why', maxlength: '500', placeholder: HINTS.review_why.placeholder}) : null;
  const save = btn('Save section', () => {
    clearFieldError(text);
    if (why) clearFieldError(why);
    if (!text.value.trim()) { setFieldError(text, 'Write the text for this section before saving.'); return; }
    if (why && !why.value.trim()) { setFieldError(why, 'Enter why this text is correct, such as Rewrote to cite the latest test run.'); return; }
    decide(doc, {kind: 'section', section: s.section, text: text.value, rationale: why?.value || ''}, status, save);
  }, 'primary');
  return h('div', {class: 'form', style: 'margin-top:14px'}, h('div', {class: 'field'}, h('label', {for: id}, s.title, h('span', {class: 's-warn', text: s.manual ? ' · AI could not draft it' : ' · needs a person'})), text),
    why ? h('div', {class: 'field'}, h('label', {for: id + '-why', text: 'Why this text is correct (required)'}), why) : null, h('div', {class: 'actions'}, save), status);
}
function rejectionItem(doc, r) {
  const status = h('p', {class: 'note'});
  const id = 'note-' + doc + '-' + r.key;
  const why = h('input', {id, maxlength: '500', placeholder: HINTS.review_why.placeholder});
  const mark = btn('Mark reviewed', () => {
    clearFieldError(why);
    if (!why.value.trim()) { setFieldError(why, 'Enter a rationale, such as Rewrote to cite the latest test run.'); return; }
    decide(doc, {kind: 'validation', key: r.key, rationale: why.value}, status, mark);
  });
  return h('div', {class: 'form', style: 'margin-top:14px'}, h('p', {}, h('strong', {text: 'Validator rejected a claim in ' + r.section}), h('span', {class: 'muted', text: ' · ' + r.reason.replaceAll('_', ' ') + (r.detail ? ': ' + r.detail : '')})),
    h('div', {class: 'field'}, h('label', {for: id, text: 'Rationale (required)'}), why), h('div', {class: 'actions'}, mark), status);
}
function changesView(data) {
  return [h('p', {class: 'lead', text: 'Update draft redrafts only the stale sections, and Redraft from scratch redrafts all of them. Either way the Word file marks insertions and deletions against the previous reviewed text.'}),
    table(['Document', 'Version', 'Tracked changes', ''], data.queue.map(q => h('tr', {},
      h('td', {text: q.document_title + ' (' + SHORT[q.document] + ')'}), h('td', {class: 'num', text: 'v' + q.version}),
      h('td', {class: 'num'}, q.redline ? q.tracked_changes.insertions + ' insertions · ' + q.tracked_changes.deletions + ' deletions' : h('span', {class: 'muted', text: 'none: first draft, or the approved text'})),
      h('td', {}, download(docRoute(q.document) + '/files/' + q.document + '.docx', 'Word', 'btn quiet')))))];
}
function approvalView(data, inDocument = false) {
  return data.queue.map(q => {
    const status = h('p', {class: 'note'});
    const refId = 'ref-' + q.document, noteId = 'comment-' + q.document;
    const reference = h('input', {id: refId, maxlength: '120', placeholder: HINTS.review_approval_ref.placeholder});
    const comment = h('textarea', {id: noteId, rows: 2, maxlength: '2000', placeholder: HINTS.review_approval_comment.placeholder, 'aria-describedby': noteId + '-help'});
    const record = btn('Record approval', () => {
      clearFieldError(reference);
      if (!reference.value.trim()) { setFieldError(reference, 'Enter the eQMS reference, such as DCR-1234.'); return; }
      act(record, async () => {
        await api(docRoute(q.document) + '/approval', send('POST', {reference: reference.value, comment: comment.value}));
        flash = {text: 'Approval recorded. v' + q.version + ' is now the baseline.', tone: 'ok'};
        render(false);
      }, error => say(status, error.message, 'error'));
    }, 'primary');
    const count = Object.values(q.blockers).reduce((n, v) => n + v, 0);
    return section(q.document_title + ' (' + SHORT[q.document] + ')', 'v' + q.version + ' · ' + (STAGE[q.stage] || [q.stage])[0],
      inDocument ? null : steps(q.stage, {version: q.version, readiness: {ready: q.ready, blockers: Array(count)}}, false),
      q.stage === 'ready' ? h('div', {class: 'form', style: 'margin-top:12px'}, h('p', {class: 'muted', text: 'Approval and signatures happen in the eQMS. Record its reference here; this version becomes the baseline that later updates redline against.'}),
        h('div', {class: 'fields'}, h('div', {class: 'field'}, h('label', {for: refId, text: 'eQMS reference (required)'}), reference), h('div', {class: 'field wide'}, h('label', {for: noteId, text: 'Comment'}), comment, h('small', {id: noteId + '-help', text: HINTS.review_approval_comment.help}))),
        h('div', {class: 'actions'}, record), status)
        : q.stage === 'approved' ? note('v' + q.version + ' is the approved baseline.', 'ok')
        : h('p', {class: 'muted', style: 'margin-top:8px'}, 'Clear the review blockers first. ', h('a', {href: inDocument ? at('documents/' + q.document + '/review') : at('review/queue'), text: inDocument ? 'Go to Review' : 'Open the review queue'})),
      q.approvals.length ? h('div', {style: 'margin-top:12px'}, table(['Version', 'eQMS reference', 'Recorded by', 'Date', 'Comment'], q.approvals.map(a => h('tr', {}, h('td', {class: 'num', text: 'v' + a.version}), h('td', {class: 'id', text: a.reference}), h('td', {text: a.approver}), h('td', {class: 'num', text: when(a.approved_at)}), h('td', {text: a.comment || '—'}))))) : null);
  });
}

/* questions */
const Q_STATUS = {open: ['Open', 'needs'], answered: ['Answered', 'primary'], applied: ['Applied', 'ok'], not_applicable: ['Not applicable', '']};
let qFilter = 'open';
async function waitDraftJob(doc) {
  for (let i = 0; i < 120; i++) {
    const state = await api(docRoute(doc) + '/draft');
    if (state.job?.state !== 'running') return state.job;
    await new Promise(resolve => setTimeout(resolve, 1000));
  }
  return {state: 'running'};
}
async function questionsPage() {
  const data = ctx.questions || await api(base() + '/questions');
  ctx.questions = data;
  const shown = flash ? note(flash.text, flash.tone) : null;
  flash = null;
  const status = h('p', {class: 'note'});
  const counts = data.counts || {open: 0, answered: 0, applied: 0, not_applicable: 0, total: 0};
  const projectName = ctx.project.details.name || ctx.pid;
  const draftedDocs = new Set(ctx.project.documents.filter(d => d.draft).map(d => d.type));
  const applyBtn = btn('Apply answers (' + counts.answered + ')', () => act(applyBtn, async () => {
    const answered = data.questions.filter(q => q.status === 'answered');
    const targets = new Set();
    for (const q of answered) {
      if (q.document && draftedDocs.has(q.document)) targets.add(q.document);
      if (!q.document) draftedDocs.forEach(d => targets.add(d));
    }
    if (!targets.size) {
      say(status, 'Generate a draft for the document first so these answers can be applied.', 'warn');
      return;
    }
    let authored = 0, redrafted = 0;
    for (const doc of targets) {
      say(status, 'Applying answers to ' + (SHORT[doc] || doc.toUpperCase()) + '…');
      const res = await api(base() + '/questions/apply', send('POST', {document: doc}));
      authored += res.authored || 0;
      if (res.redraft && res.job?.state === 'running') {
        const done = await waitDraftJob(doc);
        if (done.state === 'failed') throw new Error(done.error || 'Updating ' + SHORT[doc] + ' failed.');
        redrafted++;
      }
    }
    const parts = [];
    if (authored) parts.push('wrote ' + plural(authored, 'human section'));
    if (redrafted) parts.push('updated ' + plural(redrafted, 'document'));
    flash = {text: parts.length ? 'Applied answers: ' + parts.join(' and ') + '.' : 'Answers are already applied.', tone: 'ok'};
    render(false);
  }, error => say(status, error.message, 'error')), 'primary');
  applyBtn.disabled = !counts.answered;
  const title = head('Questions', projectName + ': answer questions raised when evidence is missing or unclear. Saved answers become cited evidence and redraft only their sections.', applyBtn);
  const glossary = glossaryPanel(['ai_question', 'evidence', 'stale']);
  const filters = h('div', {class: 'seg', role: 'group', 'aria-label': 'Filter questions'},
    [['open', 'Open (' + counts.open + ')'], ['answered', 'Answered (' + counts.answered + ')'], ['applied', 'Applied (' + counts.applied + ')'], ['all', 'All (' + counts.total + ')']].map(([key, label]) => {
      const b = h('button', {type: 'button', text: label, 'aria-pressed': String(qFilter === key)});
      b.addEventListener('click', () => { qFilter = key; render(false); });
      return b;
    }));
  const list = data.questions.filter(q => qFilter === 'all' || q.status === qFilter);
  if (!data.questions.length) return [title, glossary, shown, empty('No questions right now', 'When rules find missing inputs or AI sections ask instead of guessing, they appear here. Open a document to check or generate a draft.', link(at('documents/sad'), 'Open a document', 'btn primary'), link(at('overview'), 'Back to overview', 'btn quiet'))];
  if (!list.length) return [title, glossary, shown, status, h('div', {class: 'toolbar'}, filters), empty('No ' + qFilter.replace('_', ' ') + ' questions', 'Switch the filter to see questions in other states.', btn('Show all questions', () => { qFilter = 'all'; render(false); }, 'primary'))];
  const byDoc = new Map();
  for (const q of list) {
    const dKey = q.document || '__project__';
    if (!byDoc.has(dKey)) byDoc.set(dKey, new Map());
    const sKey = q.section || '__general__';
    if (!byDoc.get(dKey).has(sKey)) byDoc.get(dKey).set(sKey, []);
    byDoc.get(dKey).get(sKey).push(q);
  }
  const profile = ctx.session.profile.documents;
  const groups = [...byDoc.entries()].map(([dKey, secMap]) => {
    const docLabel = dKey === '__project__' ? projectName + ' · Project-wide' : projectName + ' · ' + (profile[dKey]?.title || dKey) + ' (' + (SHORT[dKey] || dKey.toUpperCase()) + ')';
    const blocks = [...secMap.entries()].map(([sKey, items]) => h('div', {class: 'q-group'},
      sKey !== '__general__' ? h('h3', {class: 'q-sec-title', text: 'Section: ' + sKey}) : null,
      h('div', {class: 'q-cards'}, items.map(q => questionCard(q)))));
    return section(docLabel, plural([...secMap.values()].flat().length, 'question'), ...blocks);
  });
  return [title, glossary, shown, status, h('div', {class: 'toolbar'}, filters), ...groups];
}
function questionCard(q) {
  const cardStatus = h('p', {class: 'note'});
  const [stLabel, stTone] = Q_STATUS[q.status] || [q.status, ''];
  const badgeText = q.status === 'applied' && q.applied_version ? stLabel + ' in v' + q.applied_version : stLabel;
  const saveAnswer = (body, button) => act(button, async () => {
    await api(base() + '/questions/' + q.id, send('POST', body));
    flash = {text: body.not_applicable ? 'Marked question #' + q.id + ' not applicable.' : 'Answer saved as ANS-' + q.id + '.', tone: 'ok'};
    render(false);
  }, error => say(cardStatus, error.message, 'error'));
  const naBtn = btn('Not applicable', e => saveAnswer({not_applicable: true}, e.currentTarget), 'quiet');
  let controls;
  if (q.options && q.options.length) {
    controls = h('div', {class: 'q-opts'},
      ...q.options.map(opt => btn(opt, e => saveAnswer({answer: opt}, e.currentTarget), q.answer === opt ? 'primary' : '')),
      naBtn);
  } else {
    const id = 'q-ans-' + q.id;
    const area = h('textarea', {id, maxlength: '4000', placeholder: HINTS.question_answer.placeholder});
    area.value = q.answer || '';
    const save = btn('Save answer', e => {
      clearFieldError(area);
      if (!area.value.trim()) { setFieldError(area, 'Enter an answer, such as The limit is 999 mL/h, from PRD section 4.2.'); return; }
      saveAnswer({answer: area.value}, e.currentTarget);
    }, 'primary');
    controls = h('div', {class: 'form'},
      h('div', {class: 'field'}, h('label', {for: id, text: 'Answer'}), area),
      h('div', {class: 'actions'}, save, naBtn));
  }
  return h('article', {class: 'q-card ' + (q.status === 'open' ? 'open' : '')},
    h('div', {class: 'q-card-head'},
      h('p', {class: 'q-card-text', text: q.text}),
      h('div', {class: 'q-meta'},
        h('span', {class: 'badge ' + (q.origin === 'ai' ? 'ai' : ''), text: q.origin === 'ai' ? 'AI question' : (q.rule || 'Rule')}),
        h('span', {class: 'badge ' + stTone, text: badgeText}))),
    h('p', {class: 'help', text: 'Why asked: ' + q.why}),
    q.about && q.about.length ? h('div', {class: 'sources'}, 'Evidence', q.about.map(id => h('span', {class: 'id', text: id}))) : null,
    q.answered_by ? h('p', {class: 'help', text: (q.status === 'not_applicable' ? 'Marked not applicable' : 'Answered as ANS-' + q.id) + ' by ' + q.answered_by + ' · ' + when(q.answered_at)}) : null,
    controls, cardStatus);
}

/* changes timeline */
const EVENT_BADGE = {
  draft: ['Draft', 'primary'], answers_applied: ['Answers', 'primary'], findings_decided: ['Review', 'primary'],
  redline: ['Redline', 'ai'], reviewed_upload: ['Reviewed upload', 'warn'], finalized: ['Finalized', 'ok'],
  azure_fetch: ['Azure DevOps', ''], github_fetch: ['GitHub', ''], approved: ['Approved', 'ok']
};
async function changesPage() {
  const {events} = await api(base() + '/changes');
  const projectName = ctx.project.details.name || ctx.pid;
  const title = head('Changes', projectName + ': every import, draft update, answer applied, review decision and approval in chronological order. Select Show changes on a draft to inspect what changed.');
  const glossary = glossaryPanel(['stale', 'redline', 'evidence']);
  if (!events.length) return [title, glossary, empty('No changes recorded yet', 'Fetch requirements, upload files or generate a draft to start the project timeline.', link(at('azure'), 'Connect Azure DevOps', 'btn primary'), link(at('documents/sad/inputs'), 'Add document inputs'))];
  const byDay = new Map();
  for (const ev of events) {
    const day = ev.at ? shortDate(ev.at) : 'Unknown date';
    if (!byDay.has(day)) byDay.set(day, []);
    byDay.get(day).push(ev);
  }
  const groups = [...byDay.entries()].map(([day, list]) => section(day, plural(list.length, 'event'),
    h('ul', {class: 'timeline'}, list.map(ev => timelineRow(ev)))));
  return [title, glossary, ...groups];
}
function timelineRow(ev) {
  const [label, tone] = EVENT_BADGE[ev.kind] || [ev.kind.replaceAll('_', ' '), ''];
  const slot = h('div', {class: 'tl-detail', hidden: true});
  let loaded = false;
  const openBtn = ev.kind === 'draft' && ev.document && ev.version ? btn('Show changes', () => act(openBtn, async () => {
    if (!slot.hidden) { slot.hidden = true; openBtn.textContent = 'Show changes'; return; }
    slot.hidden = false;
    openBtn.textContent = 'Hide changes';
    if (loaded) return;
    slot.replaceChildren(h('p', {class: 'muted', text: 'Loading version redline…'}));
    const data = await api(docRoute(ev.document) + '/redline/' + ev.version);
    loaded = true;
    const reasonEntries = Object.entries(data.reasons || {});
    const reasonBlock = reasonEntries.length ? h('div', {class: 'tl-reasons'},
      h('h3', {text: 'Why sections changed'}),
      h('ul', {class: 'rows'}, reasonEntries.map(([secId, items]) => h('li', {},
        h('strong', {text: data.section_titles?.[secId] || secId}),
        h('span', {class: 'muted', text: items.join(' · ')}))))) : null;
    slot.replaceChildren(...[reasonBlock, redlineSection(ev.document, data)].filter(Boolean));
  }, error => slot.replaceChildren(note(error.message, 'error'))), 'quiet') : null;
  const timeText = ev.at ? new Date(ev.at).toLocaleTimeString([], {hour: '2-digit', minute: '2-digit'}) : '';
  return h('li', {class: 'tl-item'},
    h('div', {class: 'tl-head'},
      h('div', {class: 'tl-main'},
        h('span', {class: 'badge ' + tone, text: label}),
        ev.document ? h('span', {class: 'badge', title: docTitle(ev.document)}, docCode(ev.document)) : null,
        h('span', {class: 'tl-summary', text: ev.summary})),
      h('div', {class: 'actions'},
        h('span', {class: 'muted', text: ev.actor + (timeText ? ' · ' + timeText : '')}),
        openBtn)),
    slot);
}

/* sources */
async function sourcesPage() {
  const profile = ctx.session.profile;
  const docs = DOCS.filter(d => profile.documents[d]);
  const states = await Promise.all(docs.map(d => api(docRoute(d) + '/inputs')));
  const shown = flash ? note(flash.text, flash.tone) : null;
  flash = null;
  const status = h('p', {class: 'note'});
  const title = head('Sources', 'Every file this project reads, by document. Files are read on this computer, and secrets found in them are redacted before anything is stored.');
  if (!states.some(x => x.uploads.length)) return [title, empty('No files yet', 'Add requirements, designs, test results or code on a document\'s Inputs step.', link(at('documents/sad/inputs'), 'Add inputs', 'btn primary'))];
  const rows = docs.flatMap((d, i) => states[i].uploads.length ? [
    h('tr', {class: 'group'}, h('th', {colspan: '5', scope: 'colgroup'}, h('a', {href: at('documents/' + d + '/inputs'), text: profile.documents[d].title + ' (' + SHORT[d] + ')'}))),
    ...states[i].uploads.map(file => h('tr', {},
      h('td', {class: 'file-name', text: file.filename}),
      h('td', {text: profile.inputs[file.role]?.label || file.role}),
      h('td', {}, file.redactions ? h('span', {class: 's-warn', text: plural(file.redactions, 'secret') + ' redacted'}) : h('span', {class: 'muted', text: 'None found'})),
      h('td', {class: 'num', text: when(file.uploaded_at)}),
      h('td', {}, btn('Remove', event => act(event.currentTarget, async () => {
        await api(docRoute(d) + '/uploads/' + file.id, {method: 'DELETE'});
        flash = {text: 'Removed ' + file.filename + '.', tone: 'ok'};
        render(false);
      }, error => say(status, error.message, 'error')), 'quiet danger'))))] : []);
  return [title, shown, status, h('section', {class: 'section'}, h('div', {class: 'table-wrap'}, h('table', {class: 'files'},
    h('thead', {}, h('tr', {}, ['File', 'Input', 'Secrets', 'Uploaded', ''].map(t => h('th', {scope: 'col', text: t})))), h('tbody', {}, rows))))];
}

/* github */
const SLOT = {
  copilot: {title: 'Copilot token', meta: 'AI review', placeholder: HINTS.github_copilot_token.placeholder, help: HINTS.github_copilot_token.help},
  repositories: {title: 'Repository token', meta: 'code knowledge base', placeholder: HINTS.github_repo_token.placeholder, help: HINTS.github_repo_token.help}};
const TOKEN_TYPE = {fine_grained: 'Fine-grained', classic: 'Classic', oauth: 'OAuth', app_user: 'GitHub App', unknown: 'Unknown type'};
const ACTIVITY = {saved: 'saved', tested: 'tested', checked_copilot: 'checked with Copilot', removed: 'removed', fetched: 'read a repository', sso: 'needed SSO authorization'};
let replacing = null;
async function githubPage() {
  const [data, {repos}] = await Promise.all([api(base() + '/settings'), api(base() + '/github/repos')]);
  const shown = flash ? note(flash.text, flash.tone) : null;
  flash = null;
  const rows = Object.fromEntries(data.github.map(r => [r.slot, r]));
  return [head('GitHub', 'Connect GitHub (read-only) for AI review with Copilot and for reading source code repositories. Save a token below, then select Test.'), shown,
    data.encryption_configured ? null : note('Saving a token needs APP_ENCRYPTION_KEY in .env. Stop the workspace, run uv run dhf setup, then start it again.', 'warn'),
    h('div', {class: 'cols even'}, h('div', {}, tokenCard('copilot', rows)), h('div', {}, tokenCard('repositories', rows))),
    repoSection(repos, rows),
    section('Token activity', 'never the token itself', data.github_audit.length ? h('ul', {class: 'rows'}, data.github_audit.map(e => h('li', {},
      h('span', {text: SLOT[e.slot].title + ' ' + (e.action.startsWith('fetched:') ? 'read ' + e.action.slice(8) : (ACTIVITY[e.action] || e.action)) + ' · ' + e.actor}), h('span', {class: 'num muted', text: when(e.at)}))))
      : h('p', {class: 'muted', text: 'No activity yet.'}))];
}
/* repositories: the knowledge base */
const SKIP = {skip_dir: 'in vendored or build folders', not_included: 'outside the chosen folders', not_source: 'not source code or docs',
  too_large: 'too large', binary: 'binary', max_files: 'past the file cap'};
const repoPath = repo => repo.split('/').map(encodeURIComponent).join('/');
function repoSection(repos, rows) {
  const status = h('p', {class: 'note'});
  const ready = Boolean(rows.repositories);
  const name = h('input', {id: 'repo-name', placeholder: HINTS.repo_name.placeholder, autocomplete: 'off', spellcheck: 'false', required: true, 'aria-describedby': 'repo-name-help'});
  const branch = h('input', {id: 'repo-branch', placeholder: HINTS.repo_branch.placeholder, autocomplete: 'off', spellcheck: 'false', 'aria-describedby': 'repo-branch-help'});
  const paths = h('input', {id: 'repo-paths', placeholder: HINTS.repo_paths.placeholder, autocomplete: 'off', spellcheck: 'false', 'aria-describedby': 'repo-paths-help'});
  const add = h('button', {class: 'btn primary', type: 'submit', text: 'Add repository', disabled: !ready});
  const form = h('form', {class: 'repo-form', novalidate: true, onsubmit: event => {
    event.preventDefault();
    clearFormErrors(form);
    say(status, '');
    if (!name.value.trim()) { setFieldError(name, 'Enter a repository as owner/name, such as kestrel-dev/pump.'); return; }
    act(add, async () => {
      await api(base() + '/github/repos', send('POST', {repo: name.value, branch: branch.value, paths: paths.value.split(',').map(p => p.trim()).filter(Boolean)}));
      flash = {text: 'Repository added. Select Read now to bring its code into the evidence.', tone: 'ok'};
      render(false);
    }, error => { say(status, error.message, 'error'); name.focus(); });
  }},
  h('div', {class: 'field'}, h('label', {for: 'repo-name', text: 'Repository (required)'}), name, h('small', {id: 'repo-name-help', text: HINTS.repo_name.help})),
  h('div', {class: 'field'}, h('label', {for: 'repo-branch', text: 'Branch'}), branch, h('small', {id: 'repo-branch-help', text: HINTS.repo_branch.help})),
  h('div', {class: 'field'}, h('label', {for: 'repo-paths', text: 'Only these folders'}), paths, h('small', {id: 'repo-paths-help', text: HINTS.repo_paths.help})),
  add);
  return section('Repositories', 'read at one pinned commit',
    h('p', {class: 'lead', text: 'Code, docs, commits and merged pull requests become cited evidence. Code links to a requirement only where a person wrote its ID: a comment such as "Implements: SRS-012", AB#<work item> in a commit or merged pull request, or a GitHub link on the Azure DevOps item.'}),
    ready ? null : note('Save the repository token above first.', 'warn'),
    repos.length ? h('ul', {class: 'repos'}, repos.map(r => repoRow(r, status))) : null,
    form, status);
}
function repoRow(r, status) {
  const rep = r.report, read = r.fetched;
  const label = read ? 'Read again' : 'Read now';
  const fetch = h('button', {class: 'btn' + (read ? '' : ' primary'), type: 'button', text: label});
  fetch.addEventListener('click', () => act(fetch, async () => {
    fetch.textContent = 'Reading…';
    say(status, 'Reading ' + r.repo + ' from GitHub. Large repositories take a minute.');
    const done = await api(base() + '/github/repos/' + repoPath(r.repo) + '/fetch', send('POST'));
    flash = {text: done.repo + ': ' + plural(done.report.files_read, 'file') + ' read, ' + plural(done.links, 'link') + ' to requirements.', tone: 'ok'};
    render(false);
  }, error => {
    fetch.textContent = label;
    say(status, error.message, 'error');
    if (web(error.url)) status.append(' ', h('a', {href: error.url, target: '_blank', rel: 'noopener', text: 'Authorize in GitHub'}));
  }));
  const remove = btn('Remove', event => act(event.currentTarget, async () => {
    if (!window.confirm('Remove ' + r.repo + ' and its evidence from this project? Nothing changes in GitHub.')) return;
    await api(base() + '/github/repos/' + repoPath(r.repo), {method: 'DELETE'});
    flash = {text: r.repo + ' removed from this project.', tone: 'ok'};
    render(false);
  }, error => say(status, error.message, 'error')), 'quiet');
  const skipped = rep ? Object.entries(rep.skipped || {}).map(([k, n]) => n.toLocaleString() + ' ' + (SKIP[k] || k)).join(', ') : '';
  const where = [r.branch ? 'branch ' + r.branch : 'default branch', r.paths.length ? r.paths.join(', ') : 'whole repository'].join(' · ');
  return h('li', {class: 'repo'},
    h('div', {class: 'repo-head'},
      h('div', {}, h('b', {class: 'mono', text: r.repo}),
        h('small', {text: read ? read.branch + ' at ' + r.sha.slice(0, 7) + ' · read ' + when(read.at) + ' · ' + where : 'Not read yet · ' + where})),
      h('div', {class: 'actions'}, fetch, remove)),
    rep ? h('dl', {class: 'kv'},
      h('dt', {text: 'Read'}), h('dd', {text: plural(rep.code_files, 'source file') + ', ' + plural(rep.docs, 'doc section') + ', ' + plural(rep.commits, 'commit') + ' since ' + rep.since + ', ' + plural(rep.pulls, 'pull request')}),
      h('dt', {text: 'Linked'}), h('dd', {}, h('b', {text: plural(r.links, 'link')}), ' to requirements, from ' + plural(r.linked_files, 'file') + ' · ' + plural(rep.code_changes, 'commit or PR', 'commits or PRs') + ' name an ID'),
      skipped ? [h('dt', {text: 'Skipped'}), h('dd', {text: skipped})] : null,
      rep.redactions ? [h('dt', {text: 'Secrets removed'}), h('dd', {text: rep.redactions.toLocaleString() + ' before storing'})] : null,
      rep.rate_remaining !== null && rep.rate_remaining !== undefined ? [h('dt', {text: 'GitHub rate limit'}), h('dd', {text: rep.rate_remaining.toLocaleString() + ' requests left this hour'})] : null) : null,
    rep ? rep.caps.map(c => note(c, 'warn')) : null,
    r.unknown_total ? h('details', {}, h('summary', {text: plural(r.unknown_total, 'ID') + ' in code or history name no requirement in this project'}),
      h('ul', {class: 'rows'}, r.unknown.map(u => h('li', {}, h('span', {class: 'id', text: u.token}), h('small', {class: 'muted', text: u.where}))))) : null,
    r.not_merged?.length ? h('details', {}, h('summary', {text: plural(r.not_merged.length, 'pull request reference') + ' not merged yet: linked once merged'}),
      h('ul', {class: 'rows'}, r.not_merged.map(n => h('li', {}, h('span', {}, web(n.url) ? h('a', {href: n.url, target: '_blank', rel: 'noopener', text: 'PR #' + n.pr}) : 'PR #' + n.pr, ' names ', h('span', {class: 'id', text: n.requirement})), h('small', {class: 'muted', text: n.state}))))) : null);
}
function checkRow(state, title, ...detail) {
  const word = {ok: 'passed', no: 'failed', na: 'not checked yet'}[state];
  return h('li', {}, h('span', {class: 'ic ' + state, 'aria-hidden': 'true'}, icon(state === 'ok' ? CHECK : state === 'no' ? ICON.x : ICON.dash, 12)),
    h('span', {}, h('b', {}, title, h('span', {class: 'sr-only', text: ': ' + word})), h('small', {}, detail)));
}
function tokenCard(slot, rows) {
  const info = SLOT[slot], row = rows[slot];
  const status = h('p', {class: 'note'});
  const fail = error => {
    say(status, error.message, 'error');
    if (web(error.url)) status.append(' ', h('a', {href: error.url, target: '_blank', rel: 'noopener', text: 'Authorize in GitHub'}));
  };
  if (!row || replacing === slot) return section(info.title, info.meta, tokenForm(slot, rows, status), status);
  const c = row.checked || {}, cp = c.copilot, days = daysLeft(row.expiry);
  const run = (path, text) => event => act(event.currentTarget, async () => {
    await api(base() + '/github/' + slot + path, send('POST'));
    flash = {text, tone: 'ok'};
    render(false);
  }, fail);
  const checks = [
    c.ok ? checkRow('ok', 'Token works', 'Signed in to GitHub as @' + c.login + ' · ' + when(c.at)) : checkRow('na', 'Token works', 'Select Test to check it.'),
    // GET /user cannot show SSO: a repository read can, and records it on the repository token.
    c.sso === 'ok' ? checkRow('ok', 'SSO', 'A repository read with this token worked.')
      : c.sso === 'required' ? checkRow('no', 'SSO', 'The organization requires SSO for this token. Authorize it in GitHub, then read again.')
      : checkRow('na', 'SSO', 'Checked when a repository is first read.')];
  if (slot === 'copilot') checks.push(
    cp ? checkRow('ok', 'GitHub Copilot', 'Copilot accepted this token' + (cp.login ? ' as @' + cp.login : '') + ' · ' + when(cp.at)) : checkRow('na', 'GitHub Copilot', 'Select Check Copilot.'));
  const allowance = slot !== 'copilot' ? null : !cp ? h('p', {class: 'muted', text: 'Select Check Copilot to see this month\'s Copilot requests.'})
    : !cp.allowance ? h('p', {class: 'muted', text: 'GitHub did not report an allowance. Select Check Copilot to try again.'})
    : h('div', {class: 'quota'}, h('h3', {text: 'Copilot requests this month'}), h('p', {class: 'help', text: 'GitHub\'s own count for this account, read ' + when(cp.at) + '.'}),
      table(['Kind', 'Used', 'Included', 'Left', 'Resets'], Object.entries(cp.allowance).filter(([, q]) => q.included !== 0 || q.used || q.unlimited).map(([k, q]) => h('tr', {},
        h('td', {text: QUOTA[k] || k.replaceAll('_', ' ')}), h('td', {class: 'num', text: q.used.toLocaleString()}),
        h('td', {class: 'num', text: q.unlimited ? 'Unlimited' : q.included.toLocaleString()}),
        h('td', {class: 'num', text: q.unlimited ? '—' : Math.max(0, q.included - q.used).toLocaleString()}),
        h('td', {class: 'num', text: q.reset ? shortDate(q.reset) : '—'})))));
  const remove = btn('Remove', event => act(event.currentTarget, async () => {
    await api(base() + '/github/' + slot, {method: 'DELETE'});
    flash = {text: info.title + ' removed.', tone: 'ok'};
    render(false);
  }, fail), 'quiet danger');
  return section(info.title, info.meta,
    h('div', {class: 'token'}, h('span', {class: 'mono token-mask', text: row.mask || 'No token'}),
      row.token_type ? h('span', {class: 'badge', text: TOKEN_TYPE[row.token_type]}) : null, c.ok ? h('span', {class: 'badge ok', text: 'Works'}) : null),
    days !== null && days <= 7 ? note(expiryText(days) + ' (' + shortDate(row.expiry) + '). ' + (days < 0 ? 'Replace this token.' : 'Create a new token in GitHub and replace this one before then.'), days < 0 ? 'error' : 'needs') : null,
    h('dl', {class: 'kv'}, h('dt', {text: 'Account'}), h('dd', {text: c.login ? '@' + c.login : 'Not tested yet'}),
      row.same_as_copilot ? [h('dt', {text: 'Token'}), h('dd', {text: 'Uses the Copilot token'})] : null,
      h('dt', {text: 'Saved'}), h('dd', {text: when(row.saved_at)}),
      h('dt', {text: 'Expiry'}), h('dd', {text: row.expiry ? shortDate(row.expiry) : 'Not set'}),
      row.api_url !== 'https://api.github.com' ? [h('dt', {text: 'API'}), h('dd', {class: 'mono', text: row.api_url})] : null),
    h('ul', {class: 'checks'}, checks), allowance,
    h('div', {class: 'actions'}, btn('Test', run('/test', info.title + ' works.')),
      slot === 'copilot' ? btn('Check Copilot', run('/check', 'Checked with GitHub Copilot.')) : null,
      btn(row.same_as_copilot ? 'Use its own token' : 'Replace token', () => { replacing = slot; render(false); }), remove), status);
}
function tokenForm(slot, rows, status) {
  const info = SLOT[slot], id = 'token-' + slot;
  const token = h('input', {id, type: 'password', autocomplete: 'off', spellcheck: 'false', placeholder: info.placeholder, 'aria-describedby': id + '-help'});
  const show = h('button', {class: 'btn', type: 'button', text: 'Show', 'aria-pressed': 'false', 'aria-controls': id});
  show.addEventListener('click', () => {
    const on = token.type === 'password';
    token.type = on ? 'text' : 'password';
    show.textContent = on ? 'Hide' : 'Show';
    show.setAttribute('aria-pressed', String(on));
  });
  const expiry = h('input', {id: id + '-expiry', type: 'date', 'aria-describedby': id + '-expiry-help'});
  const apiUrl = h('input', {id: id + '-api', value: rows[slot]?.api_url || 'https://api.github.com', placeholder: HINTS.github_api_url.placeholder, spellcheck: 'false', 'aria-describedby': id + '-api-help'});
  const reuse = slot === 'repositories' ? h('input', {type: 'checkbox', id: 'reuse-copilot', disabled: !rows.copilot}) : null;
  const fields = h('div', {class: 'stack'},
    h('div', {class: 'field'}, h('label', {for: id, text: info.title + ' (required)'}), h('div', {class: 'pat'}, token, show), h('small', {id: id + '-help', text: info.help})),
    h('div', {class: 'field'}, h('label', {for: id + '-expiry', text: 'Expiry date'}), expiry, h('small', {id: id + '-expiry-help', text: HINTS.github_expiry.help})));
  reuse?.addEventListener('change', () => { fields.hidden = reuse.checked; });
  const save = btn('Save token', () => {
    clearFieldError(token);
    if (!reuse?.checked && !token.value.trim()) { setFieldError(token, 'Paste a GitHub token, such as ' + info.placeholder); return; }
    act(save, async () => {
      const body = reuse?.checked ? {same_as_copilot: true, api_url: apiUrl.value} : {token: token.value, api_url: apiUrl.value, expiry: expiry.value ? new Date(expiry.value + 'T23:59:59').toISOString() : null};
      await api(base() + '/github/' + slot, send('POST', body));
      token.value = '';
      replacing = null;
      flash = {text: info.title + ' saved. Select Test to check it.', tone: 'ok'};
      render(false);
    }, error => { say(status, error.message, 'error'); token.focus(); });
  }, 'primary');
  return h('div', {class: 'form'},
    reuse ? h('label', {class: 'check'}, reuse, rows.copilot ? ' Use the Copilot token for repositories too' : ' Use the Copilot token for repositories too (save it first)') : null,
    fields,
    h('details', {}, h('summary', {text: 'Advanced (GitHub Enterprise Server)'}), h('div', {class: 'field'}, h('label', {for: id + '-api', text: 'API URL'}), apiUrl, h('small', {id: id + '-api-help', text: HINTS.github_api_url.help}))),
    h('div', {class: 'actions'}, save, replacing === slot ? btn('Cancel', () => { replacing = null; render(false); }, 'quiet') : null));
}

/* settings */
async function settingsPage(tab) {
  if (!['ai', 'project'].includes(tab)) tab = 'project';
  const data = await api(base() + '/settings');
  const tabs = h('nav', {class: 'tabs', 'aria-label': 'Settings'}, [['project', 'Project'], ['ai', 'AI review']].map(([key, label]) => h('a', {href: at('settings/' + key), text: label, 'aria-current': key === tab ? 'page' : null})));
  if (tab === 'project') {
    const d = ctx.project.details;
    const shown = flash ? note(flash.text, flash.tone) : null;
    flash = null;
    const archive = btn(d.archived ? 'Restore project' : 'Archive project', event => act(event.currentTarget, async () => {
      await api(base() + '/archive', send('POST', {archived: !d.archived}));
      location.hash = '#/projects';
    }), d.archived ? '' : 'danger');
    return [head('Settings', 'Update this project\'s name, release and reference details, or archive it when finished.'), tabs, shown,
      section('Project details', null, projectForm(d)),
      section(d.archived ? 'Restore' : 'Archive', null, h('p', {class: 'lead', text: 'Archiving hides the project from the switcher. Its evidence, drafts and approvals stay on this computer, and All projects can restore it.'}), d.release ? archive : h('p', {class: 'muted', text: 'Save the project details first.'}))];
  }
  if (tab === 'ai') {
    const ai = data.ai, id = ai.identity;
    const status = h('p', {class: 'note'});
    const shown = flash ? note(flash.text, flash.tone) : null;
    flash = null;
    const choice = (value, title, detail) => {
      const button = h('button', {type: 'button', 'aria-pressed': String(ai.provider === value)}, h('b', {text: title}), h('small', {text: detail}));
      button.addEventListener('click', () => ai.provider === value || act(button, async () => {
        await api(base() + '/ai', send('POST', {provider: value}));
        flash = {text: 'This project now reviews with ' + AI_NAME[value] + '.', tone: 'ok'};
        render(false);
      }, error => {
        say(status, error.message, 'error');
        if (error.action === 'Open GitHub') status.append(' ', h('a', {href: at('github'), text: 'Open GitHub'}));
      }));
      return button;
    };
    const who = {github_sign_in: 'your GitHub sign-in', project_token: 'the project Copilot token', environment: 'the token in .env'}[id.kind];
    const cp = data.github.find(g => g.slot === 'copilot'), checked = cp?.checked.copilot;
    const main = allowanceMain(checked?.allowance);
    const copilot = ai.provider === 'copilot';
    return [head('Settings', 'Choose GitHub Copilot or offline rules for this project, and which Copilot model reviews the documents.'), tabs, shown,
      h('div', {class: 'cols'},
        h('div', {}, section('AI review', ai.source === 'project' ? 'this project' : 'default',
          h('div', {class: 'seg big', role: 'group', 'aria-label': 'AI provider'}, choice('copilot', 'GitHub Copilot', 'Reviews the document against the evidence and proposes exact edits.'), choice('mock', 'Offline rules', 'No AI. Rule checks only.')),
          status,
          h('dl', {class: 'kv', style: 'margin-top:16px'},
            h('dt', {text: 'Signed in as'}), h('dd', {}, !copilot ? 'No account: nothing leaves this computer.' : who ? [id.login ? '@' + id.login + ' with ' : 'With ', who, ' ', h('span', {class: 'mono', text: id.mask})] : ['No Copilot identity yet. ', h('a', {href: at('github'), text: 'Add a Copilot token'})]),
            copilot ? [h('dt', {}, h('label', {for: 'ai-model', text: 'Model'})), h('dd', {}, modelPicker(ai.model, status))] : null,
            copilot ? [h('dt', {text: 'GitHub allowance'}), h('dd', {}, main ? allowanceText(main) : ['Not read yet. ', h('a', {href: at('github'), text: 'Check Copilot on the GitHub page'})])] : null))),
        h('div', {}, section('Guardrails', 'always on', h('ul', {class: 'rows'},
          h('li', {text: 'Every AI call goes through the response cache and the claim validator.'}),
          h('li', {text: 'Numbers, IDs and coverage come from code. The AI only writes prose around them.'}),
          h('li', {text: 'Offline rules run only the rule checks (missing sections, unreferenced requirements, unknown IDs, placeholders); no AI edits.'})))))];
  }
}

// The Copilot models this account's plan offers, read when the AI tab opens; the choice is saved per project.
function modelPicker(current, status) {
  const label = id => id.startsWith('fusion:') ? 'Auto · ' + id.slice(7)[0].toUpperCase() + id.slice(8) : id;
  const select = h('select', {id: 'ai-model', disabled: true}, h('option', {value: current, text: label(current) + ' (loading the list…)'}));
  select.addEventListener('change', () => act(select, async () => {
    await api(base() + '/ai', send('POST', {provider: 'copilot', model: select.value}));
    say(status, 'AI review now uses ' + select.selectedOptions[0].textContent + '.', 'ok');
  }, error => say(status, error.message, 'error')));
  api(base() + '/ai/models').then(({models}) => {
    const known = models.some(m => m.id === current);
    select.replaceChildren(
      ...(known ? [] : [h('option', {value: current, text: label(current)})]),
      ...models.map(m => h('option', {value: m.id, text: m.name + (m.enabled ? '' : ' (not in your plan)'), disabled: !m.enabled, title: m.note || null})));
    select.value = current;
    select.disabled = false;
  }, error => {
    select.firstChild.textContent = label(current);
    say(status, 'Could not list Copilot models: ' + error.message, 'error');
  });
  return select;
}

/* azure devops */
async function azurePage() {
  const data = await api(base() + '/settings');
  const connection = data.connections.find(c => c.document_type === null);
  const overrides = data.connections.filter(c => c.document_type);
  const shown = flash ? note(flash.text, flash.tone) : null;
  flash = null;
  return [head('Azure DevOps', 'Connect Azure DevOps (read-only) to import requirements, tests and results. Save your connection details, test access and fetch requirements.'), glossaryPanel(['pat', 'wiql', 'evidence']), shown,
    data.encryption_configured ? null : note('Saving a PAT needs APP_ENCRYPTION_KEY in .env. Stop the workspace, run uv run dhf setup, then start it again.', 'warn'),
    h('div', {class: 'cols'},
      section('Azure DevOps connection', 'read-only', connectionForm(null, connection, () => render(false))),
      h('div', {},
        section('Document connections', null, overrides.length ? h('ul', {class: 'rows'}, overrides.map(c => h('li', {}, h('a', {href: at('documents/') + c.document_type, title: docTitle(c.document_type)}, docTitle(c.document_type) + ' (' + SHORT[c.document_type] + ')'), h('span', {class: 'muted', text: c.org_url.replace(/^https:\/\//, '') + ' · ' + c.project_name})))) : h('p', {class: 'muted', text: 'None. A document page can switch to its own connection.'})),
        section('Token activity', 'never the token itself', data.audit.length ? h('ul', {class: 'rows'}, data.audit.map(e => h('li', {}, h('span', {text: e.action.replaceAll('_', ' ') + ' · ' + e.actor}), h('span', {class: 'num muted', text: when(e.at)})))) : h('p', {class: 'muted', text: 'No activity yet.'}))))];
}

/* start */
function setTheme(theme) {
  document.documentElement.dataset.theme = theme;
  const label = theme === 'dark' ? 'Light appearance' : 'Dark appearance';
  $('theme').replaceChildren(icon(theme === 'dark' ? ICON.sun : ICON.moon, 16));
  $('theme').setAttribute('aria-label', label); $('theme').title = label;
  try { localStorage.setItem('dhf-theme', theme); } catch {}
}
async function start() {
  let theme = 'light';
  try { theme = localStorage.getItem('dhf-theme') === 'dark' ? 'dark' : 'light'; } catch {}
  setTheme(theme);
  const grant = new URLSearchParams(location.hash.slice(1)).get('access');
  let refused = null;
  if (grant) {
    history.replaceState(null, '', location.pathname + '#/projects');
    try { await api('/api/session', {method: 'POST', headers: {Authorization: 'Bearer ' + grant}}); }
    catch (error) { if (error.status !== 401) throw error; refused = error; }
  }
  // A used link is harmless while this browser still has a session; say why only if it has none.
  try { ctx.session = await api('/api/session'); }
  catch (error) { throw refused || error; }
  $('who').textContent = ctx.session.actor;
  if (ctx.session.github) {
    const out = h('button', {type: 'button', class: 'btn quiet', text: 'Sign out'});
    out.addEventListener('click', async () => { await api('/api/session', {method: 'DELETE'}); location.reload(); });
    $('who').after(out);
  }
  await loadProjects();
  let saved = null;
  try { saved = localStorage.getItem('dhf-project'); } catch {}
  choose(ctx.projects.some(p => p.id === saved) ? saved : ctx.session.project_id);
  document.addEventListener('click', event => {
    if ($('picker').open && !$('picker').contains(event.target)) $('picker').open = false;
    if ($('q-pop').open && !$('q-pop').contains(event.target)) $('q-pop').open = false;
  });
  $('theme').addEventListener('click', () => setTheme(document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark'));
  $('menu').addEventListener('click', () => { const open = $('rail').classList.toggle('open'); $('menu').setAttribute('aria-expanded', String(open)); });
  document.addEventListener('keydown', event => {
    if (event.key !== 'Escape') return;
    if ($('picker').open) { $('picker').open = false; $('picker-label').focus(); }
    else if ($('q-pop').open) { $('q-pop').open = false; $('q-btn').focus(); }
    else if ($('rail').classList.contains('open')) { $('rail').classList.remove('open'); $('menu').setAttribute('aria-expanded', 'false'); $('menu').focus(); }
  });
  window.addEventListener('hashchange', () => { if (!location.hash.includes('access=')) render(); });
  $('startup').hidden = true; $('app').hidden = false;
  if (!location.hash.startsWith('#/')) history.replaceState(null, '', '#/projects');
  render(false);
}
// A link pasted into an open tab changes only the #fragment, which does not reload the page.
// Reload so start() signs in with it, also when the page is showing a sign-in message.
window.addEventListener('hashchange', () => { if (location.hash.includes('access=')) location.reload(); });
// The server says which case applies; no status means the workspace is not running at all.
start().catch(error => {
  $('startup-text').textContent = error.status ? error.message : 'The workspace is not running. Start it with: uv run dhf serve --project-id my-project';
  if (error.github) $('startup-text').after(h('a', {class: 'btn', href: '/api/github/login', text: 'Sign in with GitHub'}));
});
})();
