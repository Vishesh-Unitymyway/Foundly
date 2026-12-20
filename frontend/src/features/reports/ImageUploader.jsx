import { useEffect, useState } from 'react'

export function ImageUploader({ onFilesChange, maxFiles = 3, inputId = 'images' }) {
  const [previews, setPreviews] = useState([])
  const [error, setError] = useState('')
  const [expandedPreview, setExpandedPreview] = useState(null)

  useEffect(() => () => previews.forEach((preview) => URL.revokeObjectURL(preview.url)), [previews])

  useEffect(() => {
    if (!expandedPreview) return undefined
    const closeOnEscape = (event) => {
      if (event.key === 'Escape') setExpandedPreview(null)
    }
    window.addEventListener('keydown', closeOnEscape)
    return () => window.removeEventListener('keydown', closeOnEscape)
  }, [expandedPreview])

  const handleChange = (event) => {
    const files = Array.from(event.target.files || [])
    if (files.length > maxFiles) {
      setError(`Choose no more than ${maxFiles} photos. Your previous selection has not changed.`)
      event.target.value = ''
      return
    }
    setError('')
    previews.forEach((preview) => URL.revokeObjectURL(preview.url))
    const nextPreviews = files.map((file) => ({ name: file.name, url: URL.createObjectURL(file) }))
    setPreviews(nextPreviews)
    onFilesChange(files)
  }

  return (
    <div>
      <input
        id={inputId}
        type="file"
        accept="image/jpeg,image/png,image/gif,image/webp"
        multiple
        onChange={handleChange}
        className="block w-full text-sm text-slate-300 file:mr-4 file:rounded-lg file:border-0 file:bg-cyan-400 file:px-4 file:py-2 file:font-semibold file:text-slate-950"
      />
      {error && <p role="alert" className="mt-2 text-sm text-red-400">{error}</p>}
      {previews.length > 0 && (
        <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-3">
          {previews.map((preview) => (
            <button
              key={preview.url}
              type="button"
              onClick={() => setExpandedPreview(preview)}
              aria-label={`Enlarge photo ${preview.name}`}
              className="rounded-lg focus-visible:outline focus-visible:outline-2 focus-visible:outline-cyan-400"
            >
              <img src={preview.url} alt={`Preview of ${preview.name}`} className="h-32 w-full rounded-lg object-cover" />
            </button>
          ))}
        </div>
      )}
      {expandedPreview && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label={`Photo preview: ${expandedPreview.name}`}
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 p-5"
          onClick={() => setExpandedPreview(null)}
        >
          <div className="relative max-h-full max-w-full" onClick={(event) => event.stopPropagation()}>
            <button
              type="button"
              autoFocus
              onClick={() => setExpandedPreview(null)}
              className="absolute right-2 top-2 rounded-lg bg-slate-950/90 px-3 py-2 text-sm text-white"
            >
              Close
            </button>
            <img
              src={expandedPreview.url}
              alt={`Enlarged preview of ${expandedPreview.name}`}
              className="max-h-[85vh] max-w-[90vw] rounded-lg object-contain"
            />
          </div>
        </div>
      )}
    </div>
  )
}
