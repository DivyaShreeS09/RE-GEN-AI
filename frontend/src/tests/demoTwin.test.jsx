import { describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import DemoDigitalTwin from '../components/DemoDigitalTwin'

describe('Demo Simulation Digital Twin (original aerial campus scene)', () => {
  it('shows the original campus scene and says its figures are simulated', () => {
    const { container } = render(<DemoDigitalTwin />)
    expect(container.querySelector('img[src="/twin-bg.jpg"]')).not.toBeNull()
    expect(screen.getAllByText(/Campus Intelligence/i).length).toBeGreaterThan(0)
    expect(screen.getByText(/Simulated sample campus/i)).toBeTruthy()
    expect(screen.getByText(/not measurements/i)).toBeTruthy()
    for (const name of ['Hostel Block A', 'Seminar Hall', 'Admin Block', 'Canteen', 'Sports Complex']) expect(screen.getAllByText(name).length).toBeGreaterThan(0)
  })

  it('opens the zone analysis for the default building and hands a selection to the action plan', () => {
    const onBuildingSelect = vi.fn()
    render(<DemoDigitalTwin onBuildingSelect={onBuildingSelect} />)
    expect(screen.getByText(/Zone Analysis/i)).toBeTruthy()
    fireEvent.click(screen.getAllByText('Seminar Hall')[0])
    expect(onBuildingSelect).toHaveBeenCalledTimes(1)
    expect(onBuildingSelect.mock.calls[0][0]).toMatchObject({ id: 'seminar', name: 'Seminar Hall', buildingId: 'SH-01' })
  })

  it('never turns an uploaded result into invented buildings, and has no configurable renderer', () => {
    const { container } = render(<DemoDigitalTwin uploadResult={{ org_name: 'Someone Else', org_type: 'Hotel', water: {}, energy: {} }} />)
    expect(screen.queryByText(/Someone Else/)).toBeNull()
    expect(screen.getAllByText(/Campus Intelligence/i).length).toBeGreaterThan(0)
    expect(container.querySelector('canvas, [aria-label="3D view"]')).toBeNull()
  })
})
