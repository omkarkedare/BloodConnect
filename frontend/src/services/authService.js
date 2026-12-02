import api from '../api/axios';

const authService = {
  register: (data) => {
    const { role, ...userData } = data;
    return api.post(`/auth/register?role=${role || 'donor'}`, userData);
  },
  registerBloodCentre: (data) => api.post('/auth/register-blood-centre', data),
  login: (data) => {
    const formData = new URLSearchParams();
    formData.append('username', data.email);
    formData.append('password', data.password);
    return api.post('/auth/login', formData, {
      headers: { 'Content-Type': 'application/x-www-form-urlencoded' }
    });
  },
  getCurrentUser: () => api.get('/auth/me'),
  updateCurrentUser: (data) => api.put('/auth/me', data),
  changePassword: (data) => api.post('/auth/change-password', data),
  forgotPassword: (email) => api.post('/auth/forgot-password', { email }),
  resendResetOtp: (email) => api.post('/auth/resend-otp', { email }),
  verifyResetOtp: (data) => api.post('/auth/verify-otp', data),
  resetPassword: (data) => api.post('/auth/reset-password', data),
  logout: () => {
    localStorage.removeItem('access_token');
    localStorage.removeItem('user');
  },
};

export default authService;
