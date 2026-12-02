import { BrowserRouter, Routes, Route } from 'react-router-dom';
import { Toaster } from 'react-hot-toast';
import { AuthProvider } from './context/AuthContext';

// Layouts
import PublicLayout from './layouts/PublicLayout';
import DashboardLayout from './layouts/DashboardLayout';

// Route guards
import ProtectedRoute from './routes/ProtectedRoute';

// Public pages
import HomePage from './pages/public/HomePage';
import AboutPage from './pages/public/AboutPage';
import HowItWorksPage from './pages/public/HowItWorksPage';
import BloodGroupsPage from './pages/public/BloodGroupsPage';
import ContactPage from './pages/public/ContactPage';
import LoginPage from './pages/public/LoginPage';
import RegisterPage from './pages/public/RegisterPage';
import ForgotPasswordPage from './pages/public/ForgotPasswordPage';
import VerifyOtpPage from './pages/public/VerifyOtpPage';
import ResetPasswordPage from './pages/public/ResetPasswordPage';
import VerifyCertificatePage from './pages/public/VerifyCertificatePage';

// Donor pages
import DonorDashboard from './pages/donor/DonorDashboard';
import DonorProfile from './pages/donor/DonorProfile';
import DonorRequests from './pages/donor/DonorRequests';
import DonorRequestDetail from './pages/donor/DonorRequestDetail';
import DonorAppointmentsAndDonations from './pages/donor/DonorAppointmentsAndDonations';
import DonorSettings from './pages/donor/DonorSettings';

// Requester pages
import RequesterDashboard from './pages/requester/RequesterDashboard';
import CreateRequest from './pages/requester/CreateRequest';
import SearchDonors from './pages/requester/SearchDonors';
import DonorDetail from './pages/requester/DonorDetail';
import RequesterRequests from './pages/requester/RequesterRequests';
import RequesterRequestDetail from './pages/requester/RequesterRequestDetail';
import RequesterSettings from './pages/requester/RequesterSettings';

// Admin pages
import AdminDashboard from './pages/admin/AdminDashboard';
import ManageUsers from './pages/admin/ManageUsers';
import ManageDonors from './pages/admin/ManageDonors';
import ManageBloodCentres from './pages/admin/ManageBloodCentres';
import AdminBloodCentreDetail from './pages/admin/AdminBloodCentreDetail';
import ManageRequests from './pages/admin/ManageRequests';
import ManageDonations from './pages/admin/ManageDonations';
import Reports from './pages/admin/Reports';
import AdminSettings from './pages/admin/AdminSettings';

// Blood Centre pages
import RegisterBloodCentrePage from './pages/public/RegisterBloodCentrePage';
import BloodCentreDashboard from './pages/bloodCentre/BloodCentreDashboard';
import ManageInventory from './pages/bloodCentre/ManageInventory';
import CentreReservations from './pages/bloodCentre/CentreReservations';
import CentreOperations from './pages/bloodCentre/CentreOperations';
import CentreWorkspace from './pages/bloodCentre/CentreWorkspace';
import CentreReports from './pages/bloodCentre/CentreReports';
import CentreRequestDetail from './pages/bloodCentre/CentreRequestDetail';

import NotFound from './pages/NotFound';

export default function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <Toaster
          position="top-right"
          toastOptions={{
            duration: 4000,
            style: {
              background: '#1e293b',
              color: '#f8fafc',
              borderRadius: '12px',
              fontSize: '14px',
            },
          }}
        />
        <Routes>
          {/* Auth Routes */}
          <Route path="/login" element={<LoginPage />} />
          <Route path="/register" element={<RegisterPage />} />
          <Route path="/forgot-password" element={<ForgotPasswordPage />} />
          <Route path="/verify-otp" element={<VerifyOtpPage />} />
          <Route path="/reset-password" element={<ResetPasswordPage />} />
          <Route path="/register-blood-centre" element={<RegisterBloodCentrePage />} />

          {/* Public Routes */}
          <Route element={<PublicLayout />}>
            <Route path="/" element={<HomePage />} />
            <Route path="/about" element={<AboutPage />} />
            <Route path="/how-it-works" element={<HowItWorksPage />} />
            <Route path="/blood-groups" element={<BloodGroupsPage />} />
            <Route path="/contact" element={<ContactPage />} />
            <Route path="/verify-certificate/:certificateId?" element={<VerifyCertificatePage />} />
            <Route path="/verify/:certificateId?" element={<VerifyCertificatePage />} />
          </Route>

          {/* Donor Routes */}
          <Route
            element={
              <ProtectedRoute allowedRoles={['donor']}>
                <DashboardLayout />
              </ProtectedRoute>
            }
          >
            <Route path="/donor/dashboard" element={<DonorDashboard />} />
            <Route path="/donor/profile" element={<DonorProfile />} />
            <Route path="/donor/requests" element={<DonorRequests />} />
            <Route path="/donor/requests/:id" element={<DonorRequestDetail />} />
            <Route path="/donor/appointments-donations" element={<DonorAppointmentsAndDonations defaultTab="pending" />} />
            <Route path="/donor/appointments" element={<DonorAppointmentsAndDonations defaultTab="pending" />} />
            <Route path="/donor/donations" element={<DonorAppointmentsAndDonations defaultTab="history" />} />
            <Route path="/donor/settings" element={<DonorSettings />} />
          </Route>

          {/* Requester Routes */}
          <Route
            element={
              <ProtectedRoute allowedRoles={['requester']}>
                <DashboardLayout />
              </ProtectedRoute>
            }
          >
            <Route path="/requester/dashboard" element={<RequesterDashboard />} />
            <Route path="/requester/profile" element={<RequesterSettings />} />
            <Route path="/requester/create-request" element={<CreateRequest />} />
            <Route path="/requester/donors" element={<SearchDonors />} />
            <Route path="/requester/donors/:id" element={<DonorDetail />} />
            <Route path="/requester/requests" element={<RequesterRequests />} />
            <Route path="/requester/requests/:id" element={<RequesterRequestDetail />} />
            <Route path="/requester/settings" element={<RequesterSettings />} />
          </Route>

          {/* Admin Routes */}
          <Route
            element={
              <ProtectedRoute allowedRoles={['admin']}>
                <DashboardLayout />
              </ProtectedRoute>
            }
          >
            <Route path="/admin/dashboard" element={<AdminDashboard />} />
            <Route path="/admin/users" element={<ManageUsers />} />
            <Route path="/admin/donors" element={<ManageDonors />} />
            <Route path="/admin/blood-centres" element={<ManageBloodCentres />} />
            <Route path="/admin/blood-centres/:id" element={<AdminBloodCentreDetail />} />
            <Route path="/admin/requests" element={<ManageRequests />} />
            <Route path="/admin/donations" element={<ManageDonations />} />
            <Route path="/admin/reports" element={<Reports />} />
            <Route path="/admin/settings" element={<AdminSettings />} />
          </Route>

          {/* Blood Centre Routes */}
          <Route
            element={
              <ProtectedRoute allowedRoles={['blood_centre']}>
                <DashboardLayout />
              </ProtectedRoute>
            }
          >
            <Route path="/blood-centre/dashboard" element={<BloodCentreDashboard />} />
            <Route path="/blood-centre/inventory" element={<ManageInventory />} />
            <Route path="/blood-centre/requests" element={<CentreWorkspace section="requests" />} />
            <Route path="/blood-centre/requests/:id" element={<CentreRequestDetail />} />
            <Route path="/blood-centre/reservations" element={<CentreReservations />} />
            <Route path="/blood-centre/donor-finder" element={<CentreWorkspace section="donor-finder" />} />
            <Route path="/blood-centre/appointments-donations" element={<CentreWorkspace section="appointments" defaultApptTab="pending" />} />
            <Route path="/blood-centre/appointments" element={<CentreWorkspace section="appointments" defaultApptTab="pending" />} />
            <Route path="/blood-centre/donations" element={<CentreWorkspace section="appointments" defaultApptTab="upcoming" />} />
            <Route path="/blood-centre/certificates" element={<CentreWorkspace section="appointments" defaultApptTab="history" />} />
            <Route path="/blood-centre/reports" element={<CentreReports />} />
            <Route path="/blood-centre/appeals" element={<CentreWorkspace section="appeals" />} />
            <Route path="/blood-centre/staff" element={<CentreWorkspace section="staff" />} />
            <Route path="/blood-centre/settings" element={<CentreWorkspace section="settings" />} />
            <Route path="/blood-centre/operations" element={<CentreOperations />} />
          </Route>

          {/* 404 */}
          <Route element={<PublicLayout />}>
            <Route path="*" element={<NotFound />} />
          </Route>
        </Routes>
      </AuthProvider>
    </BrowserRouter>
  );
}
