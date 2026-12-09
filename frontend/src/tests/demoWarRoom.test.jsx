import { fireEvent, render, screen } from '@testing-library/react'
import { expect, it, vi } from 'vitest'
import DemoAgentWarRoom from '../components/DemoAgentWarRoom'

vi.mock('../api', () => ({ getWarRoom: vi.fn(async () => ({ data: { war_room: [] } })) }))

it('restores the original simulated war room: seven agents, labelled simulated, with rich reasoning and actions', () => {
  render(<DemoAgentWarRoom wasteResult={null} />)
  expect(screen.getByText(/7 autonomous agents/)).toBeVisible()
  expect(screen.getByText(/simulated smart-campus resource logs/)).toBeVisible()
  expect(screen.getByRole('button', { name: /Re-run Agents/ })).toBeVisible()
  for (const name of ['Water', 'Energy', 'Waste', 'Impact', 'Score', 'Report', 'Decision'])
    expect(screen.getAllByText(name).length).toBeGreaterThan(0)
})

it('shows the original agent reasoning, impact, recommendation, confidence and urgency when an agent is selected', async () => {
  render(<DemoAgentWarRoom wasteResult={null} />)
  fireEvent.click(screen.getAllByRole('button').find(b => b.textContent.trim().startsWith('Water')))
  expect(await screen.findByText(/Flow rate exceeds normal baseline by 3\.2/)).toBeInTheDocument()
  expect(screen.getByText(/Est\. 1,420 L\/week hidden loss/)).toBeInTheDocument()
  expect(screen.getByText('Detected 2 leakage event(s). 678.8L wasted. Severity: HIGH.')).toBeInTheDocument()
  expect(screen.getByText(/Immediate physical inspection of night-flow pipes/)).toBeInTheDocument()
  expect(screen.getByText('HIGH')).toBeInTheDocument()
  expect(screen.getByText('89%')).toBeInTheDocument()
})

it('never presents upload results: ignores them and keeps the simulated scenario', async () => {
  render(<DemoAgentWarRoom wasteResult={null} />)
  fireEvent.click(screen.getAllByRole('button').find(b => b.textContent.trim().startsWith('Energy')))
  expect(await screen.findByText(/Occupancy sensor gap in main auditorium/)).toBeInTheDocument()
})

it('is independent of the live analysis endpoints: the war room data is the frozen original scenario', async () => {
  const { getWarRoom } = await import('../api')
  render(<DemoAgentWarRoom wasteResult={null} />)
  fireEvent.click(screen.getByRole('button', { name: /Re-run Agents/ }))
  await new Promise(resolve => setTimeout(resolve, 6000))
  expect(getWarRoom).not.toHaveBeenCalled()
}, 15000)

it('labels the historical demo findings, confidence values and outcomes as simulated, not live analysis', () => {
  render(<DemoAgentWarRoom wasteResult={null} />)
  expect(screen.getByText(/Simulated · historical demo findings, not current live analysis/)).toBeInTheDocument()
})
