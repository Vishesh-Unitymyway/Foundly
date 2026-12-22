import { useState } from 'react'
import { Link } from 'react-router-dom'
import {
  resendOrganizationEmailVerification,
  submitOrganizationApplication,
  uploadOrganizationDocument,
} from '../../services/api/organizationApplications'
import { useAuth } from '../auth/useAuth'

const initialForm = {
  organization_name: '',
  organization_type: '',
  representative_name: '',
  designation: '',
  contact_phone: '',
  address: '',
  city: '',
  state: '',
  website: '',
  description: '',
}

export function OrganizationApplicationPage() {
  const { user } = useAuth()
  const emailVerified = user?.emailVerified === true || user?.emailVerified === 'true'
  const [form, setForm] = useState(initialForm)
  const [documents, setDocuments] = useState([])
  const [error, setError] = useState('')
  const [result, setResult] = useState(null)
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [isResending, setIsResending] = useState(false)
  const [resendMessage, setResendMessage] = useState('')

  const change = (event) => {
    setForm((current) => ({ ...current, [event.target.name]: event.target.value }))
  }

  const selectDocuments = (event) => {
    const selected = Array.from(event.target.files || [])
    const invalid = selected.find((file) => (
      !['application/pdf', 'image/jpeg', 'image/png'].includes(file.type)
      || file.size <= 0
      || file.size > 10 * 1024 * 1024
    ))
    if (selected.length > 5) {
      setError('Upload no more than five supporting documents.')
      setDocuments([])
      return
    }
    if (invalid) {
      setError(`${invalid.name} must be a non-empty PDF, JPEG, or PNG no larger than 10 MB.`)
      setDocuments([])
      return
    }
    setError('')
    setDocuments(selected)
  }

  const resendVerification = async () => {
    setIsResending(true)
    setResendMessage('')
    try {
      const response = await resendOrganizationEmailVerification(
        result.application.application_id,
      )
      setResendMessage(response.verification_email_sent
        ? `A new verification link was sent to ${result.application.official_email}.`
        : 'The verification email could not be sent. Please try again later.')
    } catch (resendError) {
      setResendMessage(resendError.message)
    } finally {
      setIsResending(false)
    }
  }

  const submit = async (event) => {
    event.preventDefault()
    setError('')
    if (!emailVerified) {
      setError('Verify your Foundly account email before submitting an organization application.')
      return
    }
    if (documents.length === 0 || documents.length > 5) {
      setError('Upload between one and five supporting documents.')
      return
    }
    setIsSubmitting(true)
    try {
      const uploadedDocuments = []
      for (const file of documents) {
        uploadedDocuments.push(await uploadOrganizationDocument(file))
      }
      const response = await submitOrganizationApplication({
        ...form,
        official_email: user?.email || '',
        website: form.website || null,
        documents: uploadedDocuments,
      })
      setResult(response)
    } catch (submissionError) {
      setError(submissionError.message)
    } finally {
      setIsSubmitting(false)
    }
  }

  if (result) {
    return (
      <main className="min-h-screen bg-slate-950 px-5 py-12 text-slate-100">
        <section className="mx-auto max-w-2xl rounded-2xl border border-slate-800 bg-slate-900 p-8">
          <p className="text-sm font-semibold text-cyan-300">Application received</p>
          <h1 className="mt-3 text-3xl font-bold">{result.application.organization_name}</h1>
          <p className="mt-4 text-slate-300">
            Your application is not approved yet. Platform Admin review begins only after official
            email verification, and the organization will not appear in the selector unless an
            admin explicitly approves it.
          </p>
          {result.verification_email_sent ? (
            <>
              <p role="status" className="mt-4 rounded-lg border border-emerald-800 bg-emerald-950/40 p-4 text-emerald-200">
                A verification email was sent to {result.application.official_email}. Check for
                the single-use verification link.
              </p>
              <button type="button" disabled={isResending} onClick={resendVerification} className="mt-3 rounded-lg border border-slate-700 px-4 py-2 text-sm disabled:opacity-50">
                {isResending ? 'Sending…' : 'Resend verification email'}
              </button>
              {resendMessage && <p role="status" className="mt-2 text-sm text-slate-300">{resendMessage}</p>}
            </>
          ) : (
            <>
              <p role="alert" className="mt-4 rounded-lg border border-amber-800 bg-amber-950/40 p-4 text-amber-200">
                The application is saved, but the verification email could not be sent. You can
                retry after the resend cooldown.
              </p>
              <button type="button" disabled={isResending} onClick={resendVerification} className="mt-3 rounded-lg border border-amber-700 px-4 py-2 text-sm disabled:opacity-50">
                {isResending ? 'Sending…' : 'Resend verification email'}
              </button>
              {resendMessage && <p role="status" className="mt-2 text-sm text-slate-300">{resendMessage}</p>}
            </>
          )}
          <p className="mt-4 text-sm text-slate-400">
            Application ID: {result.application.application_id}
          </p>
          <Link to="/organizations" className="mt-6 inline-block text-cyan-300 underline">
            Return to organizations
          </Link>
        </section>
      </main>
    )
  }

  return (
    <main className="min-h-screen bg-slate-950 px-5 py-12 text-slate-100">
      <section className="mx-auto max-w-3xl">
        <Link to="/organizations" className="text-sm text-cyan-300">FOUNDLY · Organizations</Link>
        <h1 className="mt-6 text-3xl font-bold">Register your organization</h1>
        <p className="mt-2 text-slate-400">
          Apply with a named representative using the verified official email associated with your
          Foundly account. After you verify the application email, a Platform Admin reviews your
          details and supporting documents before any approval.
        </p>
        {!emailVerified && (
          <p role="alert" className="mt-5 rounded-lg border border-amber-800 bg-amber-950/40 p-4 text-sm text-amber-200">
            Your Foundly account email is not verified. Verify your account email and sign in again
            before submitting; organization applications cannot bypass this requirement.
          </p>
        )}
        <form onSubmit={submit} className="mt-8 grid gap-5 rounded-2xl border border-slate-800 bg-slate-900 p-6 sm:grid-cols-2">
          <Field label="Organization name" name="organization_name" value={form.organization_name} onChange={change} placeholder="Example: North Valley University" required />
          <label className="block text-sm font-medium">
            Organization type
            <select name="organization_type" value={form.organization_type} onChange={change} required className="mt-2 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-3">
              <option value="">Choose a type</option>
              <option>University or college</option>
              <option>School</option>
              <option>Airport</option>
              <option>Transit operator</option>
              <option>Business</option>
              <option>Public institution</option>
              <option>Other</option>
            </select>
          </label>
          <Field label="Official email" name="official_email" type="email" value={user?.email || ''} onChange={change} placeholder="representative@organization.edu" required readOnly description="This must be the verified official email associated with your Foundly account." />
          <Field label="Authorized representative" name="representative_name" value={form.representative_name} onChange={change} placeholder="Your full name" required />
          <Field label="Designation" name="designation" value={form.designation} onChange={change} placeholder="Example: Student Services Director" required />
          <Field label="Contact phone" name="contact_phone" type="tel" value={form.contact_phone} onChange={change} placeholder="+1 555 010 1234" required />
          <Field label="Street address" name="address" value={form.address} onChange={change} placeholder="123 Main Street" required />
          <Field label="City" name="city" value={form.city} onChange={change} placeholder="Springfield" required />
          <Field label="State or region" name="state" value={form.state} onChange={change} placeholder="California" required />
          <Field label="Website (optional)" name="website" type="url" value={form.website} onChange={change} placeholder="https://organization.example" />
          <label className="block text-sm font-medium sm:col-span-2">
            Organization description
            <textarea name="description" value={form.description} onChange={change} minLength={20} maxLength={2000} required rows={4} placeholder="Describe the organization and how it will manage lost-and-found reports." className="mt-2 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-3" />
          </label>
          <label className="block text-sm font-medium sm:col-span-2">
            Verification documents
            <span className="mt-1 block text-xs font-normal text-slate-400">
              Upload 1–5 registration or authorization documents. PDF, JPEG, or PNG; up to 10 MB
              each. Files remain private and are available only to Platform Admin reviewers.
            </span>
            <input
              type="file"
              accept="application/pdf,image/jpeg,image/png"
              multiple
              onChange={selectDocuments}
              className="mt-3 block w-full text-sm text-slate-300 file:mr-4 file:rounded-lg file:border-0 file:bg-cyan-400 file:px-4 file:py-2 file:font-semibold file:text-slate-950"
            />
            {documents.length > 0 && (
              <ul className="mt-2 list-inside list-disc text-xs text-slate-400">
                {documents.map((file) => <li key={`${file.name}-${file.size}`}>{file.name} · {(file.size / 1024 / 1024).toFixed(1)} MB</li>)}
              </ul>
            )}
          </label>
          {error && <p role="alert" className="text-sm text-red-300 sm:col-span-2">{error}</p>}
          <button type="submit" disabled={isSubmitting || !emailVerified} className="rounded-lg bg-cyan-400 px-5 py-3 font-semibold text-slate-950 disabled:opacity-60 sm:col-span-2">
            {isSubmitting ? 'Uploading and submitting…' : 'Submit organization application'}
          </button>
        </form>
      </section>
    </main>
  )
}

function Field({
  label,
  name,
  value,
  onChange,
  placeholder,
  type = 'text',
  required = false,
  readOnly = false,
  description,
}) {
  return (
    <label className="block text-sm font-medium">
      {label}
      <input
        name={name}
        type={type}
        value={value}
        onChange={onChange}
        placeholder={placeholder}
        required={required}
        readOnly={readOnly}
        className="mt-2 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-3"
      />
      {description && <span className="mt-1 block text-xs font-normal text-slate-400">{description}</span>}
    </label>
  )
}
