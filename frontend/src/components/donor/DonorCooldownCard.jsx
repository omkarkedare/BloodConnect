import { useState } from 'react';
import {
  Clock,
  CheckCircle2,
  ShieldAlert,
  AlertTriangle,
  Calendar,
  Activity,
  HeartHandshake,
  Info,
  ArrowRight,
  ShieldCheck,
} from 'lucide-react';
import { Link } from 'react-router-dom';
import Card from '../ui/Card';
import Badge from '../ui/Badge';
import Button from '../ui/Button';
import donorService from '../../services/donorService';

const SOURCE_LABELS = {
  verified_record: 'Verified BloodConnect Record',
  self_reported: 'Self-Reported / External',
};

export default function DonorCooldownCard({ eligibility, compact = false, className = '', onHistoryUpdated }) {
  const [confirmMode, setConfirmMode] = useState('first_time');
  const [confirmDate, setConfirmDate] = useState('');
  const [submittingConfirm, setSubmittingConfirm] = useState(false);
  const [confirmError, setConfirmError] = useState(null);

  if (!eligibility) return null;

  const {
    eligibility_status,
    is_first_time_donor,
    in_cooldown,
    requires_history_confirmation,
    has_verified_history,
    cooldown_days,
    days_elapsed,
    days_remaining = 0,
    progress_percentage = 0,
    latest_donation_date,
    latest_donation_source,
    next_eligible_date,
    rule_applied,
    reasons = [],
    medical_fitness_disclaimer,
  } = eligibility;

  const todayIso = new Date().toISOString().split('T')[0];

  const handleConfirmSubmit = async (e) => {
    e.preventDefault();
    setConfirmError(null);
    if (confirmMode === 'known_date' && !confirmDate) {
      setConfirmError('Please select your last whole-blood donation date.');
      return;
    }
    if (confirmMode === 'known_date' && confirmDate > todayIso) {
      setConfirmError('Last donation date cannot be in the future.');
      return;
    }
    try {
      setSubmittingConfirm(true);
      await donorService.confirmHistory({
        donation_history_status: confirmMode,
        last_donation_date: confirmMode === 'known_date' ? confirmDate : null,
      });
      if (onHistoryUpdated) {
        await onHistoryUpdated();
      }
    } catch (err) {
      setConfirmError(err.response?.data?.detail || 'Failed to save donation history confirmation.');
    } finally {
      setSubmittingConfirm(false);
    }
  };

  const formatDate = (d) => {
    if (!d) return '—';
    return new Date(`${d}T00:00:00`).toLocaleDateString('en-IN', {
      year: 'numeric',
      month: 'short',
      day: 'numeric',
    });
  };

  let theme = {
    border: 'border-emerald-200',
    bg: 'bg-gradient-to-br from-emerald-50/70 via-white to-teal-50/40',
    iconBg: 'bg-emerald-100 text-emerald-700',
    barBg: 'bg-emerald-500',
    badgeColor: 'success',
    badgeText: is_first_time_donor ? 'First-Time Donor • Eligible' : 'Cooldown Complete • Eligible',
    title: is_first_time_donor ? 'Eligible to Donate Whole Blood' : 'Donation Cooldown Completed',
    Icon: is_first_time_donor ? HeartHandshake : CheckCircle2,
  };

  if (eligibility_status === 'in_cooldown') {
    theme = {
      border: 'border-amber-200',
      bg: 'bg-gradient-to-br from-amber-50/80 via-white to-orange-50/40',
      iconBg: 'bg-amber-100 text-amber-700',
      barBg: 'bg-amber-500',
      badgeColor: 'warning',
      badgeText: `${days_remaining} Day${days_remaining === 1 ? '' : 's'} Remaining`,
      title: 'Whole Blood Cooldown Active',
      Icon: Clock,
    };
  } else if (eligibility_status === 'pending_verification') {
    theme = {
      border: 'border-blue-200',
      bg: 'bg-gradient-to-br from-blue-50/70 via-white to-surface-50',
      iconBg: 'bg-blue-100 text-blue-700',
      barBg: 'bg-blue-500',
      badgeColor: 'info',
      badgeText: 'Verification Pending',
      title: 'Repeat Donations Paused Pending Verification',
      Icon: ShieldAlert,
    };
  } else if (eligibility_status === 'active_commitment') {
    theme = {
      border: 'border-indigo-200',
      bg: 'bg-gradient-to-br from-indigo-50/70 via-white to-surface-50',
      iconBg: 'bg-indigo-100 text-indigo-700',
      barBg: 'bg-indigo-500',
      badgeColor: 'info',
      badgeText: 'Active Commitment',
      title: 'Active Donation Commitment in Progress',
      Icon: Activity,
    };
  } else if (eligibility_status === 'review_required') {
    theme = {
      border: 'border-red-200',
      bg: 'bg-gradient-to-br from-red-50/70 via-white to-amber-50/40',
      iconBg: 'bg-red-100 text-red-700',
      barBg: 'bg-red-500',
      badgeColor: 'error',
      badgeText: requires_history_confirmation ? 'One-Time Confirmation Needed' : 'Review Required',
      title: requires_history_confirmation ? 'Confirm Your Prior Donation History' : 'Eligibility Review Required',
      Icon: AlertTriangle,
    };
  } else if (eligibility_status === 'incomplete_profile') {
    theme = {
      border: 'border-surface-200',
      bg: 'bg-surface-50/70',
      iconBg: 'bg-surface-200 text-surface-600',
      barBg: 'bg-surface-400',
      badgeColor: 'warning',
      badgeText: 'Profile Incomplete',
      title: 'Complete Profile to Calculate Cooldown',
      Icon: AlertTriangle,
    };
  }

  const StatusIcon = theme.Icon;
  const pct = Math.max(0, Math.min(100, progress_percentage || 0));

  return (
    <Card className={`p-5 sm:p-6 ${theme.border} ${theme.bg} ${className}`}>
      <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-4">
        <div className="flex items-start gap-3.5">
          <div className={`w-11 h-11 rounded-xl flex items-center justify-center shrink-0 shadow-xs ${theme.iconBg}`}>
            <StatusIcon className="w-5 h-5" />
          </div>
          <div>
            <div className="flex items-center gap-2 flex-wrap">
              <h3 className="text-base font-bold text-surface-900">{theme.title}</h3>
              <Badge color={theme.badgeColor}>{theme.badgeText}</Badge>
              {latest_donation_source && SOURCE_LABELS[latest_donation_source] && (
                <span className="inline-flex items-center px-2 py-0.5 rounded-full text-[11px] font-semibold bg-surface-100 text-surface-700 border border-surface-200">
                  Source: {SOURCE_LABELS[latest_donation_source]}
                </span>
              )}
            </div>
            <p className="text-xs text-surface-600 mt-1">
              {reasons[0] || rule_applied || 'Whole blood safety eligibility tracked automatically.'}
            </p>
            {reasons.length > 1 && (
              <ul className="mt-2 space-y-1">
                {reasons.slice(1).map((reason, idx) => (
                  <li key={idx} className="text-xs text-amber-800 flex items-start gap-1.5">
                    <AlertTriangle className="w-3.5 h-3.5 text-amber-600 shrink-0 mt-0.5" />
                    <span>{reason}</span>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>

        {(eligibility_status === 'in_cooldown' || (in_cooldown && days_remaining > 0)) && (
          <div className="bg-white/90 border border-amber-200 rounded-xl px-4 py-2.5 text-center shrink-0 shadow-xs">
            <span className="text-[11px] font-semibold uppercase tracking-wider text-amber-700 block">
              Remaining
            </span>
            <span className="text-2xl font-extrabold text-amber-900 leading-tight">
              {days_remaining}
            </span>
            <span className="text-[11px] text-amber-700 block">
              day{days_remaining === 1 ? '' : 's'}
            </span>
          </div>
        )}
      </div>

      {/* Progress Bar & Metrics */}
      {!compact && cooldown_days && latest_donation_date && (
        <div className="mt-5 pt-4 border-t border-surface-200/70">
          <div className="flex items-center justify-between text-xs mb-2">
            <span className="font-semibold text-surface-700">
              {rule_applied || `${cooldown_days}-day whole blood recovery`}
            </span>
            <span className="font-bold text-surface-800">
              {days_elapsed ?? 0} / {cooldown_days} days ({pct}%)
            </span>
          </div>
          <div className="w-full h-2.5 rounded-full bg-surface-200/80 overflow-hidden">
            <div
              className={`h-full rounded-full transition-all duration-500 ${theme.barBg}`}
              style={{ width: `${pct}%` }}
            />
          </div>
        </div>
      )}

      {/* Key Dates Grid */}
      {!compact && (
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 mt-4">
          <div className="bg-white/80 rounded-xl border border-surface-200/80 px-3.5 py-2.5">
            <span className="text-[11px] font-medium text-surface-500 block">Latest Donation</span>
            <span className="text-sm font-bold text-surface-900 flex items-center gap-1.5 mt-0.5">
              <Calendar className="w-3.5 h-3.5 text-surface-400" />
              {latest_donation_date ? formatDate(latest_donation_date) : (is_first_time_donor ? 'None (First-time)' : 'Not recorded')}
            </span>
          </div>

          <div className="bg-white/80 rounded-xl border border-surface-200/80 px-3.5 py-2.5">
            <span className="text-[11px] font-medium text-surface-500 block">Cooldown Rule</span>
            <span className="text-sm font-bold text-surface-900 mt-0.5 block">
              {cooldown_days ? `${cooldown_days} Days (${eligibility.gender === 'female' ? 'Female' : 'Male'})` : 'Review Required'}
            </span>
          </div>

          <div className="bg-white/80 rounded-xl border border-surface-200/80 px-3.5 py-2.5">
            <span className="text-[11px] font-medium text-surface-500 block">
              {next_eligible_date && in_cooldown && eligibility_status !== 'in_cooldown'
                ? 'Cooldown End Date'
                : 'Next Eligible Date'}
            </span>
            <span className="text-sm font-bold text-surface-900 mt-0.5 block">
              {next_eligible_date && (in_cooldown || eligibility_status === 'in_cooldown')
                ? formatDate(next_eligible_date)
                : eligibility_status === 'eligible'
                ? 'Eligible Now'
                : eligibility_status === 'pending_verification'
                ? 'After Admin Verification'
                : eligibility_status === 'active_commitment'
                ? 'After Commitment Resolves'
                : 'Pending Review'}
            </span>
          </div>
        </div>
      )}

      {/* Contextual Action Links & One-Time History Confirmation */}
      {eligibility_status === 'pending_verification' && (
        <div className="mt-4 flex justify-end">
          <Link to="/donor/appointments-donations?tab=history">
            <Button variant="outline" size="sm" icon={ArrowRight}>
              View Pending Donations
            </Button>
          </Link>
        </div>
      )}

      {requires_history_confirmation && !has_verified_history && !compact && (
        <form onSubmit={handleConfirmSubmit} className="mt-4 p-4 rounded-xl bg-white border border-amber-200 space-y-3">
          <div className="flex items-start gap-2">
            <ShieldCheck className="w-4 h-4 text-amber-600 shrink-0 mt-0.5" />
            <div>
              <h4 className="text-xs font-bold text-surface-900">One-Time Donation History Confirmation</h4>
              <p className="text-[11px] text-surface-600 mt-0.5">
                No prior verified BloodConnect donation records were found. Please confirm your history once so we can safely enable matching.
              </p>
            </div>
          </div>

          {confirmError && (
            <div className="text-xs text-red-700 bg-red-50 border border-red-200 rounded-lg px-3 py-2">
              {confirmError}
            </div>
          )}

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <select
              value={confirmMode}
              onChange={(e) => setConfirmMode(e.target.value)}
              className="w-full px-3 py-2 rounded-lg border border-surface-300 text-xs text-surface-900 bg-white focus:outline-none focus:ring-2 focus:ring-primary-500"
            >
              <option value="first_time">I am a first-time donor (never donated before)</option>
              <option value="known_date">I have donated before — enter last date</option>
              <option value="unknown">I have donated before — exact date unknown</option>
            </select>

            {confirmMode === 'known_date' && (
              <input
                type="date"
                value={confirmDate}
                max={todayIso}
                onChange={(e) => setConfirmDate(e.target.value)}
                required
                className="w-full px-3 py-2 rounded-lg border border-surface-300 text-xs text-surface-900 bg-white focus:outline-none focus:ring-2 focus:ring-primary-500"
              />
            )}
          </div>

          <div className="flex justify-end">
            <Button type="submit" size="sm" variant="primary" isLoading={submittingConfirm}>
              Confirm History Once
            </Button>
          </div>
        </form>
      )}

      {eligibility_status === 'review_required' && !requires_history_confirmation && (
        <div className="mt-4 flex justify-end">
          <Link to="/donor/profile">
            <Button variant="outline" size="sm" icon={ArrowRight}>
              Update Donation History / Profile
            </Button>
          </Link>
        </div>
      )}

      {/* Mandatory Medical Fitness Distinction */}
      <div className="mt-4 p-3 rounded-xl bg-white/75 border border-surface-200 text-[11px] text-surface-600 flex items-start gap-2">
        <Info className="w-4 h-4 text-surface-400 shrink-0 mt-0.5" />
        <span>
          <strong className="text-surface-800">Cooldown vs. Medical Fitness:</strong>{' '}
          {medical_fitness_disclaimer ||
            'Cooldown completion only confirms that the minimum 90/120-day inter-donation interval has passed. Official medical fitness to donate is always verified by blood bank clinicians.'}
        </span>
      </div>
    </Card>
  );
}
