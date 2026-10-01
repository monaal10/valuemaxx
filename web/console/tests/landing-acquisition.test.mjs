import { test } from 'node:test';
import assert from 'node:assert/strict';
import { signupDestination } from '../../landing/acquisition.js';

test('landing forwards only campaign labels to the app', () => {
  assert.equal(signupDestination('https://valuemaxx.dev/?utm_source=x&utm_campaign=guide-1&token=private'),
    'https://app.valuemaxx.dev/sign-up?utm_source=x&utm_campaign=guide-1');
});
test('no campaign never fabricates direct or SEO attribution', () => {
  assert.equal(signupDestination('https://valuemaxx.dev/'), 'https://app.valuemaxx.dev/sign-up');
});
test('invalid sources and personal campaign values never cross domains', () => {
  assert.equal(signupDestination('https://valuemaxx.dev/?utm_source=x&utm_campaign=me@example.com'), 'https://app.valuemaxx.dev/sign-up');
});

test('tagged homepage through untagged guide keeps first touch', () => {
  const data = new Map();
  const storage = {getItem:k=>data.get(k)??null, setItem:(k,v)=>data.set(k,v), removeItem:k=>data.delete(k)};
  signupDestination('https://valuemaxx.dev/?utm_source=x&utm_campaign=guide-1', storage, 1000);
  assert.equal(signupDestination('https://valuemaxx.dev/guides/cost-per-successful-ai-workflow', storage, 2000),
    'https://app.valuemaxx.dev/sign-up?utm_source=x&utm_campaign=guide-1');
});

test('landing first touch cannot be overwritten and expires within one day', () => {
  const data = new Map();
  const storage = {getItem:k=>data.get(k)??null, setItem:(k,v)=>data.set(k,v), removeItem:k=>data.delete(k)};
  signupDestination('https://valuemaxx.dev/?utm_source=x', storage, 1000);
  assert.equal(signupDestination('https://valuemaxx.dev/?utm_source=producthunt', storage, 2000), 'https://app.valuemaxx.dev/sign-up?utm_source=x');
  assert.equal(signupDestination('https://valuemaxx.dev/guides/test', storage, 86401001), 'https://app.valuemaxx.dev/sign-up');
});

test('blocked landing storage keeps direct campaign handoff working', () => {
  const storage = { getItem(){throw new Error('blocked');}, setItem(){throw new Error('blocked');}, removeItem(){throw new Error('blocked');} };
  assert.equal(signupDestination('https://valuemaxx.dev/?utm_source=x', storage, 1000), 'https://app.valuemaxx.dev/sign-up?utm_source=x');
});
