import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ImageUploader } from './ImageUploader'

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

describe('ImageUploader photo preview', () => {
  it('opens a larger preview when a selected photo is clicked', async () => {
    const user = userEvent.setup()
    vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:preview')
    vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => {})
    const { container } = render(<ImageUploader onFilesChange={vi.fn()} />)
    const input = container.querySelector('input[type="file"]')
    const photo = new File(['image'], 'backpack.png', { type: 'image/png' })

    await user.upload(input, photo)
    await user.click(screen.getByRole('button', { name: 'Enlarge photo backpack.png' }))

    expect(screen.getByRole('dialog', { name: 'Photo preview: backpack.png' })).toBeInTheDocument()
    expect(screen.getByAltText('Enlarged preview of backpack.png')).toHaveClass('max-h-[85vh]')
    fireEvent.click(screen.getByRole('button', { name: 'Close' }))
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  })
})
