import api from '../api/axios';

const donorService = {
  createProfile: (data) => api.post('/donors/', data),
  getProfile: () => api.get('/donors/me'),
  getReadiness: () => api.get('/donors/readiness'),
  getEligibility: () => api.get('/donors/eligibility'),
  getAchievements: () => api.get('/donors/achievements'),
  confirmHistory: (data) => api.post('/donors/me/confirm-history', data),
  reportExternalDonation: (data) => api.post('/donors/me/external-donation', data),
  updateProfile: (data) => api.put('/donors/me', data),
  searchDonors: (params) => api.get('/donors/', { params }),
};

export default donorService;
