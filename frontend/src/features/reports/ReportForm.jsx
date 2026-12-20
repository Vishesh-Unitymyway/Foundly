import { useEffect, useState } from 'react'
import { z } from 'zod'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { FormField } from '../../components/forms/FormField'
import { ErrorState } from '../../components/feedback/ErrorState'
import { createReport } from '../../services/api/reports'
import { listVerifiedOrganizations } from '../../services/api/organizations'
import { uploadReportImage } from '../../services/api/uploads'
import { ImageUploader } from './ImageUploader'

const schema = z.object({
  organization_id: z.string().trim().min(1, 'Choose a verified organization.'),
  venue_id: z.string().trim().min(1, 'Choose a venue.'),
  item_name: z.string().trim().min(2, 'Enter an item name.').max(160, 'Item name must be 160 characters or fewer.'),
  item_date: z.string().optional(),
  category: z.string().trim().min(1, 'Choose a category.').max(64, 'Category must be 64 characters or fewer.'),
  public_description: z.string().trim()
    .min(10, 'Add at least 10 characters to describe the item.')
    .max(2000, 'Description must be 2,000 characters or fewer.'),
  approximate_colour: z.string().trim().max(64, 'Colour must be 64 characters or fewer.').optional(),
  brand: z.string().trim().max(128, 'Brand must be 128 characters or fewer.').optional(),
  distinctive_features: z.string().max(500, 'Distinctive features must be 500 characters or fewer.')
    .refine(
      (value) => value.split(',').filter((item) => item.trim()).length <= 20,
      'List no more than 20 distinctive features.',
    )
    .refine(
      (value) => value.split(',').every((item) => item.trim().length <= 128),
      'Keep each feature to 128 characters or fewer.',
    ).optional(),
  location_zone: z.string().trim().max(128, 'Location must be 128 characters or fewer.').optional(),
  private_attributes: z.string().max(512, 'Private details must be 512 characters or fewer.').optional(),
  time_hint: z.string().trim().max(128, 'Approximate time must be 128 characters or fewer.').optional(),
})

export function ReportForm({ reportType }) {
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const initialOrganizationId = searchParams.get('organization_id') || ''
  const [idempotencyKey] = useState(() => crypto.randomUUID())
  const [values, setValues] = useState({
    organization_id: initialOrganizationId,
    venue_id: '',
    item_name: '',
    item_date: '',
    category: '',
    public_description: '',
    approximate_colour: '',
    brand: '',
    distinctive_features: '',
    location_zone: '',
    private_attributes: '',
    time_hint: '',
  })
  const [files, setFiles] = useState([])
  const [errors, setErrors] = useState({})
  const [submitError, setSubmitError] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [organizationSearch, setOrganizationSearch] = useState('')
  const [organizationLookup, setOrganizationLookup] = useState({
    search: null,
    items: [],
    error: null,
  })

  useEffect(() => {
    let active = true
    listVerifiedOrganizations({ search: organizationSearch, limit: 100 })
      .then((response) => {
        if (active) {
          setOrganizationLookup({
            search: organizationSearch,
            items: response.items,
            error: null,
          })
        }
      })
      .catch((error) => {
        if (active) {
          setOrganizationLookup({
            search: organizationSearch,
            items: [],
            error: error.message,
          })
        }
      })
    return () => {
      active = false
    }
  }, [organizationSearch])
  const organizationsLoading = organizationLookup.search !== organizationSearch
  const organizations = organizationsLoading ? [] : organizationLookup.items
  const organizationsError = organizationsLoading ? '' : organizationLookup.error
  const selectedOrganization = organizations.find(
    (organization) => organization.organization_id === values.organization_id,
  )

  const update = (event) => {
    setValues((current) => ({ ...current, [event.target.name]: event.target.value }))
  }

  const submit = async (event) => {
    event.preventDefault()
    setSubmitError('')
    const result = schema.safeParse(values)
    if (!result.success) {
      const nextErrors = {}
      result.error.issues.forEach((issue) => {
        nextErrors[issue.path[0]] = issue.message
      })
      setErrors(nextErrors)
      return
    }

    setErrors({})
    setSubmitting(true)
    try {
      const imageKeys = []
      for (const file of files) {
        imageKeys.push(await uploadReportImage(file))
      }

      const privateAttributes = {}
      if (result.data.private_attributes?.trim()) {
        privateAttributes.identifying_details = result.data.private_attributes.trim()
      }

      const report = await createReport({
        organization_id: result.data.organization_id,
        venue_id: result.data.venue_id,
        report_type: reportType,
        item_name: result.data.item_name,
        item_date: result.data.item_date || null,
        public_description: result.data.public_description,
        category: result.data.category,
        approximate_colour: result.data.approximate_colour || null,
        brand: result.data.brand || null,
        distinctive_features: result.data.distinctive_features
          ? result.data.distinctive_features.split(',').map((item) => item.trim()).filter(Boolean)
          : [],
        location_zone: result.data.location_zone || null,
        reported_time_range: result.data.time_hint
          ? { approximate: result.data.time_hint }
          : null,
        private_attributes: privateAttributes,
        image_object_keys: imageKeys,
      }, idempotencyKey)

      navigate(`/reports/${report.report_id}`)
    } catch (error) {
      setSubmitError(error.message)
    } finally {
      setSubmitting(false)
    }
  }

  const inputClass = 'w-full rounded-lg border border-slate-700 bg-slate-950 px-4 py-3'
  const categories = [
    'wallet',
    'phone',
    'backpack',
    'laptop',
    'keys',
    'watch',
    'headphones',
    'earbuds',
    'clothing',
    'documents',
    'other',
  ]

  return (
    <form onSubmit={submit} noValidate className="grid gap-6">
      {submitError && <ErrorState title="Unable to save report" message={submitError} />}
      <FormField label="Search verified organizations" htmlFor="organization-search" hint="Only approved organizations are listed.">
        <input
          id="organization-search"
          value={organizationSearch}
          onChange={(event) => setOrganizationSearch(event.target.value)}
          className={inputClass}
          placeholder="Search by organization name"
        />
      </FormField>
      {organizationsError && <ErrorState title="Unable to load organizations" message={organizationsError} />}
      <FormField label="Organization" htmlFor="organization_id" error={errors.organization_id}>
        <select
          id="organization_id"
          name="organization_id"
          value={values.organization_id}
          onChange={(event) => {
            setValues((current) => ({
              ...current,
              organization_id: event.target.value,
              venue_id: '',
            }))
            setErrors((current) => ({ ...current, organization_id: '', venue_id: '' }))
          }}
          className={inputClass}
          disabled={organizationsLoading || Boolean(organizationsError)}
        >
          <option value="">
            {organizationsLoading ? 'Loading organizations...' : 'Choose an approved organization'}
          </option>
          {organizations.map((organization) => (
            <option key={organization.organization_id} value={organization.organization_id}>
              {organization.name} · {organization.organization_type} · {organization.city}
            </option>
          ))}
        </select>
        {!organizationsLoading && !organizationsError && organizations.length === 0 && (
          <p className="mt-2 text-sm text-slate-400">No verified organizations match your search. Try another name or check back later.</p>
        )}
      </FormField>
      {selectedOrganization && (
        <FormField label="Venue" htmlFor="venue_id" error={errors.venue_id} hint="Choose the physical location where the item was lost or found.">
          <select
            id="venue_id"
            name="venue_id"
            value={values.venue_id}
            onChange={update}
            className={inputClass}
          >
            <option value="">Choose a venue</option>
            {selectedOrganization.venues.map((venue) => (
              <option key={venue.venue_id} value={venue.venue_id}>{venue.name}</option>
            ))}
          </select>
        </FormField>
      )}
      <FormField label="Item name" htmlFor="item_name" error={errors.item_name} hint="Use a short, recognizable name.">
        <input id="item_name" name="item_name" value={values.item_name} onChange={update} className={inputClass} placeholder="Black leather wallet" />
      </FormField>
      <FormField label="Category" htmlFor="category" error={errors.category}>
        <select id="category" name="category" value={values.category} onChange={update} className={inputClass}>
          <option value="">Choose a category</option>
          {categories.map((category) => (
            <option key={category} value={category}>
              {category.charAt(0).toUpperCase() + category.slice(1)}
            </option>
          ))}
        </select>
      </FormField>
      <FormField label={reportType === 'LOST' ? 'Date last seen' : 'Date found'} htmlFor="item_date" error={errors.item_date} hint="Use the closest date you remember; leave blank if unknown.">
        <input id="item_date" name="item_date" type="date" value={values.item_date} onChange={update} className={inputClass} />
      </FormField>
      <FormField label="Public description" htmlFor="public_description" error={errors.public_description} hint="Describe visible details only. Example: A rectangular black leather wallet with a silver zipper.">
        <textarea id="public_description" name="public_description" rows={5} value={values.public_description} onChange={update} className={inputClass} placeholder="Describe the item's visible appearance." />
      </FormField>
      <div className="grid gap-6 sm:grid-cols-2">
        <FormField label="Approximate colour" htmlFor="approximate_colour" error={errors.approximate_colour}>
          <input id="approximate_colour" name="approximate_colour" value={values.approximate_colour} onChange={update} className={inputClass} />
        </FormField>
        <FormField label="Brand" htmlFor="brand" error={errors.brand}>
          <input id="brand" name="brand" value={values.brand} onChange={update} className={inputClass} />
        </FormField>
      </div>
      <FormField label="Distinctive features" htmlFor="distinctive_features" error={errors.distinctive_features} hint="Separate features with commas.">
        <input id="distinctive_features" name="distinctive_features" value={values.distinctive_features} onChange={update} className={inputClass} placeholder="Red keychain, silver zipper" />
      </FormField>
      <FormField label="Specific location" htmlFor="location_zone" error={errors.location_zone} hint="Example: Library, Second Floor, Reading Area.">
        <input id="location_zone" name="location_zone" value={values.location_zone} onChange={update} className={inputClass} placeholder="Library, Second Floor, Reading Area" />
      </FormField>
      <FormField label="Approximate time" htmlFor="time_hint" error={errors.time_hint} hint="Examples: Around 6 PM, between 3 PM and 4 PM, or unknown.">
        <input id="time_hint" name="time_hint" value={values.time_hint} onChange={update} className={inputClass} />
      </FormField>
      <FormField label="Private identifying details" htmlFor="private_attributes" error={errors.private_attributes} hint="Shown only to authorized reviewers, never in public reports or match cards.">
        <textarea id="private_attributes" name="private_attributes" rows={3} value={values.private_attributes} onChange={update} className={inputClass} placeholder="Describe details only the actual owner would know." />
      </FormField>
      <p className="rounded-lg border border-amber-900/70 bg-amber-950/20 p-3 text-sm text-amber-200">
        Do not publish private ownership clues or personal information.
      </p>
      <FormField label="Photographs" htmlFor="images" hint="Optional. Maximum 3 images, 10 MB each.">
        <ImageUploader onFilesChange={setFiles} maxFiles={3} />
      </FormField>
      <button type="submit" disabled={submitting || organizationsLoading || Boolean(organizationsError) || organizations.length === 0} className="rounded-lg bg-cyan-400 px-5 py-3 font-semibold text-slate-950 disabled:opacity-60">
        {submitting ? 'Saving report...' : `Submit ${reportType.toLowerCase()} report`}
      </button>
    </form>
  )
}
