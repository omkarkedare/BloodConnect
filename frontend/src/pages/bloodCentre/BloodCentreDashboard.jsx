import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  Droplets, ShieldAlert, Clock, CheckCircle2, ClipboardList,
  Activity, FileText, Users, Heart, Award, PlusCircle, BarChart3,
} from 'lucide-react';
import bloodCentreService from '../../services/bloodCentreService';
import Card from '../../components/ui/Card';
import StatCard from '../../components/ui/StatCard';
import Badge from '../../components/ui/Badge';
import Alert from '../../components/ui/Alert';
import Spinner from '../../components/ui/Spinner';
import Button from '../../components/ui/Button';

export default function BloodCentreDashboard() {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const loadDashboard = () => {
    setLoading(true);
    setError('');
    bloodCentreService
      .getDashboard()
      .then((res) => setData(res.data))
      .catch((err) => setError(err.response?.data?.detail || 'Failed to load blood centre dashboard.'))
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    loadDashboard();
  }, []);

  if (loading) return <div className="flex justify-center py-12"><Spinner /></div>;
  if (error) {
    return (
      <div className="space-y-4">
        <Alert type="error" message={error} />
        <Button size="sm" variant="outline" onClick={loadDashboard}>Retry</Button>
      </div>
    );
  }
  if (!data) return null;

  const { centre, staff_permissions } = data;
  const approved = centre.status === 'approved';

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2.5 flex-wrap">
            <h1 className="text-2xl font-bold text-surface-900">{centre.name}</h1>
            <Badge color={approved ? 'success' : centre.status === 'pending_approval' ? 'warning' : 'error'}>
              {centre.status.replace('_', ' ').toUpperCase()}
            </Badge>
          </div>
          <p className="text-sm text-surface-500 mt-1">
            Licence: {centre.licence_number} • {centre.city}{centre.state ? `, ${centre.state}` : ''} • Role: {staff_permissions.staff_role.replace('_', ' ')}
          </p>
        </div>
        {approved && (
          <div className="flex flex-wrap gap-2">
            <Link to="/blood-centre/inventory"><Button variant="outline" size="sm">Stock</Button></Link>
            <Link to="/blood-centre/requests"><Button variant="outline" size="sm">Requests</Button></Link>
            <Link to="/blood-centre/reservations"><Button size="sm">Reservations</Button></Link>
            <Link to="/blood-centre/reports"><Button variant="outline" size="sm"><BarChart3 className="w-4 h-4 mr-1" />Reports</Button></Link>
          </div>
        )}
      </div>

      {!approved && (
        <Alert
          type="warning"
          message={
            centre.status === 'pending_approval'
              ? 'Your blood centre licence is awaiting administrator verification. Operational inventory and reservation actions are locked until approved.'
              : `Centre status is '${centre.status}'. ${centre.rejection_reason || 'Contact system administrator.'}`
          }
        />
      )}

      {/* Inventory & Stock Health */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <StatCard
          label="Usable Screened Units"
          value={data.usable_units_total ?? 0}
          icon={Droplets}
          color="success"
          trend="View component inventory"
          to="/blood-centre/inventory"
        />
        <StatCard
          label="Unscreened (Held)"
          value={data.unscreened_units_total ?? 0}
          icon={ShieldAlert}
          color="warning"
          trend="Screen batches to release"
          to="/blood-centre/inventory"
        />
        <StatCard
          label="Near-Expiry (<=7d)"
          value={data.near_expiry_batches ?? 0}
          icon={Clock}
          color="amber"
          trend="Monitor expiring batches"
          to="/blood-centre/inventory"
        />
        <StatCard
          label="Incoming Requests"
          value={data.matching_open_requests ?? 0}
          icon={FileText}
          color="primary"
          trend="Open requests in your city"
          to="/blood-centre/requests"
        />
      </div>

      {/* Reservations & Fulfillment */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <StatCard
          label="Active Reservations"
          value={data.active_reservations ?? data.pending_reservations ?? 0}
          icon={ClipboardList}
          color="warning"
          trend="Pending, accepted, reserved & partial"
          to="/blood-centre/reservations"
        />
        <StatCard
          label="Active Reserved Units"
          value={data.active_reserved_units ?? 0}
          icon={Activity}
          color="secondary"
          trend="Ready for blood issue"
          to="/blood-centre/reservations"
        />
        <StatCard
          label="Completed Reservations"
          value={data.completed_reservations ?? 0}
          icon={CheckCircle2}
          color="success"
          trend={`${data.issued_units_total ?? 0} unit(s) actually issued`}
          to="/blood-centre/reservations"
        />
        <StatCard
          label="Eligible Donors"
          value={data.eligible_donors_count ?? 0}
          icon={Users}
          color="purple"
          trend="Discover consented donors"
          to="/blood-centre/donor-finder"
        />
      </div>

      {/* Donor Operations & Appeals */}
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
        <StatCard
          label="Appointments & Donations"
          value={(data.upcoming_appointments ?? 0) + (data.pending_donations_to_verify ?? 0)}
          icon={Heart}
          color="primary"
          trend={`${data.upcoming_appointments ?? 0} upcoming • ${data.issued_certificates_count ?? data.verified_donations_count ?? 0} certificates`}
          to="/blood-centre/appointments-donations"
        />
        <StatCard
          label="Open Low-Stock Appeals"
          value={data.open_appeals ?? 0}
          icon={PlusCircle}
          color="amber"
          trend="Publish or review appeals"
          to="/blood-centre/appeals"
        />
      </div>

      <Card className="p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h2 className="text-base font-bold text-surface-900 mb-1">Operational Guardrails & Analytics</h2>
          <p className="text-xs text-surface-600">
            Unscreened and expired stock are automatically excluded from usable inventory and emergency routing.
            Authorized staff can verify actual donations and auto-issue QR certificates without routine admin approval.
          </p>
        </div>
        <Link to="/blood-centre/reports" className="shrink-0">
          <Button size="sm" variant="outline">
            <BarChart3 className="w-4 h-4 mr-1.5" /> Open Operational Reports
          </Button>
        </Link>
      </Card>
    </div>
  );
}
