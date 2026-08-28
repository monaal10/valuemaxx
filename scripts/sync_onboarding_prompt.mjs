// The console's agent prompt and docs/onboarding/PROMPTS.md must say the same
// thing. They drifted once already, so Prompt 1 is GENERATED from the console's
// source rather than hand-maintained beside it.
//
//   node scripts/sync_onboarding_prompt.mjs           # rewrite the doc
//   node scripts/sync_onboarding_prompt.mjs --check   # fail if it is stale
import { readFileSync, writeFileSync } from 'node:fs';

const SRC = 'web/console/src/lib/integration.ts';
const DOC = 'docs/onboarding/PROMPTS.md';
const START = '## Prompt 1 — Full guided integration (recommended)';
const END = '## Prompt 2 —';

const src = readFileSync(SRC, 'utf8');
let body = src.slice(src.indexOf('return `', src.indexOf('export function agentPrompt')));
body = body.slice(0, body.lastIndexOf('`;') + 2);
const prompt = new Function('gateway', 'key', body)('<GATEWAY>', '<KEY>');

const section = `${START}

Paste this whole message to your coding agent. It is the same text the console
hands you, with the two placeholders left for you to fill in.

\`\`\`text
${prompt.trim()}
\`\`\`

---

`;

const doc = readFileSync(DOC, 'utf8');
const next = doc.slice(0, doc.indexOf(START)) + section + doc.slice(doc.indexOf(END));

if (process.argv.includes('--check')) {
  if (next !== doc) {
    console.error(`${DOC} is stale — run: node scripts/sync_onboarding_prompt.mjs`);
    process.exit(1);
  }
  console.log('onboarding prompt is in sync');
} else {
  writeFileSync(DOC, next);
  console.log(`synced Prompt 1 (${prompt.trim().split('\n').length} lines) into ${DOC}`);
}
