import { Link } from 'react-router-dom';
import { ArrowLeft, Check, ShieldCheck } from 'lucide-react';
import BloodConnectLogo from '../common/BloodConnectLogo';

const STEPS = [
  { id: 1, label: 'Email' },
  { id: 2, label: 'Verify OTP' },
  { id: 3, label: 'Reset Password' },
];

export default function AuthRecoveryLayout({
  step = 1,
  title,
  subtitle,
  children,
}) {
  return (
    <div className="min-h-screen flex bg-surface-50">
      {/* Left Side: BloodConnect Branding Panel */}
      <div className="hidden lg:flex lg:w-1/2 bg-primary-900 text-white p-12 flex-col justify-between relative overflow-hidden">
        <div
          className="absolute inset-0 opacity-10"
          style={{
            backgroundImage:
              'radial-gradient(circle at 30% 70%, rgba(255,255,255,0.4) 0%, transparent 50%), radial-gradient(circle at 70% 30%, rgba(255,255,255,0.3) 0%, transparent 50%)',
          }}
        />

        <div className="relative z-10">
          <div className="mb-16">
            <Link to="/" className="inline-flex hover:opacity-90 transition-opacity">
              <BloodConnectLogo theme="dark" size="lg" showTagline />
            </Link>
          </div>
          <h1 className="text-5xl font-extrabold leading-tight mb-6">
            Account recovery.<br />
            <span className="text-primary-300">Fast &amp; verified.</span>
          </h1>
          <p className="text-lg text-primary-100 max-w-md leading-relaxed">
            Protect your BloodConnect donor, requester, or blood centre account with time-limited email OTP verification.
          </p>
        </div>

        <div className="relative z-10 bg-white/10 backdrop-blur-md p-6 rounded-2xl border border-white/20 flex items-start gap-4">
          <div className="w-10 h-10 rounded-xl bg-primary-500/30 border border-primary-300/30 flex items-center justify-center shrink-0">
            <ShieldCheck className="w-5 h-5 text-primary-100" />
          </div>
          <div>
            <p className="font-semibold text-sm text-white">Security Protection Active</p>
            <p className="text-xs text-primary-100/90 mt-1 leading-relaxed">
              Verification codes expire in 5 minutes, are single-use only, and automatically invalidate all prior active sessions once your password is updated.
            </p>
          </div>
        </div>
      </div>

      {/* Right Side: Recovery Form */}
      <div className="w-full lg:w-1/2 flex items-center justify-center p-6 sm:p-12">
        <div className="w-full max-w-md animate-fade-in-up">
          {/* Mobile Header */}
          <div className="lg:hidden text-center mb-8">
            <Link to="/" className="inline-flex justify-center">
              <BloodConnectLogo size="lg" showTagline />
            </Link>
          </div>

          {/* Step Progress Indicator */}
          <div className="mb-8">
            <div className="flex items-center justify-between gap-2">
              {STEPS.map((item, idx) => {
                const isDone = step > item.id;
                const isCurrent = step === item.id;
                return (
                  <div key={item.id} className="flex items-center flex-1 last:flex-none">
                    <div className="flex items-center gap-2">
                      <span
                        className={`w-7 h-7 rounded-full text-xs font-bold flex items-center justify-center transition-all duration-300 ${
                          isDone
                            ? 'bg-success-600 text-white shadow-xs'
                            : isCurrent
                              ? 'bg-primary-600 text-white ring-4 ring-primary-100'
                              : 'bg-surface-200 text-surface-500'
                        }`}
                      >
                        {isDone ? <Check className="w-3.5 h-3.5" /> : item.id}
                      </span>
                      <span
                        className={`text-xs font-semibold whitespace-nowrap ${
                          isCurrent
                            ? 'text-surface-900'
                            : isDone
                              ? 'text-success-700'
                              : 'text-surface-400'
                        }`}
                      >
                        {item.label}
                      </span>
                    </div>
                    {idx < STEPS.length - 1 && (
                      <div
                        className={`h-0.5 flex-1 mx-2 rounded-full transition-colors duration-300 ${
                          step > item.id ? 'bg-success-500' : 'bg-surface-200'
                        }`}
                      />
                    )}
                  </div>
                );
              })}
            </div>
          </div>

          <div className="mb-6">
            <h2 className="text-3xl font-bold text-surface-900 mb-2">{title}</h2>
            <p className="text-surface-500 text-sm sm:text-base">{subtitle}</p>
          </div>

          {children}

          <div className="mt-8 pt-6 border-t border-surface-200 text-center">
            <Link
              to="/login"
              className="inline-flex items-center gap-2 text-sm font-semibold text-surface-600 hover:text-primary-600 transition-colors"
            >
              <ArrowLeft className="w-4 h-4" />
              Back to Sign In
            </Link>
          </div>
        </div>
      </div>
    </div>
  );
}
