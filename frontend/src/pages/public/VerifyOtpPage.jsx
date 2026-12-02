import { useEffect, useRef, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { Clock, KeyRound, RefreshCw, ShieldCheck } from 'lucide-react';
import toast from 'react-hot-toast';
import authService from '../../services/authService';
import AuthRecoveryLayout from '../../components/auth/AuthRecoveryLayout';
import Button from '../../components/ui/Button';
import Alert from '../../components/ui/Alert';
import { RECOVERY_AUTH_STORAGE_KEY, RECOVERY_FLOW_STORAGE_KEY } from './ForgotPasswordPage';

const OTP_LENGTH = 6;

function loadStoredFlow(locationState) {
  if (locationState?.email) {
    return locationState;
  }
  try {
    const raw = sessionStorage.getItem(RECOVERY_FLOW_STORAGE_KEY);
    if (raw) {
      const parsed = JSON.parse(raw);
      if (parsed?.email) return parsed;
    }
  } catch {
    // ignore storage parse failures
  }
  return null;
}

function formatMMSS(totalSeconds) {
  const safe = Math.max(0, totalSeconds);
  const mins = Math.floor(safe / 60);
  const secs = safe % 60;
  return `${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`;
}

export default function VerifyOtpPage() {
  const location = useLocation();
  const navigate = useNavigate();
  const [flow, setFlow] = useState(() => loadStoredFlow(location.state));
  const [digits, setDigits] = useState(() => Array(OTP_LENGTH).fill(''));
  const [error, setError] = useState('');
  const [info, setInfo] = useState('');
  const [shake, setShake] = useState(false);
  const [verifying, setVerifying] = useState(false);
  const [resending, setResending] = useState(false);
  const [nowMs, setNowMs] = useState(() => Date.now());
  const inputRefs = useRef([]);

  useEffect(() => {
    const timer = setInterval(() => setNowMs(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);

  useEffect(() => {
    if (flow?.email) {
      inputRefs.current[0]?.focus();
    }
  }, [flow?.email]);

  const otpSecondsLeft = flow?.otpExpiresAt
    ? Math.max(0, Math.ceil((flow.otpExpiresAt - nowMs) / 1000))
    : 0;
  const resendSecondsLeft = flow?.resendAvailableAt
    ? Math.max(0, Math.ceil((flow.resendAvailableAt - nowMs) / 1000))
    : 0;

  const triggerShake = () => {
    setShake(true);
    setTimeout(() => setShake(false), 380);
  };

  if (!flow?.email) {
    return (
      <AuthRecoveryLayout
        step={2}
        title="Verify Your Email"
        subtitle="Start by entering your registered email address to receive a 6-digit verification code."
      >
        <Alert
          type="warning"
          title="No active recovery session"
          message="Please enter your email address first so we can send you a verification code."
          className="mb-6"
        />
        <Link to="/forgot-password">
          <Button className="w-full py-3">Request Verification Code</Button>
        </Link>
      </AuthRecoveryLayout>
    );
  }

  const otpValue = digits.join('');

  const handleDigitChange = (index, rawVal) => {
    const cleaned = rawVal.replace(/\D/g, '');
    if (!cleaned) {
      const next = [...digits];
      next[index] = '';
      setDigits(next);
      return;
    }

    if (cleaned.length > 1) {
      const pasted = cleaned.slice(0, OTP_LENGTH).split('');
      const next = Array(OTP_LENGTH).fill('');
      pasted.forEach((ch, idx) => {
        next[idx] = ch;
      });
      setDigits(next);
      const focusIdx = Math.min(pasted.length, OTP_LENGTH - 1);
      inputRefs.current[focusIdx]?.focus();
      return;
    }

    const next = [...digits];
    next[index] = cleaned;
    setDigits(next);
    if (error) setError('');
    if (index < OTP_LENGTH - 1) {
      inputRefs.current[index + 1]?.focus();
    }
  };

  const handleKeyDown = (index, e) => {
    if (e.key === 'Backspace') {
      if (!digits[index] && index > 0) {
        const next = [...digits];
        next[index - 1] = '';
        setDigits(next);
        inputRefs.current[index - 1]?.focus();
      }
    } else if (e.key === 'ArrowLeft' && index > 0) {
      inputRefs.current[index - 1]?.focus();
    } else if (e.key === 'ArrowRight' && index < OTP_LENGTH - 1) {
      inputRefs.current[index + 1]?.focus();
    }
  };

  const handlePaste = (e) => {
    e.preventDefault();
    const pasted = (e.clipboardData.getData('text') || '').replace(/\D/g, '').slice(0, OTP_LENGTH);
    if (!pasted) return;
    const next = Array(OTP_LENGTH).fill('');
    pasted.split('').forEach((ch, idx) => {
      next[idx] = ch;
    });
    setDigits(next);
    if (error) setError('');
    inputRefs.current[Math.min(pasted.length, OTP_LENGTH) - 1]?.focus();
  };

  const handleVerify = async (e) => {
    e.preventDefault();
    if (otpValue.length !== OTP_LENGTH) {
      setError('Please enter the complete 6-digit verification code.');
      triggerShake();
      return;
    }
    if (otpSecondsLeft <= 0) {
      setError('This verification code has expired. Please request a new code.');
      triggerShake();
      return;
    }

    setError('');
    setInfo('');
    setVerifying(true);
    try {
      const response = await authService.verifyResetOtp({
        email: flow.email,
        otp: otpValue,
      });
      const { reset_token, expires_in_seconds = 600 } = response.data || {};
      const authState = {
        email: flow.email,
        resetToken: reset_token,
        resetExpiresAt: Date.now() + expires_in_seconds * 1000,
      };
      sessionStorage.setItem(RECOVERY_AUTH_STORAGE_KEY, JSON.stringify(authState));
      sessionStorage.removeItem(RECOVERY_FLOW_STORAGE_KEY);
      toast.success('Verification code confirmed!');
      navigate('/reset-password', { replace: true, state: authState });
    } catch (err) {
      const detail = err.response?.data?.detail;
      setError(typeof detail === 'string' ? detail : 'Invalid or expired verification code.');
      triggerShake();
    } finally {
      setVerifying(false);
    }
  };

  const handleResend = async () => {
    if (resendSecondsLeft > 0 || resending) return;
    setError('');
    setInfo('');
    setResending(true);
    try {
      const response = await authService.resendResetOtp(flow.email);
      const { expires_in_seconds = 300, resend_cooldown_seconds = 60 } = response.data || {};
      const now = Date.now();
      const updatedFlow = {
        email: flow.email,
        otpExpiresAt: now + expires_in_seconds * 1000,
        resendAvailableAt: now + resend_cooldown_seconds * 1000,
      };
      setFlow(updatedFlow);
      setNowMs(now);
      setDigits(Array(OTP_LENGTH).fill(''));
      sessionStorage.setItem(RECOVERY_FLOW_STORAGE_KEY, JSON.stringify(updatedFlow));
      setInfo('A new 6-digit verification code has been sent. Any previous code is now invalid.');
      toast.success('New verification code sent.');
      inputRefs.current[0]?.focus();
    } catch (err) {
      const detail = err.response?.data?.detail;
      setError(typeof detail === 'string' ? detail : 'Unable to resend verification code.');
    } finally {
      setResending(false);
    }
  };

  return (
    <AuthRecoveryLayout
      step={2}
      title="Enter Verification Code"
      subtitle={
        <>
          We sent a 6-digit OTP to <span className="font-semibold text-surface-800">{flow.email}</span>.{' '}
          <Link to="/forgot-password" className="text-primary-600 font-semibold hover:underline">
            Change email
          </Link>
        </>
      }
    >
      {error && <Alert type="error" message={error} className="mb-5" />}
      {info && <Alert type="success" message={info} className="mb-5" />}

      <form onSubmit={handleVerify} className="space-y-6">
        <div>
          <label className="block text-sm font-medium text-surface-700 mb-3">
            6-Digit Verification Code
          </label>
          <div
            className={`grid grid-cols-6 gap-2 sm:gap-3 ${shake ? 'animate-gentle-shake' : ''}`}
            onPaste={handlePaste}
          >
            {digits.map((digit, index) => (
              <input
                key={index}
                ref={(el) => {
                  inputRefs.current[index] = el;
                }}
                type="text"
                inputMode="numeric"
                autoComplete={index === 0 ? 'one-time-code' : 'off'}
                maxLength={1}
                aria-label={`OTP digit ${index + 1}`}
                value={digit}
                onChange={(e) => handleDigitChange(index, e.target.value)}
                onKeyDown={(e) => handleKeyDown(index, e)}
                className={`h-12 sm:h-14 w-full text-center text-xl sm:text-2xl font-bold rounded-xl border bg-white text-surface-900 transition-all focus:outline-none focus:ring-2 focus:ring-primary-500 focus:border-primary-500 ${
                  digit
                    ? 'border-primary-400 bg-primary-50/30'
                    : error
                      ? 'border-danger-400'
                      : 'border-surface-300'
                }`}
              />
            ))}
          </div>
        </div>

        {/* Countdown & Expiry Banner */}
        <div className="flex items-center justify-between rounded-xl bg-surface-100 border border-surface-200 px-4 py-3 text-sm">
          <div className="flex items-center gap-2 text-surface-600">
            <Clock className="w-4 h-4 text-primary-600" />
            <span>Code expires in</span>
          </div>
          <span
            className={`font-mono font-bold ${
              otpSecondsLeft <= 0
                ? 'text-danger-600'
                : otpSecondsLeft <= 60
                  ? 'text-warning-600'
                  : 'text-surface-900'
            }`}
          >
            {otpSecondsLeft > 0 ? formatMMSS(otpSecondsLeft) : 'Expired'}
          </span>
        </div>

        <Button
          type="submit"
          className="w-full py-3 text-base"
          loading={verifying}
          disabled={otpValue.length !== OTP_LENGTH || otpSecondsLeft <= 0}
          icon={ShieldCheck}
        >
          Verify Code
        </Button>
      </form>

      <div className="mt-6 flex items-center justify-between text-sm">
        <span className="text-surface-500 flex items-center gap-1.5">
          <KeyRound className="w-4 h-4 text-surface-400" />
          Didn&apos;t receive the code?
        </span>
        <button
          type="button"
          onClick={handleResend}
          disabled={resendSecondsLeft > 0 || resending}
          className={`inline-flex items-center gap-1.5 font-semibold transition-colors ${
            resendSecondsLeft > 0 || resending
              ? 'text-surface-400 cursor-not-allowed'
              : 'text-primary-600 hover:text-primary-700 hover:underline cursor-pointer'
          }`}
        >
          <RefreshCw className={`w-3.5 h-3.5 ${resending ? 'animate-spin' : ''}`} />
          {resendSecondsLeft > 0 ? `Resend in ${resendSecondsLeft}s` : 'Resend OTP'}
        </button>
      </div>
    </AuthRecoveryLayout>
  );
}
