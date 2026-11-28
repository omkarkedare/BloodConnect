import api from '../api/axios';

const requestService = {
  createRequest: (data) => api.post('/blood-requests/', data),
  getRequests: (params) => api.get('/blood-requests/', { params }),
  getRequest: (id) => api.get(`/blood-requests/${id}`),
  getMatches: (id) => api.get(`/blood-requests/${id}/matches`),
  getMatchingCentres: (id) => api.get(`/blood-requests/${id}/matching-centres`),
  selectCentre: (id, data) => api.post(`/blood-requests/${id}/select-centre`, data),
  getReservations: (id) => api.get(`/blood-requests/${id}/reservations`),
  getResponses: (id) => api.get(`/blood-requests/${id}/responses`),
  updateRequest: (id, data) => api.put(`/blood-requests/${id}`, data),
  cancelRequest: (id) => api.put(`/blood-requests/${id}`, { status: 'cancelled' }),
};

export default requestService;
