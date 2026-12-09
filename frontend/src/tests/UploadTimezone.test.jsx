import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('../api', () => ({ validateUpload: vi.fn(), BASE_URL: '' }))
vi.mock('../opsApi', () => ({ listSites: vi.fn(), getSite: vi.fn() }))

import UploadCenter from '../components/UploadCenter'
import { validateUpload } from '../api'
import { getSite, listSites } from '../opsApi'

// Invented facility records.
describe('upload time zone', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    listSites.mockRejectedValue(new Error('not signed in'))
  })

  it('shows an editable default and sends the chosen zone with the file', async () => {
    validateUpload.mockResolvedValue({ data: { valid: true, errors: [], warnings: [], rows: 1 } })
    const { container } = render(<UploadCenter onProceed={() => {}} onBack={() => {}} />)
    const select = screen.getByLabelText('Time zone of the files')
    expect(select.value).toBe('Asia/Kolkata')
    expect(screen.getByText(/Default: India Standard Time/)).toBeTruthy()
    expect(screen.queryByLabelText('Facility (optional)')).toBeNull()
    fireEvent.change(select, { target: { value: 'America/New_York' } })
    expect(select.value).toBe('America/New_York')
    const input = container.querySelector('input[type="file"]')
    fireEvent.change(input, { target: { files: [new File(['timestamp,usage_liters\n'], 'w.csv', { type: 'text/csv' })] } })
    await waitFor(() => expect(validateUpload).toHaveBeenCalled())
    expect(validateUpload.mock.calls[0][0].get('timezone')).toBe('America/New_York')
  })

  it('takes the zone from the selected facility and keeps it editable', async () => {
    listSites.mockResolvedValue([{ id: 's1', name: 'North Campus', archived: false }])
    getSite.mockResolvedValue({ id: 's1', config: { timezone: 'Europe/London' } })
    render(<UploadCenter onProceed={() => {}} onBack={() => {}} />)
    const facility = await screen.findByLabelText('Facility (optional)')
    fireEvent.change(facility, { target: { value: 's1' } })
    await waitFor(() => expect(screen.getByLabelText('Time zone of the files').value).toBe('Europe/London'))
    expect(screen.getByText(/Taken from the selected facility/)).toBeTruthy()
    fireEvent.change(screen.getByLabelText('Time zone of the files'), { target: { value: 'UTC' } })
    expect(screen.getByLabelText('Time zone of the files').value).toBe('UTC')
  })
})
