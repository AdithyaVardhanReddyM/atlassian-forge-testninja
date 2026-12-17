import test from 'node:test';
import assert from 'node:assert/strict';
import { statusOf } from '../src/index.js';

const label = (p) => statusOf(p).status.value;

test('lozenge wording', () => {
  assert.deepEqual(label(null), { label: 'Not tested', type: 'default' });
  assert.deepEqual(label({ status: 'Testing' }), { label: 'Testing', type: 'inprogress' });
  assert.deepEqual(label({ status: 'Failed', failed: 2 }), { label: '2 failed', type: 'removed' });
  assert.deepEqual(label({ status: 'Not verified' }), { label: 'Not verified', type: 'moved' });
  assert.deepEqual(label({ status: 'Passed', approval: 'Approved', passed: 4, total: 4 }), { label: 'Approved', type: 'success' });
  assert.deepEqual(label({ status: 'Passed', approval: 'Changes requested' }), { label: 'Changes requested', type: 'removed' });
  assert.deepEqual(label({ status: 'Passed', approval: 'Awaiting approval', passed: 3, total: 4 }), { label: 'Passed 3/4', type: 'success' });
});
