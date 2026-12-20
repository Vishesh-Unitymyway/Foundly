import { useState } from 'react'
import { useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { ErrorState } from '../../components/feedback/ErrorState'
import { submitClaim } from '../../services/api/claims'
import { uploadReportImage } from '../../services/api/uploads'
import { ImageUploader } from '../reports/ImageUploader'

export function ClaimSubmitPage() {
  const { reportId } = useParams()
  const [searchParams] = useSearchParams()
  const lostReportId = searchParams.get('lost_report_id') || ''
  const navigate = useNavigate()
  const [answers, setAnswers] = useState('')
  const [error, setError] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [evidenceFiles, setEvidenceFiles] = useState([])

  const submit = async (event) => {
    event.preventDefault()
    setError('')
    if (!lostReportId) {
      setError('Open this claim from a potential match on your lost report.')
      return
    }
    setSubmitting(true)
    try {
      const evidenceKeys = []
      for (const file of evidenceFiles) {
        evidenceKeys.push(await uploadReportImage(file))
      }
      await submitClaim(reportId, {
        lost_report_id: lostReportId,
        answers: answers.trim() ? { identifying_details: answers.trim() } : {},
        supporting_evidence_keys: evidenceKeys,
      })
      navigate('/claims')
    } catch (submissionError) {
      setError(submissionError.message)
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="max-w-2xl">
      <h1 className="text-3xl font-bold">Submit ownership claim</h1>
      <p className="mt-3 text-slate-400">
        Provide details only the genuine owner would know. Example: “A small blue patch sewn inside the left pocket.” Do not include passwords or sensitive identity numbers.
      </p>
      <p className="mt-2 text-sm text-slate-400">
        If staff approve your claim, they will confirm the item is held at the venue and arrange a supervised pickup. Do not travel to meet anyone until staff confirms the collection details.
      </p>
      {error && <div className="mt-5"><ErrorState message={error} /></div>}
      <form onSubmit={submit} className="mt-6 grid gap-5">
        <label htmlFor="answers" className="text-sm font-medium">Private ownership evidence</label>
        <textarea
          id="answers"
          rows={5}
          value={answers}
          onChange={(event) => setAnswers(event.target.value)}
          className="rounded-lg border border-slate-700 bg-slate-950 px-4 py-3"
          placeholder="Describe distinctive features, purchase proof, serial reference, or where and when you lost it."
        />
        <label htmlFor="claim-evidence" className="text-sm font-medium">Optional supporting evidence photographs</label>
        <ImageUploader onFilesChange={setEvidenceFiles} maxFiles={3} inputId="claim-evidence" />
        <button type="submit" disabled={submitting} className="rounded-lg bg-cyan-400 px-5 py-3 font-semibold text-slate-950">
          {submitting ? 'Submitting...' : 'Submit claim'}
        </button>
      </form>
    </div>
  )
}
