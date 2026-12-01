import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { voteBreakdown } from '../src/pages/reviewInspectorUtils.js'
const c = JSON.parse(readFileSync(new URL('../../backend/data/cases/case_001.json', import.meta.url)))
test('case_001 majority and weights', () => {
  const majority = voteBreakdown(c.reviews, c.reviewers)
  assert.equal(majority.accept, 2)
  assert.equal(majority.reject, 1)
  const weighted = voteBreakdown(c.reviews, c.reviewers, true)
  assert.equal(weighted.accept, 0.8)
  assert.equal(weighted.reject, 0.9)
})
test('missing historical data is not invented', () => {
  assert.equal(voteBreakdown(undefined, c.reviewers, true), null)
  assert.equal(voteBreakdown(c.reviews, [], true), null)
})
test('revised votes are used when passed', () => {
  const revised = c.reviews.map(r => ({...r, recommendation: 'reject'}))
  assert.equal(voteBreakdown(revised, c.reviewers).reject, 3)
})
