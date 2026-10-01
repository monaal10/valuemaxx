import { test } from 'node:test';
import assert from 'node:assert/strict';
import { captureAcquisition, bindAcquisition, deliverAcquisition } from '../.test-build/acquisition.js';

function storage() {
  const data = new Map();
  return { getItem: k => data.get(k) ?? null, setItem: (k,v) => data.set(k,v), removeItem: k => data.delete(k) };
}

test('allowlisted first touch survives OAuth and later campaign does not overwrite', () => {
  const state = storage();
  captureAcquisition('https://app.valuemaxx.dev/sign-up?utm_source=x&utm_campaign=guide-1&token=SECRET', state, 1000);
  captureAcquisition('https://app.valuemaxx.dev/?neon_auth_session_verifier=SECRET', state, 2000);
  captureAcquisition('https://app.valuemaxx.dev/?utm_source=producthunt', state, 3000);
  assert.deepEqual(JSON.parse(state.getItem('vmx-acquisition-v1')), { source:'x', campaign:'guide-1', capturedAt:1000 });
});

test('absent and invalid data stay unknown, no token or URL copied', () => {
  const state = storage();
  captureAcquisition('https://app.valuemaxx.dev/?utm_source=unknownsource&utm_campaign=me@example.com', state, 1000);
  assert.equal(state.getItem('vmx-acquisition-v1'), null);
});

test('successful nonblocking delivery clears context; failed delivery retains for retry', async () => {
  const state = storage();
  captureAcquisition('https://app.valuemaxx.dev/?utm_source=seo', state, 1000);
  bindAcquisition(state, 'new-org', 1500);
  await deliverAcquisition(state, async () => { throw new Error('offline'); }, 2000, 'new-org');
  assert.notEqual(state.getItem('vmx-acquisition-v1'), null);
  const bodies = [];
  await deliverAcquisition(state, async body => { bodies.push(body); }, 3000, 'new-org');
  assert.deepEqual(bodies, [{source:'seo', campaign:null, expected_organization_id:'new-org'}]);
  assert.equal(state.getItem('vmx-acquisition-v1'), null);
});

test('expired or inaccessible storage never blocks signup', async () => {
  const state = storage();
  captureAcquisition('https://app.valuemaxx.dev/?utm_source=x', state, 1000);
  let calls = 0;
  await deliverAcquisition(state, async () => { calls++; }, 1000 + 86400001, 'new-org');
  assert.equal(calls, 0);
  const blocked = { getItem(){throw new Error('blocked');}, setItem(){throw new Error('blocked');}, removeItem(){throw new Error('blocked');} };
  captureAcquisition('https://app.valuemaxx.dev/?utm_source=x', blocked, 1000);
  await deliverAcquisition(blocked, async () => { calls++; }, 2000, 'new-org');
  assert.equal(calls, 0);
});

test('a returning user or different active workspace is never attributed', async () => {
  const state = storage();
  captureAcquisition('https://app.valuemaxx.dev/?utm_source=x', state, 1000);
  let calls = 0;
  await deliverAcquisition(state, async () => { calls++; }, 2000, 'existing-org');
  bindAcquisition(state, 'new-org', 2500);
  await deliverAcquisition(state, async () => { calls++; }, 3000, 'other-org');
  assert.equal(calls, 0);
});

test('damaged storage is discarded so a valid new campaign can be captured', () => {
  const state = storage();
  state.setItem('vmx-acquisition-v1', 'broken JSON');
  captureAcquisition('https://app.valuemaxx.dev/?utm_source=x', state, 1000);
  assert.deepEqual(JSON.parse(state.getItem('vmx-acquisition-v1')), { source:'x', campaign:null, capturedAt:1000 });
});
