import Badge from './Badge';

const statusColorMap = {
  open: 'green',
  in_progress: 'blue',
  fulfilled: 'purple',
  cancelled: 'gray',
  expired: 'red',
  pending: 'yellow',
  accepted: 'green',
  confirmed: 'green',
  rejected: 'red',
  verified: 'green',
  withdrawn: 'gray',
  matched: 'blue',
  partially_verified: 'yellow',
  donation_verified: 'green',
  donation_rejected: 'red',
  pending_verification: 'yellow',
  normal: 'blue',
  urgent: 'orange',
  critical: 'red',
  eligible: 'green',
  in_cooldown: 'yellow',
  active_commitment: 'blue',
  review_required: 'orange',
  incomplete_profile: 'gray',
};

const statusLabelMap = {
  open: 'Open',
  in_progress: 'In Progress',
  fulfilled: 'Fulfilled',
  cancelled: 'Cancelled',
  expired: 'Expired',
  pending: 'Pending',
  accepted: 'Accepted',
  confirmed: 'Confirmed',
  rejected: 'Rejected',
  verified: 'Verified',
  withdrawn: 'Withdrawn',
  matched: 'Matched',
  partially_verified: 'Partially Verified',
  donation_verified: 'Donation Verified',
  donation_rejected: 'Donation Rejected',
  pending_verification: 'Pending Verification',
  normal: 'Normal',
  urgent: 'Urgent',
  critical: 'Critical',
  eligible: 'Eligible',
  in_cooldown: 'In Cooldown',
  active_commitment: 'Active Commitment',
  review_required: 'Review Required',
  incomplete_profile: 'Incomplete Profile',
};

export default function StatusBadge({ status }) {
  return (
    <Badge color={statusColorMap[status] || 'gray'}>
      {statusLabelMap[status] || status}
    </Badge>
  );
}
