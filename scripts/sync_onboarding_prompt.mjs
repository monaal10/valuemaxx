// The console's agent prompt and docs/onboarding/PROMPTS.md must say the same
// thing. They drifted once already, so Prompt 1 is GENERATED from the console's
// source rather than hand-maintained beside it.
//
//   node scripts/sync_onboarding_prompt.mjs           # rewrite the doc
//   node scripts/sync_onboarding_prompt.mjs --check   # fail if it is stale
import { readFileSync, writeFileSync } from 'node:fs';

const SRC = 'web/console/src/lib/integration.ts';
const DOC = 'docs/onboarding/PROMPTS.md';
const src = readFileSync(SRC, 'utf8');

// Both prompts are generated. Prompt 0 was hand-written beside its console copy for
// exactly one commit before this was extended to cover it, which is how the first
// drift started too.
function render(exportName) {
  let body = src.slice(src.indexOf('return `', src.indexOf(`export function ${exportName}`)));
  body = body.slice(0, body.indexOf('`;') + 2);
  return new Function('gateway', 'key', 'api', body)('<GATEWAY>', '<KEY>', '<API>').trim();
}

const capture = render('capturePrompt');
const prompt = render('agentPrompt');

const START0 = '## Prompt 0 — See your spend first (start here)';
const START = '## Prompt 1 — Full guided integration (recommended)';
const END = '## Prompt 2 —';

const section0 = `${START0}

This asks you nothing. It makes one edit, and it ends with a number you did not have
before. Do this first: an outcome is only meaningful once there is spend to divide,
and the scan it performs is what makes Prompt 1 a single question instead of six.

\`\`\`text
${capture}
\`\`\`

Once this is merged and a few calls have run, the console shows your spend. Then use
Prompt 1, which will already know the answers above.

---

`;

const section = `${START}

Paste this whole message to your coding agent. It is the same text the console
hands you, with the two placeholders left for you to fill in.

\`\`\`text
${prompt.trim()}
\`\`\`

---

`;

const doc = readFileSync(DOC, 'utf8');
const next =
  doc.slice(0, doc.indexOf(START0)) + section0 + section + doc.slice(doc.indexOf(END));

if (process.argv.includes('--check')) {
  if (next !== doc) {
    console.error(`${DOC} is stale — run: node scripts/sync_onboarding_prompt.mjs`);
    process.exit(1);
  }
  console.log('onboarding prompt is in sync');
} else {
  writeFileSync(DOC, next);
  console.log(`synced Prompts 0 and 1 into ${DOC}`);
}
