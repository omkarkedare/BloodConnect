import api from '../api/axios';

const adminService = {
  getDashboard: () => api.get('/admin/stats'),
  getUsers: (params) => api.get('/admin/users', { params }),
  getDonors: (params) => api.get('/admin/donors', { params }),
  toggleUserActive: (userId, data) => api.put(`/admin/users/${userId}/status`, data),
  getRequests: (params) => api.get('/admin/requests', { params }),
  getDonations: (params) => api.get('/admin/donations', { params }),
  verifyDonation: (donationId, data) => api.put(`/admin/donations/${donationId}/verify`, data),
  rejectDonation: (donationId, data) => api.put(`/admin/donations/${donationId}/reject`, data),
  getBloodCentres: (params) => api.get('/admin/blood-centres', { params }),
  getBloodCentreDetail: (centreId) => api.get(`/admin/blood-centres/${centreId}`),
  getBloodCentreDonations: (centreId, params) => api.get(`/admin/blood-centres/${centreId}/donations`, { params }),
  approveBloodCentre: (centreId) => api.put(`/admin/blood-centres/${centreId}/approve`),
  rejectBloodCentre: (centreId, reason) => api.put(`/admin/blood-centres/${centreId}/reject?reason=${encodeURIComponent(reason)}`),
  suspendBloodCentre: (centreId, reason) => api.put(`/admin/blood-centres/${centreId}/suspend?reason=${encodeURIComponent(reason)}`),
};

export default adminService;
