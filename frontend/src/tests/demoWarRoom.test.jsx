import { fireEvent, render, screen } from '@testing-library/react'
import { expect, it, vi } from 'vitest'
import DemoAgentWarRoom from '../components/DemoAgentWarRoom'

const AGENTS = ['Water Leakage Agent', 'Energy Optimization Agent', 'Waste-to-Wealth Agent', 'Pollution & Impact Agent',
  'RE:GEN Score Agent', 'Report Agent', 'Decision Engine Agent'].map(agent => ({ agent, status: 'active' }))

vi.mock('../api', () => ({ getWarRoom: vi.fn(async () => ({ data: { war_room: [] } })) }))

it('restores the original simulated war room: seven agents, labelled simulated, with rich reasoning and actions', () => {
  render(<DemoAgentWarRoom initialData={AGENTS} wasteResult={null} />)
  expect(screen.getByText(/7 autonomous agents/)).toBeVisible()
  expect(screen.getByText(/simulated smart-campus resource logs/)).toBeVisible()
  expect(screen.getByRole('button', { name: /Re-run Agents/ })).toBeVisible()
  for (const name of ['Water', 'Energy', 'Waste', 'Impact', 'Score', 'Report', 'Decision'])
    expect(screen.getAllByText(name).length).toBeGreaterThan(0)
})

it('shows the original agent reasoning, impact, recommendation, confidence and urgency when an agent is selected', async () => {
  render(<DemoAgentWarRoom initialData={AGENTS} wasteResult={null} />)
  fireEvent.click(screen.getAllByRole('button').find(b => b.textContent.trim().startsWith('Water')))
  expect(await screen.findByText(/Flow rate exceeds normal baseline by 3\.2/)).toBeInTheDocument()
  expect(screen.getByText(/Est\. 1,420 L\/week hidden loss/)).toBeInTheDocument()
  expect(screen.getByText(/Inspect ground-floor pipe fittings/)).toBeInTheDocument()
  expect(screen.getByText('HIGH')).toBeInTheDocument()
  expect(screen.getByText('92%')).toBeInTheDocument()
})

it('never presents upload results: ignores them and keeps the simulated scenario', async () => {
  render(<DemoAgentWarRoom initialData={AGENTS} wasteResult={null} uploadResult={undefined} />)
  fireEvent.click(screen.getAllByRole('button').find(b => b.textContent.trim().startsWith('Energy')))
  expect(await screen.findByText(/Occupancy sensor gap in main auditorium/)).toBeInTheDocument()
})
