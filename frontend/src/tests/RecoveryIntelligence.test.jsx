import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import RecoveryIntelligence from '../components/RecoveryIntelligence'

// Invented mission records.
const analysis = source => ({ id: 'm1', version: 2, state: 'in_progress', inputs: { kind: 'analysis', goal: 'resource_review' }, result: { findings: [], pending: [] },
  events: [{ at: '2026-10-05T00:00:00Z', agent: 'Water Leakage Agent', action: 'inspected', reason: 'Checked.', evidence: { planner: { tool: 'water', source } } }] })

describe('analysis investigation labelling', () => {
  it('says a rule-based investigation used no language model', () => {
    render(<RecoveryIntelligence mission={analysis('deterministic')} />)
    expect(screen.getByText(/Rule-based investigation: no language model/)).toBeTruthy()
    expect(screen.getByText(/Chosen by: fixed rules/)).toBeTruthy()
    expect(screen.queryByText(/AI-assisted/)).toBeNull()
  })

  it('says when a model chose a step, and that figures are not from it', () => {
    render(<RecoveryIntelligence mission={analysis('ai')} />)
    expect(screen.getByText(/AI-assisted investigation.*fixed calculations/)).toBeTruthy()
    expect(screen.getByText(/Chosen by: AI model/)).toBeTruthy()
  })
})
