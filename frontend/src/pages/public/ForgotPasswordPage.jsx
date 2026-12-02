import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Mail, Send } from 'lucide-react';
import toast from 'react-hot-toast';
import authService from '../../services/authService';
import AuthRecoveryLayout from '../../components/auth/AuthRecoveryLayout';
import Input from '../../components/forms/Input';
import Button from '../../components/ui/Button';
import Alert from '../../components/ui/Alert';

export const RECOVERY_FLOW_STORAGE_KEY = 'bc_pw_reset_flow';
export const RECOVERY_AUTH_STORAGE_KEY = 'bc_pw_reset_auth';

export default function ForgotPasswordPage() {
  const [email, setEmail] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  const navigate = useNavigate();

  const handleSubmit = async (e) => {
    e.preventDefault();
    const trimmedEmail = email.trim();
    if (!trimmedEmail) {
      setError('Please enter your registered email address.');
      return;
    }

    setError('');
    setLoading(true);
    try {
      const response = await authService.forgotPassword(trimmedEmail);
      const { expires_in_seconds = 300, resend_cooldown_seconds = 60, message } = response.data || {};
      const now = Date.now();
      const flowState = {
        email: trimmedEmail,
        otpExpiresAt: now + expires_in_seconds * 1000,
        resendAvailableAt: now + resend_cooldown_seconds * 1000,
      };
      sessionStorage.setItem(RECOVERY_FLOW_STORAGE_KEY, JSON.stringify(flowState));
      sessionStorage.removeItem(RECOVERY_AUTH_STORAGE_KEY);
      toast.success(message || 'Verification code sent if the account exists.');
      navigate('/verify-otp', { state: flowState });
    } catch (err) {
      const detail = err.response?.data?.detail;
      setError(typeof detail === 'string' ? detail : 'Unable to process your request. Please try again.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <AuthRecoveryLayout
      step={1}
      title="Forgot Password?"
      subtitle="Enter your registered email address and we'll send a 6-digit verification code to reset your password."
    >
      {error && <Alert type="error" message={error} className="mb-6" />}

      <form onSubmit={handleSubmit} className="space-y-5 w-full">
        <Input
          label="Registered Email Address"
          name="email"
          type="email"
          icon={Mail}
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          placeholder="you@example.com"
          autoComplete="email"
          autoFocus
          required
        />

        <Button
          type="submit"
          className="w-full py-3 text-base"
          loading={loading}
          icon={Send}
        >
          Send Verification Code
        </Button>
      </form>
    </AuthRecoveryLayout>
  );
}
