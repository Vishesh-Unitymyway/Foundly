import { Navigate, Route, Routes } from 'react-router-dom'
import { ProtectedRoute } from '../features/auth/ProtectedRoute'
import { LandingPage } from '../features/dashboard/LandingPage'
import { DashboardPage } from '../features/dashboard/DashboardPage'
import { SignInPage } from '../features/auth/SignInPage'
import { SignUpPage } from '../features/auth/SignUpPage'
import { ReportsPage } from '../features/reports/ReportsPage'
import { AppLayout } from '../components/layout/AppLayout'
import { NotFoundPage } from '../features/system/NotFoundPage'
import { CreateReportPage } from '../features/reports/CreateReportPage'
import { ReportDetailPage } from '../features/reports/ReportDetailPage'
import { ClaimsPage } from '../features/claims/ClaimsPage'
import { ClaimSubmitPage } from '../features/claims/ClaimSubmitPage'
import { AdminPage } from '../features/admin/AdminPage'
import { AdminRoute } from '../features/admin/AdminRoute'
import { ProfilePage } from '../features/profile/ProfilePage'
import { OrganizationsPage } from '../features/organizations/OrganizationsPage'
import { OrganizationApplicationPage } from '../features/organizations/OrganizationApplicationPage'
import { VerifyOrganizationEmailPage } from '../features/organizations/VerifyOrganizationEmailPage'
import { PlatformAdminRoute } from '../features/admin/PlatformAdminRoute'
import {
  PlatformAdminOrganizationReviewPage,
  PlatformAdminOrganizationsPage,
} from '../features/admin/PlatformAdminOrganizationsPage'

export function AppRouter() {
  return (
    <Routes>
      <Route path="/" element={<LandingPage />} />
      <Route path="/organizations" element={<OrganizationsPage />} />
      <Route path="/organizations/verify-email" element={<VerifyOrganizationEmailPage />} />
      <Route path="/signin" element={<SignInPage />} />
      <Route path="/signup" element={<SignUpPage />} />
      <Route element={<ProtectedRoute />}>
        <Route path="/organizations/apply" element={<OrganizationApplicationPage />} />
        <Route element={<AppLayout />}>
          <Route path="/dashboard" element={<DashboardPage />} />
          <Route path="/reports" element={<ReportsPage />} />
          <Route path="/reports/lost/new" element={<CreateReportPage reportType="LOST" />} />
          <Route path="/reports/found/new" element={<CreateReportPage reportType="FOUND" />} />
          <Route path="/reports/:reportId" element={<ReportDetailPage />} />
          <Route path="/found-reports/:reportId/claim" element={<ClaimSubmitPage />} />
          <Route path="/claims" element={<ClaimsPage />} />
          <Route element={<AdminRoute />}>
            <Route path="/admin" element={<AdminPage />} />
          </Route>
          <Route element={<PlatformAdminRoute />}>
            <Route path="/platform-admin/organizations" element={<PlatformAdminOrganizationsPage />} />
            <Route path="/platform-admin/organizations/:applicationId" element={<PlatformAdminOrganizationReviewPage />} />
          </Route>
          <Route path="/profile" element={<ProfilePage />} />
        </Route>
      </Route>
      <Route path="/home" element={<Navigate to="/" replace />} />
      <Route path="*" element={<NotFoundPage />} />
    </Routes>
  )
}
