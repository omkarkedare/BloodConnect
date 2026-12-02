import { useEffect, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { CheckCircle2, Lock, ShieldCheck } from 'lucide-react';
import toast from 'react-hot-toast';
import authService from '../../services/authService';
import AuthRecoveryLayout from '../../components/auth/AuthRecoveryLayout';
import Input from '../../components/forms/Input';
import Button from '../../components/ui/Button';
import Alert from '../../components/ui/Alert';
import { RECOVERY_AUTH_STORAGE_KEY, RECOVERY_FLOW_STORAGE_KEY } from './ForgotPasswordPage';

function loadStoredResetAuth(locationState) {
  if (locationState?.resetToken) {
    return locationState;
  }
  try {
    const raw = sessionStorage.getItem(RECOVERY_AUTH_STORAGE_KEY);
    if (raw) {
      const parsed = JSON.parse(raw);
      if (parsed?.resetToken) return parsed;
    }
  } catch {
    // ignore storage parse failures
  }
  return null;
}

export default function ResetPasswordPage() {
  const location = useLocation();
  const navigate = useNavigate();
  const [resetAuth] = useState(() => loadStoredResetAuth(location.state));
  const [form, setForm] = useState({ new_password: '', confirm_password: '' });
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  const [nowMs, setNowMs] = useState(() => Date.now());

  useEffect(() => {
    const timer = setInterval(() => setNowMs(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);

  const isSessionExpired =
    !resetAuth?.resetToken ||
    (resetAuth.resetExpiresAt && resetAuth.resetExpiresAt <= nowMs);

  if (isSessionExpired) {
    return (
      <AuthRecoveryLayout
        step={3}
        title="Reset Session Expired"
        subtitle="Your single-use password reset authorization is missing or has expired."
      >
        <Alert
          type="warning"
          title="Verification required"
          message="Please request a fresh 6-digit OTP and verify your email again before setting a new password."
          className="mb-6"
        />
        <Link to="/forgot-password">
          <Button className="w-full py-3">Start Password Recovery</Button>
        </Link>
      </AuthRecoveryLayout>
    );
  }

  const passwordBytes = new TextEncoder().encode(form.new_password).length;
  const hasMinLength = form.new_password.trim().length >= 8;
  const withinMaxBytes = passwordBytes <= 72;
  const passwordsMatch =
    form.new_password.length > 0 && form.new_password === form.confirm_password;

  const handleChange = (e) => {
    setForm((prev) => ({ ...prev, [e.target.name]: e.target.value }));
    if (error) setError('');
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!hasMinLength) {
      setError('New password must be at least 8 characters long.');
      return;
    }
    if (!withinMaxBytes) {
      setError('New password cannot exceed 72 bytes.');
      return;
    }
    if (!passwordsMatch) {
      setError('New password and confirm password do not match.');
      return;
    }

    setError('');
    setLoading(true);
    try {
      const response = await authService.resetPassword({
        reset_token: resetAuth.resetToken,
        new_password: form.new_password,
        confirm_password: form.confirm_password,
      });
      sessionStorage.removeItem(RECOVERY_AUTH_STORAGE_KEY);
      sessionStorage.removeItem(RECOVERY_FLOW_STORAGE_KEY);
      toast.success(response.data?.message || 'Password updated successfully!');
      navigate('/login', { replace: true, state: { passwordReset: true } });
    } catch (err) {
      const detail = err.response?.data?.detail;
      setError(typeof detail === 'string' ? detail : 'Unable to reset password. Please try again.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <AuthRecoveryLayout
      step={3}
      title="Set New Password"
      subtitle={
        resetAuth.email
          ? `Choose a strong new password for ${resetAuth.email}.`
          : 'Choose a strong new password for your BloodConnect account.'
      }
    >
      {error && <Alert type="error" message={error} className="mb-6" />}

      <form onSubmit={handleSubmit} className="space-y-5">
        <Input
          label="New Password"
          name="new_password"
          type="password"
          icon={Lock}
          value={form.new_password}
          onChange={handleChange}
          placeholder="Minimum 8 characters"
          autoComplete="new-password"
          autoFocus
          required
        />

        <Input
          label="Confirm New Password"
          name="confirm_password"
          type="password"
          icon={Lock}
          value={form.confirm_password}
          onChange={handleChange}
          placeholder="Re-enter your new password"
          autoComplete="new-password"
          required
        />

        {/* Password Requirements Checklist */}
        <div className="rounded-xl bg-surface-100 border border-surface-200 p-4 space-y-2 text-xs">
          <div className={`flex items-center gap-2 ${hasMinLength ? 'text-success-700 font-semibold' : 'text-surface-500'}`}>
            <CheckCircle2 className={`w-4 h-4 ${hasMinLength ? 'text-success-600' : 'text-surface-300'}`} />
            <span>At least 8 characters long</span>
          </div>
          <div className={`flex items-center gap-2 ${withinMaxBytes && form.new_password ? 'text-success-700 font-semibold' : 'text-surface-500'}`}>
            <CheckCircle2 className={`w-4 h-4 ${withinMaxBytes && form.new_password ? 'text-success-600' : 'text-surface-300'}`} />
            <span>Within 72-byte security limit</span>
          </div>
          <div className={`flex items-center gap-2 ${passwordsMatch ? 'text-success-700 font-semibold' : 'text-surface-500'}`}>
            <CheckCircle2 className={`w-4 h-4 ${passwordsMatch ? 'text-success-600' : 'text-surface-300'}`} />
            <span>Both passwords match</span>
          </div>
        </div>

        <Button
          type="submit"
          className="w-full py-3 text-base"
          loading={loading}
          disabled={!hasMinLength || !withinMaxBytes || !passwordsMatch}
          icon={ShieldCheck}
        >
          Update Password
        </Button>
      </form>
    </AuthRecoveryLayout>
  );
}
